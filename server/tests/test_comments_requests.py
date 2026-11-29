"""The strict request model of a comment (task 3.1)."""

from typing import Any

import pytest
from pydantic import ValidationError

from kaban.requests import CommentAdd, CommentAddWithToken

BELL, LINE_SEPARATOR, LONE_SURROGATE = chr(0x07), chr(0x2028), chr(0xD800)


def valid(data: Any, model: type[CommentAddWithToken] = CommentAdd) -> Any:
    return model.model_validate(data, strict=True)


@pytest.mark.parametrize(
    "data",
    [
        ["owner", "x"],
        "x",
        None,
        {"actor": "  ", "text": "x"},
        {"actor": "", "text": "x"},
        {"actor": "own" + chr(0) + "er", "text": "x"},
        {"text": "x"},
        {"actor": None, "text": "x"},
        {"actor": "owner"},
        {"actor": "owner", "text": None},
        {"actor": "owner", "text": 5},
        {"actor": "owner", "text": ""},
        {"actor": "owner", "text": " \n\t "},
        {"actor": "owner", "text": "Ring" + BELL},
        {"actor": "owner", "text": "broken " + LONE_SURROGATE + " text"},
        {"actor": "owner", "kind": "note", "text": "x"},
        {"actor": "owner", "kind": 1, "text": "x"},
        {"actor": "owner", "text": "x", "lane": "propose"},
        {"actor": "owner", "text": "x", "author": "owner"},
    ],
)
def test_invalid_comment_is_refused(data: Any) -> None:
    with pytest.raises(ValidationError):
        valid(data)


@pytest.mark.parametrize(
    "data",
    [
        {"actor": "owner", "kind": "answer", "text": "Yes"},
        {"actor": "owner", "kind": "answer", "answers": None, "text": "Yes"},
        {"actor": "owner", "kind": "answer", "answers": 1, "text": "Yes"},
        {"actor": "owner", "answers": "c1", "text": "Yes"},
        {"actor": "owner", "kind": None, "answers": "c1", "text": "Yes"},
        {"actor": "owner", "kind": "comment", "answers": "c1", "text": "Yes"},
        {"actor": "owner", "kind": "question", "answers": "c1", "text": "Why?"},
        {"actor": "owner", "kind": "answer", "answers": "c1" + LINE_SEPARATOR,
         "text": "Yes"},
    ],
)  # fmt: skip
def test_kind_and_answers_must_agree(data: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        valid(data)


def test_null_kind_and_answers_count_as_not_given() -> None:
    body = valid({"actor": "owner", "kind": None, "answers": None, "text": "x"})
    assert (body.comment_kind, body.answers) == ("comment", None)


def test_the_three_kinds() -> None:
    assert valid({"actor": "o", "text": "x"}).comment_kind == "comment"
    question = valid({"actor": "o", "kind": "question", "text": "Why?"})
    assert (question.comment_kind, question.answers) == ("question", None)
    answer = valid({"actor": "o", "kind": "answer", "answers": "c1", "text": "Y"})
    assert (answer.comment_kind, answer.answers) == ("answer", "c1")


def test_the_answers_value_is_taken_as_sent() -> None:
    # Whether it names a question of the card is the service's to say (400).
    body = valid({"actor": "o", "kind": "answer", "answers": "C01", "text": "Y"})
    assert body.answers == "C01"


def test_text_keeps_tabs_line_breaks_and_line_separators() -> None:
    text = "Line one\n\tLine two\r\n" + LINE_SEPARATOR
    assert valid({"actor": "owner", "text": text}).text == text


def test_with_identity_on_the_actor_may_be_left_out() -> None:
    assert valid({"text": "x"}, CommentAddWithToken).actor is None
    assert valid({"text": "x", "actor": None}, CommentAddWithToken).actor is None
    with pytest.raises(ValidationError):
        valid({"text": "x", "actor": " "}, CommentAddWithToken)
