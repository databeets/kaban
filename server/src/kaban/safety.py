"""Checks made on every request before routing, in a fixed order.

Host 421, then for POST, PATCH and PUT: Origin 403, the access token 401 or 503 (in
the API space, with identity on only), and content type 415; then body size 413.
With identity on, `GET /api/v1/whoami` has the same token check, after Host.
They run before the app, so a refused request reaches no route.
"""

import asyncio
import re
from collections import deque

from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from kaban.access import (
    UNAUTHORIZED_MESSAGE,
    WHOAMI_UNAUTHORIZED_MESSAGE,
    check_access,
    refusal_response,
    set_actor,
)
from kaban.tokens import TokensPath

MAX_BODY_BYTES = 1_048_576
# After refusing a request whose body is still arriving, the rest of the body is
# read and thrown away before the answer is sent, so the client has finished
# writing when we answer and does not lose the answer to a connection reset. The
# draining is bounded: a client that sends more than this, or sends slowly, gets
# the answer with `Connection: close` and the connection is closed.
DRAIN_MAX_BYTES = 4 * 1024 * 1024
DRAIN_SECONDS = 2.0
READ_BODY_SECONDS = 10.0
# Scope key under which a callable that aborts the connection is offered to the app.
ABORT_CONNECTION_KEY = "kaban.abort_connection"
BAD_HOST_STATUS = 421
BAD_ORIGIN_STATUS = 403
REQUEST_TIMEOUT_STATUS = 408
UNSUPPORTED_BODY_STATUS = 415
BODY_TOO_LARGE_STATUS = 413

_PORT = (
    r"(?:[1-9][0-9]{0,3}|[1-5][0-9]{4}|6[0-4][0-9]{3}"
    r"|65[0-4][0-9]{2}|655[0-2][0-9]|6553[0-5])"
)
_LOOPBACK = rf"(127\.0\.0\.1|localhost)(:{_PORT})?"
# The methods that change something; the JSON-only and Origin rules cover all of them.
WRITE_METHODS = frozenset({"POST", "PATCH", "PUT"})
HOST_PATTERN = re.compile(_LOOPBACK, re.IGNORECASE)
ORIGIN_PATTERN = re.compile(rf"https?://{_LOOPBACK}", re.IGNORECASE)
API_PATH = "/api"
# The one read that needs a token when identity is on: it says whose it is.
WHOAMI_PATH = "/api/v1/whoami"


def in_api_space(path: str) -> bool:
    """`/api` and every path under `/api/`, as the router and the web app see it."""
    return path == API_PATH or path.startswith(API_PATH + "/")


def _refuse(status: int, message: str) -> JSONResponse:
    return JSONResponse({"error": message}, status_code=status)


