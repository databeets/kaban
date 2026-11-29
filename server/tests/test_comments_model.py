"""The comment model and a card's thread of comments (tasks 1.1 and 1.2)."""

from typing import Any

import pytest

from kaban.comments import (
    COMMENT_KINDS,
    EMPTY_THREAD,
    MAX_COMMENT_TEXT_BYTES,
    MAX_COMMENTS,
    Comment,
    CommentsFull,
    CommentThread,
    QuestionAnswered,
    UnknownQuestion,
    comment_json,
    parse_comment,
)
from kaban.models import InvalidValue

STAMP = "2026-11-28T10:00:00Z"
BELL = chr(0x07)
LINE_SEPARATOR = chr(0x2028)
LONE_SURROGATE = chr(0xD800)


def fields(**changes: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "id": "c1",
        "kind": "comment",
        "answers": None,
        "author": "agent:writer",
        "created": STAMP,
        "text": "Started on the parser.",
    }
    return {**base, **changes}


def comment(number: int, kind: str = "comment", answers: str | None = None,
            text: str = "x") -> Comment:  # fmt: skip
    return Comment(
        id=f"c{number}",
        kind=kind,
        answers=answers,
        author="owner",
        created=STAMP,
        text=text,
    )


def thread_of(*comments: Comment) -> CommentThread:
    thread = EMPTY_THREAD
    for one in comments:
        thread = thread.added(one)
    return thread


# 1.1 The comment


def test_the_three_kinds() -> None:
    assert COMMENT_KINDS == ("comment", "question", "answer")


def test_a_valid_comment_and_its_json_in_key_order() -> None:
    made = parse_comment(fields())
    assert list(comment_json(made)) == [
        "id", "kind", "answers", "author", "created", "text",
    ]  # fmt: skip
    assert comment_json(made) == fields()


def test_an_answer_names_a_question() -> None:
    made = parse_comment(fields(id="c2", kind="answer", answers="c1"))
    assert made.answers == "c1"


@pytest.mark.parametrize("value", ["c1", "c9", "c10", "c123456"])
def test_valid_ids(value: str) -> None:
    assert parse_comment(fields(id=value)).id == value


@pytest.mark.parametrize("value", ["c0", "c01", "C1", "1", "c", "c-1", "c1 ", 1, None])
def test_invalid_ids(value: object) -> None:
    with pytest.raises(InvalidValue, match="id"):
        parse_comment(fields(id=value))


@pytest.mark.parametrize("value", ["note", "Comment", "", None, 1])
def test_invalid_kinds(value: object) -> None:
    with pytest.raises(InvalidValue, match="kind"):
        parse_comment(fields(kind=value))


@pytest.mark.parametrize(
    "changes",
    [
        {"kind": "answer", "answers": None},
        {"kind": "answer", "answers": 1},
        {"kind": "answer", "answers": "C01"},
        {"kind": "answer", "answers": "c1" + LINE_SEPARATOR},
        {"kind": "comment", "answers": "c1"},
        {"kind": "question", "answers": "c1"},
    ],
)
def test_answers_only_on_an_answer_and_only_an_id(changes: dict[str, Any]) -> None:
    with pytest.raises(InvalidValue, match="answers"):
        parse_comment(fields(**changes))


@pytest.mark.parametrize("value", ["", "  ", "own\x00er", "a\nb", "a" + LINE_SEPARATOR])
def test_invalid_authors(value: str) -> None:
    with pytest.raises(InvalidValue, match="actor"):
        parse_comment(fields(author=value))


@pytest.mark.parametrize(
    "value", ["yesterday", "2026-11-28 10:00:00Z", "2026-13-01T00:00:00Z", 5]
)
def test_invalid_times(value: object) -> None:
    with pytest.raises(InvalidValue, match="created"):
        parse_comment(fields(created=value))


@pytest.mark.parametrize(
    "value",
    [" \n\t ", "", "   ", "Ring" + BELL, "broken " + LONE_SURROGATE + " text", 5, None],
)
def test_invalid_texts(value: object) -> None:
    with pytest.raises(InvalidValue, match="text"):
        parse_comment(fields(text=value))


