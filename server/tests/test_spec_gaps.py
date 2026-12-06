"""Scenarios added to the specs after the first build, one test each or so."""

import re
import time
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.helpers import (
    OWNER,
    assert_error,
    make_board,
    make_card,
    move,
    snapshot,
)

JSON = {"Content-Type": "application/json"}
CARD_KEYS = {
    "id", "board", "title", "lane", "type", "goal", "impact", "urgency", "source",
    "repo", "change", "depends_on", "ai_budget_usd", "external_ref",
    "start_date", "due_date", "parent_id",
    "eta", "eta_status", "eta_note", "eta_updated", "revision",
    "lane_revision", "previous_lane", "created", "updated",
    # add-card-comments: the two comment keys on every card; add-runs: `run`.
    "comment_count", "open_questions", "run",
}  # fmt: skip
EVERY_FIELD: dict[str, Any] = {
    "body": "text",
    "type": "duty:triage",
    "goal": "g",
    "impact": 1,
    "urgency": 2,
    "source": "s",
    "repo": "r",
    "change": "c",
    "ai_budget_usd": 2.5,
    "external_ref": "ABC-1",
    "start_date": "2026-12-01",
    "due_date": "2026-12-10",
}


def post(client: TestClient, path: str, body: Any) -> Any:
    import json

    return client.post(path, content=json.dumps(body), headers=JSON)


# boards


def test_board_timestamp_form(client: TestClient) -> None:
    created = make_board(client)["created"]
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", created)


@pytest.mark.parametrize(
    "body",
    [
        {"key": "other", "name": "", "actor": "owner"},
        {"key": "other", "name": "   ", "actor": "owner"},
        {"key": "other", "name": "A\nB", "actor": "owner"},
        {"key": "other", "name": "Other"},
        {"key": "other", "name": "Other", "actor": ""},
        {"key": "other", "name": "Other", "actor": "owner", "lanes": []},
        ["other"],
        "other",
    ],
)
def test_board_create_refusals_leave_boards_unchanged(
    client: TestClient, tmp_path: Path, body: Any
) -> None:
    make_board(client)
    before, disk = client.get("/api/v1/boards").json(), snapshot(tmp_path)
    assert_error(post(client, "/api/v1/boards", body), 400)
    assert client.get("/api/v1/boards").json() == before
    assert snapshot(tmp_path) == disk


def test_duplicate_board_leaves_board_file_unchanged(
    client: TestClient, tmp_path: Path
) -> None:
    make_board(client)
    before = snapshot(tmp_path)
    again = {"key": "alpha", "name": "Again", **OWNER}
    assert_error(client.post("/api/v1/boards", json=again), 409)
    assert snapshot(tmp_path) == before


# cards


@pytest.mark.parametrize(
    "body",
    [
        {"title": "", **OWNER},
        {"title": "   ", **OWNER},
        {"title": "A\nB", **OWNER},
        {"title": "A", "actor": ""},
        "Fix the login page",
        ["x"],
        {"title": "A", **OWNER, "type": ""},
        {"title": "A", **OWNER, "type": "a b"},
        {"title": "A", **OWNER, "type": "-bad"},
        {"title": "A", **OWNER, "type": "a" * 65},
        {"title": "A", **OWNER, "type": "Change"},
        {"title": "A", **OWNER, "impact": 2.5},
        {"title": "A", **OWNER, "urgency": "2"},
        {"title": "A", **OWNER, "ai_budget_usd": "2.5"},
        {"title": "A", **OWNER, "goal": 7},
        {"title": "A", **OWNER, "source": 7},
        {"title": "A", **OWNER, "repo": 7},
        {"title": "A", **OWNER, "change": 7},
        {"title": "A", **OWNER, "external_ref": 7},
        {"title": "A", **OWNER, "depends_on": "task-0001"},
        {"title": "A", **OWNER, "depends_on": ["task-0001", "task-0001"]},
    ],
)
def test_card_create_refusals_add_no_file(
    client: TestClient, tmp_path: Path, body: Any
) -> None:
    make_board(client)
    make_card(client)
    before = snapshot(tmp_path)
    assert_error(post(client, "/api/v1/boards/alpha/cards", body), 400)
    assert snapshot(tmp_path) == before