class RequestGuard:
    """Pure ASGI middleware; it passes non-HTTP scopes through.

    With `tokens_file` set, identity is on: a write in the API space needs a
    token found in that file, which is read again for every such write.
    """

    def __init__(
        self,
        app: ASGIApp,
        max_body_bytes: int = MAX_BODY_BYTES,
        tokens_file: TokensPath | None = None,
        read_body_seconds: float = READ_BODY_SECONDS,
    ) -> None:
        self._app = app
        self._max_body_bytes = max_body_bytes
        self._tokens_file = tokens_file
        self._read_body_seconds = read_body_seconds

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return
        headers = Headers(scope=scope)
        refusal = self._refusal_from_headers(scope, headers)
        if refusal is not None:
            await _answer(refusal, scope, receive, send)
            return
        _offer_abort(scope, receive)
        try:
            messages = await self._read_body(receive)
        except TimeoutError:
            refusal = _refuse(REQUEST_TIMEOUT_STATUS, "request body timed out")
            refusal.headers["connection"] = "close"
            await refusal(scope, receive, send)
            return
        if messages is None:
            refusal = _refuse(BODY_TOO_LARGE_STATUS, "request body is too large")
            await _answer(refusal, scope, receive, send)
            return
        await self._app(scope, _replay(messages, receive), send)

    def _refusal_from_headers(
        self, scope: Scope, headers: Headers
    ) -> JSONResponse | None:
        if HOST_PATTERN.fullmatch(headers.get("host", "")) is None:
            return _refuse(BAD_HOST_STATUS, "Host must be localhost or 127.0.0.1")
        if self._tokens_file is not None and _asks_who_am_i(scope):
            refused = self._token_refusal(
                scope,
                headers,
                self._tokens_file,
                what="request",
                unauthorized=WHOAMI_UNAUTHORIZED_MESSAGE,
            )
            if refused is not None:
                return refused
        if scope["method"] in WRITE_METHODS:
            origin = headers.get("origin")
            if origin is not None and ORIGIN_PATTERN.fullmatch(origin) is None:
                return _refuse(BAD_ORIGIN_STATUS, "Origin is not allowed")
            if self._tokens_file is not None and in_api_space(scope["path"]):
                refused = self._token_refusal(scope, headers, self._tokens_file)
                if refused is not None:
                    return refused
            media_type = headers.get("content-type", "").split(";")[0].strip().lower()
            if media_type != "application/json":
                return _refuse(
                    UNSUPPORTED_BODY_STATUS, "Content-Type must be application/json"
                )
        length = headers.get("content-length", "")
        if length.isascii() and length.isdigit() and int(length) > self._max_body_bytes:
            return _refuse(BODY_TOO_LARGE_STATUS, "request body is too large")
        return None

    @staticmethod
    def _token_refusal(
        scope: Scope,
        headers: Headers,
        tokens_file: TokensPath,
        what: str = "write",
        unauthorized: str = UNAUTHORIZED_MESSAGE,
    ) -> JSONResponse | None:
        """The access token check: a refusal, or None with the actor in the scope.

        `what` names the request in the log line; `unauthorized` is the 401's text.
        """
        verdict = check_access(headers, tokens_file)
        refused = refusal_response(scope, verdict, what, unauthorized)
        if refused is not None:
            return refused
        if verdict.actor is None:  # cannot happen; fail closed if it does
            raise RuntimeError("an access check found neither actor nor fault")
        set_actor(scope, verdict.actor)
        return None

    async def _read_body(self, receive: Receive) -> list[Message] | None:
        """Read the body; raise `TimeoutError` on timeout, return `None` over limit."""
        messages: list[Message] = []
        total = 0
        loop = asyncio.get_running_loop()
        deadline = loop.time() + self._read_body_seconds
        while True:
            remaining = deadline - loop.time()
            if remaining <= 0:
                raise TimeoutError
            message = await asyncio.wait_for(receive(), timeout=remaining)
            messages.append(message)
            if message["type"] != "http.request":
                return messages
            total += len(message.get("body", b""))
            if total > self._max_body_bytes:
                return None
            if not message.get("more_body", False):
                return messages


def _asks_who_am_i(scope: Scope) -> bool:
    """A read of `whoami` (a write there gets the write's checks anyway)."""
    return scope["method"] not in WRITE_METHODS and scope["path"] == WHOAMI_PATH


def _offer_abort(scope: Scope, receive: Receive) -> None:
    """Put a function that drops the connection at once into the scope, if possible.

    Uvicorn closes a connection politely, which waits for the client to read what
    is already buffered, so a client that never reads would keep it open. The
    ASGI interface has no way to say "abort", so this reaches the transport that
    belongs to the `receive` Uvicorn gave us. If Uvicorn changes and the transport
    is not found, nothing is offered and the stream falls back to a polite close.
    """
    transport = getattr(getattr(receive, "__self__", None), "transport", None)
    abort = getattr(transport, "abort", None)
    if callable(abort):
        scope[ABORT_CONNECTION_KEY] = abort


async def _drain(receive: Receive) -> bool:
    """Read and discard the rest of the request body, within the bounds.

    Returns True if the whole body was read or the client has gone, False if a
    bound was reached first. Nothing is kept, so memory use does not grow.
    """
    total = 0
    try:
        async with asyncio.timeout(DRAIN_SECONDS):
            while True:
                message = await receive()
                if message["type"] != "http.request":
                    return True
                if not message.get("more_body", False):
                    return True
                total += len(message.get("body", b""))
                if total > DRAIN_MAX_BYTES:
                    return False
    except TimeoutError:
        return False


async def _answer(
    response: JSONResponse, scope: Scope, receive: Receive, send: Send
) -> None:
    """Send a refusal after draining the request body (see `DRAIN_MAX_BYTES`)."""
    if not await _drain(receive):
        response.headers["connection"] = "close"
    await response(scope, receive, send)


def _replay(messages: list[Message], receive: Receive) -> Receive:
    """Give the app the messages already read, then the real `receive`."""
    pending = deque(messages)

    async def replay() -> Message:
        if pending:
            return pending.popleft()
        return await receive()

    return replay