@pytest.mark.parametrize(
    "value",
    [
        "Line one\n\tLine two\r\n",
        "a" + LINE_SEPARATOR + "b",
        "Café 👩" + chr(0x200D) + "💻",
    ],
)
def test_texts_kept_exactly(value: str) -> None:
    assert parse_comment(fields(text=value)).text == value


@pytest.mark.parametrize(
    "data",
    [
        ["c1"],
        "c1",
        {k: v for k, v in fields().items() if k != "answers"},
        {**fields(), "card": "task-0001"},
    ],
)
def test_not_exactly_the_six_keys(data: object) -> None:
    with pytest.raises(InvalidValue):
        parse_comment(data)


# 1.2 The thread


def test_an_empty_thread() -> None:
    assert (EMPTY_THREAD.count, EMPTY_THREAD.open_questions) == (0, ())
    assert EMPTY_THREAD.next_id == "c1"


def test_open_questions_in_the_order_asked_whatever_order_they_are_answered() -> None:
    thread = thread_of(
        comment(1, "question"),
        comment(2),
        comment(3, "question"),
        comment(4, "question"),
    )
    assert thread.open_questions == ("c1", "c3", "c4")
    thread = thread.added(comment(5, "answer", "c3"))
    assert thread.open_questions == ("c1", "c4")
    thread = thread.added(comment(6, "answer", "c1"))
    assert thread.open_questions == ("c4",)
    assert (thread.count, thread.next_id) == (6, "c7")


def test_next_id_after_a_gap() -> None:
    assert thread_of(comment(1), comment(5)).next_id == "c6"


def test_ids_must_go_up() -> None:
    with pytest.raises(InvalidValue, match="after"):
        thread_of(comment(2), comment(1))
    with pytest.raises(InvalidValue, match="after"):
        thread_of(comment(2), comment(2))


def test_a_second_answer_is_refused() -> None:
    thread = thread_of(comment(1, "question"), comment(2, "answer", "c1"))
    with pytest.raises(QuestionAnswered):
        thread.added(comment(3, "answer", "c1"))
    assert thread.count == 2


@pytest.mark.parametrize("target", ["c1", "c9"])
def test_an_answer_to_a_plain_comment_or_to_nothing_is_refused(target: str) -> None:
    thread = thread_of(comment(1))
    with pytest.raises(UnknownQuestion):
        thread.added(comment(2, "answer", target))
    with pytest.raises(UnknownQuestion):
        thread.check_answers(target)


def test_an_answer_to_a_later_comment_is_refused() -> None:
    with pytest.raises(UnknownQuestion):
        thread_of(comment(1, "answer", "c2"))


def test_the_501st_comment_is_refused_as_full() -> None:
    thread = thread_of(*(comment(n) for n in range(1, MAX_COMMENTS + 1)))
    assert thread.count == 500
    with pytest.raises(CommentsFull, match="full"):
        thread.added(comment(501))


def test_text_bytes_up_to_the_limit_exactly() -> None:
    assert MAX_COMMENT_TEXT_BYTES == 10_485_760
    big = [comment(n, text="a" * 1_000_000) for n in range(1, 11)]
    thread = thread_of(*big)
    assert thread.text_bytes == 10_000_000
    assert thread.added(comment(11, text="a" * 485_760)).count == 11
    with pytest.raises(CommentsFull, match="full"):
        thread.added(comment(11, text="a" * 485_761))


def test_text_bytes_are_counted_in_utf8_not_characters() -> None:
    # "é" is two bytes: 5,242,880 of them fill the 10 MiB exactly.
    half = MAX_COMMENT_TEXT_BYTES // 2
    thread = thread_of(comment(1, text="é" * (half - 1)))
    assert thread.text_bytes == MAX_COMMENT_TEXT_BYTES - 2
    assert thread.added(comment(2, text="é")).text_bytes == MAX_COMMENT_TEXT_BYTES
    with pytest.raises(CommentsFull, match="full"):
        thread.added(comment(2, text="éa"))
