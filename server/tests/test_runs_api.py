"""The `card-runs` scenarios through the API, and runs in the other specs."""

import json
import re
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from kaban.events import Event, RunChanged
from tests.helpers import snapshot
from tests.runs_helpers import (
    RUN_KEYS,
    SUMMARY_KEYS,
    TIMESTAMP,
    Board,
    events,
    new_board,
)
from tests.workflow_helpers import document_review, factory


@pytest.fixture
def b(tmp_path: Path) -> Iterator[Board]:
    data_dir = tmp_path / "data"
    client, hub = new_board(data_dir)
    with client:
        board = Board(client, hub, data_dir)
        board.board("alpha")
        yield board


def summary(run: dict[str, Any]) -> dict[str, Any]:
    return {key: run[key] for key in SUMMARY_KEYS}


def build_board(b: Board, workflow: Any = None) -> str:
    """Board `build` with the factory example; a card moved to `propose`."""
    b.board("build", factory() if workflow is None else workflow)
    return b.in_propose("build")


# Run object and claiming


def test_keys_of_a_claimed_run(b: Board) -> None:
    card = b.in_propose()
    run = b.claimed(card)
    assert list(run) == RUN_KEYS
    assert re.fullmatch(TIMESTAMP, run["claimed"])
    for key in ("started", "ended", "end_reason", "ended_by", "cost_usd"):
        assert run[key] is None
    assert run["question"] is None and run["note"] is None


def test_a_dispatcher_claims_a_card(b: Board) -> None:
    card = b.in_propose()
    response = b.claim(card, reporter="agent:planner")
    assert response.status_code == 201
    run = response.json()
    assert {k: run[k] for k in RUN_KEYS[:10]} == {
        "id": "r1",
        "board": "alpha",
        "card": card,
        "lane": "propose",
        "lane_revision": 2,
        "state": "claimed",
        "skill": None,
        "runner": None,
        "claimed_by": "dispatcher",
        "reporter": "agent:planner",
    }


def test_the_lanes_skill_and_runner_are_recorded(b: Board) -> None:
    card = build_board(b)
    response = b.claim(card, board="build")
    assert response.status_code == 201
    body = response.json()
    assert (body["skill"], body["runner"], body["reporter"]) == (
        "openspec-propose",
        "planner",
        None,
    )


def test_later_workflow_changes_do_not_rewrite_a_run(b: Board) -> None:
    card = build_board(b)
    assert b.claim(card, board="build").status_code == 201
    changed = factory()
    changed["lanes"][2]["runner"] = "big-planner"
    replaced = b.client.put(
        "/api/v1/boards/build/workflow", json={"actor": "owner", "workflow": changed}
    )
    assert replaced.status_code == 200
    assert b.run(card, board="build")["runner"] == "planner"


def test_ids_count_per_card(b: Board) -> None:
    card = b.in_propose()
    b.claimed(card)
    b.reported(card, "r1", "failed")
    b.moved(card, "inbox")
    b.moved(card, "propose")
    other = b.card()
    b.moved(other, "implement")
    assert b.claimed(card, 4)["id"] == "r2"
    assert b.claimed(other, 2)["id"] == "r1"


@pytest.mark.parametrize("actor", ["owner", "agent:planner"])
def test_only_a_dispatcher_claims(b: Board, actor: str) -> None:
    card = b.in_propose()
    listener = b.listen()
    response = b.claim(card, actor=actor)
    assert response.status_code == 403
    assert set(response.json()) == {"error"} and response.json()["error"]
    assert b.runs(card) == [] and events(listener) == []


def test_shape_of_a_refused_claim(b: Board) -> None:
    card = b.card()
    listener = b.listen()
    response = b.claim(card, 1)
    assert response.status_code == 409
    body = response.json()
    assert set(body) == {"error", "reason"} and body["error"]
    assert body["reason"] == "not-agent-lane"
    assert not b.runs_file(card).exists() and events(listener) == []


def test_card_in_a_done_lane(b: Board) -> None:
    card = b.card()
    b.moved(card, "archive")
    assert b.claim(card, 2).json()["reason"] == "not-agent-lane"
    assert b.runs(card) == []


def test_claim_for_an_earlier_visit(b: Board) -> None:
    card = b.in_propose()
    b.moved(card, "inbox")
    b.moved(card, "propose")
    response = b.claim(card, 2)
    assert response.status_code == 409 and response.json()["reason"] == "lane-revision"
    assert b.runs(card) == []


# One run per visit


def test_two_claims_one_after_the_other(b: Board) -> None:
    card = b.in_propose()
    first = b.claimed(card)
    second = b.claim(card)
    assert second.status_code == 409
    body = second.json()
    assert set(body) == {"error", "reason", "run"} and body["reason"] == "run-exists"
    assert body["run"] == {
        "id": "r1",
        "state": "claimed",
        "runner": None,
        "claimed_by": "dispatcher",
        "claimed": first["claimed"],
        "started": None,
        "ended": None,
    }
    assert len(b.runs(card)) == 1


@pytest.mark.parametrize("state", ["done", "failed", "needs-input"])
def test_an_ended_run_blocks_the_rest_of_its_visit(b: Board, state: str) -> None:
    card = b.in_propose()
    b.claimed(card)
    b.reported(card, "r1", state)
    response = b.claim(card)
    assert response.status_code == 409 and response.json()["reason"] == "run-exists"
    assert (response.json()["run"]["id"], response.json()["run"]["state"]) == (
        "r1",
        state,
    )
    assert len(b.runs(card)) == 1


