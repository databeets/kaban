import json
import logging
import re
import socket
import sqlite3
import subprocess
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
import uvicorn

from kaban.events import EventHub
from kaban.sqlite_store import DB_FILE
from tests.helpers import build_app_and_hub

OWNER = {"actor": "owner"}


@dataclass(frozen=True)
class Running:
    url: str
    hub: EventHub


@contextmanager
def running_server(
    data_dir: Path, ping_seconds: float = 5.0, web_dir: Path | None = None
) -> Iterator[Running]:
    """Run the app under uvicorn in a thread."""
    app, hub = build_app_and_hub(data_dir, ping_seconds, web_dir)
    config = uvicorn.Config(
        app,
        host="127.0.0.1",
        port=0,
        log_level="warning",
    )
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run)
    thread.start()
    try:
        deadline = time.monotonic() + 5
        while not server.started:
            assert time.monotonic() < deadline, "server did not start"
            time.sleep(0.01)
        port = server.servers[0].sockets[0].getsockname()[1]
        yield Running(f"http://127.0.0.1:{port}", hub)
    finally:
        server.should_exit = True
        thread.join(timeout=10)


class Message:
    """One parsed SSE message."""

    def __init__(self) -> None:
        self.fields: dict[str, str] = {}

    @property
    def data(self) -> dict[str, Any]:
        loaded: dict[str, Any] = json.loads(self.fields["data"])
        return loaded


def read_any_message(lines: Iterator[str]) -> Message:
    """Read lines up to the next message, pings included; comment lines are skipped."""
    message = Message()
    for line in lines:
        if line.startswith(":"):
            continue
        if line == "":
            if message.fields:
                return message
            continue
        name, _, value = line.partition(": ")
        message.fields[name] = value
    raise AssertionError("stream ended")


def read_message(lines: Iterator[str]) -> Message:
    """Read the next message that is not a ping."""
    while True:
        message = read_any_message(lines)
        if message.fields["event"] != "stream.ping":
            return message


def test_events_arrive_framed_and_in_time(tmp_path: Path) -> None:
    with running_server(tmp_path) as server, httpx.Client(base_url=server.url) as api:
        api.post("/api/v1/boards", json={"key": "alpha", "name": "A", **OWNER})
        with api.stream("GET", "/api/v1/events/stream", timeout=5) as stream:
            assert stream.status_code == 200
            assert stream.headers["content-type"].startswith("text/event-stream")
            assert stream.headers["cache-control"] == "no-cache"
            lines = stream.iter_lines()

            card = api.post(
                "/api/v1/boards/alpha/cards", json={"title": "T", **OWNER}
            ).json()
            responded = time.monotonic()
            created = read_message(lines)
            assert time.monotonic() - responded < 1
            assert created.fields["event"] == "card.moved"
            assert created.fields["id"] == created.data["id"]
            assert created.data["key"] == f"{card['id']}:inbox:1"
            assert created.data["from"] is None

            api.post(
                f"/api/v1/boards/alpha/cards/{card['id']}/move",
                json={"lane": "propose", "actor": "agent:triage"},
            )
            responded = time.monotonic()
            moved = read_message(lines)
            assert time.monotonic() - responded < 1
            assert moved.data["key"] == f"{card['id']}:propose:2"
            assert moved.data["from"] == "inbox"
            assert moved.data["actor"] == "agent:triage"
            assert moved.fields["id"] > created.fields["id"]


def test_filtered_stream_skips_other_boards(tmp_path: Path) -> None:
    with running_server(tmp_path) as server, httpx.Client(base_url=server.url) as api:
        for key in ("alpha", "beta"):
            api.post("/api/v1/boards", json={"key": key, "name": key, **OWNER})
        with api.stream(
            "GET", "/api/v1/events/stream?board=alpha", timeout=5
        ) as stream:
            lines = stream.iter_lines()
            api.post("/api/v1/boards/beta/cards", json={"title": "B", **OWNER})
            alpha = api.post(
                "/api/v1/boards/alpha/cards", json={"title": "A", **OWNER}
            ).json()
            first = read_message(lines)
            assert first.data["board"] == "alpha"
            assert first.data["card"] == alpha["id"]


def test_stream_for_unknown_board_is_404(tmp_path: Path) -> None:
    with running_server(tmp_path) as server:
        response = httpx.get(f"{server.url}/api/v1/events/stream?board=nosuch")
        assert response.status_code == 404
        assert response.json()["error"]


