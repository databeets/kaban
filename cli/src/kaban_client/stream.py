"""Reading the server-sent event stream.

`parse_events` is the pure part: lines in, event objects out. `EventStream`
wraps an open HTTP response and turns every way the stream can stop (it ends,
it goes silent, the socket breaks) into `Unreachable`, because to a caller they
all mean the same: the connection is gone and events may have been missed.
"""

from collections.abc import Iterable, Iterator
from http.client import HTTPException, HTTPResponse
from socket import socket
from types import TracebackType
from typing import Self

from kaban_client.errors import UnexpectedAnswer, Unreachable
from kaban_client.shapes import (
    BOARD_DELETED,
    BOARD_RENAMED,
    COMMENTED,
    MOVED,
    RUN_CHANGED,
    UPDATED,
    JsonObject,
    check_event,
    parse_json,
)
from kaban_client.shapes import (
    CARD_ETA as CARD_ETA,
)
from kaban_client.watchdog import Watchdog

# The message types this client knows. Any other type is skipped, so a later
# server that adds a kind does not break `watch`.
EVENT_TYPES = (
    MOVED,
    UPDATED,
    CARD_ETA,
    COMMENTED,
    RUN_CHANGED,
    BOARD_DELETED,
    BOARD_RENAMED,
)


def _field(line: str) -> tuple[str, str]:
    """Split `name: value` as the SSE format says: one space after the colon is
    dropped, and a line with no colon is a field name with an empty value."""
    name, _, value = line.partition(":")
    return name, value.removeprefix(" ")


def parse_events(
    lines: Iterable[bytes], types: tuple[str, ...] = EVENT_TYPES
) -> Iterator[JsonObject]:
    """Yield the data of every message of one of `types` (by default
    `card.moved`, `card.updated`, `card.commented` and `run.changed`), in order.

    A message is the `event:` and `data:` lines up to a blank line. Comment
    lines (starting with `:`), other fields and messages of another type are
    dropped. A message cut off by the end of the input is dropped too.
    """
    event_type = ""
    data: list[str] = []
    for raw in lines:
        try:
            line = raw.decode("utf-8").rstrip("\r\n")
        except UnicodeDecodeError:
            raise UnexpectedAnswer("the event stream is not UTF-8 text") from None
        if line == "":
            if event_type in types and data:
                yield _event_object(event_type, "\n".join(data))
            event_type, data = "", []
        elif line.startswith(":"):
            continue
        else:
            name, value = _field(line)
            if name == "event":
                event_type = value
            elif name == "data":
                data.append(value)


def _event_object(event_type: str, text: str) -> JsonObject:
    try:
        parsed = parse_json(text)
    except ValueError:
        raise UnexpectedAnswer("an event's data is not JSON") from None
    if not isinstance(parsed, dict):
        raise UnexpectedAnswer("an event's data is not a JSON object")
    return check_event(event_type, parsed)


class EventStream:
    """An open event stream. Iterate it, or call `next_event` with a timeout."""

    def __init__(
        self,
        address: str,
        sock: socket,
        response: HTTPResponse,
        read_timeout: float,
        types: tuple[str, ...] = EVENT_TYPES,
    ) -> None:
        self._address = address
        # Kept apart from the connection object, which lets go of its socket
        # as soon as a response without a length starts.
        self._sock = sock
        self._response = response
        self._read_timeout = read_timeout
        self._events = parse_events(iter(response.readline, b""), types)
        self._watchdog: Watchdog | None = None

    def shut_down_after(self, seconds: float) -> None:
        """End the stream when `seconds` have passed in all, however slowly
        bytes arrive: the reader then sees the stream end."""
        self._watchdog = Watchdog(self._sock, seconds)

    def next_event(self, timeout: float | None = None) -> JsonObject:
        """Wait up to `timeout` seconds (the stream's own limit when None) for
        silence to count as a lost connection, and return the next event."""
        self._sock.settimeout(self._read_timeout if timeout is None else timeout)
        try:
            return next(self._events)
        except UnexpectedAnswer as error:
            error.status = 200  # the stream answered, but not as the API does
            raise
        except StopIteration:
            raise Unreachable(self._address, "the event stream ended") from None
        except TimeoutError:
            raise Unreachable(self._address, "the event stream went silent") from None
        except (OSError, HTTPException) as error:
            raise Unreachable(
                self._address, f"the event stream broke: {error}"
            ) from None

    def __iter__(self) -> Self:
        return self

    def __next__(self) -> JsonObject:
        return self.next_event()

    def close(self) -> None:
        if self._watchdog is not None:
            self._watchdog.cancel()
        self._response.close()
        self._sock.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.close()