def test_a_new_visit_allows_a_new_attempt(b: Board) -> None:
    card = b.in_propose()
    b.claimed(card)
    b.reported(card, "r1", "failed")
    b.moved(card, "inbox")
    b.moved(card, "propose")
    response = b.claim(card, 4)
    assert response.status_code == 201
    assert (response.json()["id"], response.json()["lane_revision"]) == ("r2", 4)


def test_a_blocked_card_is_not_claimed(b: Board) -> None:
    dependency = b.card()
    card = b.in_propose(depends_on=[dependency])
    response = b.claim(card)
    assert response.status_code == 409 and response.json()["reason"] == "blocked"
    assert b.runs(card) == []


def test_a_card_whose_dependencies_are_done_is_claimed(b: Board) -> None:
    dependency = b.card()
    b.moved(dependency, "archive")
    card = b.in_propose(depends_on=[dependency])
    assert b.claim(card).status_code == 201


def test_dependencies_block_a_claim_but_not_a_move(b: Board) -> None:
    dependency = b.card()
    card = b.card(depends_on=[dependency])
    assert b.moved(card, "implement")["lane"] == "implement"
    assert b.claim(card).json()["reason"] == "blocked"


def test_the_201st_claim(b: Board) -> None:
    card = b.card()
    visit = 1
    for _ in range(200):
        visit = b.moved(card, "propose")["lane_revision"]
        b.claimed(card, visit)
        b.reported(card, b.runs(card)[0]["id"], "failed")
        b.moved(card, "inbox")
    visit = b.moved(card, "propose")["lane_revision"]
    response = b.claim(card, visit)
    assert response.status_code == 409 and response.json()["reason"] == "runs-full"
    assert len(b.runs(card)) == 200


@pytest.mark.parametrize(
    "body",
    [
        {"actor": "dispatcher"},
        {"actor": "dispatcher", "lane_revision": "2"},
        {"actor": "dispatcher", "lane_revision": 0},
        {"actor": "dispatcher", "lane_revision": 2.0},
        {"actor": "dispatcher", "lane_revision": True},
        {"actor": "dispatcher", "lane_revision": None},
        {"actor": "dispatcher", "lane_revision": 2, "skill": "other"},
        {"actor": "dispatcher", "lane_revision": 2, "reporter": "r" * 101},
        {"actor": "dispatcher", "lane_revision": 2, "reporter": "agent:a\nb"},
        {"actor": "dispatcher", "lane_revision": 2, "reporter": " "},
        {"actor": "dispatcher", "lane_revision": 2, "reporter": 3},
        {"actor": " ", "lane_revision": 2},
        {"lane_revision": 2},
        {"actor": "owner", "lane_revision": 0},
    ],
)
def test_invalid_claim_is_refused_without_effect(
    b: Board, body: dict[str, Any]
) -> None:
    card = b.in_propose()
    listener = b.listen()
    before = snapshot(b.data_dir)
    response = b.client.post(f"/api/v1/boards/alpha/cards/{card}/runs", json=body)
    assert response.status_code == 400, response.text
    assert b.runs(card) == [] and snapshot(b.data_dir) == before
    assert events(listener) == []


def test_null_reporter_counts_as_not_given(b: Board) -> None:
    card = b.in_propose()
    assert b.claimed(card, reporter=None)["reporter"] is None


def test_claim_body_that_is_not_an_object(b: Board) -> None:
    card = b.in_propose()
    response = b.client.post(f"/api/v1/boards/alpha/cards/{card}/runs", json=[1])
    assert response.status_code == 400


def test_claim_for_a_card_that_does_not_exist(b: Board) -> None:
    response = b.claim("task-999999")
    assert response.status_code == 404 and set(response.json()) == {"error"}


def test_a_run_leaves_the_card_unchanged(b: Board) -> None:
    card = b.in_propose()
    before = b.card_file(card).read_bytes()
    read = b.read(card)
    b.claimed(card)
    b.reported(card, "r1", "done")
    after = b.read(card)
    assert b.card_file(card).read_bytes() == before
    assert (after["revision"], after["updated"]) == (2, read["updated"])


# Reports


def test_the_run_starts_and_running_again_changes_nothing(b: Board) -> None:
    card = b.in_propose()
    b.claimed(card)
    started = b.reported(card, "r1", "running")
    assert started["state"] == "running" and started["ended"] is None
    assert re.fullmatch(TIMESTAMP, started["started"])
    listener = b.listen()
    before = snapshot(b.data_dir)
    time.sleep(1.1)
    again = b.reported(card, "r1", "running")
    assert again == started and snapshot(b.data_dir) == before
    assert events(listener) == []


def test_done_with_a_note_and_a_cost(b: Board) -> None:
    card = b.in_propose()
    b.claimed(card)
    b.reported(card, "r1", "running")
    run = b.reported(
        card, "r1", "done", note="Proposal written.\nSee the card.", cost_usd=0.42
    )
    assert re.fullmatch(TIMESTAMP, run["ended"])
    assert (run["state"], run["end_reason"], run["ended_by"]) == (
        "done",
        "reported",
        "dispatcher",
    )
    assert (run["note"], run["cost_usd"]) == ("Proposal written.\nSee the card.", 0.42)


def test_failed_before_it_started(b: Board) -> None:
    card = b.in_propose()
    b.claimed(card)
    run = b.reported(card, "r1", "failed")
    assert (run["state"], run["started"]) == ("failed", None)
    assert re.fullmatch(TIMESTAMP, run["ended"])


