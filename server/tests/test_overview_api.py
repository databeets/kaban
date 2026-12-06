"""The overview through the service and the HTTP API (tasks 4.1, 4.3 to 4.5)."""

import asyncio
import sqlite3
import threading
import time
from collections.abc import Coroutine
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from kaban.board_service import BoardService
from kaban.events import Event, EventHub, EventIdGenerator
from kaban.identity import ActorClaim
from kaban.models import NewCard
from kaban.overview import GROUPS
from kaban.requests import GroupId, StuckReason
from kaban.sqlite_store import DB_FILE, SqliteStore
from kaban.workflow import parse_workflow
from tests.helpers import OWNER, build_app_and_hub, snapshot
from tests.identity_helpers import identity_app
from tests.runs_helpers import DISPATCHER
from tests.runs_helpers import Board as Runs
from tests.test_stream import read_any_message, read_message, running_server
from tests.workflow_helpers import amy, document_review, factory

OWNER_CLAIM = ActorClaim.unproven("owner")
DISPATCHER_CLAIM = ActorClaim.unproven("dispatcher")


def run[T](coroutine: Coroutine[Any, Any, T]) -> T:
    return asyncio.run(coroutine)


def group(body: dict[str, Any], name: str) -> dict[str, Any]:
    found: dict[str, Any] = next(g for g in body["groups"] if g["group"] == name)
    return found


def ids(body: dict[str, Any], name: str) -> list[str]:
    return [entry["card"]["id"] for entry in group(body, name)["entries"]]


def membership(body: dict[str, Any], card_id: str) -> list[str]:
    return [name for name in GROUPS if card_id in ids(body, name)]


def test_the_contract_types_name_the_groups_and_reasons() -> None:
    from typing import get_args

    from kaban.overview import REASONS

    assert get_args(GroupId) == GROUPS
    assert get_args(StuckReason) == REASONS


# 4.1 the hub's last id


def test_last_id_is_none_before_any_publish_and_the_last_after() -> None:
    hub = EventHub()
    assert hub.last_id is None
    first = Event("1-000000", "t", "alpha", "task-0001", "inbox", None, 1, "owner")
    second = Event("1-000001", "t", "alpha", "task-0001", "approve", "inbox", 2, "o")
    hub.publish(first)
    assert hub.last_id == "1-000000"
    hub.publish(second)
    assert hub.last_id == "1-000001"


def test_last_id_after_the_two_events_of_a_move_that_ends_a_run(
    tmp_path: Path,
) -> None:
    hub = EventHub()
    with SqliteStore(tmp_path) as store:
        service = BoardService(store, hub, EventIdGenerator())
        seen = hub.subscribe()
        run(service.create_board("alpha", "Alpha", actor=OWNER_CLAIM))
        card = run(service.create_card("alpha", NewCard(title="A"), OWNER_CLAIM))
        run(service.move_card("alpha", card.id, "propose", OWNER_CLAIM))
        run(service.claim_run("alpha", card.id, 2, DISPATCHER_CLAIM))
        while not seen.queue.empty():
            seen.queue.get_nowait()
        run(service.move_card("alpha", card.id, "approve", OWNER_CLAIM))
        kinds = []
        last = None
        while not seen.queue.empty():
            event = seen.queue.get_nowait()
            kinds.append(event.kind)
            last = event.id
        assert kinds == ["run.changed", "card.moved"]
        assert hub.last_id == last


# 4.3 the service


def new_service(data_dir: Path) -> BoardService:
    return BoardService(SqliteStore(data_dir), EventHub(), EventIdGenerator())


