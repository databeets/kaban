"""Checks made on every request before routing, in a fixed order.

Host 421, then Origin 403 and content type 415 (POST, PATCH and PUT only), then body
size 413. They run before the app, so a refused request reaches no route.
"""

import asyncio
import re
from collections import deque

from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

MAX_BODY_BYTES = 1_048_576
# After refusing a request whose body is still arriving, the rest of the body is
# read and thrown away before the answer is sent, so the client has finished
# writing when we answer and does not lose the answer to a connection reset. The
# draining is bounded: a client that sends more than this, or sends slowly, gets
# the answer with `Connection: close` and the connection is closed.
DRAIN_MAX_BYTES = 4 * 1024 * 1024
DRAIN_SECONDS = 2.0
# Scope key under which a callable that aborts the connection is offered to the app.
ABORT_CONNECTION_KEY = "kaban.abort_connection"
BAD_HOST_STATUS = 421
BAD_ORIGIN_STATUS = 403
UNSUPPORTED_BODY_STATUS = 415
BODY_TOO_LARGE_STATUS = 413

_LOOPBACK = r"(127\.0\.0\.1|localhost)(:[0-9]{1,5})?"
# The methods that change something; the JSON-only and Origin rules cover all of them.
WRITE_METHODS = frozenset({"POST", "PATCH", "PUT"})
HOST_PATTERN = re.compile(_LOOPBACK, re.IGNORECASE)
ORIGIN_PATTERN = re.compile(rf"http://{_LOOPBACK}", re.IGNORECASE)


def _refuse(status: int, message: str) -> JSONResponse:
    return JSONResponse({"error": message}, status_code=status)


class RequestGuard:
    """Pure ASGI middleware; it passes non-HTTP scopes through."""

    def __init__(self, app: ASGIApp, max_body_bytes: int = MAX_BODY_BYTES) -> None:
        self._app = app
        self._max_body_bytes = max_body_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return
        headers = Headers(scope=scope)
        refusal = self._refusal_from_headers(scope["method"], headers)
        if refusal is not None:
            await _answer(refusal, scope, receive, send)
            return
        _offer_abort(scope, receive)
        messages = await self._read_body(receive)
        if messages is None:
            refusal = _refuse(BODY_TOO_LARGE_STATUS, "request body is too large")
            await _answer(refusal, scope, receive, send)
            return
        await self._app(scope, _replay(messages, receive), send)

    def _refusal_from_headers(
        self, method: str, headers: Headers
    ) -> JSONResponse | None:
        if HOST_PATTERN.fullmatch(headers.get("host", "")) is None:
            return _refuse(BAD_HOST_STATUS, "Host must be localhost or 127.0.0.1")
        if method in WRITE_METHODS:
            origin = headers.get("origin")
            if origin is not None and ORIGIN_PATTERN.fullmatch(origin) is None:
                return _refuse(BAD_ORIGIN_STATUS, "Origin is not allowed")
            media_type = headers.get("content-type", "").split(";")[0].strip().lower()
            if media_type != "application/json":
                return _refuse(
                    UNSUPPORTED_BODY_STATUS, "Content-Type must be application/json"
                )
        length = headers.get("content-length", "")
        if length.isascii() and length.isdigit() and int(length) > self._max_body_bytes:
            return _refuse(BODY_TOO_LARGE_STATUS, "request body is too large")
        return None

    async def _read_body(self, receive: Receive) -> list[Message] | None:
        """Read the body, stopping as soon as it is over the limit (then `None`)."""
        messages: list[Message] = []
        total = 0
        while True:
            message = await receive()
            messages.append(message)
            if message["type"] != "http.request":
                return messages
            total += len(message.get("body", b""))
            if total > self._max_body_bytes:
                return None
            if not message.get("more_body", False):
                return messages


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
