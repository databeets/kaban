"""In-place board rename: store, events, service, HTTP API, identity, and SSE."""

from __future__ import annotations

import asyncio
import json
import threading
import time
from collections.abc import Coroutine
from http.client import HTTPConnection
from pathlib import Path
from typing import Any

import pytest
import uvicorn
from fastapi.testclient import TestClient

from kaban.api import create_app
from kaban.board_service import (
    BoardService,
    ForbiddenError,
    InvalidError,
    NotFoundError,
)
from kaban.events import (
    AnyEvent,
    BoardRenamedEvent,
    EventHub,
    EventIdGenerator,
    Subscription,
)
from kaban.identity import ActorClaim, ActorMismatchError
from kaban.models import Board, Card, InvalidValue, NewCard
from kaban.sqlite_store import BoardNotFoundError, SqliteStore
from kaban.workflow import parse_workflow
from tests.helpers import OWNER, assert_error, build_app, make_board, make_card, move
from tests.identity_helpers import add_token, bearer
from tests.test_board_service import FakeClock, MemoryStore
from tests.workflow_helpers import document_review

OWNER_CLAIM = ActorClaim.unproven("owner")
AGENT_CLAIM = ActorClaim.unproven("agent:writer")
DISPATCHER_CLAIM = ActorClaim.unproven("dispatcher")
T0 = "2026-11-27T18:00:00Z"
T1 = "2026-11-27T19:00:00Z"


def run[T](coro: Coroutine[Any, Any, T]) -> T:
    return asyncio.run(coro)


def drain(subscription: Subscription) -> list[AnyEvent]:
    items: list[AnyEvent] = []
    while not subscription.queue.empty():
        items.append(subscription.queue.get_nowait())
    return items


def domain_card(
    card_id: str = "task-0001",
    board: str = "alpha",
    lane: str = "drafted",
) -> Card:
    return Card(
        id=card_id,
        board=board,
        title="A card",
        lane=lane,
        revision=1,
        lane_revision=1,
        created=T0,
        updated=T0,
        lane_entered=T0,
    )


# --- Events -------------------------------------------------------------------


def test_board_renamed_event_shape() -> None:
    event = BoardRenamedEvent(
        id="0000000000001-000000",
        at="2026-11-29T14:00:00Z",
        board="alpha",
        name="👩‍💻 amy",
        actor="owner",
    )
    assert event.to_json() == {
        "id": "0000000000001-000000",
        "at": "2026-11-29T14:00:00Z",
        "source": "board",
        "kind": "board.renamed",
        "board": "alpha",
        "name": "👩‍💻 amy",
        "actor": "owner",
    }


# --- SqliteStore --------------------------------------------------------------


def test_sqlite_store_rename_board_preserves_data_and_checks_missing(
    tmp_path: Path,
) -> None:
    custom = parse_workflow(document_review())
    with SqliteStore(tmp_path) as store:
        store.save_board(Board("alpha", "Alpha", T0), workflow=custom)
        store.save_board(Board("beta", "Beta", T0))
        c1 = domain_card("task-0001", "alpha", "drafted")
        store.save_card(c1)

        renamed = store.rename_board("alpha", "👩‍💻 amy")
        assert renamed == Board("alpha", "👩‍💻 amy", T0)
        assert store.get_board("alpha") == renamed
        assert store.get_board("beta") == Board("beta", "Beta", T0)
        assert store.get_workflow("alpha") == custom
        assert store.list_cards("alpha") == [c1]

        with pytest.raises(BoardNotFoundError):
            store.rename_board("nosuch", "Nope")

        with pytest.raises(InvalidValue):
            store.rename_board("alpha", "   ")
        assert store.get_board("alpha") == renamed

        store.delete_board("alpha", T1)
        with pytest.raises(BoardNotFoundError):
            store.rename_board("alpha", "After Delete")

    with SqliteStore(tmp_path) as reloaded:
        assert reloaded.get_board("alpha") is None
        assert reloaded.get_board("beta") == Board("beta", "Beta", T0)