def test_done_then_the_dispatchers_move(b: Board) -> None:
    card = build_board(b)
    assert b.claim(card, board="build").status_code == 201
    assert b.report(card, "r1", "done", board="build").status_code == 200
    read = b.read(card, board="build")
    assert read["lane"] == "propose" and read["run"]["state"] == "done"
    workflow = b.client.get("/api/v1/boards/build/workflow").json()
    target = workflow["outcomes"]["propose"]["done"]
    assert target == "approve"
    moved = b.move(card, target, "build", actor="dispatcher", lane_revision=2)
    assert moved.status_code == 200 and moved.json()["lane"] == "approve"


def test_the_named_agent_reports_for_itself(b: Board) -> None:
    card = b.in_propose()
    b.claimed(card, reporter="agent:planner")
    run = b.reported(card, "r1", "done", actor="agent:planner")
    assert (run["state"], run["ended_by"]) == ("done", "agent:planner")


def test_another_agent_is_refused(b: Board) -> None:
    card = b.in_propose()
    b.claimed(card, reporter="agent:planner")
    listener = b.listen()
    response = b.report(card, "r1", "done", actor="agent:builder")
    assert response.status_code == 403 and set(response.json()) == {"error"}
    assert b.run(card)["state"] == "claimed" and events(listener) == []


def test_the_owner_clears_a_stuck_run_but_cannot_report_done(b: Board) -> None:
    card = b.in_propose()
    other = b.in_propose()
    b.claimed(card)
    b.claimed(other)
    assert b.report(other, "r1", "done", actor="owner").status_code == 403
    assert b.run(other)["state"] == "claimed"
    b.reported(card, "r1", "running")
    run = b.reported(card, "r1", "failed", actor="owner", note="Dispatcher gone.")
    assert (run["state"], run["ended_by"]) == ("failed", "owner")


def test_report_after_the_end(b: Board) -> None:
    card = b.in_propose()
    b.claimed(card)
    b.reported(card, "r1", "failed")
    response = b.report(card, "r1", "done")
    assert response.status_code == 409
    assert set(response.json()) == {"error", "reason"}
    assert response.json()["reason"] == "run-ended"
    assert b.run(card)["state"] == "failed"


def test_clearing_a_stuck_run_does_not_free_the_visit(b: Board) -> None:
    card = b.in_propose()
    b.claimed(card)
    b.reported(card, "r1", "running")
    b.reported(card, "r1", "failed", actor="owner")
    response = b.claim(card)
    assert response.status_code == 409 and response.json()["reason"] == "run-exists"
    assert [run["id"] for run in b.runs(card)] == ["r1"]


@pytest.mark.parametrize(
    "body",
    [
        {"state": "done", "note": "a" * 4001},
        {"state": "done", "note": " \n"},
        {"state": "done", "note": ""},
        {"state": "failed", "note": "Red\u001b[31m"},
        {"state": "failed", "note": 3},
        {"state": "running", "note": "x"},
        {"state": "failed", "cost_usd": -0.01},
        {"state": "failed", "cost_usd": "0.5"},
        {"state": "failed", "cost_usd": 100000.5},
        {"state": "failed", "cost_usd": True},
        {"state": "running", "cost_usd": 1},
        {"state": "done", "question": "c1"},
        {"state": "running", "question": "c1"},
        {"state": "needs-input", "question": "q1"},
        {"state": "needs-input", "question": 1},
        {"state": "claimed"},
        {"state": "finished"},
        {"state": None},
        {},
        {"state": "done", "lane": "approve"},
        {"state": "done", "actor": None},
    ],
)
def test_invalid_report_is_refused_without_effect(
    b: Board, body: dict[str, Any]
) -> None:
    card = b.in_propose()
    b.claimed(card)
    listener = b.listen()
    before = snapshot(b.data_dir)
    response = b.client.post(
        f"/api/v1/boards/alpha/cards/{card}/runs/r1/report",
        json={"actor": "dispatcher", **body},
    )
    assert response.status_code == 400, response.text
    assert b.run(card)["state"] == "claimed" and snapshot(b.data_dir) == before
    assert events(listener) == []


def test_claimed_is_not_a_report_on_a_running_run(b: Board) -> None:
    card = b.in_propose()
    b.claimed(card)
    b.reported(card, "r1", "running")
    assert b.report(card, "r1", "claimed").status_code == 400
    assert b.run(card)["state"] == "running"


def test_longest_note_in_multi_byte_characters(b: Board) -> None:
    card = b.in_propose()
    b.claimed(card)
    note = "\U0001f600" * 4000
    assert b.reported(card, "r1", "done", note=note)["note"] == note


def test_null_note_cost_and_question_count_as_not_given(b: Board) -> None:
    card = b.in_propose()
    b.claimed(card)
    run = b.reported(card, "r1", "running", note=None, cost_usd=None, question=None)
    assert run["state"] == "running"


def test_cost_limits(b: Board) -> None:
    for cost in (0, 100000, 1.5):
        card = b.in_propose()
        b.claimed(card)
        assert b.reported(card, "r1", "done", cost_usd=cost)["cost_usd"] == cost


def test_unknown_run(b: Board) -> None:
    card = b.in_propose()
    b.claimed(card)
    response = b.report(card, "r9", "done")
    assert response.status_code == 404 and set(response.json()) == {"error"}
    assert b.run(card)["state"] == "claimed"


