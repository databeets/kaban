"""The HTTP layer: routes, error shapes and the event stream."""

import asyncio
import contextlib
import json
import logging
import re
from collections import deque
from collections.abc import AsyncIterator, Callable, Mapping, Sequence
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.responses import Response
from starlette.types import Receive, Scope, Send

from kaban.access import (
    UNAUTHORIZED_STATUS,
    UNAVAILABLE_STATUS,
    proven_actor,
)
from kaban.board_service import (
    BoardBusyError,
    BoardService,
    ConflictError,
    DeleteFailedError,
    ForbiddenError,
    InvalidError,
    LanesInUseError,
    NotFoundError,
    RunConflict,
    StaleRevisionError,
)
from kaban.comments import comment_json
from kaban.events import AnyEvent, EventHub, StoredEvent, Subscription
from kaban.identity import ActorClaim, ActorMismatchError
from kaban.models import (
    Card,
    InvalidValue,
    board_json,
    card_json,
    format_timestamp,
    utc_now,
)
from kaban.overview import DEFAULT_LIMIT, GROUPS, MAX_LIMIT
from kaban.requests import (
    BoardBusyBody,
    BoardCreate,
    BoardCreateWithToken,
    BoardDelete,
    BoardDeletedOut,
    BoardDeleteWithToken,
    BoardOut,
    BoardRename,
    BoardRenameWithToken,
    CardCreate,
    CardCreateWithToken,
    CardEdit,
    CardEditWithToken,
    CardEtaUpdate,
    CardEtaUpdateWithToken,
    CardMove,
    CardMoveWithToken,
    CommentAdd,
    CommentAddWithToken,
    CommentOut,
    CommentsOut,
    OverviewOut,
    RunClaim,
    RunClaimWithToken,
    RunConflictBody,
    RunOut,
    RunReport,
    RunReportWithToken,
    RunsOut,
    WhoAmIOut,
    WorkflowOut,
    WorkflowReplace,
    WorkflowReplaceWithToken,
)
from kaban.runs import Run, run_json, run_summary
from kaban.safety import (
    ABORT_CONNECTION_KEY,
    BAD_HOST_STATUS,
    BAD_ORIGIN_STATUS,
    BODY_TOO_LARGE_STATUS,
    REQUEST_TIMEOUT_STATUS,
    UNSUPPORTED_BODY_STATUS,
    RequestGuard,
)
from kaban.tokens import TokensPath
from kaban.web import WebApp
from kaban.workflow import Workflow, parse_workflow, workflow_json
from kaban.workflows_sync import WorkflowSync

PING_SECONDS = 5.0
DISCONNECT_WAIT_SECONDS = 1.0
logger = logging.getLogger("uvicorn.error")
_warned_about_abort = False
API_PREFIX = "/api/v1"


class ErrorBody(BaseModel):
    error: str


class StaleBody(BaseModel):
    """The body of a 409 on a route that takes a revision.

    `card`, the card as it is now, is present for a stale revision and absent when
    the card's file was changed on the disk. `reason` is `file-changed` for a
    move refused because the runs file of the card, whose open run it would
    end, was changed on the disk.
    """

    error: str
    card: dict[str, Any] | None = None
    reason: Literal["file-changed"] | None = None


class LanesInUseBody(BaseModel):
    """The body of a 409 for a workflow replacement that would strand cards."""

    error: str
    lanes: list[str]


# For a move: the workflow's two refusals, besides the ones every write has.
MOVE_RESPONSES: dict[int | str, dict[str, Any]] = {
    403: {
        "model": ErrorBody,
        "description": (
            "The board's workflow allows this move, but not to the actor's kind "
            "(or the Origin is not loopback)."
        ),
    },
    409: {
        "model": StaleBody,
        "description": (
            "The board's workflow has no move from the card's lane to that lane, "
            "the revision or lane_revision sent is not the card's current one (the "
            "body then holds `card`, the card as it is now), or the card's file was "
            "changed on the disk, or the runs file of a card whose open run the move "
            "would end was (the body then holds `error` and `reason` "
            "`file-changed`)."
        ),
    },
}

# The full form, every key present, for GET and a successful PUT. The routes
# return plain dicts, so `response_model=None` keeps this as the only schema.
WORKFLOW_ANSWER: dict[int | str, dict[str, Any]] = {
    200: {"model": WorkflowOut, "description": "The board's workflow."}
}

WORKFLOW_RESPONSES: dict[int | str, dict[str, Any]] = {
    403: {
        "model": ErrorBody,
        "description": (
            "The actor is not an owner under the board's current workflow (or the "
            "Origin is not loopback)."
        ),
    },
    409: {
        "model": LanesInUseBody,
        "description": (
            "Lanes that still hold cards would disappear (`lanes` lists them, in "
            "board order), or the workflow file was changed on the disk (the body "
            "then holds only `error`)."
        ),
    },
}


# Comments: the answers are described in full (every key present).
COMMENTS_ANSWER: dict[int | str, dict[str, Any]] = {
    200: {"model": CommentsOut, "description": "The card's comments, oldest first."}
}
COMMENT_RESPONSES: dict[int | str, dict[str, Any]] = {
    201: {"model": CommentOut, "description": "The comment as added."},
    400: {
        "model": ErrorBody,
        "description": (
            "The request is invalid, or an answer names no question of this card."
        ),
    },
    409: {
        "model": ErrorBody,
        "description": (
            "The question already has an answer, the card's comments are full "
            "(500 comments or 10,485,760 bytes of text), or the card's comments "
            "file was changed on the disk."
        ),
    },
}


