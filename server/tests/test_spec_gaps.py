"""Scenarios added to the specs after the first build, one test each or so."""

import re
import time
from pathlib import Path
from typing import Any

import pytest
import yaml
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
    "repo", "change", "depends_on", "ai_budget_usd", "external_ref", "revision",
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
}


def post(client: TestClient, path: str, body: Any) -> Any:
    import json

    return client.post(path, content=json.dumps(body), headers=JSON)


def frontmatter(path: Path) -> dict[str, Any]:
    loaded = yaml.safe_load(path.read_text().split("---\n")[1])
    assert isinstance(loaded, dict)
    return loaded


def boards_folder(tmp_path: Path) -> list[str]:
    folder = tmp_path / "data/boards"
    return sorted(p.name for p in folder.iterdir()) if folder.exists() else []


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
    before, folder = client.get("/api/v1/boards").json(), boards_folder(tmp_path)
    assert_error(post(client, "/api/v1/boards", body), 400)
    assert client.get("/api/v1/boards").json() == before
    assert boards_folder(tmp_path) == folder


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
        {"title": "A", **OWNER, "type": "bug"},
        {"title": "A", **OWNER, "type": "duty:"},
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
    for value in ("change", "note", "duty:triage"):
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


# files


def test_unset_fields_are_absent_and_budget_is_a_number(
    client: TestClient, tmp_path: Path
) -> None:
    make_board(client)
    make_card(client)
    make_card(client, ai_budget_usd=2.5)
    cards = tmp_path / "data/boards/alpha/cards"
    assert set(frontmatter(cards / "task-0001.md")) == {
        "id", "board", "title", "lane", "revision", "lane_revision", "created",
        "updated",
    }  # fmt: skip
    budget = frontmatter(cards / "task-0002.md")["ai_budget_usd"]
    assert budget == 2.5 and isinstance(budget, float)


def test_no_reserved_keys_with_every_field_set(
    client: TestClient, tmp_path: Path
) -> None:
    make_board(client)
    first = make_card(client)
    make_card(client, depends_on=[first["id"]], **EVERY_FIELD)
    for path in (
        tmp_path / "data/boards/alpha/board.md",
        tmp_path / "data/boards/alpha/cards/task-0001.md",
        tmp_path / "data/boards/alpha/cards/task-0002.md",
    ):
        assert not {"tags", "aliases", "cssclasses"} & set(frontmatter(path))


def test_null_optional_fields_are_absent_from_the_file(
    client: TestClient, tmp_path: Path
) -> None:
    make_board(client)
    card = make_card(client, type=None, impact=None, depends_on=None)
    assert card["type"] is None and card["impact"] is None and card["depends_on"] == []
    keys = set(frontmatter(tmp_path / "data/boards/alpha/cards/task-0001.md"))
    assert not {"type", "impact", "depends_on"} & keys