def test_unknown_run_before_body_validation(b: Board) -> None:
    card = b.in_propose()
    response = b.client.post(
        f"/api/v1/boards/alpha/cards/{card}/runs/r1/report", json={"state": "finished"}
    )
    assert response.status_code == 404


def test_reporter_check_before_an_ended_run(b: Board) -> None:
    card = b.in_propose()
    b.claimed(card)
    b.reported(card, "r1", "failed")
    assert b.report(card, "r1", "done", actor="agent:other").status_code == 403


def test_dispatcher_check_before_the_cards_lane(b: Board) -> None:
    card = b.card()
    assert b.claim(card, 1, actor="agent:planner").status_code == 403


def test_foreign_origin_on_a_claim(b: Board) -> None:
    card = b.in_propose()
    listener = b.listen()
    response = b.client.post(
        f"/api/v1/boards/alpha/cards/{card}/runs",
        json={"actor": "dispatcher", "lane_revision": 2},
        headers={"Origin": "https://evil.example"},
    )
    assert response.status_code == 403
    assert b.runs(card) == [] and events(listener) == []


def test_content_type_on_a_report(b: Board) -> None:
    card = b.in_propose()
    b.claimed(card)
    response = b.client.post(
        f"/api/v1/boards/alpha/cards/{card}/runs/r1/report",
        content=json.dumps({"actor": "dispatcher", "state": "done"}),
        headers={"Content-Type": "text/plain"},
    )
    assert response.status_code == 415 and b.run(card)["state"] == "claimed"


def test_wrong_lane_revision_while_another_holds_the_card(b: Board) -> None:
    card = b.in_propose()
    b.claimed(card)
    assert b.claim(card, 1).json()["reason"] == "lane-revision"


def test_held_and_blocked(b: Board) -> None:
    dependency = b.card()
    b.moved(dependency, "archive")
    card = b.in_propose(depends_on=[dependency])
    b.claimed(card)
    b.moved(dependency, "inbox")
    assert b.claim(card).json()["reason"] == "run-exists"


def test_line_breaks_in_a_note(b: Board) -> None:
    card = b.in_propose()
    b.claimed(card)
    run = b.reported(card, "r1", "failed", note="Line one\r\n\tLine two")
    assert run["note"] == "Line one\r\n\tLine two"


# Questions (the seam waiting for `add-card-comments`)

WAITING_FOR_COMMENTS = pytest.mark.xfail(
    strict=True,
    reason="waiting for add-card-comments: this branch has no comments API",
)


def add_comment(b: Board, card: str, kind: str) -> None:
    response = b.client.post(
        f"/api/v1/boards/alpha/cards/{card}/comments",
        json={"actor": "dispatcher", "kind": kind, "text": "Which store?"},
    )
    assert response.status_code == 201, response.text


@WAITING_FOR_COMMENTS
def test_needs_input_names_the_question(b: Board) -> None:
    card = b.in_propose()
    b.claimed(card)
    add_comment(b, card, "question")
    run = b.reported(card, "r1", "needs-input", question="c1")
    assert (run["state"], run["question"]) == ("needs-input", "c1")


@WAITING_FOR_COMMENTS
def test_question_naming_a_plain_comment(b: Board) -> None:
    card = b.in_propose()
    b.claimed(card)
    add_comment(b, card, "comment")
    assert b.report(card, "r1", "needs-input", question="c1").status_code == 400
    assert b.run(card)["state"] == "claimed"


def test_question_that_names_no_comment_is_refused(b: Board) -> None:
    card = b.in_propose()
    b.claimed(card)
    assert b.report(card, "r1", "needs-input", question="c1").status_code == 400
    assert b.run(card)["state"] == "claimed"


def test_question_is_checked_before_the_reporter_rule(b: Board) -> None:
    card = b.in_propose()
    b.claimed(card)
    response = b.report(card, "r1", "needs-input", question="c1", actor="agent:x")
    assert response.status_code == 400


# Reading runs


def test_newest_first_and_one_run(b: Board) -> None:
    card = b.in_propose()
    first = b.claimed(card)
    assert b.run(card) == first
    b.reported(card, "r1", "failed")
    b.moved(card, "inbox")
    b.moved(card, "propose")
    b.claimed(card, 4)
    runs = b.runs(card)
    assert [run["id"] for run in runs] == ["r2", "r1"]
    assert all(list(run) == RUN_KEYS for run in runs)


def test_runs_through_another_board(b: Board) -> None:
    b.board("beta")
    card = b.in_propose("beta")
    assert b.claim(card, board="beta").status_code == 201
    for path in ("runs", "runs/r1"):
        response = b.client.get(f"/api/v1/boards/alpha/cards/{card}/{path}")
        assert response.status_code == 404
    assert b.client.get("/api/v1/boards/nosuch/cards/x/runs").status_code == 404


def test_only_open_runs_by_card(b: Board) -> None:
    older = b.in_propose()
    newer = b.card()
    ended = b.in_propose()
    b.moved(newer, "implement")
    b.claimed(newer, 2)
    b.reported(newer, "r1", "failed")
    b.moved(newer, "inbox")
    revision = b.moved(newer, "implement")["lane_revision"]
    b.claimed(newer, revision)
    b.claimed(older)
    b.claimed(ended)
    b.reported(ended, "r1", "failed")
    response = b.client.get("/api/v1/boards/alpha/open-runs")
    assert response.status_code == 200
    found = [(run["card"], run["id"]) for run in response.json()["runs"]]
    assert found == [(older, "r1"), (newer, "r2")]
    assert b.client.get("/api/v1/boards/nosuch/open-runs").status_code == 404