def test_refused_requests_emit_nothing(tmp_path: Path) -> None:
    with (
        running_server(tmp_path, ping_seconds=0.2) as server,
        httpx.Client(base_url=server.url) as api,
    ):
        api.post("/api/v1/boards", json={"key": "alpha", "name": "A", **OWNER})
        card = api.post(
            "/api/v1/boards/alpha/cards", json={"title": "T", **OWNER}
        ).json()
        with api.stream("GET", "/api/v1/events/stream", timeout=5) as stream:
            lines = stream.iter_lines()
            api.post(
                f"/api/v1/boards/alpha/cards/{card['id']}/move",
                json={"lane": "done", **OWNER},
            )
            api.post(
                f"/api/v1/boards/alpha/cards/{card['id']}/move",
                json={"lane": "inbox", **OWNER},
            )
            api.post("/api/v1/boards/alpha/cards", json={"actor": "owner"})
            # Pings prove the stream is alive and idle: nothing else arrives.
            pings = 0
            while pings < 2:
                message = read_any_message(lines)
                assert message.fields["event"] == "stream.ping"
                assert "id" not in message.fields
                pings += 1


def test_every_subscriber_gets_each_event_once(tmp_path: Path) -> None:
    with running_server(tmp_path) as server, httpx.Client(base_url=server.url) as api:
        api.post("/api/v1/boards", json={"key": "alpha", "name": "A", **OWNER})
        with (
            api.stream("GET", "/api/v1/events/stream", timeout=5) as one,
            api.stream("GET", "/api/v1/events/stream", timeout=5) as two,
        ):
            api.post("/api/v1/boards/alpha/cards", json={"title": "T", **OWNER})
            ids = [read_message(s.iter_lines()).data["id"] for s in (one, two)]
            assert ids[0] == ids[1]


def test_subscriber_is_removed_after_client_disconnects(tmp_path: Path) -> None:
    with running_server(tmp_path) as server, httpx.Client(base_url=server.url) as api:
        assert server.hub.subscriber_count == 0
        with api.stream("GET", "/api/v1/events/stream", timeout=5) as stream:
            assert next(stream.iter_lines()) == ": connected"
            assert server.hub.subscriber_count == 1
        deadline = time.monotonic() + 5
        while server.hub.subscriber_count and time.monotonic() < deadline:
            time.sleep(0.05)
        assert server.hub.subscriber_count == 0


def server_side_established(server_port: int, client_port: int) -> bool:
    """Whether the server's end of this connection is ESTABLISHED, per `lsof`."""
    output = subprocess.run(
        ["lsof", "-nP", f"-iTCP:{server_port}"], capture_output=True, text=True
    ).stdout
    server_end = rf"127\.0\.0\.1:{server_port}->127\.0\.0\.1:{client_port} "
    return re.search(server_end + r"\(ESTABLISHED\)", output) is not None


class Records(logging.Handler):
    """Collects log records, to check what the server library logged."""

    def __init__(self) -> None:
        super().__init__()
        self.records: list[logging.LogRecord] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.records.append(record)


def test_subscriber_that_stops_reading_is_dropped_and_others_are_not(
    tmp_path: Path,
) -> None:
    total = 20_000
    records = Records()
    with (
        running_server(tmp_path, ping_seconds=0.2) as server,
        httpx.Client(base_url=server.url) as api,
    ):
        logging.getLogger("uvicorn.error").addHandler(records)
        api.post("/api/v1/boards", json={"key": "alpha", "name": "A", **OWNER})
        port = int(server.url.rsplit(":", 1)[1])

        # Subscriber A connects and then never reads.
        stalled = socket.socket()
        stalled.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4096)
        stalled.connect(("127.0.0.1", port))
        client_port = stalled.getsockname()[1]
        stalled.sendall(
            b"GET /api/v1/events/stream HTTP/1.1\r\nHost: localhost\r\n\r\n"
        )
        deadline = time.monotonic() + 5
        while server.hub.subscriber_count < 1 and time.monotonic() < deadline:
            time.sleep(0.01)
        assert server_side_established(port, client_port)

        # Subscriber B reads everything in a thread.
        seen: set[str] = set()

        def read_all() -> None:
            with (
                httpx.Client(base_url=server.url, timeout=60) as reader,
                reader.stream("GET", "/api/v1/events/stream") as stream,
            ):
                for line in stream.iter_lines():
                    if line.startswith("id: "):
                        seen.add(line[4:])
                        if len(seen) == total:
                            return

        reader_thread = threading.Thread(target=read_all)
        reader_thread.start()
        deadline = time.monotonic() + 5
        while server.hub.subscriber_count < 2 and time.monotonic() < deadline:
            time.sleep(0.01)

        statuses: set[int] = set()
        dropped_at = 0.0
        for _ in range(total):
            response = api.post(
                "/api/v1/boards/alpha/cards", json={"title": "T", **OWNER}
            )
            statuses.add(response.status_code)
            if not dropped_at and server.hub.subscriber_count == 1:
                dropped_at = time.monotonic()  # A was dropped; B is still there
                # Without A reading anything, its connection must close within 1 s.
                while server_side_established(port, client_port):
                    assert time.monotonic() - dropped_at < 1, "still ESTABLISHED"
                    time.sleep(0.02)
        reader_thread.join(timeout=60)
        assert statuses == {201}
        assert len(seen) == total
        assert dropped_at, "the stalled subscriber was never dropped"

        # A resumes reading: some events, then the end of the connection.
        stalled.settimeout(10)
        received = b""
        try:
            while chunk := stalled.recv(65536):
                received += chunk
        except ConnectionResetError:
            pass
        stalled.close()
        assert 0 < received.count(b"event: card.moved") < total
    # An expected drop must not look like an error to whoever reads the log.
    errors = [r.getMessage() for r in records.records if r.levelno >= logging.ERROR]
    assert errors == []
    logging.getLogger("uvicorn.error").removeHandler(records)