# For the routes that take a `revision`: a 409 may carry the current card.
STALE_RESPONSES: dict[int | str, dict[str, Any]] = {
    409: {
        "model": StaleBody,
        "description": (
            "The revision sent is not the card's current one (the body then holds "
            "`card`, the card as it is now), or the card's file was changed on "
            "the disk (the body then holds only `error`)."
        ),
    },
}


# Runs (`add-runs`): the answers of the run routes.
RUN_ANSWER: dict[int | str, dict[str, Any]] = {
    200: {"model": RunOut, "description": "The run."}
}
RUNS_ANSWER: dict[int | str, dict[str, Any]] = {
    200: {"model": RunsOut, "description": "The runs."}
}
RUN_NOT_FOUND: dict[int | str, dict[str, Any]] = {
    404: {"model": ErrorBody, "description": "The board, card or run does not exist."}
}
CLAIM_RESPONSES: dict[int | str, dict[str, Any]] = {
    201: {"model": RunOut, "description": "The new run, `claimed`."},
    403: {
        "model": ErrorBody,
        "description": (
            "The actor does not count as `dispatcher` under the board's workflow "
            "(or the Origin is not loopback)."
        ),
    },
    409: {
        "model": RunConflictBody,
        "description": (
            "Refused by the state of the card, its runs or its runs file; `reason` "
            "says which: `not-agent-lane`, `lane-revision`, `run-exists` (the body "
            "then also holds `run`, the run of the card's current visit), "
            "`blocked`, `runs-full` or `file-changed`."
        ),
    },
}
REPORT_RESPONSES: dict[int | str, dict[str, Any]] = {
    **RUN_ANSWER,
    **RUN_NOT_FOUND,
    403: {
        "model": ErrorBody,
        "description": (
            "The actor is neither the run's claimer nor its reporter, and for "
            "`failed` does not count as owner or dispatcher (or the Origin is not "
            "loopback)."
        ),
    },
    409: {
        "model": RunConflictBody,
        "description": (
            "`reason` is `run-ended` for a run that has ended, or `file-changed` "
            "for a runs file changed on the disk."
        ),
    },
}

# A board rename.
BOARD_RENAME_RESPONSES: dict[int | str, dict[str, Any]] = {
    200: {"model": BoardOut, "description": "The renamed board."},
    403: {
        "model": ErrorBody,
        "description": (
            "The actor does not count as `owner` under the board's workflow (or "
            "the Origin is not loopback)."
        ),
    },
}

# A board delete (`add-board-delete`).
DELETE_RESPONSES: dict[int | str, dict[str, Any]] = {
    200: {
        "model": BoardDeletedOut,
        "description": (
            "The board as it was, the number of cards its card list held, and "
            "the `deleted_at` timestamp written in storage."
        ),
    },
    400: {
        "model": ErrorBody,
        "description": (
            "The request is invalid, or `confirm` is not exactly the board's key."
        ),
    },
    403: {
        "model": ErrorBody,
        "description": (
            "The actor does not count as `owner` under the board's workflow (or "
            "the Origin is not loopback)."
        ),
    },
    409: {
        "model": BoardBusyBody,
        "description": (
            "Agents are working on cards of the board: runs in state `claimed` or "
            "`running`. `cards` lists those cards in ascending card number."
        ),
    },
    500: {
        "model": ErrorBody,
        "description": "The board could not be deleted in storage; nothing changed.",
    },
}

ERROR_RESPONSES: dict[int | str, dict[str, Any]] = {
    UNSUPPORTED_BODY_STATUS: {
        "model": ErrorBody,
        "description": "The request body is not declared as JSON.",
    },
    BODY_TOO_LARGE_STATUS: {
        "model": ErrorBody,
        "description": "The request body is over the size limit.",
    },
    REQUEST_TIMEOUT_STATUS: {
        "model": ErrorBody,
        "description": "The request body timed out.",
    },
    BAD_HOST_STATUS: {"model": ErrorBody, "description": "The Host is not loopback."},
    BAD_ORIGIN_STATUS: {
        "model": ErrorBody,
        "description": "The Origin of a POST, PATCH or PUT is not loopback.",
    },
    400: {"model": ErrorBody, "description": "The request is invalid."},
    404: {"model": ErrorBody, "description": "The board or card does not exist."},
    409: {"model": ErrorBody, "description": "The request clashes with existing data."},
}


# The answers only a server with identity on gives to a write. They are listed
# in its API description only: a server with identity off describes its API
# exactly as before.
BEARER_SCHEME = "bearer"
MISMATCH_NOTE = (
    "With identity on, also when the body names an `actor` other than the "
    "access token's."
)
IDENTITY_RESPONSES: dict[int | str, dict[str, Any]] = {
    UNAUTHORIZED_STATUS: {
        "model": ErrorBody,
        "description": (
            "The request has no valid access token. The answer has the header "
            '`WWW-Authenticate: Bearer realm="kaban"`.'
        ),
    },
    403: {
        "model": ErrorBody,
        "description": (
            "The body names an `actor` other than the access token's (or the "
            "Origin is not loopback)."
        ),
    },
    UNAVAILABLE_STATUS: {
        "model": ErrorBody,
        "description": "The server cannot use its tokens file.",
    },
}
SECURITY_SCHEMES: dict[str, Any] = {
    BEARER_SCHEME: {
        "type": "http",
        "scheme": "bearer",
        "description": (
            "An access token from `kaban-server token add`, needed on every write. "
            "Reads never need one."
        ),
    }
}