# The card's run


def test_an_agent_is_working_on_the_card(b: Board) -> None:
    card = build_board(b)
    claimed = b.client.post(
        f"/api/v1/boards/build/cards/{card}/runs",
        json={"actor": "dispatcher", "lane_revision": 2},
    ).json()
    started = b.report(card, "r1", "running", board="build").json()
    listed = b.client.get("/api/v1/boards/build/cards").json()["cards"]
    entry = next(item for item in listed if item["id"] == card)
    assert set(entry["run"]) == SUMMARY_KEYS
    assert entry["run"] == {
        "id": "r1",
        "state": "running",
        "runner": "planner",
        "claimed_by": "dispatcher",
        "claimed": claimed["claimed"],
        "started": started["started"],
        "ended": None,
    }


def test_an_ended_attempt_stays_on_the_card_for_its_visit(b: Board) -> None:
    card = b.in_propose()
    b.claimed(card)
    run = b.reported(card, "r1", "failed")
    shown = b.read(card)["run"]
    assert (shown["id"], shown["state"], shown["started"]) == ("r1", "failed", None)
    assert shown["ended"] == run["ended"]


def test_never_tried_in_this_visit(b: Board) -> None:
    card = b.in_propose()
    b.claimed(card)
    b.reported(card, "r1", "failed")
    b.moved(card, "inbox")
    b.moved(card, "propose")
    listed = b.client.get("/api/v1/boards/alpha/cards?lane=propose").json()["cards"]
    assert next(item for item in listed if item["id"] == card)["run"] is None


def test_read_reflects_the_run_of_the_current_visit(b: Board) -> None:
    card = b.in_propose()
    b.claimed(card)
    read = b.read(card)
    assert (read["run"]["id"], read["run"]["state"]) == ("r1", "claimed")
    assert (read["run"]["claimed_by"], read["run"]["ended"]) == ("dispatcher", None)
    assert read["revision"] == 2


def test_every_card_object_carries_run(b: Board) -> None:
    created = b.client.post(
        "/api/v1/boards/alpha/cards", json={"title": "T", "actor": "owner"}
    ).json()
    assert created["run"] is None
    card = created["id"]
    b.moved(card, "propose")
    run = b.claimed(card)
    edited = b.client.patch(
        f"/api/v1/boards/alpha/cards/{card}",
        json={"actor": "owner", "revision": 2, "title": "U"},
    ).json()
    assert edited["run"] == summary(run)
    assert b.move(card, "propose").json()["run"] == summary(run)
    stale = b.client.patch(
        f"/api/v1/boards/alpha/cards/{card}",
        json={"actor": "owner", "revision": 2, "title": "V"},
    )
    assert stale.status_code == 409
    assert stale.json()["card"]["run"] == summary(run)
    assert "body" in stale.json()["card"]
    moved = b.moved(card, "inbox")
    assert moved["run"] is None


# A move out of the lane


def test_the_owner_pulls_a_card_back(b: Board) -> None:
    card = b.in_propose()
    b.claimed(card)
    b.reported(card, "r1", "running")
    moved = b.moved(card, "inbox")
    assert (moved["lane"], moved["run"]) == ("inbox", None)
    run = b.run(card)
    assert (run["state"], run["end_reason"], run["ended_by"]) == (
        "failed",
        "card-moved",
        "owner",
    )
    assert run["ended"] == moved["updated"]
    line = json.loads(b.runs_file(card).read_text().splitlines()[-1])
    assert (line["state"], line["end_reason"]) == ("failed", "card-moved")
    assert "lane: inbox" in b.card_file(card).read_text()


def test_a_move_within_the_lane_keeps_the_run(b: Board) -> None:
    card = b.in_propose()
    b.claimed(card)
    assert b.move(card, "propose").status_code == 200
    assert b.run(card)["state"] == "claimed"


def test_a_new_visit_is_a_new_run(b: Board) -> None:
    card = b.in_propose()
    b.claimed(card)
    b.moved(card, "inbox")
    b.moved(card, "propose")
    response = b.claim(card, 4)
    assert response.status_code == 201 and response.json()["id"] == "r2"
    assert b.run(card, "r1")["state"] == "failed"


def test_a_failed_attempt_tried_again_on_the_factory_example(b: Board) -> None:
    b.board("build", factory())
    card = b.in_propose("build")
    claim = b.claim(card, 2, board="build")
    assert claim.status_code == 201 and claim.json()["id"] == "r1"
    report = b.report(card, "r1", "failed", board="build")
    assert report.status_code == 200 and report.json()["state"] == "failed"
    workflow = b.client.get("/api/v1/boards/build/workflow").json()
    target = workflow["outcomes"]["propose"]["failed"]
    assert target == "needs-input"
    first = b.move(card, target, "build", actor="dispatcher", lane_revision=2)
    assert first.status_code == 200
    assert {k: first.json()[k] for k in ("lane", "lane_revision", "previous_lane")} == {
        "lane": "needs-input",
        "lane_revision": 3,
        "previous_lane": "propose",
    }
    assert first.json()["run"] is None
    second = b.move(card, "propose", "build", actor="owner")
    assert second.status_code == 200
    assert (second.json()["lane"], second.json()["lane_revision"]) == ("propose", 4)
    assert second.json()["run"] is None
    again = b.claim(card, 4, board="build")
    assert again.status_code == 201
    assert (again.json()["id"], again.json()["lane_revision"]) == ("r2", 4)
    assert b.run(card, "r1", "build")["state"] == "failed"