def test_board_create_emits_nothing_and_ids_sort_across_boards(
    tmp_path: Path,
) -> None:
    with running_server(tmp_path) as server, httpx.Client(base_url=server.url) as api:
        api.post("/api/v1/boards", json={"key": "alpha", "name": "A", **OWNER})
        api.post("/api/v1/boards", json={"key": "beta", "name": "B", **OWNER})
        with api.stream("GET", "/api/v1/events/stream", timeout=5) as stream:
            lines = stream.iter_lines()
            api.post("/api/v1/boards", json={"key": "gamma", "name": "G", **OWNER})
            for board in ("alpha", "beta", "alpha"):
                api.post(f"/api/v1/boards/{board}/cards", json={"title": "T", **OWNER})
            messages = [read_message(lines) for _ in range(3)]
        assert [m.data["board"] for m in messages] == ["alpha", "beta", "alpha"]
        ids = [m.fields["id"] for m in messages]
        assert ids == sorted(set(ids))


def test_a_move_then_an_edit_arrive_in_order_with_their_event_types(
    tmp_path: Path,
) -> None:
    with running_server(tmp_path) as server, httpx.Client(base_url=server.url) as api:
        api.post("/api/v1/boards", json={"key": "alpha", "name": "A", **OWNER})
        card = api.post(
            "/api/v1/boards/alpha/cards", json={"title": "T", **OWNER}
        ).json()
        url = f"/api/v1/boards/alpha/cards/{card['id']}"
        with api.stream("GET", "/api/v1/events/stream", timeout=5) as stream:
            lines = stream.iter_lines()
            api.post(f"{url}/move", json={"lane": "propose", **OWNER})
            moved = read_message(lines)

            patch = {"revision": 2, "actor": "agent:orchestrator", "title": "New"}
            api.patch(url, json={**patch, "goal": "g1"})
            responded = time.monotonic()
            updated = read_message(lines)
            assert time.monotonic() - responded < 1

            assert moved.fields["event"] == "card.moved"
            assert updated.fields["event"] == "card.updated"
            assert updated.fields["id"] == updated.data["id"]
            assert updated.fields["id"] > moved.fields["id"]
            assert updated.data["kind"] == "card.updated"
            assert updated.data["fields"] == ["goal", "title"]
            assert updated.data["key"] == f"{card['id']}:updated:3"
            assert updated.data["actor"] == "agent:orchestrator"
            assert "title" not in updated.data


def test_a_filtered_stream_gets_only_its_boards_edits(tmp_path: Path) -> None:
    with running_server(tmp_path) as server, httpx.Client(base_url=server.url) as api:
        cards = {}
        for key in ("alpha", "beta"):
            api.post("/api/v1/boards", json={"key": key, "name": key, **OWNER})
            cards[key] = api.post(
                f"/api/v1/boards/{key}/cards", json={"title": key, **OWNER}
            ).json()
        with api.stream(
            "GET", "/api/v1/events/stream?board=alpha", timeout=5
        ) as stream:
            lines = stream.iter_lines()
            for key in ("beta", "alpha"):
                card = cards[key]
                api.patch(
                    f"/api/v1/boards/{key}/cards/{card['id']}",
                    json={"revision": 1, "title": "Edited", **OWNER},
                )
            first = read_message(lines)
            assert first.fields["event"] == "card.updated"
            assert first.data["board"] == "alpha"
            assert first.data["card"] == cards["alpha"]["id"]