def test_last_event_follows_every_kind_of_write(tmp_path: Path) -> None:
    hub = EventHub()
    with SqliteStore(tmp_path) as store:
        service = BoardService(store, hub, EventIdGenerator())
        assert service.overview()["last_event"] is None
        # A board create emits no event.
        run(
            service.create_board(
                "build", "Build", parse_workflow(factory()), actor=OWNER_CLAIM
            )
        )
        assert service.overview()["last_event"] is None
        card = run(service.create_card("build", NewCard(title="A"), OWNER_CLAIM))
        created = service.overview()["last_event"]
        assert created is not None and created == hub.last_id
        run(service.move_card("build", card.id, "propose", OWNER_CLAIM))
        moved = service.overview()["last_event"]
        assert moved == hub.last_id and moved > created
        run(service.claim_run("build", card.id, 2, DISPATCHER_CLAIM))
        claimed = service.overview()["last_event"]
        assert claimed == hub.last_id and claimed > moved
        data = factory()
        data["aging"] = {"approve": {"stuck_after": "2d"}}
        run(service.replace_workflow("build", parse_workflow(data), OWNER_CLAIM))
        replaced = service.overview()["last_event"]
        assert replaced == hub.last_id and replaced > claimed


def test_a_fresh_service_on_old_data_has_no_last_event(tmp_path: Path) -> None:
    service = new_service(tmp_path)
    run(service.create_board("alpha", "Alpha", actor=OWNER_CLAIM))
    card = run(service.create_card("alpha", NewCard(title="A"), OWNER_CLAIM))
    run(service.move_card("alpha", card.id, "approve", OWNER_CLAIM))
    again = new_service(tmp_path).overview()
    assert again["last_event"] is None
    assert ids(again, "waiting-on-me") == [card.id]


def test_an_entrys_card_is_the_card_list_entry(tmp_path: Path) -> None:
    runs = Runs(*build_client(tmp_path))
    runs.board()
    card = runs.in_propose(body="Secret plan")
    runs.claimed(card)
    client = runs.client
    client.post(
        f"/api/v1/boards/alpha/cards/{card}/comments",
        json={**OWNER, "kind": "question", "text": "Why?"},
    )
    body = client.get("/api/v1/overview").json()
    listed = client.get("/api/v1/boards/alpha/cards").json()["cards"]
    entry = group(body, "agents-working")["entries"][0]
    assert entry["card"] == listed[0]
    assert entry["card"]["open_questions"] == ["c1"]
    assert entry["card"]["run"]["state"] == "claimed"
    assert "Secret plan" not in str(body)


def build_client(tmp_path: Path) -> tuple[TestClient, EventHub, Path]:
    data_dir = tmp_path / "data"
    app, hub = build_app_and_hub(data_dir)
    return TestClient(app, base_url="http://localhost"), hub, data_dir


# 4.4 the route


def test_overview_of_an_empty_server(client: TestClient) -> None:
    response = client.get("/api/v1/overview")
    assert response.status_code == 200
    body = response.json()
    assert list(body) == ["at", "last_event", "groups"]
    assert body["last_event"] is None
    assert body["groups"] == [{"group": g, "count": 0, "entries": []} for g in GROUPS]


def test_a_read_changes_no_file_and_emits_nothing(tmp_path: Path) -> None:
    client, hub, data_dir = build_client(tmp_path)
    with client:
        runs = Runs(client, hub, data_dir)
        runs.board("build", factory())
        runs.board("docs", document_review())
        card = runs.card("build")
        runs.moved(card, "propose", "build")
        runs.moved(card, "approve", "build", **DISPATCHER)
        runs.card("docs")
        before = snapshot(data_dir)
        last = hub.last_id
        listener = hub.subscribe()
        answers = [client.get("/api/v1/overview") for _ in range(3)]
        assert [answer.status_code for answer in answers] == [200, 200, 200]
        assert listener.queue.empty()
        assert hub.last_id == last
        assert snapshot(data_dir) == before
        assert ids(answers[0].json(), "waiting-on-me") == [card]


