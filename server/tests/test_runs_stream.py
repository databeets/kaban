"""Runs against a real server socket: the stream, the board filter, and claims
sent at the same moment."""

import contextlib
import copy
import threading
import time
from pathlib import Path
from typing import Any

import httpx

from kaban.events import RunChanged
from kaban.workflow import DEFAULT_WORKFLOW_DATA
from tests.test_stream import read_any_message, read_message, running_server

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


# Races the review ran by hand, against a real server socket


def at_once(*calls: Any) -> list[Any]:
    """Send the calls from threads released together; their answers in order."""
    start = threading.Barrier(len(calls))
    answers: list[Any] = [None] * len(calls)

    def send(index: int) -> None:
        start.wait(timeout=10)
        answers[index] = calls[index]()

    threads = [threading.Thread(target=send, args=(n,)) for n in range(len(calls))]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=20)
    return answers


def test_a_claim_racing_a_move_never_leaves_an_open_run(tmp_path: Path) -> None:
    with running_server(tmp_path) as server, httpx.Client(base_url=server.url) as api:
        board(api, "alpha")
        for round_number in range(24):
            card = setup_card(api)
            url = f"/api/v1/boards/alpha/cards/{card}"
            api.post(f"{url}/move", json={"lane": "propose", **OWNER})
            claim_first = round_number % 2 == 0

            def claim(url: str = url) -> httpx.Response:
                with httpx.Client(base_url=server.url) as client:
                    body = {**DISPATCHER, "lane_revision": 2}
                    return client.post(f"{url}/runs", json=body)

            def move(url: str = url) -> httpx.Response:
                with httpx.Client(base_url=server.url) as client:
                    return client.post(f"{url}/move", json={"lane": "inbox", **OWNER})

            calls = (claim, move) if claim_first else (move, claim)
            answers = dict(zip(("claim", "move") if claim_first else ("move", "claim"),
                               at_once(*calls), strict=True))  # fmt: skip
            assert answers["move"].status_code == 200
            runs = api.get(f"{url}/runs").json()["runs"]
            if answers["claim"].status_code == 201:
                (only,) = runs
                assert (only["state"], only["end_reason"]) == ("failed", "card-moved")
            else:
                assert answers["claim"].status_code == 409 and runs == []
                assert answers["claim"].json()["reason"] in (
                    "not-agent-lane",
                    "lane-revision",
                )
            assert api.get(url).json()["lane"] == "inbox"
        assert api.get("/api/v1/boards/alpha/open-runs").json() == {"runs": []}
        # Both orders, one after the other, so each is seen at least once.
        for first in ("claim", "move"):
            card = setup_card(api)
            url = f"/api/v1/boards/alpha/cards/{card}"
            api.post(f"{url}/move", json={"lane": "propose", **OWNER})
            steps = {
                "claim": lambda url=url: api.post(
                    f"{url}/runs", json={**DISPATCHER, "lane_revision": 2}
                ),
                "move": lambda url=url: api.post(
                    f"{url}/move", json={"lane": "inbox", **OWNER}
                ),
            }
            order = [first, "move" if first == "claim" else "claim"]
            answers = {name: steps[name]() for name in order}
            runs = api.get(f"{url}/runs").json()["runs"]
            if first == "claim":
                assert answers["claim"].status_code == 201
                assert runs[0]["state"] == "failed"
            else:
                assert answers["claim"].status_code == 409 and runs == []
        assert api.get("/api/v1/boards/alpha/open-runs").json() == {"runs": []}


