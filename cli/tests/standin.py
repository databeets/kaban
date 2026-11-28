"""A small HTTP server that answers as a test says, and records what it got.

It stands in for a Kaban server, so the client is tested over a real socket.
Answers are close-delimited (HTTP/1.0), which keeps the stand-in simple.
"""

import contextlib
import json
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

Writer = Callable[[bytes], None]


@dataclass
class Seen:
    """One request as it arrived."""

    method: str
    target: str  # path and query
    headers: dict[str, str]  # names lower-cased
    body: bytes

    def json(self) -> Any:
        return json.loads(self.body)


@dataclass
class Reply:
    status: int = 200
    body: bytes | str | dict[str, Any] | None = None
    content_type: str = "application/json"
    headers: dict[str, str] = field(default_factory=dict)
    # For a stream: called with a `write` function once the headers are sent.
    stream: Callable[[Writer], None] | None = None
    # Accept the request and never answer.
    hang: bool = False


Handler = Callable[[Seen], Reply]


class StandIn:
    def __init__(self, handler: Handler | Reply) -> None:
        self.seen: list[Seen] = []
        self.handler: Handler = (
            handler if callable(handler) else (lambda _seen: handler)
        )
        self._stopped = threading.Event()
        owner = self

        class RequestHandler(BaseHTTPRequestHandler):
            def _answer(self) -> None:
                # The client may have given up on the answer, as some tests make it.
                with contextlib.suppress(BrokenPipeError, ConnectionResetError):
                    self._serve()

            def _serve(self) -> None:
                length = int(self.headers.get("Content-Length", "0"))
                seen = Seen(
                    self.command,
                    self.path,
                    {name.lower(): value for name, value in self.headers.items()},
                    self.rfile.read(length),
                )
                owner.seen.append(seen)
                reply = owner.handler(seen)
                if reply.hang:
                    owner._stopped.wait()
                    return
                self.send_response(reply.status)
                self.send_header("Content-Type", reply.content_type)
                for name, value in reply.headers.items():
                    self.send_header(name, value)
                self.end_headers()
                if reply.stream is not None:
                    reply.stream(self._write)
                    return
                body = reply.body
                if isinstance(body, dict):
                    body = json.dumps(body)
                if isinstance(body, str):
                    body = body.encode("utf-8")
                self.wfile.write(body or b"")

            def _write(self, data: bytes) -> None:
                self.wfile.write(data)
                self.wfile.flush()

            do_GET = do_POST = do_PATCH = do_PUT = _answer

            def log_message(self, format: str, *args: object) -> None:
                pass

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), RequestHandler)
        self._server.daemon_threads = True
        self.port: int = self._server.server_address[1]
        self.url = f"http://127.0.0.1:{self.port}"
        self._thread = threading.Thread(
            target=self._server.serve_forever, args=(0.02,), daemon=True
        )
        self._thread.start()

    def close(self) -> None:
        self._stopped.set()
        self._server.shutdown()
        self._server.server_close()