# --- BoardService -------------------------------------------------------------


def test_service_rename_board_rules_events_and_noop() -> None:
    store = MemoryStore()
    hub = EventHub()
    clock = FakeClock()
    service = BoardService(store, hub, EventIdGenerator(), clock)
    listener = hub.subscribe()

    custom = parse_workflow(document_review())
    run(service.create_board("alpha", "Alpha", custom, actor=OWNER_CLAIM))
    card = run(service.create_card("alpha", NewCard(title="One"), OWNER_CLAIM))
    drain(listener)

    # Non-owners refused.
    with pytest.raises(ForbiddenError):
        run(service.rename_board("alpha", "Renamed", AGENT_CLAIM))
    with pytest.raises(ForbiddenError):
        run(service.rename_board("alpha", "Renamed", DISPATCHER_CLAIM))
    with pytest.raises(ForbiddenError):
        run(service.rename_board("alpha", "Renamed", ActorClaim.unproven("Owner")))
    assert drain(listener) == []

    # Invalid name refused with InvalidError before saving/emitting.
    for bad in ("", "   ", "two\nlines", "a\x00b"):
        with pytest.raises(InvalidError):
            run(service.rename_board("alpha", bad, OWNER_CLAIM))
    assert drain(listener) == []

    # Missing board raises NotFoundError.
    with pytest.raises(NotFoundError):
        run(service.rename_board("nosuch", "New Name", OWNER_CLAIM))

    # Happy path with emoji preserves created, workflow, and cards.
    clock.advance(60)
    renamed = run(service.rename_board("alpha", "👩‍💻 amy", OWNER_CLAIM))
    assert renamed == Board("alpha", "👩‍💻 amy", "2026-11-27T18:00:00Z")
    assert service.get_workflow("alpha") == custom
    assert service.list_cards("alpha") == [card]

    [event] = drain(listener)
    assert isinstance(event, BoardRenamedEvent)
    assert event.board == "alpha"
    assert event.name == "👩‍💻 amy"
    assert event.actor == "owner"
    assert event.at == "2026-11-27T18:01:00Z"

    # Renaming to the same name is a no-op (no save, no event).
    saves_before = store.saves
    same = run(service.rename_board("alpha", "👩‍💻 amy", OWNER_CLAIM))
    assert same == renamed
    assert store.saves == saves_before
    assert drain(listener) == []

    # Deleted board raises NotFoundError.
    run(service.delete_board("alpha", OWNER_CLAIM))
    with pytest.raises(NotFoundError):
        run(service.rename_board("alpha", "Back", OWNER_CLAIM))

    # Proven actor mismatch raises ActorMismatchError.
    run(service.create_board("beta", "Beta", actor=OWNER_CLAIM))
    with pytest.raises(ActorMismatchError):
        run(
            service.rename_board(
                "beta", "Beta 2", ActorClaim(proven="agent:x", declared="owner")
            )
        )


# --- HTTP API -----------------------------------------------------------------