def test_a_claim_racing_a_workflow_replacement(tmp_path: Path) -> None:
    gate_propose = copy.deepcopy(DEFAULT_WORKFLOW_DATA)
    gate_propose["lanes"][1]["kind"] = "gate"
    with running_server(tmp_path) as server, httpx.Client(base_url=server.url) as api:
        for round_number in range(12):
            key = f"race{round_number}"
            board(api, key)
            card = setup_card(api, key)
            url = f"/api/v1/boards/{key}/cards/{card}"
            api.post(f"{url}/move", json={"lane": "propose", **OWNER})

            def claim(url: str = url) -> httpx.Response:
                with httpx.Client(base_url=server.url) as client:
                    body = {**DISPATCHER, "lane_revision": 2}
                    return client.post(f"{url}/runs", json=body)

            def replace(key: str = key) -> httpx.Response:
                with httpx.Client(base_url=server.url) as client:
                    return client.put(
                        f"/api/v1/boards/{key}/workflow",
                        json={**OWNER, "workflow": gate_propose},
                    )

            claimed, replaced = at_once(claim, replace)
            assert replaced.status_code == 200
            runs = api.get(f"{url}/runs").json()["runs"]
            if claimed.status_code == 201:
                (only,) = runs
                assert only["state"] == "claimed"
                assert api.get(url).json()["run"]["id"] == "r1"
            else:
                assert claimed.status_code == 409
                assert claimed.json()["reason"] == "not-agent-lane" and runs == []


# Runs and the stream ping (the merge with `add-stream-ping`)


def test_pings_and_run_events_share_a_stream_and_only_runs_carry_ids(
    tmp_path: Path,
) -> None:
    with (
        running_server(tmp_path, ping_seconds=0.2) as server,
        httpx.Client(base_url=server.url) as api,
    ):
        board(api, "alpha")
        card = setup_card(api)
        url = f"/api/v1/boards/alpha/cards/{card}"
        api.post(f"{url}/move", json={"lane": "propose", **OWNER})
        with api.stream("GET", "/api/v1/events/stream", timeout=10) as stream:
            lines = stream.iter_lines()
            first = read_any_message(lines)
            assert first.fields["event"] == "stream.ping" and "id" not in first.fields
            api.post(f"{url}/runs", json={**DISPATCHER, "lane_revision": 2})
            time.sleep(0.5)  # pings arrive meanwhile
            api.post(f"{url}/runs/r1/report", json={**DISPATCHER, "state": "done"})
            received = [read_any_message(lines) for _ in range(8)]
    runs = [m for m in received if m.fields["event"] == "run.changed"]
    pings = [m for m in received if m.fields["event"] == "stream.ping"]
    assert [m.data["state"] for m in runs] == ["claimed", "done"]
    assert pings and all("id" not in m.fields for m in pings)
    assert all(m.fields["id"] == m.data["id"] for m in runs)


def test_a_stopped_server_with_open_streams_releases_its_lock(tmp_path: Path) -> None:
    """SIGTERM ends a server whose streams have carried runs and pings, within
    a time limit, and the data directory's lock goes with it."""
    from tests.process_helpers import base_env
    from tests.process_helpers import running_server as running_process

    data_dir = tmp_path / "data"
    env = base_env(KABAN_DATA_DIR=data_dir)
    first = tmp_path / "first"
    first.mkdir()
    with running_process(first, env) as process:
        api = httpx.Client(base_url=process.url, timeout=5)
        board(api, "alpha")
        card = setup_card(api)
        url = f"/api/v1/boards/alpha/cards/{card}"
        api.post(f"{url}/move", json={"lane": "propose", **OWNER})
        readers = [
            httpx.Client(base_url=process.url, timeout=10).stream(
                "GET", "/api/v1/events/stream"
            )
            for _ in range(3)
        ]
        streams = [reader.__enter__() for reader in readers]
        assert api.post(f"{url}/runs", json={**DISPATCHER, "lane_revision": 2})
        for stream in streams:
            assert read_message(stream.iter_lines()).fields["event"] in (
                "run.changed",
                "stream.ping",
            )
        started = time.monotonic()
        process.process.terminate()
        process.process.wait(timeout=15)
        assert time.monotonic() - started < 15
        for reader in readers:
            with contextlib.suppress(httpx.HTTPError):
                reader.__exit__(None, None, None)
        api.close()
    second = tmp_path / "second"
    second.mkdir()
    with running_process(second, env) as again:
        runs = httpx.get(f"{again.url}{url}/runs").json()["runs"]
        assert [run["state"] for run in runs] == ["claimed"]
