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
    "start_date",
    "due_date",
    "parent_id",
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


def test_schedule_and_parent_validation() -> None:
    from kaban.models import InvalidValue

    def make(
        *,
        start_date: str | None = None,
        due_date: str | None = None,
        parent_id: str | None = None,
    ) -> Card:
        return Card(
            id="task-0002",
            board="alpha",
            title="A",
            lane="inbox",
            revision=1,
            lane_revision=1,
            created="2026-11-27T18:02:11Z",
            updated="2026-11-27T18:02:11Z",
            start_date=start_date,
            due_date=due_date,
            parent_id=parent_id,
        )

    ok = make(start_date="2026-12-01", due_date="2026-12-10", parent_id="task-0001")
    assert (ok.start_date, ok.due_date, ok.parent_id) == (
        "2026-12-01",
        "2026-12-10",
        "task-0001",
    )
    # Same-day milestone allowed.
    same = make(start_date="2026-12-01", due_date="2026-12-01")
    assert same.start_date == same.due_date == "2026-12-01"

    for bad_date in ("", "2026-02-30", "20261201", "2026-12-01T00:00:00Z", "2026-12-1"):
        with pytest.raises(InvalidValue, match="start_date"):
            make(start_date=bad_date)
        with pytest.raises(InvalidValue, match="due_date"):
            make(due_date=bad_date)

    with pytest.raises(InvalidValue, match="start_date"):
        make(start_date="2026-12-10", due_date="2026-12-01")

    for bad_parent in ("", "task-1", "bad-0001", "task-0002"):
        with pytest.raises(InvalidValue, match="parent_id"):
            make(parent_id=bad_parent)