def test_api_rename_board_happy_path_preserves_cards_workflow_comments_and_runs(
    tmp_path: Path,
) -> None:
    app = build_app(tmp_path)
    with TestClient(app, base_url="http://localhost") as client:
        wf = document_review()
        created = client.post(
            "/api/v1/boards",
            json={"key": "amy", "name": "Amy", "workflow": wf, **OWNER},
        )
        assert created.status_code == 201
        board_before = created.json()

        c1 = make_card(client, "amy", title="First")
        assert move(client, c1, "open-for-comment").status_code == 200
        assert (
            client.post(
                f"/api/v1/boards/amy/cards/{c1['id']}/comments",
                json={"text": "keep comment", **OWNER},
            ).status_code
            == 201
        )
        assert move(client, c1, "revising").status_code == 200
        claimed = client.post(
            f"/api/v1/boards/amy/cards/{c1['id']}/runs",
            json={"actor": "dispatcher", "lane_revision": 3},
        )
        assert claimed.status_code == 201

        res = client.patch(
            "/api/v1/boards/amy",
            json={"name": "👩‍💻 amy", **OWNER},
        )
        assert res.status_code == 200
        renamed = res.json()
        assert renamed == {
            "key": "amy",
            "name": "👩‍💻 amy",
            "created": board_before["created"],
        }

        # Board list and overview reflect the new name; cards and data remain.
        assert client.get("/api/v1/boards").json() == {"boards": [renamed]}
        assert len(client.get("/api/v1/boards/amy/cards").json()["cards"]) == 1
        assert (
            client.get("/api/v1/boards/amy/workflow").json()["lanes"][0]["slug"]
            == "drafted"
        )
        assert (
            len(
                client.get(
                    f"/api/v1/boards/amy/cards/{c1['id']}/comments"
                ).json()["comments"]
            )
            == 1
        )
        assert (
            len(
                client.get(f"/api/v1/boards/amy/cards/{c1['id']}/runs").json()[
                    "runs"
                ]
            )
            == 1
        )
        ov = client.get("/api/v1/overview?group=agents-working").json()
        assert ov["groups"][0]["entries"][0]["board_name"] == "👩‍💻 amy"


@pytest.mark.parametrize(
    "body",
    [
        {"actor": "owner"},
        {"name": "", "actor": "owner"},
        {"name": "   ", "actor": "owner"},
        {"name": None, "actor": "owner"},
        {"name": 123, "actor": "owner"},
        {"name": "line1\nline2", "actor": "owner"},
        {"name": "bad\x07char", "actor": "owner"},
        {"name": "Valid"},
        {"name": "Valid", "actor": "owner", "key": "other"},
    ],
)
def test_api_rename_board_invalid_bodies_are_400(
    tmp_path: Path, body: dict[str, Any]
) -> None:
    app = build_app(tmp_path)
    with TestClient(app, base_url="http://localhost") as client:
        make_board(client, "alpha")
        res = client.patch("/api/v1/boards/alpha", json=body)
        assert_error(res, 400)
        assert client.get("/api/v1/boards").json()["boards"][0]["name"] == "Alpha"


def test_api_rename_board_404_and_403_and_identity(tmp_path: Path) -> None:
    app = build_app(tmp_path)
    with TestClient(app, base_url="http://localhost") as client:
        assert_error(
            client.patch(
                "/api/v1/boards/nosuch", json={"name": "Nope", **OWNER}
            ),
            404,
        )
        make_board(client, "alpha")
        assert_error(
            client.patch(
                "/api/v1/boards/alpha",
                json={"name": "Hack", "actor": "agent:writer"},
            ),
            403,
        )
        assert_error(
            client.patch(
                "/api/v1/boards/alpha",
                json={"name": "Hack", "actor": "dispatcher"},
            ),
            403,
        )
        assert (
            client.post(
                "/api/v1/boards/alpha/delete",
                json={"actor": "owner", "confirm": "alpha"},
            ).status_code
            == 200
        )
        assert_error(
            client.patch(
                "/api/v1/boards/alpha", json={"name": "Zombie", **OWNER}
            ),
            404,
        )

    # Identity on: token required, non-owner 403, owner without body actor 200.
    tokens = tmp_path / "tokens.json"
    owner_tok, _ = add_token(tokens, "owner")
    agent_tok, _ = add_token(tokens, "agent:writer")
    store = SqliteStore(tmp_path / "ident_data")
    hub = EventHub()
    service = BoardService(store, hub, EventIdGenerator())
    ident_app = create_app(service, hub, tokens_file=tokens)
    with TestClient(ident_app, base_url="http://localhost") as client:
        assert (
            client.post(
                "/api/v1/boards",
                json={"key": "alpha", "name": "Alpha"},
                headers=bearer(owner_tok),
            ).status_code
            == 201
        )
        assert (
            client.patch("/api/v1/boards/alpha", json={"name": "X"}).status_code
            == 401
        )
        assert (
            client.patch(
                "/api/v1/boards/alpha",
                json={"name": "X"},
                headers=bearer(agent_tok),
            ).status_code
            == 403
        )
        res = client.patch(
            "/api/v1/boards/alpha",
            json={"name": "👩‍💻 amy"},
            headers=bearer(owner_tok),
        )
        assert res.status_code == 200
        assert res.json()["name"] == "👩‍💻 amy"


