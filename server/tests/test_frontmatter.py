from typing import Any

import pytest
import yaml

from kaban.frontmatter import (
    FileFormatError,
    board_from_text,
    board_to_text,
    card_from_text,
    card_to_text,
)
from kaban.models import Board, Card

STAMP = "2026-11-27T18:02:11Z"


def make_card(**changes: Any) -> Card:
    fields: dict[str, Any] = {
        "id": "task-0001",
        "board": "alpha",
        "title": "A title",
        "lane": "inbox",
        "revision": 1,
        "lane_revision": 1,
        "created": STAMP,
        "updated": STAMP,
    }
    return Card(**{**fields, **changes})


FULL = make_card(
    body="line one\n\nline three",
    type="duty:backup",
    goal="g",
    impact=2,
    urgency=3,
    source="s",
    repo="r",
    change="c",
    depends_on=("task-0002", "task-0003"),
    ai_budget_usd=2.5,
    external_ref="ABC-1",
)


def frontmatter_of(text: str) -> dict[str, Any]:
    loaded = yaml.safe_load(text.split("---\n")[1])
    assert isinstance(loaded, dict)
    return loaded


@pytest.mark.parametrize(
    "card",
    [
        make_card(),
        FULL,
        make_card(body=""),
        make_card(body="a\nb\n"),
        make_card(body="\nx"),
    ],
)
def test_card_round_trip(card: Card) -> None:
    assert card_from_text(card_to_text(card)) == card


@pytest.mark.parametrize(
    "title", ["yes", "null", "123", "1.5", "- x", "a: b", "# c", STAMP]
)
def test_titles_stay_strings(title: str) -> None:
    card = make_card(title=title)
    assert frontmatter_of(card_to_text(card))["title"] == title
    assert card_from_text(card_to_text(card)).title == title


def test_long_title_is_not_wrapped() -> None:
    card = make_card(title="word " * 60)
    assert card_from_text(card_to_text(card)) == card


def test_depends_on_is_a_block_list() -> None:
    text = card_to_text(FULL)
    assert "depends_on:\n- task-0002\n- task-0003\n" in text


def test_optional_fields_absent_when_unset() -> None:
    keys = set(frontmatter_of(card_to_text(make_card())))
    assert keys == {
        "id",
        "board",
        "title",
        "lane",
        "revision",
        "lane_revision",
        "created",
        "updated",
    }


def test_values_are_flat_and_no_reserved_keys() -> None:
    data = frontmatter_of(card_to_text(FULL))
    for value in data.values():
        if isinstance(value, list):
            assert all(isinstance(item, str) for item in value)
        else:
            assert isinstance(value, str | int | float)
    assert not {"tags", "aliases", "cssclasses"} & set(data)
    assert isinstance(data["revision"], int)
    assert isinstance(data["impact"], int)
    assert isinstance(data["created"], str)


def test_file_layout() -> None:
    text = card_to_text(make_card(body="hello"))
    assert text.startswith("---\n")
    assert text.endswith("---\n\nhello\n")


def test_board_round_trip() -> None:
    board = Board(key="alpha", name="yes", created=STAMP)
    text = board_to_text(board)
    assert set(frontmatter_of(text)) == {"key", "name", "created"}
    assert board_from_text(text) == board


@pytest.mark.parametrize(
    "text",
    [
        "no frontmatter",
        "---\nid: x\n",
        "---\n[1, 2]\n---\n",
        "---\nid: [unclosed\n---\n",
        "---\nid: task-0001\n---\n",
    ],
)
def test_bad_files_are_refused(text: str) -> None:
    with pytest.raises(FileFormatError):
        card_from_text(text)


def test_unknown_key_and_wrong_type_are_refused() -> None:
    good = card_to_text(make_card())
    with pytest.raises(FileFormatError):
        card_from_text(good.replace("lane: inbox\n", "lane: inbox\nextra: 1\n"))
    with pytest.raises(FileFormatError):
        card_from_text(good.replace("revision: 1", "revision: one"))
