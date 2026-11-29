"""A stand-in that behaves like one board of a Kaban server: it keeps card
lanes, lists them, and streams `card.moved` events to its subscribers."""

import json
import queue
import threading
import time
from urllib.parse import parse_qs, urlsplit

from tests.standin import Reply, Seen, StandIn, Writer

LANES = ["inbox", "propose", "approve", "implement", "verify", "needs-input", "archive"]


class FakeKaban:
    def __init__(self, board: str = "alpha") -> None:
        self.board = board
        self.lanes: dict[str, str] = {}
        self._subscribers: list[queue.Queue[bytes | None]] = []
        self._lock = threading.Lock()
        self._closing = False
        self._counter = 0
        self.opens = 0  # how many streams have been opened in all
        self.gone = False  # the board was deleted
        self.server = StandIn(self._handle)
        self.url = self.server.url

    # What a test does to the board

    def add_card(self, card_id: str, lane: str = "inbox") -> None:
        self.lanes[card_id] = lane

    def move(self, card_id: str, lane: str, announce: bool = True) -> None:
        previous = self.lanes[card_id]
        self.lanes[card_id] = lane
        if announce:
            self.announce(card_id, previous, lane)

    def announce(self, card_id: str, previous: str, lane: str) -> None:
        """Send a `card.moved` event without changing the card."""
        self._counter += 1
        event = {
            "id": f"e{self._counter}",
            "at": "2026-01-01T00:00:00Z",
            "source": "board",
            "kind": "card.moved",
            "board": self.board,
            "card": card_id,
            "lane": lane,
            "from": previous,
            "revision": self._counter,
            "key": f"{card_id}:{lane}:{self._counter}",
            "actor": "agent:test",
        }
        data = json.dumps(event)
        self._send(f"event: card.moved\nid: {event['id']}\ndata: {data}\n\n".encode())

    def announce_edit(self, card_id: str, lane: str) -> None:
        """Send a `card.updated` event for a card that is in `lane`."""
        self._counter += 1
        event = {
            "id": f"e{self._counter}",
            "at": "2026-01-01T00:00:00Z",
            "source": "board",
            "kind": "card.updated",
            "board": self.board,
            "card": card_id,
            "lane": lane,
            "fields": ["title"],
            "revision": self._counter,
            "key": f"{card_id}:updated:{self._counter}",
            "actor": "agent:test",
        }
        data = json.dumps(event)
        self._send(f"event: card.updated\nid: {event['id']}\ndata: {data}\n\n".encode())

    def delete_board(self, announce: bool = True) -> None:
        """Delete the board: send its `board.deleted` and end every stream, as
        the real server ends a filtered one; afterwards the board is 404."""
        self.gone = True
        if announce:
            self._counter += 1
            event = {
                "id": f"e{self._counter}",
                "at": "2026-01-01T00:00:00Z",
                "source": "board",
                "kind": "board.deleted",
                "board": self.board,
                "actor": "owner",
            }
            data = json.dumps(event)
            self._send(
                f"event: board.deleted\nid: {event['id']}\ndata: {data}\n\n".encode()
            )
        self._send(None)

    def drop_streams(self) -> None:
        """End every open stream, as a stopped server does."""
        self._send(None)

    def wait_for_subscribers(self, count: int = 1) -> None:
        deadline = time.monotonic() + 10
        while len(self._subscribers) < count:
            assert time.monotonic() < deadline, "nobody subscribed"
            time.sleep(0.01)

    def wait_for_opens(self, count: int) -> None:
        deadline = time.monotonic() + 10
        while self.opens < count:
            assert time.monotonic() < deadline, "the stream was not opened again"
            time.sleep(0.01)

    def close(self) -> None:
        self._closing = True
        self.server.close()

    # The server side

    def _send(self, data: bytes | None) -> None:
        with self._lock:
            subscribers = list(self._subscribers)
        for subscriber in subscribers:
            subscriber.put(data)

    def _handle(self, seen: Seen) -> Reply:
        parts = urlsplit(seen.target)
        query = parse_qs(parts.query)
        if self.gone:
            return Reply(404, {"error": "board not found"})
        if parts.path == "/api/v1/events/stream":
            if query.get("board", [self.board]) != [self.board]:
                return Reply(404, {"error": "no such board"})
            # Subscribed before the headers go out, as the real server does.
            mine: queue.Queue[bytes | None] = queue.Queue()
            with self._lock:
                self._subscribers.append(mine)
                self.opens += 1
            return Reply(
                200,
                content_type="text/event-stream",
                stream=lambda write: self._stream(write, mine),
            )
        if parts.path == f"/api/v1/boards/{self.board}/cards":
            lane = query.get("lane", [None])[0]
            if lane is not None and lane not in LANES:
                return Reply(400, {"error": f"{lane} is not a lane"})
            cards = [
                {"id": card_id, "lane": card_lane, "title": card_id, "revision": 1}
                for card_id, card_lane in self.lanes.items()
                if lane is None or card_lane == lane
            ]
            return Reply(200, {"cards": cards})
        return Reply(404, {"error": "no such board"})

    def _stream(self, write: Writer, mine: queue.Queue[bytes | None]) -> None:
        try:
            write(b": open\n\n")
            while not self._closing:
                try:
                    data = mine.get(timeout=0.05)
                except queue.Empty:
                    continue
                if data is None:
                    return
                write(data)
        except OSError:
            pass
        finally:
            with self._lock:
                self._subscribers.remove(mine)
