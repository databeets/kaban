"""The loop of `kaban mcp` (design decision 4): read a line, answer it, until
the input ends.

Standard output belongs to the protocol alone. At the start the program keeps a
private copy of it and points descriptor 1 and `sys.stdout` at standard error,
so nothing else in the process can ever write to the protocol channel.
"""

import contextlib
import os
import sys
from collections.abc import Callable
from typing import BinaryIO

from kaban_cli.settings import Session
from kaban_client.shapes import JsonObject
from kaban_mcp.protocol import INVALID_REQUEST, Server, error_message
from kaban_mcp.results import dump, plain

LIMIT = 4_194_304  # bytes in one line, without its line feed
_CHUNK = 65_536

Write = Callable[[bytes], object]


class _Gone(Exception):
    """The harness closed the protocol channel."""


def _blank(line: bytes) -> bool:
    return line.strip(b" \t") == b""


def _drop_rest(reader: BinaryIO) -> None:
    """Read and drop the rest of an over-long line, up to its line feed."""
    while True:
        chunk = reader.readline(_CHUNK)
        if not chunk or chunk.endswith(b"\n"):
            return


def serve(server: Server, reader: BinaryIO, write: Write) -> None:
    """Answer each line of `reader` with the server's messages until it ends,
    then close what is still open. A failed write ends the loop quietly."""

    def send(messages: list[JsonObject]) -> None:
        for message in messages:
            try:
                write((dump(message) + "\n").encode("utf-8"))
            except OSError as error:
                raise _Gone from error

    try:
        while True:
            line = reader.readline(LIMIT + 1)
            if not line:
                break
            if len(line) > LIMIT and not line.endswith(b"\n"):
                _drop_rest(reader)
                send([error_message(None, INVALID_REQUEST, "line too long")])
                continue
            line = line.removesuffix(b"\n").removesuffix(b"\r")
            if _blank(line):
                continue
            send(server.handle(line))
        send(server.finish())
    except _Gone:
        return


def _fd_writer(fd: int) -> Write:
    def write(data: bytes) -> None:
        view = memoryview(data)
        while view:
            written = os.write(fd, view)
            view = view[written:]

    return write


def note(line: str) -> None:
    """One line on standard error, best effort: a harness that closed it or
    stopped reading never ends the program or loses a request."""
    with contextlib.suppress(OSError):
        _fd_writer(2)((line + "\n").encode("utf-8", "replace"))


def run(session: Session) -> int:
    """Serve on this process's standard input and output; exit status 0."""
    sys.stdout.flush()
    protocol_fd = os.dup(1)
    os.dup2(2, 1)
    sys.stdout = sys.stderr
    scope = "all boards" if session.board is None else f"board {plain(session.board)}"
    actor = "the token's actor" if session.actor is None else plain(session.actor)
    note(f"kaban mcp: serving {scope} as {actor}")
    try:
        serve(Server(session, log=note), sys.stdin.buffer, _fd_writer(protocol_fd))
    finally:
        os.close(protocol_fd)
    return 0