def test_accepted_type_values(client: TestClient) -> None:
    make_board(client)
    for value in (
        "change",
        "note",
        "duty:triage",
        "duty:morning",
        "slack-amy",
        "inbox:email",
        "pr-review",
    ):
        assert make_card(client, type=value)["type"] == value


def test_error_bodies_on_each_kind_of_refusal(client: TestClient) -> None:
    make_board(client)
    assert_error(
        client.post(
            "/api/v1/boards/alpha/cards/task-999999/move",
            json={"lane": "propose", **OWNER},
        ),
        404,
    )
    assert_error(
        client.post("/api/v1/boards", json={"key": "alpha", "name": "x", **OWNER}),
        409,
    )
    assert_error(client.delete("/api/v1/boards"), 405)
    assert_error(client.get("/api/v1/boards/alpha/cards?lane=done"), 400)


def test_list_and_move_carry_exactly_the_card_keys(client: TestClient) -> None:
    make_board(client)
    card = make_card(client)
    assert set(card) == CARD_KEYS | {"body"}
    listed = client.get("/api/v1/boards/alpha/cards").json()["cards"]
    assert set(listed[0]) == CARD_KEYS
    assert set(move(client, card, "propose").json()) == CARD_KEYS
    assert set(move(client, card, "propose").json()) == CARD_KEYS


def test_same_lane_move_keeps_updated(client: TestClient) -> None:
    make_board(client)
    card = make_card(client)
    first = move(client, card, "propose").json()
    time.sleep(1.1)
    again = move(client, card, "propose").json()
    assert again["updated"] == first["updated"] and again["revision"] == 2


def test_lane_filter_keeps_creation_order(client: TestClient) -> None:
    make_board(client)
    cards = [make_card(client) for _ in range(4)]
    move(client, cards[2], "propose")
    move(client, cards[0], "propose")
    listed = client.get("/api/v1/boards/alpha/cards?lane=propose").json()["cards"]
    assert [c["id"] for c in listed] == [cards[0]["id"], cards[2]["id"]]


def test_lane_slugs_are_exact(client: TestClient) -> None:
    make_board(client)
    card = make_card(client)
    for wrong in ("Propose", "PROPOSE", "needs_input", "needs input", " propose"):
        assert_error(move(client, card, wrong), 400)
    listed = client.get("/api/v1/boards/alpha/cards").json()["cards"]
    assert listed[0]["lane"] == "inbox"
    assert_error(client.get("/api/v1/boards/alpha/cards?lane=Inbox"), 400)


def test_refused_move_leaves_every_card_file_unchanged(
    client: TestClient, tmp_path: Path
) -> None:
    make_board(client)
    card = make_card(client)
    before = snapshot(tmp_path)
    for body in ({"lane": "done", **OWNER}, {"lane": "propose"}, ["x"], {}):
        assert_error(
            post(client, f"/api/v1/boards/alpha/cards/{card['id']}/move", body), 400
        )
    assert snapshot(tmp_path) == before


# optional fields and budgets


def test_unset_fields_and_budget_is_a_number(client: TestClient) -> None:
    make_board(client)
    plain = make_card(client)
    with_budget = make_card(client, ai_budget_usd=2.5)
    assert plain["ai_budget_usd"] is None
    assert with_budget["ai_budget_usd"] == 2.5
    assert isinstance(with_budget["ai_budget_usd"], float)


def test_every_field_round_trips_through_api(client: TestClient) -> None:
    make_board(client)
    first = make_card(client)
    second = make_card(
        client, depends_on=[first["id"]], parent_id=first["id"], **EVERY_FIELD
    )
    read = client.get(f"/api/v1/boards/alpha/cards/{second['id']}").json()
    for key, value in EVERY_FIELD.items():
        assert read[key] == value
    assert read["depends_on"] == [first["id"]]
    assert read["parent_id"] == first["id"]


def test_null_optional_fields_mean_unset(client: TestClient) -> None:
    make_board(client)
    card = make_card(client, type=None, impact=None, depends_on=None)
    assert card["type"] is None and card["impact"] is None and card["depends_on"] == []
