"""Comments on a card: the comment itself, its rules, and a card's thread of them.

A comment is only ever added. A question is a comment of kind `question`; an
answer is a comment of kind `answer` that names one question of the same card.
"""

import re
from dataclasses import dataclass
from typing import Any

from kaban.models import InvalidValue, StoreError, check_actor, check_timestamp
from kaban.text import check_body

COMMENT_ID_PATTERN = re.compile(r"^c[1-9][0-9]*$")
COMMENT_KINDS = ("comment", "question", "answer")
# The keys of a comment, in the order the API and the comments file write them.
COMMENT_KEYS = ("id", "kind", "answers", "author", "created", "text")
MAX_COMMENTS = 500
MAX_COMMENT_TEXT_BYTES = 10_485_760  # the sum of a card's comment texts, in UTF-8


class CommentsFileChanged(StoreError):
    """A card's comments file on disk is not what the store last read or wrote.

    Also when it was deleted, is no longer a regular file, or appeared for a card
    the store holds no comments for. The store refuses to write over it.
    """


class UnknownQuestion(InvalidValue):
    """An answer names no question of the card. A 400: the request is wrong."""


class QuestionAnswered(ValueError):
    """An answer to a question that already has one. A 409."""


class CommentsFull(ValueError):
    """A comment that would take the card past one of its comment limits. A 409."""


def comment_number(comment_id: str) -> int:
    """The number in a comment id such as `c12`."""
    if COMMENT_ID_PATTERN.fullmatch(comment_id) is None:
        raise ValueError(f"not a comment id: {comment_id!r}")
    return int(comment_id[1:])


def format_comment_id(number: int) -> str:
    return f"c{number}"


def check_comment_text(value: object) -> str:
    """A comment's text: the card body's character rules, and not blank."""
    if not isinstance(value, str):
        raise InvalidValue("text must be a string")
    try:
        check_body(value)
    except ValueError as error:
        raise InvalidValue(f"text {error}") from None
    if not value.strip():
        raise InvalidValue("text must not be blank")
    return value


@dataclass(frozen=True, kw_only=True)
class Comment:
    id: str
    kind: str
    answers: str | None
    author: str
    created: str
    text: str

    def __post_init__(self) -> None:
        if (
            not isinstance(self.id, str)
            or COMMENT_ID_PATTERN.fullmatch(self.id) is None
        ):
            raise InvalidValue("id must look like c1")
        if not isinstance(self.kind, str) or self.kind not in COMMENT_KINDS:
            raise InvalidValue("kind must be comment, question or answer")
        if self.kind == "answer":
            if (
                not isinstance(self.answers, str)
                or COMMENT_ID_PATTERN.fullmatch(self.answers) is None
            ):
                raise InvalidValue("answers must name a question, such as c1")
        elif self.answers is not None:
            raise InvalidValue("answers must be null unless kind is answer")
        check_actor(self.author)
        check_timestamp("created", self.created)
        check_comment_text(self.text)

    @property
    def text_bytes(self) -> int:
        return len(self.text.encode("utf-8"))


def parse_comment(data: object) -> Comment:
    """A comment from its JSON object, judged by every rule of a comment."""
    if not isinstance(data, dict):
        raise InvalidValue("a comment must be a JSON object")
    keys = set(data)
    if keys != set(COMMENT_KEYS):
        missing = sorted(set(COMMENT_KEYS) - keys)
        extra = sorted(keys - set(COMMENT_KEYS))
        parts = [f"missing {', '.join(missing)}"] if missing else []
        parts += [f"unknown {', '.join(extra)}"] if extra else []
        raise InvalidValue(
            f"a comment has exactly the keys id, kind, answers, "
            f"author, created and text ({'; '.join(parts)})"
        )
    return Comment(**{key: data[key] for key in COMMENT_KEYS})


def comment_json(comment: Comment) -> dict[str, Any]:
    """A comment as the API returns it, keys in the file's order."""
    return {key: getattr(comment, key) for key in COMMENT_KEYS}


@dataclass(frozen=True)
class CommentThread:
    """A card's comments, oldest first, with what is derived from them.

    Immutable: `added` returns a new thread, so a refused or failed write leaves
    the thread the store holds as it was.
    """

    comments: tuple[Comment, ...] = ()
    # The ids of the questions without an answer, in the order they were asked.
    open_questions: tuple[str, ...] = ()
    # Every question's id, answered or not.
    questions: frozenset[str] = frozenset()
    text_bytes: int = 0

    @property
    def count(self) -> int:
        return len(self.comments)

    @property
    def next_id(self) -> str:
        """One above the highest id: ids in a thread only go up."""
        if not self.comments:
            return format_comment_id(1)
        return format_comment_id(comment_number(self.comments[-1].id) + 1)

    def check_answers(self, answers: str | None) -> None:
        """400 for an answer that names no question of this card."""
        if answers is not None and answers not in self.questions:
            raise UnknownQuestion(f"answers: no such question on this card: {answers}")

    def check_room(self, text_bytes: int) -> None:
        """409 for a comment that would pass either of the card's limits."""
        if self.count >= MAX_COMMENTS:
            raise CommentsFull(
                f"the card's comments are full: it holds {MAX_COMMENTS} comments"
            )
        if self.text_bytes + text_bytes > MAX_COMMENT_TEXT_BYTES:
            raise CommentsFull(
                "the card's comments are full: their texts would pass "
                f"{MAX_COMMENT_TEXT_BYTES} bytes"
            )

    def added(self, comment: Comment) -> CommentThread:
        """The thread with one more comment, or a refusal naming the rule."""
        if self.comments and comment_number(comment.id) <= comment_number(
            self.comments[-1].id
        ):
            raise InvalidValue(
                f"id {comment.id} does not come after {self.comments[-1].id}"
            )
        self.check_answers(comment.answers)
        if comment.answers is not None and comment.answers not in self.open_questions:
            raise QuestionAnswered(f"question {comment.answers} already has an answer")
        self.check_room(comment.text_bytes)
        open_questions = self.open_questions
        questions = self.questions
        if comment.kind == "question":
            open_questions = (*open_questions, comment.id)
            questions = questions | {comment.id}
        elif comment.answers is not None:
            open_questions = tuple(q for q in open_questions if q != comment.answers)
        return CommentThread(
            comments=(*self.comments, comment),
            open_questions=open_questions,
            questions=questions,
            text_bytes=self.text_bytes + comment.text_bytes,
        )


EMPTY_THREAD = CommentThread()


def thread_json(thread: CommentThread) -> dict[str, Any]:
    """The two keys every card object carries about its comments."""
    return {
        "comment_count": thread.count,
        "open_questions": list(thread.open_questions),
    }