def write_responses(
    route: dict[int | str, dict[str, Any]], identity_on: bool
) -> dict[int | str, dict[str, Any]]:
    """A write route's own responses, with identity's answers when it is on."""
    if not identity_on:
        return route
    merged = {**IDENTITY_RESPONSES, **route}
    if 403 in route:
        own = route[403]
        merged[403] = {**own, "description": f"{own['description']} {MISMATCH_NOTE}"}
    return merged


def write_operation(model: type[BaseModel], identity_on: bool) -> dict[str, Any]:
    """The OpenAPI extras of a write: its body, and with identity on its token."""
    extra = body_schema(model)
    if identity_on:
        extra["security"] = [{BEARER_SCHEME: []}]
    return extra


class KabanApp(FastAPI):
    """FastAPI with its default 422 validation entries left out of the OpenAPI.

    With identity on, the description also declares the bearer token scheme
    (for the description only: the safety layer enforces it).
    """

    identity_on: bool = False

    def openapi(self) -> dict[str, Any]:
        schema = super().openapi()
        for path_item in schema.get("paths", {}).values():
            for operation in path_item.values():
                operation.get("responses", {}).pop("422", None)
        components = schema.get("components", {}).get("schemas", {})
        components.pop("HTTPValidationError", None)
        components.pop("ValidationError", None)
        if self.identity_on:
            schema.setdefault("components", {})["securitySchemes"] = SECURITY_SCHEMES
        return schema


def body_schema(model: type[BaseModel]) -> dict[str, Any]:
    """The OpenAPI request body for a route that reads its body itself."""
    schema = model.model_json_schema()
    return {
        "requestBody": {
            "required": True,
            "content": {"application/json": {"schema": schema}},
        }
    }


class RepeatedKeyError(ValueError):
    """A JSON object has the same key twice."""