@pytest.mark.parametrize(
    "query",
    [
        "limit=501",
        "limit=-1",
        "limit=ten",
        "limit=1.5",
        "limit=1&limit=2",
        "limit=",
        "limit=007",
        "limit=+1",
        "limit=1e2",
        "limit=" + "9" * 40,
        "group=waiting",
        "group=Stuck",
        "group=stuck&group=recently-done",
        "group=stuck&group=stuck",
        "group=",
    ],
)
def test_invalid_parameters_are_refused(client: TestClient, query: str) -> None:
    response = client.get(f"/api/v1/overview?{query}")
    assert response.status_code == 400
    body = response.json()
    assert set(body) == {"error"} and body["error"]


def test_limits_and_one_group_through_the_route(tmp_path: Path) -> None:
    client, hub, data_dir = build_client(tmp_path)
    with client:
        runs = Runs(client, hub, data_dir)
        runs.board()
        cards = [runs.card() for _ in range(3)]
        for card in cards:
            runs.moved(card, "approve")
        done = runs.card()
        runs.moved(done, "archive")
        full = client.get("/api/v1/overview").json()
        two = client.get("/api/v1/overview?limit=2").json()
        assert group(two, "waiting-on-me")["count"] == 3
        assert ids(two, "waiting-on-me") == ids(full, "waiting-on-me")[:2]
        zero = client.get("/api/v1/overview?limit=0&other=1").json()
        assert all(g["entries"] == [] for g in zero["groups"])
        assert group(zero, "recently-done")["count"] == 1
        one = client.get("/api/v1/overview?group=waiting-on-me&limit=0").json()
        assert one["groups"] == [{"group": "waiting-on-me", "count": 3, "entries": []}]
        assert client.get("/api/v1/overview?limit=500").status_code == 200
        assert client.get("/api/v1/overview?limit=0").status_code == 200


def test_reads_stay_open_with_identity_on(tmp_path: Path) -> None:
    with identity_app(tmp_path) as identity:
        card = identity.card()
        moved = identity.client.post(
            f"/api/v1/boards/alpha/cards/{card['id']}/move",
            json={"lane": "approve"},
            headers=identity.o,
        )
        assert moved.status_code == 200
        for headers in ({}, {"Authorization": "Bearer kaban_" + "0" * 64}):
            response = identity.client.get("/api/v1/overview", headers=headers)
            assert response.status_code == 200
            assert ids(response.json(), "waiting-on-me") == [card["id"]]


def test_the_api_description_has_the_overview(client: TestClient) -> None:
    document = client.get("/api/openapi.json").json()
    get = document["paths"]["/api/v1/overview"]["get"]
    parameters = {p["name"]: p for p in get["parameters"]}
    assert set(parameters) == {"group", "limit"}
    assert parameters["group"]["schema"]["enum"] == list(GROUPS)
    assert parameters["limit"]["schema"]["maximum"] == 500
    answer = get["responses"]["200"]["content"]["application/json"]["schema"]
    assert answer == {"$ref": "#/components/schemas/OverviewOut"}
    schemas = document["components"]["schemas"]
    assert set(schemas["OverviewOut"]["required"]) == {"at", "last_event", "groups"}
    assert set(schemas["GroupOut"]["required"]) == {"group", "count", "entries"}
    assert set(schemas["EntryOut"]["required"]) == {
        "card",
        "board_name",
        "lane_name",
        "lane_entered",
        "reasons",
    }
    assert "400" in get["responses"]
    assert "security" not in get


# Changes move cards between groups, through the API


def test_through_a_document_review(tmp_path: Path) -> None:
    client, hub, data_dir = build_client(tmp_path)
    with client:
        runs = Runs(client, hub, data_dir)
        runs.board("docs", document_review())
        card = runs.card("docs")
        runs.moved(card, "open-for-comment", "docs")
        seen = [membership(client.get("/api/v1/overview").json(), card)]
        runs.moved(card, "revising", "docs", **DISPATCHER)
        seen.append(membership(client.get("/api/v1/overview").json(), card))
        claim = runs.claim(card, 3, "docs")
        assert claim.status_code == 201
        seen.append(membership(client.get("/api/v1/overview").json(), card))
        reported = runs.report(card, "r1", "done", "docs")
        assert reported.status_code == 200
        runs.moved(card, "awaiting-decision", "docs", **DISPATCHER)
        seen.append(membership(client.get("/api/v1/overview").json(), card))
        runs.moved(card, "decided", "docs")
        seen.append(membership(client.get("/api/v1/overview").json(), card))
    assert seen == [
        ["waiting-outside"],
        [],
        ["agents-working"],
        ["waiting-on-me"],
        ["recently-done"],
    ]


