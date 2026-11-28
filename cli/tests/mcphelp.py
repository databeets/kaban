"""Helpers for the tests of `kaban mcp`: sessions, messages and an in-memory
run of the loop."""

import io
import json
from collections.abc import Callable
from typing import Any

from kaban_cli.settings import Session, Token
from kaban_mcp.protocol import Server
from kaban_mcp.serve import serve

MODERN_META = {
    "io.modelcontextprotocol/protocolVersion": "2026-07-28",
    "io.modelcontextprotocol/clientCapabilities": {},
}
TOKEN = "kaban_" + "c3" * 32


def make_session(
    url: str = "http://127.0.0.1:9",
    board: str | None = "alpha",
    card: str | None = None,
    run: str | None = None,
    actor: str | None = "agent:test",
    token: str | None = None,
) -> Session:
    return Session(
        url,
        board,
        board is None,
        card,
        run,
        actor,
        None if token is None else Token(token, "KABAN_TOKEN"),
    )


def request(method: str, message_id: Any = 1, **params: Any) -> dict[str, Any]:
    return {
        "jsonrpc": "2.0",
        "id": message_id,
        "method": method,
        "params": {**params, "_meta": MODERN_META},
    }


def call(name: str, arguments: Any = None, message_id: Any = 1) -> dict[str, Any]:
    params: dict[str, Any] = {"name": name}
    if arguments is not None:
        params["arguments"] = arguments
    return request("tools/call", message_id, **params)


def line(message: Any) -> bytes:
    return json.dumps(message).encode("utf-8") + b"\n"


def run_lines(server: Server, *lines: bytes) -> tuple[list[dict[str, Any]], bytes]:
    """Feed the lines to the loop; the parsed messages and the raw output."""
    out = io.BytesIO()
    serve(server, io.BytesIO(b"".join(lines)), out.write)
    raw = out.getvalue()
    return [json.loads(item) for item in raw.splitlines()], raw


def one(server: Server, message: Any) -> dict[str, Any]:
    (answer,) = run_lines(server, line(message))[0]
    return answer


def result(server: Server, message: Any) -> dict[str, Any]:
    answer = one(server, message)
    assert "error" not in answer, answer
    found: dict[str, Any] = answer["result"]
    return found


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


Lines = Callable[..., tuple[list[dict[str, Any]], bytes]]
