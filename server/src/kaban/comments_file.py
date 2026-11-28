"""The comments file of a card: JSON Lines, one comment object per line.

`boards/<board>/cards/<id>.comments.jsonl`, UTF-8, each line the comment exactly
as the API returns it, with its keys in the order `id, kind, answers, author,
created, text`, ending with a line feed. Characters outside ASCII are written as
they are. JSON escapes every control character but U+007F to U+009F, and line
splitters may treat U+2028 and U+2029 as line ends, so those are escaped too:
the only raw control character in the file is the line feed after each line.
"""

import json
from typing import Any

from kaban.comments import (
    EMPTY_THREAD,
    Comment,
    CommentsFull,
    CommentThread,
    QuestionAnswered,
    comment_json,
    parse_comment,
)
from kaban.models import InvalidValue

COMMENTS_SUFFIX = ".comments.jsonl"
# A file larger than this is refused at start without being read whole: 500 comments of
# 10 MiB of text in all, as JSON, fit well within it.
MAX_COMMENTS_FILE_BYTES = 33_554_432

# Raw characters a written line must not hold, though JSON allows them in strings.
_ESCAPED = {code: f"\\u{code:04x}" for code in (*range(0x7F, 0xA0), 0x2028, 0x2029)}


class CommentsFileError(ValueError):
    """A comments file is not valid. The message names the line."""


def comment_line(comment: Comment) -> bytes:
    """One comment as its line of the file, line feed included."""
    text = json.dumps(comment_json(comment), ensure_ascii=False)
    return (text.translate(_ESCAPED) + "\n").encode("utf-8")


def thread_to_bytes(thread: CommentThread) -> bytes:
    return b"".join(comment_line(comment) for comment in thread.comments)


class _RepeatedKey(ValueError):
    pass


def _object_without_repeats(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    if len({key for key, _ in pairs}) != len(pairs):
        raise _RepeatedKey
    return dict(pairs)


def thread_from_bytes(data: bytes) -> CommentThread:
    """Every comment of a file, judged by the rules a request is judged by.

    An empty file holds no comments. Anything else must be UTF-8 lines, each a
    comment, each ending with a line feed, that together form a valid thread.
    """
    if not data:
        return EMPTY_THREAD
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as error:
        raise CommentsFileError(f"not valid UTF-8 ({error.reason})") from None
    if not text.endswith("\n"):
        raise CommentsFileError("the last line does not end with a line feed")
    thread = EMPTY_THREAD
    # Split on line feeds only: U+2028 or a lone CR inside a line is not a line end.
    for number, line in enumerate(text[:-1].split("\n"), start=1):
        try:
            thread = thread.added(_parse_line(line))
        except (InvalidValue, QuestionAnswered, CommentsFull) as error:
            raise CommentsFileError(f"line {number}: {error}") from None
    return thread


def _parse_line(line: str) -> Comment:
    try:
        data = json.loads(line, object_pairs_hook=_object_without_repeats)
    except _RepeatedKey:
        raise InvalidValue("a key appears twice") from None
    except ValueError, RecursionError:
        raise InvalidValue("not a JSON object") from None
    return parse_comment(data)