def test_workflow_replaced_under_an_open_run(b: Board) -> None:
    card = b.in_propose()
    b.claimed(card)
    b.reported(card, "r1", "running")
    replaced = b.client.put(
        "/api/v1/boards/alpha/workflow", json={"actor": "owner", "workflow": factory()}
    )
    assert replaced.status_code == 200
    edited = b.client.patch(
        f"/api/v1/boards/alpha/cards/{card}",
        json={"actor": "owner", "revision": 2, "title": "New"},
    )
    assert edited.status_code == 200
    assert b.run(card)["state"] == "running"
    assert b.read(card)["run"]["id"] == "r1"


def test_outcomes_stay_data(b: Board) -> None:
    card = build_board(b)
    assert b.claim(card, board="build").status_code == 201
    report = b.report(card, "r1", "done", board="build")
    assert report.status_code == 200
    assert b.read(card, "build")["lane"] == "propose"
    moved = b.move(card, "needs-input", "build", actor="dispatcher")
    assert moved.status_code == 200 and moved.json()["lane"] == "needs-input"


def test_a_run_left_alone_stays_open(b: Board) -> None:
    card = b.in_propose()
    claimed = b.claimed(card)
    time.sleep(2)  # the spec waits 10 seconds; nothing in the server keeps time
    assert b.run(card) == claimed


# Events


def test_claim_start_and_outcome_events(b: Board) -> None:
    card = b.in_propose()
    listener = b.listen()
    b.claimed(card)
    b.reported(card, "r1", "running")
    b.reported(card, "r1", "done")
    received = events(listener)
    assert all(isinstance(event, RunChanged) for event in received)
    assert [event.state for event in received] == ["claimed", "running", "done"]  # type: ignore[union-attr]


def test_refused_claim_emits_nothing(b: Board) -> None:
    card = b.card()
    listener = b.listen()
    assert b.claim(card, 1).status_code == 409
    assert events(listener) == []


def test_event_for_an_outcome(b: Board) -> None:
    card = b.in_propose()
    b.claimed(card, reporter="agent:planner")
    listener = b.listen()
    b.reported(
        card,
        "r1",
        "done",
        actor="agent:planner",
        note="Wrote the proposal.",
        cost_usd=1.5,
    )
    (event,) = events(listener)
    data = event.to_json()
    assert re.fullmatch(TIMESTAMP, data.pop("at")) and data.pop("id")
    assert data == {
        "source": "board",
        "kind": "run.changed",
        "board": "alpha",
        "card": card,
        "run": "r1",
        "lane": "propose",
        "lane_revision": 2,
        "state": "done",
        "skill": None,
        "runner": None,
        "claimed_by": "dispatcher",
        "reporter": "agent:planner",
        "end_reason": "reported",
        "cost_usd": 1.5,
        "question": None,
        "key": f"{card}:run:r1:done",
        "actor": "agent:planner",
    }
    assert "Wrote the proposal." not in json.dumps(event.to_json())


def test_run_ends_then_the_card_moves(b: Board) -> None:
    card = b.in_propose()
    b.claimed(card)
    listener = b.listen()
    b.moved(card, "inbox")
    first, second = events(listener)
    assert isinstance(first, RunChanged) and isinstance(second, Event)
    assert (first.run, first.lane, first.state) == ("r1", "propose", "failed")
    assert (first.end_reason, first.actor) == ("card-moved", "owner")
    assert second.lane == "inbox" and second.id > first.id


# The runs file


def test_no_file_before_the_first_claim_and_the_first_claim_creates_it(
    b: Board,
) -> None:
    card = b.in_propose()
    assert not b.runs_file(card).exists()
    b.claimed(card)
    assert b.runs_file(card).is_file()


def test_file_matches_the_runs(b: Board) -> None:
    card = b.in_propose()
    b.claimed(card)
    report = b.reported(card, "r1", "failed")
    b.moved(card, "inbox")
    b.moved(card, "propose")
    second = b.claimed(card, 4)
    text = b.runs_file(card).read_text()
    lines = text.split("\n")
    assert text.endswith("\n") and len(lines) == 3
    assert [json.loads(line) for line in lines[:2]] == [report, second]
    assert all(list(json.loads(line)) == RUN_KEYS for line in lines[:2])


def test_line_breaks_in_a_note_in_the_file(b: Board) -> None:
    card = b.in_propose()
    b.claimed(card)
    note = "one\ntwo\tthree\u2028four"
    b.reported(card, "r1", "failed", note=note)
    text = b.runs_file(card).read_text()
    assert text.count("\n") == 1 and "\t" not in text and "\u2028" not in text
    assert json.loads(text)["note"] == note


def test_file_holds_the_outcome(b: Board) -> None:
    card = b.in_propose()
    b.claimed(card)
    done = b.reported(card, "r1", "done")
    assert json.loads(b.runs_file(card).read_text().splitlines()[-1]) == done


def test_report_after_a_hand_edit(b: Board) -> None:
    card = b.in_propose()
    b.claimed(card)
    path = b.runs_file(card)
    path.write_text(path.read_text().replace('"runner":null', '"runner":"me"'))
    edited = path.read_text()
    listener = b.listen()
    response = b.report(card, "r1", "done")
    assert response.status_code == 409 and response.json()["reason"] == "file-changed"
    assert path.read_text() == edited and events(listener) == []