def test_refused_and_unchanged_edits_emit_nothing_on_the_stream(
    tmp_path: Path,
) -> None:
    with running_server(tmp_path) as server, httpx.Client(base_url=server.url) as api:
        api.post("/api/v1/boards", json={"key": "alpha", "name": "A", **OWNER})
        card = api.post(
            "/api/v1/boards/alpha/cards", json={"title": "Same", **OWNER}
        ).json()
        url = f"/api/v1/boards/alpha/cards/{card['id']}"
        subscription = server.hub.subscribe()
        assert (
            api.patch(url, json={"revision": 1, "title": "Same", **OWNER}).status_code
            == 200
        )
        assert (
            api.patch(url, json={"revision": 5, "title": "X", **OWNER}).status_code
            == 409
        )
        assert (
            api.patch(url, json={"revision": 1, "impact": 4, **OWNER}).status_code
            == 400
        )
        time.sleep(0.3)
        assert subscription.queue.empty()
        server.hub.unsubscribe(subscription)


def test_simultaneous_edits_of_one_revision_let_exactly_one_through(
    tmp_path: Path,
) -> None:
    with running_server(tmp_path) as server, httpx.Client(base_url=server.url) as api:
        api.post("/api/v1/boards", json={"key": "alpha", "name": "A", **OWNER})
        card = api.post(
            "/api/v1/boards/alpha/cards", json={"title": "T", **OWNER}
        ).json()
        url = f"/api/v1/boards/alpha/cards/{card['id']}"
        subscription = server.hub.subscribe()
        start = threading.Barrier(30)
        statuses: list[int] = []

        def attempt(number: int) -> None:
            with httpx.Client(base_url=server.url) as client:
                start.wait()
                response = client.patch(
                    url, json={"revision": 1, "title": f"T{number}", **OWNER}
                )
                statuses.append(response.status_code)

        threads = [threading.Thread(target=attempt, args=(n,)) for n in range(30)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=20)
        assert sorted(statuses) == [200] + [409] * 29
        final = api.get(url).json()
        assert final["revision"] == 2
        assert subscription.queue.qsize() == 1
        server.hub.unsubscribe(subscription)


# add-card-comments: `card.commented` on the stream (task 3.7)


def test_a_move_a_comment_and_an_edit_arrive_in_order_to_two_subscribers(
    tmp_path: Path,
) -> None:
    with (
        running_server(tmp_path) as server,
        httpx.Client(base_url=server.url) as api,
        httpx.Client(base_url=server.url) as other,
    ):
        api.post("/api/v1/boards", json={"key": "alpha", "name": "A", **OWNER})
        card = api.post(
            "/api/v1/boards/alpha/cards", json={"title": "T", **OWNER}
        ).json()
        url = f"/api/v1/boards/alpha/cards/{card['id']}"
        with (
            api.stream("GET", "/api/v1/events/stream", timeout=5) as first,
            other.stream("GET", "/api/v1/events/stream", timeout=5) as second,
        ):
            streams = [first.iter_lines(), second.iter_lines()]
            received: list[list[Message]] = [[], []]

            def read_each() -> None:
                for messages, lines in zip(received, streams, strict=True):
                    messages.append(read_message(lines))

            api.post(f"{url}/move", json={"lane": "propose", **OWNER})
            read_each()
            api.post(f"{url}/comments", json={"text": "Which store?", **OWNER})
            responded = time.monotonic()
            read_each()
            assert time.monotonic() - responded < 1
            api.patch(url, json={"revision": 2, "title": "New", **OWNER})
            read_each()
        for messages in received:
            kinds = [m.fields["event"] for m in messages]
            assert kinds == ["card.moved", "card.commented", "card.updated"]
            ids = [m.fields["id"] for m in messages]
            assert ids == sorted(ids) and len(set(ids)) == 3
            commented = messages[1]
            assert commented.fields["id"] == commented.data["id"]
            assert commented.data["kind"] == "card.commented"
            assert commented.data["key"] == f"{card['id']}:comment:c1"
            assert "Which store?" not in commented.fields["data"]
        assert [m.fields["id"] for m in received[0]] == [
            m.fields["id"] for m in received[1]
        ]