def _object_without_repeats(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    if len({key for key, _ in pairs}) != len(pairs):
        raise RepeatedKeyError
    return dict(pairs)


async def read_body[M: BaseModel](request: Request, model: type[M]) -> M:
    """Read and validate the JSON body. This runs after the 404 lookups.

    The body is not a FastAPI parameter: FastAPI would validate it (400) before the
    handler could look up the board and card (404).
    """
    raw = await request.body()
    try:
        data = json.loads(
            raw.decode("utf-8"), object_pairs_hook=_object_without_repeats
        )
    except UnicodeDecodeError:
        raise InvalidError("body is not valid UTF-8") from None
    except RepeatedKeyError:
        raise InvalidError("body has a repeated key") from None
    except ValueError, RecursionError:
        raise InvalidError("body is not valid JSON") from None
    try:
        return model.model_validate(data, strict=True)
    except ValidationError as error:
        raise InvalidError(_message(error.errors()[0], skip=0)) from None


def create_app(
    service: BoardService,
    hub: EventHub,
    ping_seconds: float = PING_SECONDS,
    web_dir: Path | None = None,
    tokens_file: TokensPath | None = None,
    workflow_sync: WorkflowSync | None = None,
) -> FastAPI:
    """The app. With `tokens_file` set, identity is on for every write."""
    active_sync = workflow_sync if workflow_sync is not None else service.workflow_sync

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        watch_task: asyncio.Task[None] | None = None
        try:
            if active_sync is not None:
                await active_sync.sync_startup(service)
                watch_task = asyncio.create_task(active_sync.watch_loop(service))
            yield
        finally:
            if watch_task is not None:
                watch_task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await watch_task
            service.close()

    app = KabanApp(
        title="Kaban",
        version="0.6.0",
        responses=ERROR_RESPONSES,
        docs_url="/api/docs",
        openapi_url="/api/openapi.json",
        redoc_url=None,
        redirect_slashes=False,
        lifespan=lifespan,
    )
    identity_on = tokens_file is not None
    app.identity_on = identity_on
    app.add_middleware(RequestGuard, tokens_file=tokens_file)

    def card_answer(card: Card, *, with_body: bool) -> dict[str, Any]:
        """A card as every route returns it, with its two comment keys and `run`."""
        return service.card_entry(card, with_body=with_body)

    _add_error_handlers(app, card_answer)
    # The body forms: with identity off, exactly the ones that require `actor`.
    board_create: type[BoardCreateWithToken] = (
        BoardCreateWithToken if identity_on else BoardCreate
    )
    board_delete: type[BoardDeleteWithToken] = (
        BoardDeleteWithToken if identity_on else BoardDelete
    )
    board_rename: type[BoardRenameWithToken] = (
        BoardRenameWithToken if identity_on else BoardRename
    )
    card_create: type[CardCreateWithToken] = (
        CardCreateWithToken if identity_on else CardCreate
    )
    card_edit: type[CardEditWithToken] = CardEditWithToken if identity_on else CardEdit
    card_eta_update: type[CardEtaUpdateWithToken] = (
        CardEtaUpdateWithToken if identity_on else CardEtaUpdate
    )
    card_move: type[CardMoveWithToken] = CardMoveWithToken if identity_on else CardMove
    workflow_replace: type[WorkflowReplaceWithToken] = (
        WorkflowReplaceWithToken if identity_on else WorkflowReplace
    )
    run_claim: type[RunClaimWithToken] = RunClaimWithToken if identity_on else RunClaim
    run_report: type[RunReportWithToken] = (
        RunReportWithToken if identity_on else RunReport
    )

    comment_add: type[CommentAddWithToken] = (
        CommentAddWithToken if identity_on else CommentAdd
    )

    def claim(request: Request, declared: str | None) -> ActorClaim:
        """The write's actor claim: the token's actor, found by the safety layer,
        and the body's `actor`."""
        if not identity_on:
            return ActorClaim.unproven(declared)
        proven = proven_actor(request.scope)
        if proven is None:  # a write that escaped the token check: fail closed
            raise RuntimeError("a write reached a route without a checked token")
        return ActorClaim(proven=proven, declared=declared)

    async def known_board(board: str) -> str:
        """Answer 404 for an unknown board before the body is looked at.

        `async` keeps this on the event loop, the only thread that touches the store.
        """
        service.get_board(board)
        return board

    async def known_card(
        board: Annotated[str, Depends(known_board)], card_id: str
    ) -> str:
        """Answer 404 for an unknown card before the body is looked at."""
        service.get_card(board, card_id)
        return card_id

    CardIdInPath = Annotated[str, Depends(known_card)]
    BoardKeyInPath = Annotated[str, Depends(known_board)]
    api = APIRouter(prefix=API_PREFIX)

    @api.post(
        "/boards",
        status_code=201,
        openapi_extra=write_operation(board_create, identity_on),
        responses=write_responses({}, identity_on),
    )
    async def create_board(request: Request) -> dict[str, Any]:
        body = await read_body(request, board_create)
        workflow = _workflow(body.workflow) if body.has_workflow else None
        board = await service.create_board(
            body.key, body.name, workflow, actor=claim(request, body.actor)
        )
        return board_json(board)

    @api.get("/boards")
    async def list_boards() -> dict[str, Any]:
        return {"boards": [board_json(board) for board in service.list_boards()]}

    @api.patch(
        "/boards/{board}",
        openapi_extra=write_operation(board_rename, identity_on),
        responses=write_responses(BOARD_RENAME_RESPONSES, identity_on),
        response_model=None,
    )
    async def rename_board(board: BoardKeyInPath, request: Request) -> dict[str, Any]:
        body = await read_body(request, board_rename)
        renamed = await service.rename_board(
            board, body.name, claim(request, body.actor)
        )
        return board_json(renamed)

    @api.post(
        "/boards/{board}/delete",
        openapi_extra=write_operation(board_delete, identity_on),
        responses=write_responses(DELETE_RESPONSES, identity_on),
        response_model=None,
    )
    async def delete_board(board: BoardKeyInPath, request: Request) -> dict[str, Any]:
        body = await read_body(request, board_delete)
        # Exactly the key, letter case included and nothing trimmed: a request
        # sent to the wrong address deletes nothing.
        if body.confirm != board:
            raise InvalidError("confirm must repeat the board's key exactly")
        deleted, cards, deleted_at = await service.delete_board(
            board, claim(request, body.actor)
        )
        return {
            "board": board_json(deleted),
            "cards": cards,
            "deleted_at": deleted_at,
        }

    @api.post(
        "/boards/{board}/cards",
        status_code=201,
        openapi_extra=write_operation(card_create, identity_on),
        responses=write_responses({}, identity_on),
    )
    async def create_card(board: BoardKeyInPath, request: Request) -> dict[str, Any]:
        body = await read_body(request, card_create)
        card = await service.create_card(
            board, body.to_new_card(), claim(request, body.actor)
        )
        return card_answer(card, with_body=True)

    @api.get("/boards/{board}/cards")
    async def list_cards(
        board: BoardKeyInPath, lane: str | None = None
    ) -> dict[str, Any]:
        cards = service.list_cards(board, lane)
        return {"cards": [card_answer(card, with_body=False) for card in cards]}

    @api.get("/boards/{board}/cards/{card_id}")
    async def read_card(board: BoardKeyInPath, card_id: CardIdInPath) -> dict[str, Any]:
        return card_answer(service.get_card(board, card_id), with_body=True)

    @api.patch(
        "/boards/{board}/cards/{card_id}",
        openapi_extra=write_operation(card_edit, identity_on),
        responses=write_responses(STALE_RESPONSES, identity_on),
    )
    async def edit_card(
        board: BoardKeyInPath, card_id: CardIdInPath, request: Request
    ) -> dict[str, Any]:
        body = await read_body(request, card_edit)
        card = await service.edit_card(
            board,
            card_id,
            body.to_changes(),
            body.revision,
            claim(request, body.actor),
        )
        return card_answer(card, with_body=True)

    @api.put(
        "/boards/{board}/cards/{card_id}/eta",
        openapi_extra=write_operation(card_eta_update, identity_on),
        responses=write_responses({}, identity_on),
    )
    async def set_card_eta(
        board: BoardKeyInPath, card_id: CardIdInPath, request: Request
    ) -> dict[str, Any]:
        body = await read_body(request, card_eta_update)
        card = await service.set_card_eta(
            board,
            card_id,
            actor=claim(request, body.actor),
            eta=body.eta,
            eta_status=body.eta_status,
            eta_note=body.eta_note,
        )
        return card_answer(card, with_body=True)

    @api.get("/boards/{board}/workflow", responses=WORKFLOW_ANSWER, response_model=None)
    async def read_workflow(board: BoardKeyInPath) -> dict[str, Any]:
        return workflow_json(service.get_workflow(board))

    @api.put(
        "/boards/{board}/workflow",
        openapi_extra=write_operation(workflow_replace, identity_on),
        responses={
            **WORKFLOW_ANSWER,
            **write_responses(WORKFLOW_RESPONSES, identity_on),
        },
        response_model=None,
    )
    async def replace_workflow(
        board: BoardKeyInPath, request: Request
    ) -> dict[str, Any]:
        body = await read_body(request, workflow_replace)
        workflow = await service.replace_workflow(
            board, _workflow(body.workflow), claim(request, body.actor)
        )
        return workflow_json(workflow)

    @api.post(
        "/boards/{board}/cards/{card_id}/move",
        openapi_extra=write_operation(card_move, identity_on),
        responses=write_responses(MOVE_RESPONSES, identity_on),
    )
    async def move_card(
        board: BoardKeyInPath, card_id: CardIdInPath, request: Request
    ) -> dict[str, Any]:
        body = await read_body(request, card_move)
        card = await service.move_card(
            board,
            card_id,
            body.lane,
            claim(request, body.actor),
            body.revision,
            body.lane_revision,
        )
        return card_answer(card, with_body=False)

    @api.get(
        "/boards/{board}/cards/{card_id}/comments",
        responses=COMMENTS_ANSWER,
        response_model=None,
    )
    async def list_comments(
        board: BoardKeyInPath, card_id: CardIdInPath
    ) -> dict[str, Any]:
        comments = service.list_comments(board, card_id)
        return {"comments": [comment_json(comment) for comment in comments]}

    @api.post(
        "/boards/{board}/cards/{card_id}/comments",
        status_code=201,
        openapi_extra=write_operation(comment_add, identity_on),
        responses=write_responses(COMMENT_RESPONSES, identity_on),
        response_model=None,
    )
    async def add_comment(
        board: BoardKeyInPath, card_id: CardIdInPath, request: Request
    ) -> dict[str, Any]:
        body = await read_body(request, comment_add)
        comment = await service.add_comment(
            board,
            card_id,
            body.text,
            claim(request, body.actor),
            kind=body.comment_kind,
            answers=body.answers,
        )
        return comment_json(comment)

    # Runs (`add-runs`)

    async def known_run(
        board: BoardKeyInPath, card_id: CardIdInPath, run_id: str
    ) -> str:
        """Answer 404 for an unknown run before the body is looked at."""
        service.get_run(board, card_id, run_id)
        return run_id

    RunIdInPath = Annotated[str, Depends(known_run)]

    @api.post(
        "/boards/{board}/cards/{card_id}/runs",
        status_code=201,
        openapi_extra=write_operation(run_claim, identity_on),
        responses=write_responses(CLAIM_RESPONSES, identity_on),
        response_model=None,
    )
    async def claim_run(
        board: BoardKeyInPath, card_id: CardIdInPath, request: Request
    ) -> dict[str, Any]:
        body = await read_body(request, run_claim)
        run = await service.claim_run(
            board,
            card_id,
            body.lane_revision,
            claim(request, body.actor),
            reporter=body.reporter,
        )
        return run_json(run)

    @api.get(
        "/boards/{board}/cards/{card_id}/runs",
        responses={**RUNS_ANSWER, **RUN_NOT_FOUND},
        response_model=None,
    )
    async def list_runs(board: BoardKeyInPath, card_id: CardIdInPath) -> dict[str, Any]:
        return _runs_json(service.list_runs(board, card_id))

    @api.get(
        "/boards/{board}/cards/{card_id}/runs/{run_id}",
        responses={**RUN_ANSWER, **RUN_NOT_FOUND},
        response_model=None,
    )
    async def read_run(
        board: BoardKeyInPath, card_id: CardIdInPath, run_id: RunIdInPath
    ) -> dict[str, Any]:
        return run_json(service.get_run(board, card_id, run_id))

    @api.post(
        "/boards/{board}/cards/{card_id}/runs/{run_id}/report",
        openapi_extra=write_operation(run_report, identity_on),
        responses=write_responses(REPORT_RESPONSES, identity_on),
        response_model=None,
    )
    async def report_run(
        board: BoardKeyInPath,
        card_id: CardIdInPath,
        run_id: RunIdInPath,
        request: Request,
    ) -> dict[str, Any]:
        body = await read_body(request, run_report)
        run = await service.report_run(
            board,
            card_id,
            run_id,
            body.state,
            claim(request, body.actor),
            note=body.note,
            cost_usd=body.cost_usd,
            question=body.question,
        )
        return run_json(run)

    @api.get("/boards/{board}/open-runs", responses=RUNS_ANSWER, response_model=None)
    async def open_runs(board: BoardKeyInPath) -> dict[str, Any]:
        return _runs_json(service.open_runs(board))

    @api.get(
        "/whoami",
        responses=whoami_responses(identity_on),
        response_model=None,
        openapi_extra={"security": [{BEARER_SCHEME: []}]} if identity_on else None,
    )
    async def whoami(request: Request) -> dict[str, Any]:
        """Which actor the request's token acts as (the safety layer checked it)."""
        if not identity_on:
            return {"identity": False, "actor": None}
        actor = proven_actor(request.scope)
        if actor is None:  # a request that escaped the token check: fail closed
            raise RuntimeError("whoami reached the route without a checked token")
        return {"identity": True, "actor": actor}

    @api.get(
        "/overview",
        responses=OVERVIEW_RESPONSES,
        response_model=None,
        openapi_extra={"parameters": OVERVIEW_PARAMETERS},
    )
    async def overview(request: Request) -> dict[str, Any]:
        """What waits on the owner, which agents work, what waits on the outside,
        what is stuck and what was recently done, across every board.

        `async` keeps it on the event loop, between two writes (see
        `BoardService.overview`)."""
        group, limit = overview_query(request.query_params.multi_items())
        return service.overview(group, limit)

    @api.get("/events/stream")
    async def stream(
        request: Request,
        board: str | None = None,
        last_event_id: str | None = None,
    ) -> Response:
        if board is not None:
            service.get_board(board)
        raw_last_id = request.headers.get("last-event-id")
        if raw_last_id is None or raw_last_id.strip() == "":
            raw_last_id = last_event_id
        cursor = raw_last_id.strip() if raw_last_id is not None else ""
        # Subscribe before reading missed events from storage so no event can
        # slip between the replay snapshot and the live stream.
        subscription = hub.subscribe(board)
        try:
            replay = service.list_events_after(cursor, board) if cursor else []
        except BaseException:
            hub.unsubscribe(subscription)
            raise
        return EventStream(hub, subscription, ping_seconds, replay=replay)

    app.include_router(api)
    if web_dir is not None:
        # The router calls `default` only when no route matched at all, so every
        # API route and its 404/405 answers stay as they are.
        app.router.default = WebApp(web_dir, app.router.default)
    return app


def _runs_json(runs: list[Run]) -> dict[str, Any]:
    return {"runs": [run_json(run) for run in runs]}


# The overview (the `overview` spec). Its two query parameters are read by
# hand, so that a repeated one is refused instead of "the last one wins"; this
# is their description.
OVERVIEW_PARAMETERS: list[dict[str, Any]] = [
    {
        "name": "group",
        "in": "query",
        "required": False,
        "description": "Answer only this group.",
        "schema": {"type": "string", "enum": list(GROUPS)},
    },
    {
        "name": "limit",
        "in": "query",
        "required": False,
        "description": (
            "The most entries of each group to answer, after ordering; `count` "
            "stays the number of cards in the group. 0 answers counts only."
        ),
        "schema": {
            "type": "integer",
            "minimum": 0,
            "maximum": MAX_LIMIT,
            "default": DEFAULT_LIMIT,
        },
    },
]
OVERVIEW_RESPONSES: dict[int | str, dict[str, Any]] = {
    200: {
        "model": OverviewOut,
        "description": "The overview: the five groups, or the one asked for.",
    },
    400: {
        "model": ErrorBody,
        "description": (
            "`group` is not one of the five ids, `limit` is not a whole number "
            "from 0 to 500, or either is given more than once."
        ),
    },
}
_LIMIT_FORM = re.compile(r"^(0|[1-9][0-9]*)$")


def overview_query(items: list[tuple[str, str]]) -> tuple[str | None, int]:
    """`group` and `limit` from the query, each at most once; other parameters
    are ignored, as on the card list."""
    values: dict[str, list[str]] = {"group": [], "limit": []}
    for name, value in items:
        if name in values:
            values[name].append(value)
    for name, given in values.items():
        if len(given) > 1:
            raise InvalidError(f"{name} must be given at most once")
    group = values["group"][0] if values["group"] else None
    if group is not None and group not in GROUPS:
        raise InvalidError(f"group must be one of {', '.join(GROUPS)}")
    limit = DEFAULT_LIMIT
    if values["limit"]:
        text = values["limit"][0]
        # The length check keeps a huge number of digits from becoming an int.
        if not _LIMIT_FORM.fullmatch(text) or len(text) > 3 or int(text) > MAX_LIMIT:
            raise InvalidError(
                f"limit must be a whole number from 0 to {MAX_LIMIT}, in digits"
            )
        limit = int(text)
    return group, limit


def whoami_responses(identity_on: bool) -> dict[int | str, dict[str, Any]]:
    """`whoami` is the one read that needs a token, and only with identity on."""
    answer: dict[int | str, dict[str, Any]] = {
        200: {
            "model": WhoAmIOut,
            "description": (
                "`identity` false and `actor` null with identity off; else the "
                "actor of the request's access token."
            ),
        }
    }
    if not identity_on:
        return answer
    return {
        **answer,
        UNAUTHORIZED_STATUS: IDENTITY_RESPONSES[UNAUTHORIZED_STATUS],
        UNAVAILABLE_STATUS: IDENTITY_RESPONSES[UNAVAILABLE_STATUS],
    }


def _workflow(definition: object) -> Workflow:
    """Apply every rule of a definition, as sent; the request model did not."""
    try:
        return parse_workflow(definition)
    except InvalidValue as error:
        raise InvalidError(str(error)) from None


class EventStream(Response):
    """The server-sent events response for one subscriber.

    It is written by hand, not with Starlette's StreamingResponse, because it has
    to stop in the middle of a write: a subscriber the hub dropped may be blocked
    on a full socket, and nothing else would close that connection.
    """

    media_type = "text/event-stream"

    def __init__(
        self,
        hub: EventHub,
        subscription: Subscription,
        ping_seconds: float,
        replay: Sequence[StoredEvent] = (),
    ) -> None:
        super().__init__()
        self._hub = hub
        self._subscription = subscription
        self._ping_seconds = ping_seconds
        self._replay: deque[StoredEvent] = deque(replay)
        self._replayed_ids: set[str] = {event.event_id for event in replay}
        self._next_ping = 0.0

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        subscription = self._subscription
        _warn_once_if_no_abort(scope)
        watchers = [
            asyncio.create_task(subscription.dropped.wait()),
            asyncio.create_task(_wait_for_disconnect(receive)),
        ]
        try:
            await send(
                {
                    "type": "http.response.start",
                    "status": 200,
                    "headers": [
                        (b"content-type", b"text/event-stream; charset=utf-8"),
                        (b"cache-control", b"no-cache"),
                    ],
                }
            )
            self._next_ping = asyncio.get_running_loop().time() + self._ping_seconds
            chunk: str | None = ": connected\n\n"
            while chunk is not None and await _write(send, chunk, watchers):
                if (
                    subscription.ending
                    and subscription.queue.empty()
                    and not self._replay
                ):
                    # Its board was deleted and its `board.deleted` is written:
                    # an ordinary end of the response, not an abort.
                    await send(
                        {"type": "http.response.body", "body": b"", "more_body": False}
                    )
                    return
                chunk = await self._next_chunk(watchers)
            if subscription.dropped.is_set():
                abort = scope.get(ABORT_CONNECTION_KEY)
                if abort is not None:
                    abort()
                    # Let the server see the disconnect before this app returns, so
                    # it does not log an error for a response left unfinished.
                    await asyncio.wait({watchers[1]}, timeout=DISCONNECT_WAIT_SECONDS)
        finally:
            self._hub.unsubscribe(subscription)
            for watcher in watchers:
                watcher.cancel()

    async def _next_chunk(self, watchers: list[asyncio.Task[Any]]) -> str | None:
        """The next message to write (a due ping, else a replayed or live event).

        The ping is checked first, so a steady flow of events cannot starve it.
        Live events already sent during replay are skipped so reconnects never
        duplicate an event.
        """
        loop = asyncio.get_running_loop()
        if loop.time() >= self._next_ping:
            return self._ping()
        if self._replay:
            return _sse_stored_message(self._replay.popleft())
        while True:
            if loop.time() >= self._next_ping:
                return self._ping()
            if any(watcher.done() for watcher in watchers):
                return None
            if not self._subscription.queue.empty():
                event = self._subscription.queue.get_nowait()
                if event.id in self._replayed_ids:
                    self._replayed_ids.discard(event.id)
                    continue
                return _sse_message(event)
            waiting = asyncio.create_task(self._subscription.queue.get())
            done, _ = await asyncio.wait(
                {waiting, *watchers},
                timeout=max(0.0, self._next_ping - loop.time()),
                return_when=asyncio.FIRST_COMPLETED,
            )
            if waiting in done:
                event = waiting.result()
                if event.id in self._replayed_ids:
                    self._replayed_ids.discard(event.id)
                    continue
                return _sse_message(event)
            waiting.cancel()
            if any(watcher in done for watcher in watchers):
                return None
            return self._ping()

    def _ping(self) -> str:
        """The ping message, moving the next deadline on by whole intervals."""
        now = asyncio.get_running_loop().time()
        missed = int((now - self._next_ping) // self._ping_seconds)
        self._next_ping += (max(missed, 0) + 1) * self._ping_seconds
        return _ping_message(utc_now())


def _warn_once_if_no_abort(scope: Scope) -> None:
    """Say, once, that dropped subscribers cannot be disconnected promptly."""
    global _warned_about_abort
    if ABORT_CONNECTION_KEY not in scope and not _warned_about_abort:
        _warned_about_abort = True
        logger.warning(
            "kaban-server: cannot reach the connection to abort it; a subscriber "
            "that stops reading will keep its connection until it reads again "
            "(Uvicorn's internals may have changed)"
        )


async def _write(send: Send, text: str, watchers: list[asyncio.Task[Any]]) -> bool:
    """Send one chunk, giving up if the subscriber is dropped or the client leaves.

    Returns False when it gave up. A write blocked on a full socket is cancelled.
    """

    async def write() -> None:
        await send(
            {"type": "http.response.body", "body": text.encode(), "more_body": True}
        )

    writing = asyncio.create_task(write())
    done, _ = await asyncio.wait(
        {writing, *watchers}, return_when=asyncio.FIRST_COMPLETED
    )
    if writing in done:
        writing.result()
        return True
    writing.cancel()
    return False


async def _wait_for_disconnect(receive: Receive) -> None:
    while (await receive())["type"] != "http.disconnect":
        pass


def _sse_message(event: AnyEvent) -> str:
    data = json.dumps(event.to_json(), separators=(",", ":"))
    return f"event: {event.kind}\nid: {event.id}\ndata: {data}\n\n"


def _sse_stored_message(event: StoredEvent) -> str:
    return f"event: {event.kind}\nid: {event.event_id}\ndata: {event.payload_json}\n\n"


def _ping_message(now: datetime) -> str:
    """A `stream.ping` message: named, with no id, so it is not a card event."""
    data = json.dumps(
        {"kind": "stream.ping", "at": format_timestamp(now)}, separators=(",", ":")
    )
    return f"event: stream.ping\ndata: {data}\n\n"


def _error(
    status: int, message: str, headers: Mapping[str, str] | None = None
) -> JSONResponse:
    return JSONResponse({"error": message}, status_code=status, headers=headers)


def _message(error: Mapping[str, Any], skip: int) -> str:
    """A short message of our own for a validation error.

    `skip` drops the first location part when FastAPI adds one ("query").
    """
    parts = [str(part) for part in error["loc"] if not isinstance(part, int)]
    field = ".".join(parts[skip:])
    kind = error["type"]
    if kind in ("model_type", "model_attributes_type", "dict_type"):
        return "body must be a JSON object"
    if not field:
        return str(error.get("ctx", {}).get("error", "body is invalid"))
    if kind == "missing":
        return f"{field} is required"
    if kind == "extra_forbidden":
        return f"{field} is not allowed"
    if kind == "value_error":
        # A rule of the domain may name its field itself; name it only once.
        reason = str(error["ctx"]["error"])
        return reason if reason.startswith(f"{field} ") else f"{field} {reason}"
    if kind == "literal_error":
        expected = error.get("ctx", {}).get("expected")
        if expected:
            return f"{field} must be one of {str(expected).replace(chr(39), '')}"
        return f"{field} is not an accepted value"
    if kind in ("string_pattern_mismatch", "string_too_short"):
        return f"{field} has an invalid form"
    if kind == "greater_than_equal":
        return f"{field} must be at least {error.get('ctx', {}).get('ge')}"
    if kind == "less_than_equal":
        return f"{field} must be at most {error.get('ctx', {}).get('le')}"
    if kind in _TYPE_WORDS:
        return f"{field} must be {_TYPE_WORDS[kind]}"
    return f"{field} is invalid"


# What a value of the wrong JSON type should have been, in plain words.
_TYPE_WORDS = {
    "string_type": "a string",
    "int_type": "a whole number",
    "int_from_float": "a whole number",
    "float_type": "a number",
    "bool_type": "true or false",
    "list_type": "a list",
}


type CardAnswer = Callable[..., dict[str, Any]]


def _card_without_comments(card: Card, *, with_body: bool) -> dict[str, Any]:
    """For an app without the board service (only tests build one)."""
    return card_json(card, with_body=with_body)


def _add_error_handlers(
    app: FastAPI, card_answer: CardAnswer = _card_without_comments
) -> None:
    """The error shapes; `card_answer` writes the card inside a stale 409."""

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request: Request, exc: RequestValidationError) -> Any:
        return _error(400, _message(exc.errors()[0], skip=1))

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, exc: StarletteHTTPException) -> Any:
        messages = {404: "not found", 405: "method not allowed"}
        message = messages.get(exc.status_code, str(exc.detail))
        return _error(exc.status_code, message, exc.headers)

    @app.exception_handler(NotFoundError)
    async def not_found(request: Request, exc: NotFoundError) -> Any:
        return _error(404, str(exc))

    @app.exception_handler(StaleRevisionError)
    async def stale(request: Request, exc: StaleRevisionError) -> Any:
        body = {"error": str(exc), "card": card_answer(exc.card, with_body=True)}
        return JSONResponse(body, status_code=409)

    @app.exception_handler(RunConflict)
    async def run_conflict(request: Request, exc: RunConflict) -> Any:
        body: dict[str, Any] = {"error": str(exc), "reason": exc.reason}
        if exc.run is not None:
            body["run"] = run_summary(exc.run)
        return JSONResponse(body, status_code=409)

    @app.exception_handler(BoardBusyError)
    async def board_busy(request: Request, exc: BoardBusyError) -> Any:
        return JSONResponse({"error": str(exc), "cards": exc.cards}, status_code=409)

    @app.exception_handler(DeleteFailedError)
    async def delete_failed(request: Request, exc: DeleteFailedError) -> Any:
        return _error(500, str(exc))

    @app.exception_handler(LanesInUseError)
    async def lanes_in_use(request: Request, exc: LanesInUseError) -> Any:
        return JSONResponse({"error": str(exc), "lanes": exc.lanes}, status_code=409)

    @app.exception_handler(ActorMismatchError)
    async def not_the_tokens_actor(request: Request, exc: ActorMismatchError) -> Any:
        return _error(403, str(exc))

    @app.exception_handler(ForbiddenError)
    async def forbidden(request: Request, exc: ForbiddenError) -> Any:
        return _error(403, str(exc))

    @app.exception_handler(ConflictError)
    async def conflict(request: Request, exc: ConflictError) -> Any:
        return _error(409, str(exc))

    @app.exception_handler(InvalidError)
    async def invalid(request: Request, exc: InvalidError) -> Any:
        return _error(400, str(exc))

    @app.exception_handler(Exception)
    async def unexpected(request: Request, exc: Exception) -> Any:
        return _error(500, "internal error")
