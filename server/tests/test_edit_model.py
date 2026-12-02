"""The strict request models for edits and moves."""

from typing import Any

import pytest
from pydantic import ValidationError

from kaban.models import EDITABLE_FIELDS, CardChanges
from kaban.requests import CardEdit, CardMove


def edit(**fields: Any) -> CardEdit:
    return CardEdit.model_validate({"revision": 1, "actor": "o", **fields}, strict=True)


def test_only_named_fields_are_in_the_changes() -> None:
    assert edit(title="T", goal=None).to_changes() == {"title": "T", "goal": None}


def test_null_is_kept_as_a_clear_not_dropped() -> None:
    assert edit(impact=None).to_changes() == {"impact": None}
    assert edit(depends_on=None).to_changes() == {"depends_on": ()}
    assert edit(body=None).to_changes() == {"body": ""}
    assert edit(start_date=None, due_date="", parent_id="").to_changes() == {
        "start_date": None,
        "due_date": None,
        "parent_id": None,
    }


def test_depends_on_becomes_a_tuple() -> None:
    assert edit(depends_on=["task-0001"]).to_changes() == {"depends_on": ("task-0001",)}


def test_revision_and_actor_are_not_changes() -> None:
    assert "revision" not in edit(title="T").to_changes()
    assert "actor" not in edit(title="T").to_changes()


@pytest.mark.parametrize(
    "fields",
    [
        {},
        {"revision": 1},
        {"actor": "o", "title": "T"},
        {"revision": 1, "actor": "o"},
        {"revision": 0, "actor": "o", "title": "T"},
        {"revision": True, "actor": "o", "title": "T"},
        {"revision": 1, "actor": "o", "title": None},
        {"revision": 1, "actor": "o", "lane": "inbox"},
        {"revision": 1, "actor": "o", "lane_revision": 1},
        {"revision": 1, "actor": "o", "title": "T", "created": "x"},
        {"revision": 1, "actor": "o", "start_date": "2026-02-30"},
        {"revision": 1, "actor": "o", "due_date": "20261201"},
        {
            "revision": 1,
            "actor": "o",
            "start_date": "2026-12-10",
            "due_date": "2026-12-01",
        },
        {"revision": 1, "actor": "o", "parent_id": "task-1"},
    ],
)
def test_invalid_edits_are_refused(fields: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        CardEdit.model_validate(fields, strict=True)


def test_a_move_may_name_a_revision_but_not_null() -> None:
    assert (
        CardMove.model_validate({"lane": "inbox", "actor": "o"}, strict=True).revision
        is None
    )
    moved = CardMove.model_validate(
        {"lane": "inbox", "actor": "o", "revision": 3}, strict=True
    )
    assert moved.revision == 3
    with pytest.raises(ValidationError):
        CardMove.model_validate(
            {"lane": "inbox", "actor": "o", "revision": None}, strict=True
        )


def test_the_editable_names_are_the_same_in_every_place() -> None:
    own = set(CardEdit.model_fields) - {"revision", "actor"}
    assert own == set(EDITABLE_FIELDS) == set(CardChanges.__annotations__)
    assert len(EDITABLE_FIELDS) == len(set(EDITABLE_FIELDS))
