import re

import pytest

from kaban.lanes import LANES
from kaban.models import (
    Board,
    Card,
    board_json,
    card_json,
    card_number,
    format_card_id,
    format_timestamp,
    utc_now,
)

CARD_KEYS = {
    "id",
    "board",
    "title",
    "lane",
    "type",
    "goal",
    "impact",
    "urgency",
    "source",
    "repo",
    "change",
    "depends_on",
    "ai_budget_usd",
    "external_ref",
    "eta",
    "eta_status",
    "eta_note",
    "eta_updated",
    "revision",
    "lane_revision",
    "previous_lane",
    "created",
    "updated",
}


def make_card() -> Card:
    return Card(
        id="task-0001",
        board="alpha",
        title="A",
        lane="inbox",
        revision=1,
        lane_revision=1,
        created="2026-11-27T18:02:11Z",
        updated="2026-11-27T18:02:11Z",
        body="text",
    )


def test_lanes_are_the_eight_in_board_order() -> None:
    assert LANES == (
        "backlog",
        "inbox",
        "propose",
        "approve",
        "implement",
        "verify",
        "needs-input",
        "archive",
    )


def test_board_json_has_exactly_its_keys() -> None:
    board = Board(key="alpha", name="Alpha", created="2026-11-27T18:02:11Z")
    assert set(board_json(board)) == {"key", "name", "created"}


def test_card_json_with_body_and_unset_fields_null() -> None:
    data = card_json(make_card(), with_body=True)
    assert set(data) == CARD_KEYS | {"body"}
    assert data["body"] == "text"
    assert data["depends_on"] == []
    unset = CARD_KEYS - {"id", "board", "title", "lane", "depends_on"}
    unset -= {"revision", "lane_revision", "created", "updated"}
    assert all(data[key] is None for key in unset)


def test_card_json_without_body() -> None:
    assert set(card_json(make_card(), with_body=False)) == CARD_KEYS


def test_timestamp_form() -> None:
    stamp = format_timestamp(utc_now())
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", stamp)


def test_card_numbers() -> None:
    assert card_number("task-0042") == 42
    assert card_number("task-10000") == 10000
    assert format_card_id(1) == "task-0001"
    assert format_card_id(10000) == "task-10000"
    with pytest.raises(ValueError):
        card_number("task-1")