def test_a_failed_run_until_the_card_leaves_its_lane(tmp_path: Path) -> None:
    client, hub, data_dir = build_client(tmp_path)
    with client:
        runs = Runs(client, hub, data_dir)
        runs.board()
        card = runs.in_propose()
        runs.claimed(card)
        runs.report(card, "r1", "failed", **OWNER)
        body = client.get("/api/v1/overview").json()
        assert membership(body, card) == ["waiting-on-me", "stuck"]
        entry = group(body, "stuck")["entries"][0]
        assert entry["reasons"] == ["run-failed"]
        assert entry["card"]["run"]["ended"] == runs.run(card)["ended"]
        assert runs.claim(card).status_code == 409
        assert membership(client.get("/api/v1/overview").json(), card) == [
            "waiting-on-me",
            "stuck",
        ]
        runs.moved(card, "inbox")
        runs.moved(card, "propose")
        assert membership(client.get("/api/v1/overview").json(), card) == []


def test_eta_stuck_surfaces_as_run_stalled_until_cleared_or_moved(
    tmp_path: Path,
) -> None:
    client, hub, data_dir = build_client(tmp_path)
    with client:
        runs = Runs(client, hub, data_dir)
        runs.board()
        card = runs.in_propose()
        runs.claimed(card)
        resp = client.put(
            f"/api/v1/boards/alpha/cards/{card}/eta",
            json={**OWNER, "eta_status": "stuck", "eta_note": "No activity for 6m"},
        )
        assert resp.status_code == 200
        body = client.get("/api/v1/overview").json()
        assert membership(body, card) == ["agents-working", "stuck"]
        entry = group(body, "stuck")["entries"][0]
        assert entry["reasons"] == ["run-stalled"]
        assert entry["card"]["eta_status"] == "stuck"
        assert entry["card"]["eta_note"] == "No activity for 6m"

        resp = client.put(
            f"/api/v1/boards/alpha/cards/{card}/eta",
            json={**OWNER, "eta_status": "on-track", "eta_note": "Resumed"},
        )
        assert resp.status_code == 200
        assert membership(client.get("/api/v1/overview").json(), card) == [
            "agents-working"
        ]

        resp = client.put(
            f"/api/v1/boards/alpha/cards/{card}/eta",
            json={**OWNER, "eta_status": "stuck", "eta_note": "Stalled again"},
        )
        assert resp.status_code == 200
        assert membership(client.get("/api/v1/overview").json(), card) == [
            "agents-working",
            "stuck",
        ]
        # Moving the card clears its ETA fields, so it leaves `stuck`.
        runs.moved(card, "approve")
        assert membership(client.get("/api/v1/overview").json(), card) == [
            "waiting-on-me"
        ]


def test_a_replaced_workflow_changes_the_groups(tmp_path: Path) -> None:
    client, hub, data_dir = build_client(tmp_path)
    with client:
        runs = Runs(client, hub, data_dir)
        runs.board()
        card = runs.card()
        workflow = client.get("/api/v1/boards/alpha/workflow").json()
        next(lane for lane in workflow["lanes"] if lane["slug"] == "inbox")["kind"] = (
            "gate"
        )
        response = client.put(
            "/api/v1/boards/alpha/workflow", json={**OWNER, "workflow": workflow}
        )
        assert response.status_code == 200
        entry = group(client.get("/api/v1/overview").json(), "waiting-on-me")
        assert [e["lane_name"] for e in entry["entries"]] == ["Inbox"]
        assert entry["entries"][0]["card"]["id"] == card