def test_runs_file_made_by_hand_for_a_card_without_runs(b: Board) -> None:
    card = b.in_propose()
    other = b.in_propose()
    b.claimed(other)
    line = b.runs_file(other).read_text().replace(other, card)
    b.runs_file(card).write_text(line)
    response = b.claim(card)
    assert response.status_code == 409 and response.json()["reason"] == "file-changed"
    assert b.runs_file(card).read_text() == line


def test_a_move_that_would_end_a_run_after_a_hand_edit(b: Board) -> None:
    card = b.in_propose()
    b.claimed(card)
    b.runs_file(card).unlink()
    before = b.card_file(card).read_bytes()
    listener = b.listen()
    response = b.move(card, "inbox")
    assert response.status_code == 409
    assert set(response.json()) == {"error", "reason"}
    assert response.json()["reason"] == "file-changed"
    assert b.card_file(card).read_bytes() == before
    assert not b.runs_file(card).exists() and events(listener) == []
    # A move that ends no run is not held up by the runs file.
    plain = b.in_propose()
    b.runs_file(plain).write_text("anything\n")
    assert b.move(plain, "inbox").status_code == 200


def test_reads_after_a_hand_edit(b: Board) -> None:
    card = b.in_propose()
    b.claimed(card)
    path = b.runs_file(card)
    path.write_text(path.read_text().replace('"state":"claimed"', '"state":"done"'))
    assert b.run(card)["state"] == "claimed"
    assert b.read(card)["run"]["state"] == "claimed"


