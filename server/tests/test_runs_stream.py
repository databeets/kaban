"""Runs against a real server socket: the stream, the board filter, and claims
sent at the same moment."""

import threading
from pathlib import Path
from typing import Any

import httpx
import pytest

from kaban.events import RunChanged
from tests.test_stream import read_message, running_server

OWNER = {"actor": "owner"}
DISPATCHER = {"actor": "dispatcher"}


def setup_card(api: httpx.Client, board: str = "alpha") -> str:
    created = api.post(f"/api/v1/boards/{board}/cards", json={"title": "T", **OWNER})
    assert created.status_code == 201
    card: str = created.json()["id"]
    return card


def board(api: httpx.Client, key: str) -> None:
    response = api.post("/api/v1/boards", json={"key": key, "name": key, **OWNER})
    assert response.status_code == 201


def test_move_claim_and_report_arrive_in_order(tmp_path: Path) -> None:
    with running_server(tmp_path) as server, httpx.Client(base_url=server.url) as api:
        board(api, "alpha")
        card = setup_card(api)
        with api.stream("GET", "/api/v1/events/stream", timeout=10) as stream:
            lines = stream.iter_lines()
            url = f"/api/v1/boards/alpha/cards/{card}"
            api.post(f"{url}/move", json={"lane": "propose", **OWNER})
            api.post(f"{url}/runs", json={**DISPATCHER, "lane_revision": 2})
            api.post(f"{url}/runs/r1/report", json={**DISPATCHER, "state": "done"})
            received = [read_message(lines) for _ in range(3)]
    assert [m.fields["event"] for m in received] == [
        "card.moved",
        "run.changed",
        "run.changed",
    ]
    assert [m.data.get("state") for m in received[1:]] == ["claimed", "done"]
    ids = [m.fields["id"] for m in received]
    assert ids == sorted(ids) and len(set(ids)) == 3
    assert all(m.fields["id"] == m.data["id"] for m in received)
    assert received[1].data["kind"] == "run.changed"


@pytest.mark.xfail(
    strict=True, reason="waiting for add-card-comments: no comments API on this branch"
)
def test_move_claim_and_comment_arrive_in_order(tmp_path: Path) -> None:
    with running_server(tmp_path) as server, httpx.Client(base_url=server.url) as api:
        board(api, "alpha")
        card = setup_card(api)
        url = f"/api/v1/boards/alpha/cards/{card}"
        with api.stream("GET", "/api/v1/events/stream", timeout=10) as stream:
            lines = stream.iter_lines()
            api.post(f"{url}/move", json={"lane": "propose", **OWNER})
            api.post(f"{url}/runs", json={**DISPATCHER, "lane_revision": 2})
            comment = api.post(f"{url}/comments", json={**OWNER, "text": "Hi"})
            assert comment.status_code == 201
            received = [read_message(lines) for _ in range(3)]
    assert [m.fields["event"] for m in received] == [
        "card.moved",
        "run.changed",
        "card.commented",
    ]


def test_a_filtered_stream_gets_only_its_boards_run_events(tmp_path: Path) -> None:
    with running_server(tmp_path) as server, httpx.Client(base_url=server.url) as api:
        board(api, "alpha")
        board(api, "beta")
        cards = {}
        for key in ("alpha", "beta"):
            cards[key] = setup_card(api, key)
            api.post(
                f"/api/v1/boards/{key}/cards/{cards[key]}/move",
                json={"lane": "propose", **OWNER},
            )
        with api.stream(
            "GET", "/api/v1/events/stream?board=alpha", timeout=10
        ) as stream:
            lines = stream.iter_lines()
            for key in ("beta", "alpha"):
                claimed = api.post(
                    f"/api/v1/boards/{key}/cards/{cards[key]}/runs",
                    json={**DISPATCHER, "lane_revision": 2},
                )
                assert claimed.status_code == 201
            message = read_message(lines)
    assert message.fields["event"] == "run.changed"
    assert (message.data["board"], message.data["card"]) == ("alpha", cards["alpha"])


def test_ten_claims_at_once_let_exactly_one_through(tmp_path: Path) -> None:
    with running_server(tmp_path) as server, httpx.Client(base_url=server.url) as api:
        board(api, "alpha")
        card = setup_card(api)
        url = f"/api/v1/boards/alpha/cards/{card}"
        api.post(f"{url}/move", json={"lane": "propose", **OWNER})
        subscription = server.hub.subscribe()
        start = threading.Barrier(10)
        answers: list[tuple[int, dict[str, Any]]] = []

        def attempt() -> None:
            with httpx.Client(base_url=server.url) as client:
                start.wait(timeout=10)
                response = client.post(
                    f"{url}/runs", json={**DISPATCHER, "lane_revision": 2}
                )
                answers.append((response.status_code, response.json()))

        threads = [threading.Thread(target=attempt) for _ in range(10)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=20)
        assert sorted(status for status, _ in answers) == [201] + [409] * 9
        for status, body in answers:
            if status == 409:
                assert body["reason"] == "run-exists" and body["run"]["id"] == "r1"
        assert len(api.get(f"{url}/runs").json()["runs"]) == 1
        received = []
        while not subscription.queue.empty():
            received.append(subscription.queue.get_nowait())
        assert [type(event) for event in received] == [RunChanged]
        server.hub.unsubscribe(subscription)


def test_a_subscriber_gets_no_event_for_a_repeated_start(tmp_path: Path) -> None:
    with running_server(tmp_path) as server, httpx.Client(base_url=server.url) as api:
        board(api, "alpha")
        card = setup_card(api)
        url = f"/api/v1/boards/alpha/cards/{card}"
        api.post(f"{url}/move", json={"lane": "propose", **OWNER})
        api.post(f"{url}/runs", json={**DISPATCHER, "lane_revision": 2})
        running = {**DISPATCHER, "state": "running"}
        first = api.post(f"{url}/runs/r1/report", json=running).json()
        subscription = server.hub.subscribe()
        again = api.post(f"{url}/runs/r1/report", json=running)
        assert again.status_code == 200 and again.json() == first
        assert subscription.queue.empty()
        server.hub.unsubscribe(subscription)