def test_a_filtered_stream_gets_only_its_boards_comment_events(tmp_path: Path) -> None:
    with running_server(tmp_path) as server, httpx.Client(base_url=server.url) as api:
        cards = {}
        for key in ("alpha", "beta"):
            api.post("/api/v1/boards", json={"key": key, "name": key, **OWNER})
            cards[key] = api.post(
                f"/api/v1/boards/{key}/cards", json={"title": key, **OWNER}
            ).json()
        with api.stream(
            "GET", "/api/v1/events/stream?board=alpha", timeout=5
        ) as stream:
            lines = stream.iter_lines()
            for key in ("beta", "alpha"):
                api.post(
                    f"/api/v1/boards/{key}/cards/{cards[key]['id']}/comments",
                    json={"text": "x", **OWNER},
                )
            first = read_message(lines)
            assert first.fields["event"] == "card.commented"
            assert first.data["board"] == "alpha"
            assert first.data["card"] == cards["alpha"]["id"]


def test_last_event_id_replays_missed_events_across_reconnect_without_duplicates(
    tmp_path: Path,
) -> None:
    with running_server(tmp_path) as server, httpx.Client(base_url=server.url) as api:
        for key in ("alpha", "beta"):
            api.post("/api/v1/boards", json={"key": key, "name": key, **OWNER})

        with api.stream("GET", "/api/v1/events/stream", timeout=5) as first_stream:
            lines = first_stream.iter_lines()
            c1 = api.post(
                "/api/v1/boards/alpha/cards", json={"title": "First", **OWNER}
            ).json()
            first_ev = read_message(lines)
            last_seen = first_ev.fields["id"]

        # While disconnected, emit multiple domain events across boards.
        api.post(
            f"/api/v1/boards/alpha/cards/{c1['id']}/move",
            json={"lane": "propose", **OWNER},
        )
        api.post("/api/v1/boards/beta/cards", json={"title": "Beta", **OWNER})
        api.patch(
            f"/api/v1/boards/alpha/cards/{c1['id']}",
            json={"revision": 2, "title": "First edited", **OWNER},
        )
        api.post(
            f"/api/v1/boards/alpha/cards/{c1['id']}/comments",
            json={"text": "Note", **OWNER},
        )

        # Reconnect with Last-Event-ID header: get all 4 missed events, then a live one.
        with api.stream(
            "GET",
            "/api/v1/events/stream",
            headers={"Last-Event-ID": last_seen},
            timeout=5,
        ) as resumed:
            lines = resumed.iter_lines()
            replayed = [read_message(lines) for _ in range(4)]
            api.post(
                f"/api/v1/boards/alpha/cards/{c1['id']}/move",
                json={"lane": "approve", **OWNER},
            )
            live = read_message(lines)

        all_events = [*replayed, live]
        assert [m.fields["event"] for m in all_events] == [
            "card.moved",
            "card.moved",
            "card.updated",
            "card.commented",
            "card.moved",
        ]
        assert [m.data["board"] for m in all_events] == [
            "alpha",
            "beta",
            "alpha",
            "alpha",
            "alpha",
        ]
        ids = [m.fields["id"] for m in all_events]
        assert ids == sorted(set(ids))
        assert ids[0] > last_seen

        # Board-filtered reconnect with query param fallback skips beta's event.
        with api.stream(
            "GET",
            f"/api/v1/events/stream?board=alpha&last_event_id={last_seen}",
            timeout=5,
        ) as filtered:
            lines = filtered.iter_lines()
            alpha_replayed = [read_message(lines) for _ in range(4)]
        assert all(m.data["board"] == "alpha" for m in alpha_replayed)
        assert [m.fields["id"] for m in alpha_replayed] == [
            ids[0],
            ids[2],
            ids[3],
            ids[4],
        ]