def test_the_answer_reflects_exactly_the_events_up_to_last_event(
    tmp_path: Path,
) -> None:
    """Moves race with reads on a real server: in every answer, each card is at
    the revision of its latest event at or before `last_event`, never later."""
    # Pings every 50 ms interleave with the events; they must not count.
    with (
        running_server(tmp_path, ping_seconds=0.05) as server,
        httpx.Client(base_url=server.url) as api,
    ):
        api.post("/api/v1/boards", json={"key": "alpha", "name": "A", **OWNER})
        cards = []
        for _ in range(4):
            card = api.post("/api/v1/boards/alpha/cards", json={"title": "T", **OWNER})
            cards.append(card.json()["id"])
        events: list[dict[str, Any]] = []
        moves_done = threading.Event()
        rounds = 40

        def listen() -> None:
            with (
                httpx.Client(base_url=server.url) as streamer,
                streamer.stream("GET", "/api/v1/events/stream", timeout=30) as stream,
            ):
                lines = stream.iter_lines()
                expected = len(cards) * rounds
                connected.set()
                while len(events) < expected:
                    events.append(read_message(lines).data)

        def mover(card: str) -> None:
            with httpx.Client(base_url=server.url) as writer:
                for index in range(rounds):
                    lane = "approve" if index % 2 == 0 else "verify"
                    moved = writer.post(
                        f"/api/v1/boards/alpha/cards/{card}/move",
                        json={"lane": lane, **OWNER},
                    )
                    assert moved.status_code == 200

        def reader() -> list[dict[str, Any]]:
            answers = []
            with httpx.Client(base_url=server.url) as client:
                while not moves_done.is_set():
                    answers.append(client.get("/api/v1/overview").json())
            return answers

        connected = threading.Event()
        listener = threading.Thread(target=listen)
        listener.start()
        assert connected.wait(timeout=10)
        with ThreadPoolExecutor(max_workers=len(cards) + 2) as pool:
            readers = [pool.submit(reader) for _ in range(2)]
            movers = [pool.submit(mover, card) for card in cards]
            for future in movers:
                future.result(timeout=60)
            moves_done.set()
            answers = [a for future in readers for a in future.result(timeout=60)]
        listener.join(timeout=30)
        assert not listener.is_alive()
    assert len(answers) > 10
    checked = 0
    for answer in answers:
        last = answer["last_event"]
        if last is None:
            continue
        shown = {
            e["card"]["id"]: e["card"]["revision"]
            for e in group(answer, "waiting-on-me")["entries"]
        }
        for card in cards:
            mine = [e for e in events if e["card"] == card and e["id"] <= last]
            if not mine:
                assert card not in shown
                continue
            assert shown[card] == mine[-1]["revision"], (answer["last_event"], card)
            checked += 1
    assert checked > 0


# 4.5 the answer time


