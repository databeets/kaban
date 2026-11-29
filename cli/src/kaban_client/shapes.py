"""Checks that an answer looks like the Kaban API's, and nothing more.

The client passes the server's JSON on untouched, so it only checks the few
keys it relies on. Anything else is `UnexpectedAnswer`, which also catches a
`--url` that points at some other web server.
"""

import json
import math
from typing import Any

from kaban_client.errors import UnexpectedAnswer

type JsonObject = dict[str, Any]


def _finite(text: str) -> float:
    value = float(text)
    if not math.isfinite(value):
        raise ValueError("a number too large to be JSON")
    return value


def _no_constant(name: str) -> Any:
    raise ValueError(f"{name} is not JSON")


def parse_json(raw: bytes | str) -> Any:
    """`json.loads`, refusing `NaN` and the infinities (and numbers so large
    that they become one), which would be printed back as invalid JSON.
    Raises `ValueError`, which includes bad UTF-8."""
    return json.loads(raw, parse_constant=_no_constant, parse_float=_finite)


def _record(item: Any, strings: tuple[str, ...], present: tuple[str, ...] = ()) -> bool:
    """Whether `item` is an object with those string fields and those keys."""
    return (
        isinstance(item, dict)
        and all(isinstance(item.get(key), str) for key in strings)
        and all(key in item for key in present)
    )


# What the command line prints from each kind of record, so that a record
# lacking it is rejected here, with the HTTP status, and not while printing.
BOARD = ("key", "name")
CARD = ("id", "lane", "title")
EVENT = ("at", "board", "card", "lane", "actor")
MOVED = "card.moved"
UPDATED = "card.updated"
COMMENTED = "card.commented"
COMMENT = ("id", "kind", "author", "created", "text")
COMMENT_EVENT = ("at", "board", "card", "comment", "comment_kind", "actor")


def check_boards(body: JsonObject) -> JsonObject:
    boards = body.get("boards")
    if not isinstance(boards, list) or not all(_record(b, BOARD) for b in boards):
        raise UnexpectedAnswer("the answer has no list of boards")
    return body


def check_cards(body: JsonObject) -> JsonObject:
    cards = body.get("cards")
    if not isinstance(cards, list) or not all(_record(c, CARD) for c in cards):
        raise UnexpectedAnswer("the answer has no list of cards")
    return body


def check_board(body: JsonObject) -> JsonObject:
    if not _record(body, BOARD):
        raise UnexpectedAnswer("the answer is not a board")
    return body


def check_workflow(body: JsonObject) -> JsonObject:
    """A board's workflow as the API answers it. The client does not know its
    keys, so only the lanes' slugs, which the one-line text output prints, are
    looked at."""
    lanes = body.get("lanes")
    if not isinstance(lanes, list) or not all(
        _record(lane, ("slug",)) for lane in lanes
    ):
        raise UnexpectedAnswer("the answer is not a workflow")
    return body


def check_card(body: JsonObject) -> JsonObject:
    if not _record(body, CARD, ("revision",)):
        raise UnexpectedAnswer("the answer is not a card")
    revision = body["revision"]
    # `True` is an `int` in Python, and is not a revision.
    if not isinstance(revision, int) or isinstance(revision, bool) or revision < 1:
        raise UnexpectedAnswer("the card's revision is not a positive integer")
    return body


def check_card_with_body(body: JsonObject) -> JsonObject:
    """A card read on its own, which the API always answers with its `body`."""
    check_card(body)
    if not isinstance(body.get("body"), str):
        raise UnexpectedAnswer("the card has no body")
    return body


def check_event(event_type: str, body: JsonObject) -> JsonObject:
    """Check the data of a stream message of type `event_type` (`card.moved`,
    `card.updated` or `card.commented`): the keys that kind has (for a
    comment, those its text line prints), and that the data says the same
    kind as the message, so a message cannot claim one kind and carry another."""
    # A move without `kind` is accepted, as before the key was relied on; an
    # edit has no such past, so a missing `kind` fails there.
    if body.get("kind", MOVED) != event_type:
        raise UnexpectedAnswer("a stream message is not the event it says it is")
    if event_type == COMMENTED:
        valid = _record(body, COMMENT_EVENT) and (
            body["comment_kind"] != "answer" or isinstance(body.get("answers"), str)
        )
    elif event_type == UPDATED:
        fields = body.get("fields")
        valid = (
            _record(body, EVENT)
            and isinstance(fields, list)
            and all(isinstance(name, str) for name in fields)
        )
    else:
        valid = _record(body, EVENT, ("from",))
    if not valid:
        raise UnexpectedAnswer("a stream message is not a card event")
    return body


# Comments (add-card-comments)


def check_comment(body: JsonObject) -> JsonObject:
    """A comment: the keys the text output prints, and `answers` for an answer."""
    if not _record(body, COMMENT, ("answers",)):
        raise UnexpectedAnswer("the answer is not a comment")
    if body["kind"] == "answer" and not isinstance(body["answers"], str):
        raise UnexpectedAnswer("the answer is not a comment")
    return body


def check_comments(body: JsonObject) -> JsonObject:
    comments = body.get("comments")
    if not isinstance(comments, list):
        raise UnexpectedAnswer("the answer has no list of comments")
    for comment in comments:
        if not isinstance(comment, dict):
            raise UnexpectedAnswer("the answer has no list of comments")
        check_comment(comment)
    return body
