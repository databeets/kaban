import inspect
import json
import re
import threading
import time
from datetime import UTC, datetime
from pathlib import Path

import httpx

from kaban.api import PING_SECONDS, _ping_message, create_app
from tests.helpers import build_app_and_hub
from tests.test_stream import OWNER, read_any_message, running_server

INTERVAL = 0.3


def test_the_ping_message_is_named_has_no_id_and_two_data_keys() -> None:
    moment = datetime(2026, 1, 2, 3, 4, 5, 678901, tzinfo=UTC)
    assert _ping_message(moment) == (
        "event: stream.ping\n"
        'data: {"kind":"stream.ping","at":"2026-01-02T03:04:05Z"}\n'
        "\n"
    )


def test_the_first_ping_comes_after_one_interval_and_after_the_opening_comment(
    tmp_path: Path,
) -> None:
    with (
        running_server(tmp_path, INTERVAL) as server,
        httpx.Client(base_url=server.url) as api,
        api.stream("GET", "/api/v1/events/stream", timeout=5) as stream,
    ):
        opened = time.monotonic()
        lines = stream.iter_lines()
        assert next(lines) == ": connected"
        assert time.monotonic() - opened < INTERVAL / 2
        ping = read_any_message(lines)
        waited = time.monotonic() - opened
        assert ping.fields["event"] == "stream.ping"
        assert INTERVAL * 0.8 <= waited < INTERVAL * 2


def test_an_idle_stream_gets_a_ping_every_interval_and_no_keep_alive(
    tmp_path: Path,
) -> None:
    with (
        running_server(tmp_path, INTERVAL) as server,
        httpx.Client(base_url=server.url) as api,
    ):
        with api.stream("GET", "/api/v1/events/stream", timeout=5) as stream:
            lines = stream.iter_lines()
            seen: list[str] = []
            times: list[float] = []
            for line in lines:
                seen.append(line)
                if line.startswith("event:"):
                    times.append(time.monotonic())
                if len(times) == 5:
                    break
        gaps = [
            later - earlier for earlier, later in zip(times, times[1:], strict=False)
        ]
        assert all(INTERVAL * 0.6 <= gap <= INTERVAL * 1.6 for gap in gaps), gaps
        assert not any("keep-alive" in line for line in seen)
        comments = [line for line in seen if line.startswith(":")]
        assert comments == [": connected"]


def test_pings_keep_coming_while_events_are_sent_faster_than_the_interval(
    tmp_path: Path,
) -> None:
    with (
        running_server(tmp_path, INTERVAL) as server,
        httpx.Client(base_url=server.url) as api,
    ):
        api.post("/api/v1/boards", json={"key": "alpha", "name": "A", **OWNER})
        stopping = threading.Event()
        created: list[str] = []

        def create_cards() -> None:
            with httpx.Client(base_url=server.url) as writer:
                while not stopping.is_set():
                    card = writer.post(
                        "/api/v1/boards/alpha/cards", json={"title": "T", **OWNER}
                    ).json()
                    created.append(card["id"])
                    time.sleep(0.02)

        with api.stream("GET", "/api/v1/events/stream", timeout=5) as stream:
            lines = stream.iter_lines()
            thread = threading.Thread(target=create_cards)
            thread.start()
            pings = 0
            moves: list[str] = []
            try:
                while pings < 4:
                    message = read_any_message(lines)
                    if message.fields["event"] == "stream.ping":
                        pings += 1
                    else:
                        moves.append(message.data["card"])
            finally:
                stopping.set()
                thread.join()
        assert len(moves) > pings
        assert moves == created[: len(moves)]


def test_pings_reach_a_filtered_stream_that_sees_no_events(tmp_path: Path) -> None:
    with (
        running_server(tmp_path, INTERVAL) as server,
        httpx.Client(base_url=server.url) as api,
    ):
        for key in ("alpha", "beta"):
            api.post("/api/v1/boards", json={"key": key, "name": key, **OWNER})
        with api.stream(
            "GET", "/api/v1/events/stream?board=alpha", timeout=5
        ) as stream:
            lines = stream.iter_lines()
            for _ in range(3):
                api.post("/api/v1/boards/beta/cards", json={"title": "T", **OWNER})
            names = [read_any_message(lines).fields["event"] for _ in range(3)]
        assert names == ["stream.ping"] * 3


def test_pings_leave_event_ids_and_order_alone(tmp_path: Path) -> None:
    with (
        running_server(tmp_path, 0.1) as server,
        httpx.Client(base_url=server.url) as api,
    ):
        api.post("/api/v1/boards", json={"key": "alpha", "name": "A", **OWNER})
        with api.stream("GET", "/api/v1/events/stream", timeout=5) as stream:
            lines = stream.iter_lines()
            card = api.post(
                "/api/v1/boards/alpha/cards", json={"title": "T", **OWNER}
            ).json()
            messages = [read_any_message(lines)]
            for lane in ("propose", "approve"):
                time.sleep(0.35)
                api.post(
                    f"/api/v1/boards/alpha/cards/{card['id']}/move",
                    json={"lane": lane, **OWNER},
                )
            while sum(m.fields["event"] == "card.moved" for m in messages) < 3:
                messages.append(read_any_message(lines))
        pings = [m for m in messages if m.fields["event"] == "stream.ping"]
        events = [m for m in messages if m.fields["event"] == "card.moved"]
        assert len(pings) >= 2
        assert all("id" not in m.fields for m in pings)
        assert [m.data["lane"] for m in events] == ["inbox", "propose", "approve"]
        ids = [m.fields["id"] for m in events]
        assert ids == sorted(set(ids))
        assert all(m.fields["id"] == m.data["id"] for m in events)
        for ping in pings:
            assert set(ping.data) == {"kind", "at"}
            assert ping.data["kind"] == "stream.ping"
            assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", ping.data["at"])
            assert json.loads(ping.fields["data"]) == ping.data


def test_a_client_that_leaves_between_pings_ends_the_loop(tmp_path: Path) -> None:
    with (
        running_server(tmp_path, 0.1) as server,
        httpx.Client(base_url=server.url) as api,
    ):
        with api.stream("GET", "/api/v1/events/stream", timeout=5) as stream:
            lines = stream.iter_lines()
            read_any_message(lines)
            assert server.hub.subscriber_count == 1
        deadline = time.monotonic() + 5
        while server.hub.subscriber_count and time.monotonic() < deadline:
            time.sleep(0.02)
        assert server.hub.subscriber_count == 0


def test_the_default_ping_period_is_five_seconds() -> None:
    assert PING_SECONDS == 5.0
    assert inspect.signature(create_app).parameters["ping_seconds"].default == 5.0
    assert (
        inspect.signature(build_app_and_hub).parameters["ping_seconds"].default == 5.0
    )