# --- SSE live stream + Last-Event-ID replay -----------------------------------


def _read_sse_event(response: Any) -> tuple[str, str, dict[str, Any]]:
    event_type = ""
    event_id = ""
    data_lines: list[str] = []
    while True:
        raw = response.readline()
        if not raw:
            raise AssertionError("unexpected EOF on SSE stream")
        line = raw.decode("utf-8").rstrip("\r\n")
        if line == "":
            if event_type and data_lines:
                return event_type, event_id, json.loads("\n".join(data_lines))
            event_type, event_id, data_lines = "", "", []
            continue
        if line.startswith(":"):
            continue
        key, _, val = line.partition(":")
        val = val.removeprefix(" ")
        if key == "event":
            event_type = val
        elif key == "id":
            event_id = val
        elif key == "data":
            data_lines.append(val)


def test_api_rename_board_emits_sse_and_replays_last_event_id(
    tmp_path: Path,
) -> None:
    store = SqliteStore(tmp_path / "sse_data")
    hub = EventHub()
    service = BoardService(store, hub, EventIdGenerator())
    app = create_app(service, hub, ping_seconds=60.0)
    run(service.create_board("alpha", "Alpha", actor=OWNER_CLAIM))
    c1 = run(service.create_card("alpha", NewCard(title="One"), OWNER_CLAIM))
    first_id = store.latest_event_id()
    assert first_id is not None

    server = uvicorn.Server(
        uvicorn.Config(app, host="127.0.0.1", port=0, log_level="error")
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    try:
        deadline = time.monotonic() + 5
        while not server.started:
            assert time.monotonic() < deadline
            time.sleep(0.01)
        port = int(server.servers[0].sockets[0].getsockname()[1])

        conn = HTTPConnection("127.0.0.1", port, timeout=5)
        conn.request("GET", "/api/v1/events/stream?board=alpha")
        resp = conn.getresponse()
        assert resp.status == 200

        # Trigger rename via HTTP.
        api = HTTPConnection("127.0.0.1", port, timeout=5)
        api.request(
            "PATCH",
            "/api/v1/boards/alpha",
            body=json.dumps({"name": "👩‍💻 amy", **OWNER}),
            headers={"Content-Type": "application/json"},
        )
        patch_resp = api.getresponse()
        assert patch_resp.status == 200
        api.close()

        ev_type, ev_id, payload = _read_sse_event(resp)
        assert ev_type == "board.renamed"
        assert payload == {
            "id": ev_id,
            "at": payload["at"],
            "source": "board",
            "kind": "board.renamed",
            "board": "alpha",
            "name": "👩‍💻 amy",
            "actor": "owner",
        }
        assert c1.id
        conn.close()

        # Reconnect with Last-Event-ID before the rename: replays board.renamed.
        replay_conn = HTTPConnection("127.0.0.1", port, timeout=5)
        replay_conn.request(
            "GET",
            "/api/v1/events/stream?board=alpha",
            headers={"Last-Event-ID": first_id},
        )
        replay_resp = replay_conn.getresponse()
        assert replay_resp.status == 200
        r_type, r_id, r_payload = _read_sse_event(replay_resp)
        assert (r_type, r_id, r_payload) == (ev_type, ev_id, payload)
        replay_conn.close()
    finally:
        server.should_exit = True
        thread.join(5)