def test_restart_with_an_open_run(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    client, hub = new_board(data_dir)
    with client:
        b = Board(client, hub, data_dir)
        b.board()
        card = b.in_propose()
        b.claimed(card)
        b.reported(card, "r1", "failed")
        b.moved(card, "inbox")
        b.moved(card, "propose")
        b.claimed(card, 4)
        b.reported(card, "r2", "running")
        runs = b.runs(card)
    client, hub = new_board(data_dir)
    with client:
        b = Board(client, hub, data_dir)
        assert b.runs(card) == runs
        open_runs = client.get("/api/v1/boards/alpha/open-runs").json()["runs"]
        assert [run["id"] for run in open_runs] == ["r2"]
        assert (b.read(card)["run"]["id"], b.read(card)["run"]["state"]) == (
            "r2",
            "running",
        )
        assert b.claim(card, 4).json()["reason"] == "run-exists"
        b.reported(card, "r2", "failed")
        b.moved(card, "inbox")
        revision = b.moved(card, "propose")["lane_revision"]
        assert b.claimed(card, revision)["id"] == "r3"


def test_a_line_written_by_hand_is_read_at_start(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    client, hub = new_board(data_dir)
    with client:
        b = Board(client, hub, data_dir)
        b.board()
        card = b.in_propose()
        other = b.in_propose()
        b.claimed(other)
        b.reported(other, "r1", "failed")
        line = b.runs_file(other).read_text().replace(other, card)
    b.runs_file(card).write_text(line)
    client, hub = new_board(data_dir)
    with client:
        b = Board(client, hub, data_dir)
        assert [run["id"] for run in b.runs(card)] == ["r1"]
        assert (b.read(card)["run"]["id"], b.read(card)["run"]["state"]) == (
            "r1",
            "failed",
        )
        assert b.runs_file(card).read_text() == line


def test_empty_runs_file(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    client, hub = new_board(data_dir)
    with client:
        b = Board(client, hub, data_dir)
        b.board()
        card = b.in_propose()
    b.runs_file(card).write_bytes(b"")
    client, hub = new_board(data_dir)
    with client:
        b = Board(client, hub, data_dir)
        assert b.claimed(card)["id"] == "r1"


# A move conditional on the visit


def test_the_dispatchers_move_after_an_edit(b: Board) -> None:
    card = b.in_propose()
    edited = b.client.patch(
        f"/api/v1/boards/alpha/cards/{card}",
        json={"actor": "owner", "revision": 2, "title": "Edited"},
    )
    assert edited.json()["revision"] == 3
    moved = b.moved(card, "approve", actor="dispatcher", lane_revision=2)
    assert (moved["lane"], moved["revision"], moved["lane_revision"]) == (
        "approve",
        4,
        4,
    )


def test_the_card_has_left_the_visit(b: Board) -> None:
    card = b.in_propose()
    b.moved(card, "inbox")
    b.moved(card, "propose")
    before = b.card_file(card).read_bytes()
    listener = b.listen()
    response = b.move(card, "approve", actor="dispatcher", lane_revision=2)
    assert response.status_code == 409
    body = response.json()
    assert set(body) == {"error", "card"}
    assert (body["card"]["lane"], body["card"]["lane_revision"]) == ("propose", 4)
    assert "body" in body["card"]
    assert b.card_file(card).read_bytes() == before and events(listener) == []
    same_lane = b.move(card, "propose", lane_revision=2)
    assert same_lane.status_code == 409
    assert b.card_file(card).read_bytes() == before


@pytest.mark.parametrize("value", [1.5, 0, "1", None, True])
def test_move_with_a_lane_revision_that_is_not_a_positive_integer(
    b: Board, value: Any
) -> None:
    card = b.card()
    before = snapshot(b.data_dir)
    listener = b.listen()
    assert b.move(card, "propose", lane_revision=value).status_code == 400
    assert snapshot(b.data_dir) == before and events(listener) == []


def test_workflow_rules_before_a_stale_lane_revision(b: Board) -> None:
    b.board("docs", document_review())
    card = b.card("docs")
    response = b.move(
        card, "open-for-comment", "docs", actor="agent:writer", lane_revision=7
    )
    assert response.status_code == 403


def test_stale_lane_revision_before_a_hand_edited_file(b: Board) -> None:
    card = b.in_propose()
    path = b.card_file(card)
    path.write_text(path.read_text().replace("title: A card", "title: Changed"))
    changed = path.read_text()
    response = b.move(card, "approve", lane_revision=1)
    assert response.status_code == 409 and "card" in response.json()
    assert path.read_text() == changed


# Whoami with identity off


def test_whoami_with_identity_off(b: Board) -> None:
    for headers in ({}, {"Authorization": "Bearer nonsense"}):
        response = b.client.get("/api/v1/whoami", headers=headers)
        assert response.status_code == 200
        assert response.content == b'{"identity":false,"actor":null}'


# The API description


def test_openapi_describes_the_run_routes(b: Board) -> None:
    schema = b.client.get("/api/openapi.json").json()
    paths = schema["paths"]
    claim = paths["/api/v1/boards/{board}/cards/{card_id}/runs"]
    assert {"201", "400", "403", "404", "409"} <= set(claim["post"]["responses"])
    assert {"200", "404"} <= set(claim["get"]["responses"])
    body = claim["post"]["requestBody"]["content"]["application/json"]["schema"]
    assert set(body["properties"]) == {"actor", "lane_revision", "reporter"}
    assert set(body["required"]) == {"actor", "lane_revision"}
    report = paths["/api/v1/boards/{board}/cards/{card_id}/runs/{run_id}/report"]
    assert {"200", "400", "403", "404", "409"} <= set(report["post"]["responses"])
    body = report["post"]["requestBody"]["content"]["application/json"]["schema"]
    assert set(body["properties"]) == {"actor", "state", "note", "cost_usd", "question"}
    one = paths["/api/v1/boards/{board}/cards/{card_id}/runs/{run_id}"]["get"]
    assert {"200", "404"} <= set(one["responses"])
    assert {"200", "404"} <= set(
        paths["/api/v1/boards/{board}/open-runs"]["get"]["responses"]
    )
    assert "200" in paths["/api/v1/whoami"]["get"]["responses"]
    components = schema["components"]["schemas"]
    assert set(components["RunOut"]["required"]) == set(RUN_KEYS)
    assert set(components["RunSummaryOut"]["required"]) == SUMMARY_KEYS
    assert set(components["RunConflictBody"]["properties"]) == {
        "error",
        "reason",
        "run",
    }
    move = paths["/api/v1/boards/{board}/cards/{card_id}/move"]["post"]
    move_body = move["requestBody"]["content"]["application/json"]["schema"]
    assert "lane_revision" in move_body["properties"]


# Review items 3 and 5: plain error texts, and a cost of -0.0


@pytest.mark.parametrize(
    ("body", "message"),
    [
        ({"note": " \n"}, "note must not be blank"),
        ({"note": "a" * 4001}, "note must be at most 4000 characters"),
        ({"note": 3}, "note must be a string"),
        ({"cost_usd": "0.5"}, "cost_usd must be a number"),
        ({"cost_usd": True}, "cost_usd must be a number"),
        ({"cost_usd": -1}, "cost_usd must be from 0 to 100000"),
        ({"question": "x"}, "question must be the id of a comment, such as c1"),
        (
            {"state": "claimed"},
            "state must be one of running, done, needs-input or failed",
        ),
    ],
)
def test_a_report_refusal_names_its_field_once(
    b: Board, body: dict[str, Any], message: str
) -> None:
    card = b.in_propose()
    b.claimed(card)
    response = b.report(card, "r1", **{"state": "failed", **body})
    assert response.status_code == 400
    assert response.json()["error"] == message


@pytest.mark.parametrize(
    ("body", "message"),
    [
        ({"reporter": "r" * 101}, "reporter must be at most 100 characters"),
        ({"reporter": "a\nb"}, "reporter must be a single line"),
        ({"lane_revision": "2"}, "lane_revision must be a whole number"),
        ({"lane_revision": 0}, "lane_revision must be at least 1"),
    ],
)
def test_a_claim_refusal_names_its_field_once(
    b: Board, body: dict[str, Any], message: str
) -> None:
    card = b.in_propose()
    response = b.claim(card, **body)
    assert response.status_code == 400
    assert response.json()["error"] == message


def test_a_cost_of_minus_zero_is_zero(b: Board) -> None:
    card = b.in_propose()
    b.claimed(card)
    response = b.client.post(
        f"/api/v1/boards/alpha/cards/{card}/runs/r1/report",
        content=b'{"actor": "dispatcher", "state": "done", "cost_usd": -0.0}',
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 200
    assert b'"cost_usd":0,' in response.content
    assert b'"cost_usd":0,' in b.runs_file(card).read_bytes()
    assert b"-0.0" not in b.runs_file(card).read_bytes()


def test_an_agent_lane_turned_into_another_kind_keeps_its_open_run(b: Board) -> None:
    card = b.in_propose()
    b.claimed(card)
    gate = b.client.get("/api/v1/boards/alpha/workflow").json()
    gate["lanes"][1]["kind"] = "gate"
    replaced = b.client.put(
        "/api/v1/boards/alpha/workflow", json={"actor": "owner", "workflow": gate}
    )
    assert replaced.status_code == 200
    assert b.reported(card, "r1", "running")["state"] == "running"
    assert b.read(card)["run"]["state"] == "running"
    assert b.reported(card, "r1", "done")["state"] == "done"
    assert (b.read(card)["run"]["id"], b.read(card)["run"]["state"]) == ("r1", "done")