def test_last_event_id_replays_across_server_restart_and_ignores_pings(
    tmp_path: Path,
) -> None:
    with (
        running_server(tmp_path, ping_seconds=0.1) as server_one,
        httpx.Client(base_url=server_one.url) as api,
    ):
        api.post("/api/v1/boards", json={"key": "alpha", "name": "A", **OWNER})
        with api.stream("GET", "/api/v1/events/stream", timeout=5) as stream:
            lines = stream.iter_lines()
            c1 = api.post(
                "/api/v1/boards/alpha/cards", json={"title": "Before", **OWNER}
            ).json()
            first = read_message(lines)
            last_seen = first.fields["id"]
            # Wait for at least one ping to confirm pings are not persisted.
            while read_any_message(lines).fields["event"] != "stream.ping":
                pass

        # Emit two more events before server shutdown.
        api.post(
            f"/api/v1/boards/alpha/cards/{c1['id']}/move",
            json={"lane": "propose", **OWNER},
        )
        api.patch(
            f"/api/v1/boards/alpha/cards/{c1['id']}",
            json={"revision": 2, "goal": "ship", **OWNER},
        )

    # Confirm no stream.ping row exists in SQLite.
    with sqlite3.connect(tmp_path / DB_FILE) as conn:
        kinds = [
            row[0]
            for row in conn.execute(
                "SELECT kind FROM events ORDER BY seq ASC"
            ).fetchall()
        ]
        assert kinds == ["card.moved", "card.moved", "card.updated"]

    # Restart a brand-new server against the same SQLite directory.
    with (
        running_server(tmp_path) as server_two,
        httpx.Client(base_url=server_two.url) as api,
        api.stream(
            "GET",
            "/api/v1/events/stream",
            headers={"Last-Event-ID": last_seen},
            timeout=5,
        ) as stream,
    ):
        lines = stream.iter_lines()
        missed = [read_message(lines) for _ in range(2)]
        api.post(
            f"/api/v1/boards/alpha/cards/{c1['id']}/move",
            json={"lane": "approve", **OWNER},
        )
        after_restart = read_message(lines)

    events = [*missed, after_restart]
    assert [m.fields["event"] for m in events] == [
        "card.moved",
        "card.updated",
        "card.moved",
    ]
    ids = [m.fields["id"] for m in events]
    assert ids == sorted(set(ids))
    assert ids[0] > last_seen


def test_unknown_last_event_id_streams_live_cleanly(tmp_path: Path) -> None:
    with running_server(tmp_path) as server, httpx.Client(base_url=server.url) as api:
        api.post("/api/v1/boards", json={"key": "alpha", "name": "A", **OWNER})
        api.post("/api/v1/boards/alpha/cards", json={"title": "Old", **OWNER})

        with api.stream(
            "GET",
            "/api/v1/events/stream",
            headers={"Last-Event-ID": "0000000000000-999999"},
            timeout=5,
        ) as stream:
            assert stream.status_code == 200
            lines = stream.iter_lines()
            assert next(lines) == ": connected"
            card = api.post(
                "/api/v1/boards/alpha/cards", json={"title": "Live", **OWNER}
            ).json()
            live = read_message(lines)
            assert live.data["card"] == card["id"]


def test_event_stream_deduplicates_replay_and_live_queue() -> None:
    import asyncio
    from collections.abc import MutableMapping

    from kaban.api import EventStream
    from kaban.events import Event, StoredEvent

    async def scenario() -> list[str]:
        hub = EventHub()
        sub = hub.subscribe()
        ev1 = Event(
            id="0000000001000-000001",
            at="2026-11-27T18:00:00Z",
            board="alpha",
            card="task-0001",
            lane="inbox",
            from_lane=None,
            revision=1,
            actor="owner",
        )
        ev2 = Event(
            id="0000000001000-000002",
            at="2026-11-27T18:00:01Z",
            board="alpha",
            card="task-0001",
            lane="propose",
            from_lane="inbox",
            revision=2,
            actor="owner",
        )
        # Simulate ev1 already being in both replay and the live subscription queue,
        # followed by ev2 only in the live queue.
        replay = [
            StoredEvent(
                event_id=ev1.id,
                kind=ev1.kind,
                payload_json=json.dumps(ev1.to_json(), separators=(",", ":")),
                created_at=ev1.at,
            )
        ]
        hub.publish(ev1)
        hub.publish(ev2)

        stream = EventStream(hub, sub, ping_seconds=60.0, replay=replay)
        chunks: list[str] = []
        disconnect = asyncio.Event()

        async def receive() -> MutableMapping[str, Any]:
            await disconnect.wait()
            return {"type": "http.disconnect"}

        async def send(message: MutableMapping[str, Any]) -> None:
            if message["type"] == "http.response.body":
                text = message["body"].decode()
                chunks.append(text)
                if ev2.id in text:
                    disconnect.set()

        await stream({"type": "http"}, receive, send)
        return chunks

    chunks = asyncio.run(scenario())
    joined = "".join(chunks)
    assert joined.count("id: 0000000001000-000001") == 1
    assert joined.count("id: 0000000001000-000002") == 1