def test_two_thousand_cards_answer_within_a_second(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    data_dir = tmp_path / "data"
    with SqliteStore(data_dir) as store:
        service = BoardService(store, EventHub(), EventIdGenerator())
        lanes = ["inbox", "propose", "approve", "implement", "verify", "needs-input"]
        lanes += ["archive", "backlog"]
        claims = 0
        gates = 0
        for number in range(10):
            key = f"board{number}"
            run(
                service.create_board(
                    key, key, parse_workflow(factory()), actor=OWNER_CLAIM
                )
            )
            for index in range(200):
                card = run(service.create_card(key, NewCard(title="A"), OWNER_CLAIM))
                lane = lanes[index % len(lanes)]
                claims, gates = place(service, key, card.id, lane, claims, gates)
    app, _ = build_app_and_hub(data_dir)
    with TestClient(app, base_url="http://localhost") as client:
        client.get("/api/v1/overview")  # warm up
        started = time.perf_counter()
        response = client.get("/api/v1/overview")
        elapsed = time.perf_counter() - started
        started = time.perf_counter()
        badge = client.get("/api/v1/overview?group=waiting-on-me&limit=0")
        badge_elapsed = time.perf_counter() - started
    assert badge.status_code == 200 and badge_elapsed < 1.0
    assert response.status_code == 200
    body = response.json()
    with capsys.disabled():
        print(
            f"\noverview of 2,000 cards answered in {elapsed * 1000:.1f} ms, "
            f"the badge read in {badge_elapsed * 1000:.1f} ms"
        )
    assert elapsed < 1.0
    assert (
        group(body, "waiting-on-me")["count"] + group(body, "agents-working")["count"]
        == gates + claims
    )


def place(
    service: BoardService, board: str, card: str, lane: str, claims: int, gates: int
) -> tuple[int, int]:
    """Move a card of a factory board to `lane` by a path the workflow allows,
    claiming it when the lane is an agent lane."""
    paths = {
        "inbox": [],
        "backlog": [("backlog", OWNER_CLAIM)],
        "propose": [("propose", OWNER_CLAIM)],
        "approve": [("propose", OWNER_CLAIM), ("approve", DISPATCHER_CLAIM)],
        "implement": [
            ("propose", OWNER_CLAIM),
            ("approve", DISPATCHER_CLAIM),
            ("implement", OWNER_CLAIM),
        ],
        "verify": [
            ("propose", OWNER_CLAIM),
            ("approve", DISPATCHER_CLAIM),
            ("implement", OWNER_CLAIM),
            ("verify", DISPATCHER_CLAIM),
        ],
        "needs-input": [("propose", OWNER_CLAIM), ("needs-input", DISPATCHER_CLAIM)],
        "archive": [("archive", OWNER_CLAIM)],
    }
    moved = None
    for target, actor in paths[lane]:
        moved = run(service.move_card(board, card, target, actor))
    if lane in ("propose", "implement"):
        assert moved is not None
        run(service.claim_run(board, card, moved.lane_revision, DISPATCHER_CLAIM))
        claims += 1
    if lane in ("approve", "verify", "needs-input"):
        gates += 1
    return claims, gates


def test_time_bounds_with_a_clock(tmp_path: Path) -> None:
    """Aging by time alone: the same held state, read at two moments."""
    moment = [datetime(2026, 11, 28, 9, 0, 0, tzinfo=UTC)]
    hub = EventHub()
    with SqliteStore(tmp_path) as store:
        service = BoardService(store, hub, EventIdGenerator(), now=lambda: moment[0])
        data = factory()
        data["aging"] = {"approve": {"stuck_after": "1m"}}
        run(
            service.create_board(
                "build", "Build", parse_workflow(data), actor=OWNER_CLAIM
            )
        )
        card = run(service.create_card("build", NewCard(title="A"), OWNER_CLAIM))
        run(service.move_card("build", card.id, "propose", OWNER_CLAIM))
        run(service.move_card("build", card.id, "approve", DISPATCHER_CLAIM))
        last = hub.last_id
        moment[0] += timedelta(seconds=59)
        assert ids(service.overview(), "stuck") == []
        moment[0] += timedelta(seconds=1)
        later = service.overview()
        assert ids(later, "stuck") == [card.id]
        assert group(later, "stuck")["entries"][0]["reasons"] == ["lane-aged"]
        assert later["last_event"] == last == hub.last_id


def test_old_times_written_while_stopped_are_read_at_start(tmp_path: Path) -> None:
    """Backdated `lane_entered`, `claimed`, and `ended` in SQLite age the cards,
    and reading overview writes nothing."""
    data = factory()
    data["aging"] = {
        "approve": {"stuck_after": "2d"},
        "propose": {"run_stuck_after": "4h"},
    }
    client, hub, data_dir = build_client(tmp_path)
    with client:
        runs = Runs(client, hub, data_dir)
        runs.board("build", data)
        aged = runs.card("build")
        runs.moved(aged, "propose", "build")
        runs.moved(aged, "approve", "build", **DISPATCHER)
        working = runs.in_propose("build")
        assert runs.claim(working, 2, "build").status_code == 201
        done = runs.in_propose("build")
        assert runs.claim(done, 2, "build").status_code == 201
        assert runs.report(done, "r1", "done", "build").status_code == 200
    now = datetime.now(UTC)

    def stamp(**delta: float) -> str:
        return (now - timedelta(**delta)).strftime("%Y-%m-%dT%H:%M:%SZ")

    with sqlite3.connect(data_dir / DB_FILE) as conn:
        conn.execute(
            "UPDATE cards SET lane_entered = ? WHERE board_key = 'build' AND id = ?",
            (stamp(days=3), aged),
        )
        conn.execute(
            "UPDATE runs SET claimed = ? WHERE board_key = 'build' AND card_id = ?",
            (stamp(seconds=5 * 3600), working),
        )
        conn.execute(
            "UPDATE runs SET ended = ? WHERE board_key = 'build' AND card_id = ?",
            (stamp(seconds=120), done),
        )
    before = snapshot(data_dir)
    app, _ = build_app_and_hub(data_dir)
    with TestClient(app, base_url="http://localhost") as again:
        body = again.get("/api/v1/overview").json()
    reasons = {e["card"]["id"]: e["reasons"] for e in group(body, "stuck")["entries"]}
    assert reasons == {
        aged: ["lane-aged"],
        working: ["run-aged"],
        done: ["outcome-not-moved"],
    }
    assert ids(body, "agents-working") == [working]
    assert ids(body, "waiting-on-me") == [aged]
    assert group(body, "waiting-on-me")["entries"][0]["lane_entered"] == stamp(days=3)
    assert snapshot(data_dir) == before


# A badge read builds no entry


def test_a_counts_only_read_builds_no_card_entry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service = new_service(tmp_path)
    run(service.create_board("alpha", "Alpha", actor=OWNER_CLAIM))
    for i in range(30):
        card = run(service.create_card("alpha", NewCard(title="A"), OWNER_CLAIM))
        if i == 0:
            # Also exercise an open question in a queue lane on counts-only reads.
            run(
                service.add_comment(
                    "alpha", card.id, "Need clarity?", OWNER_CLAIM, kind="question"
                )
            )
        else:
            run(service.move_card("alpha", card.id, "approve", OWNER_CLAIM))
    built: list[str] = []
    entry = service.card_entry

    def counting(card: Any, *, with_body: bool = False) -> dict[str, Any]:
        built.append(card.id)
        return entry(card, with_body=with_body)

    monkeypatch.setattr(service, "card_entry", counting)
    badge = service.overview("waiting-on-me", 0)
    assert badge["groups"] == [{"group": "waiting-on-me", "count": 30, "entries": []}]
    assert built == []
    assert group(service.overview(None, 0), "waiting-on-me")["count"] == 30
    assert built == []
    service.overview("waiting-on-me", 5)
    assert len(built) == 5
    built.clear()
    full = service.overview()
    # Every entry the answer returns is built once per group it is in.
    assert len(built) == sum(len(g["entries"]) for g in full["groups"]) == 30


def test_a_ping_is_not_an_event_and_does_not_move_last_event(tmp_path: Path) -> None:
    """On a quiet server that pings every 50 ms, the overview keeps answering
    the id of the last real event, while the stream goes on pinging."""
    with (
        running_server(tmp_path, ping_seconds=0.05) as server,
        httpx.Client(base_url=server.url) as api,
    ):
        api.post("/api/v1/boards", json={"key": "alpha", "name": "A", **OWNER})
        with api.stream("GET", "/api/v1/events/stream", timeout=10) as stream:
            lines = stream.iter_lines()
            api.post("/api/v1/boards/alpha/cards", json={"title": "T", **OWNER})
            created = read_message(lines)
            first = api.get("/api/v1/overview").json()
            assert first["last_event"] == created.fields["id"]
            pings = 0
            answers = []
            deadline = time.monotonic() + 5
            while pings < 5:
                assert time.monotonic() < deadline, "no pings arrived"
                message = read_any_message(lines)
                assert message.fields["event"] == "stream.ping"
                assert "id" not in message.fields
                pings += 1
                answers.append(api.get("/api/v1/overview").json())
        assert server.hub.last_id == created.fields["id"]
    assert all(a["last_event"] == created.fields["id"] for a in answers)
    assert all({**a, "at": None} == {**first, "at": None} for a in answers)


def test_overview_surfaces_overdue_and_due_soon_through_route(tmp_path: Path) -> None:
    client, hub, data_dir = build_client(tmp_path)
    with client:
        runs = Runs(client, hub, data_dir)
        runs.board()
        now = datetime.now(UTC).date()
        past = (now - timedelta(days=2)).isoformat()
        soon = (now + timedelta(days=2)).isoformat()
        overdue_id = client.post(
            "/api/v1/boards/alpha/cards",
            json={"title": "Late", "due_date": past, **OWNER},
        ).json()["id"]
        soon_id = client.post(
            "/api/v1/boards/alpha/cards",
            json={"title": "Soon", "due_date": soon, **OWNER},
        ).json()["id"]
        done_id = client.post(
            "/api/v1/boards/alpha/cards",
            json={"title": "Done", "due_date": past, **OWNER},
        ).json()["id"]
        runs.moved(soon_id, "approve")
        runs.moved(done_id, "archive")

        body = client.get("/api/v1/overview").json()
        assert [e["card"]["id"] for e in body["overdue"]] == [overdue_id]
        assert body["overdue"][0]["overdue"] is True
        waiting = group(body, "waiting-on-me")["entries"]
        assert waiting[0]["card"]["id"] == soon_id
        assert waiting[0]["due_soon"] is True
        done = group(body, "recently-done")["entries"]
        assert done[0]["card"]["id"] == done_id
        assert "overdue" not in done[0]


def test_overview_surfaces_open_questions_and_in_place_needs_input(
    tmp_path: Path,
) -> None:
    moment = [datetime(2026, 11, 28, 9, 0, 0, tzinfo=UTC)]
    hub = EventHub()
    with SqliteStore(tmp_path) as store:
        service = BoardService(store, hub, EventIdGenerator(), now=lambda: moment[0])
        run(
            service.create_board(
                "amy", "Amy", parse_workflow(amy()), actor=OWNER_CLAIM
            )
        )
        queued = run(service.create_card("amy", NewCard(title="Q"), OWNER_CLAIM))
        run(
            service.add_comment(
                "amy", queued.id, "Which board?", OWNER_CLAIM, kind="question"
            )
        )
        in_proc = run(service.create_card("amy", NewCard(title="P"), OWNER_CLAIM))
        moved = run(service.move_card("amy", in_proc.id, "process", OWNER_CLAIM))
        claimed = run(
            service.claim_run("amy", in_proc.id, moved.lane_revision, DISPATCHER_CLAIM)
        )
        run(
            service.add_comment(
                "amy", in_proc.id, "Need input?", OWNER_CLAIM, kind="question"
            )
        )
        run(
            service.report_run(
                "amy",
                in_proc.id,
                claimed.id,
                "needs-input",
                DISPATCHER_CLAIM,
                question="c1",
            )
        )
        # Advance past OUTCOME_GRACE_S: needs-input: null must not be stuck.
        moment[0] += timedelta(minutes=10)
        body = service.overview()
        assert set(ids(body, "waiting-on-me")) == {queued.id, in_proc.id}
        assert ids(body, "stuck") == []
        # Answering the queued card's question removes it from waiting-on-me.
        run(
            service.add_comment(
                "amy", queued.id, "Personal.", OWNER_CLAIM, kind="answer", answers="c1"
            )
        )
        after = service.overview()
        assert ids(after, "waiting-on-me") == [in_proc.id]
