from typing import Any

import pytest
from pydantic import ValidationError

from kaban.requests import BoardCreate, CardCreate, CardMove

GOOD_BOARD: dict[str, Any] = {"key": "alpha", "name": "Alpha", "actor": "owner"}
GOOD_CARD: dict[str, Any] = {"title": "A", "actor": "owner"}


def test_board_create_accepts_valid_body() -> None:
    assert BoardCreate.model_validate(GOOD_BOARD).key == "alpha"


@pytest.mark.parametrize("key", ["Alpha-1", "a", "1abc", "a" * 21, "al-pha", ""])
def test_board_create_refuses_bad_key(key: str) -> None:
    with pytest.raises(ValidationError):
        BoardCreate.model_validate({**GOOD_BOARD, "key": key})


@pytest.mark.parametrize("name", ["", "   ", "two\nlines", "cr\rhere"])
def test_board_create_refuses_bad_name(name: str) -> None:
    with pytest.raises(ValidationError):
        BoardCreate.model_validate({**GOOD_BOARD, "name": name})


def test_board_create_refuses_missing_actor_and_extra_key() -> None:
    with pytest.raises(ValidationError):
        BoardCreate.model_validate({"key": "alpha", "name": "A"})
    with pytest.raises(ValidationError):
        BoardCreate.model_validate({**GOOD_BOARD, "extra": 1})


def test_card_create_accepts_every_optional_field() -> None:
    body = {
        **GOOD_CARD,
        "body": "text",
        "type": "duty:backup",
        "goal": "g",
        "impact": 1,
        "urgency": 3,
        "source": "s",
        "repo": "r",
        "change": "c",
        "depends_on": ["task-0001", "task-0002"],
        "ai_budget_usd": 2.5,
        "external_ref": "ABC-1",
        "start_date": "2026-12-01",
        "due_date": "2026-12-15",
        "parent_id": "task-0001",
    }
    new = CardCreate.model_validate(body).to_new_card()
    assert new.depends_on == ("task-0001", "task-0002")
    assert new.ai_budget_usd == 2.5
    assert new.type == "duty:backup"
    assert (new.start_date, new.due_date, new.parent_id) == (
        "2026-12-01",
        "2026-12-15",
        "task-0001",
    )


def test_card_create_accepts_minimal_body_and_integer_budget() -> None:
    assert CardCreate.model_validate(GOOD_CARD).to_new_card().body == ""
    assert (
        CardCreate.model_validate({**GOOD_CARD, "ai_budget_usd": 0}).ai_budget_usd == 0
    )


@pytest.mark.parametrize(
    "body",
    [
        {"actor": "owner"},
        {"title": "", "actor": "owner"},
        {"title": "  ", "actor": "owner"},
        {"title": "a\nb", "actor": "owner"},
        {"title": "A"},
        {"title": "A", "actor": ""},
        {**GOOD_CARD, "id": "task-0001"},
        {**GOOD_CARD, "lane": "implement"},
        {**GOOD_CARD, "revision": 3},
        {**GOOD_CARD, "impact": 0},
        {**GOOD_CARD, "impact": 4},
        {**GOOD_CARD, "impact": "2"},
        {**GOOD_CARD, "impact": 2.5},
        {**GOOD_CARD, "impact": True},
        {**GOOD_CARD, "urgency": True},
        {**GOOD_CARD, "ai_budget_usd": -1},
        {**GOOD_CARD, "ai_budget_usd": "1"},
        {**GOOD_CARD, "ai_budget_usd": True},
        {**GOOD_CARD, "ai_budget_usd": float("inf")},
        {**GOOD_CARD, "type": ""},
        {**GOOD_CARD, "type": "Task"},
        {**GOOD_CARD, "type": "duty:a b"},
        {**GOOD_CARD, "type": ":bad"},
        {**GOOD_CARD, "type": "a" * 65},
        {**GOOD_CARD, "depends_on": "task-0001"},
        {**GOOD_CARD, "depends_on": [1]},
        {**GOOD_CARD, "depends_on": ["task-0001", "task-0001"]},
        {**GOOD_CARD, "goal": 5},
        {**GOOD_CARD, "start_date": "2026-02-30"},
        {**GOOD_CARD, "start_date": "20261201"},
        {**GOOD_CARD, "due_date": "2026-12-01T00:00:00Z"},
        {**GOOD_CARD, "start_date": "2026-12-10", "due_date": "2026-12-01"},
        {**GOOD_CARD, "parent_id": "task-1"},
        {"title": None, "actor": "owner"},
        {"title": "A", "actor": None},
    ],
)
def test_card_create_refusals(body: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        CardCreate.model_validate(body)


def test_card_move() -> None:
    assert CardMove.model_validate({"lane": "propose", "actor": "a"}).lane == "propose"


@pytest.mark.parametrize(
    "body",
    [
        {"actor": "a"},
        {"lane": "inbox"},
        {"lane": "inbox", "actor": ""},
    ],
)
def test_card_move_refusals(body: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        CardMove.model_validate(body)
