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
CARD_ETA = "card.eta"
COMMENTED = "card.commented"
COMMENT = ("id", "kind", "author", "created", "text")
COMMENT_EVENT = ("at", "board", "card", "comment", "comment_kind", "actor")
RUN_CHANGED = "run.changed"
# A run, as its text lines print it: these are strings, the other printed keys
# strings, numbers or null.
RUN = ("id", "card", "state")
RUN_PRINTED = (
    "board", "lane", "lane_revision", "skill", "runner", "claimed_by", "reporter",
    "claimed", "started", "ended", "end_reason", "ended_by", "cost_usd", "question",
)  # fmt: skip
RUN_EVENT = ("at", "board", "card", "run", "state", "lane", "actor")
BOARD_DELETED = "board.deleted"
BOARD_DELETED_EVENT = ("at", "board", "actor")
BOARD_RENAMED = "board.renamed"
BOARD_RENAMED_EVENT = ("at", "board", "name", "actor")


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


def _plain(value: Any) -> bool:
    """A value a text line can print: a string, a number or null."""
    return value is None or (
        isinstance(value, str | int | float) and not isinstance(value, bool)
    )


def _is_run(item: Any) -> bool:
    return (
        _record(item, RUN)
        and all(_plain(item.get(key)) for key in RUN_PRINTED)
        and (item.get("note") is None or isinstance(item.get("note"), str))
    )


def check_run(body: JsonObject) -> JsonObject:
    if not _is_run(body):
        raise UnexpectedAnswer("the answer is not a run")
    return body


def check_runs(body: JsonObject) -> JsonObject:
    runs = body.get("runs")
    if not isinstance(runs, list) or not all(_is_run(run) for run in runs):
        raise UnexpectedAnswer("the answer has no list of runs")
    return body


def check_deleted(body: JsonObject) -> JsonObject:
    """The answer to a board delete: the board, card count, and deleted_at."""
    cards = body.get("cards")
    if not (
        _record(body.get("board"), BOARD)
        and isinstance(cards, int)
        and not isinstance(cards, bool)
        and cards >= 0
        and isinstance(body.get("deleted_at"), str)
    ):
        raise UnexpectedAnswer("the answer is not a board delete")
    return body


def check_whoami(body: JsonObject) -> JsonObject:
    actor = body.get("actor")
    if not isinstance(body.get("identity"), bool) or not (
        actor is None or isinstance(actor, str)
    ):
        raise UnexpectedAnswer("the answer does not say who the token acts as")
    if body["identity"] and actor is None:
        raise UnexpectedAnswer("the answer says identity is on but names no actor")
    return body


def check_event(event_type: str, body: JsonObject) -> JsonObject:
    """Check the data of a stream message of type `event_type` (`card.moved`,
    `card.updated`, `card.eta`, `card.commented`, `run.changed`,
    `board.deleted` or `board.renamed`): the keys that kind has (for a comment,
    those its text line prints), and that the
    data says the same kind as the message, so a message cannot claim one kind
    and carry another."""
    # A move without `kind` is accepted, as before the key was relied on; an
    # edit has no such past, so a missing `kind` fails there.
    if body.get("kind", MOVED) != event_type:
        raise UnexpectedAnswer("a stream message is not the event it says it is")
    if event_type == BOARD_DELETED:
        if not _record(body, BOARD_DELETED_EVENT):
            raise UnexpectedAnswer("a stream message is not a board delete event")
        return body
    if event_type == BOARD_RENAMED:
        if not _record(body, BOARD_RENAMED_EVENT):
            raise UnexpectedAnswer("a stream message is not a board rename event")
        return body
    if event_type == RUN_CHANGED:
        if not _record(body, RUN_EVENT):
            raise UnexpectedAnswer("a stream message is not a run event")
        return body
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
    elif event_type == CARD_ETA:
        eta_keys = ("eta", "eta_status", "eta_note", "eta_updated")
        valid = _record(body, EVENT, eta_keys) and all(
            body[key] is None or isinstance(body[key], str) for key in eta_keys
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


# The overview (add-overview)


def check_overview(body: JsonObject) -> JsonObject:
    """An overview: `at` and `last_event`, and `groups` a list of objects each
    with a string `group`, an integer `count` and a list `entries` of objects
    each with a `card` object. The keys a text line prints are checked when it
    is printed."""
    groups = body.get("groups")
    valid = (
        "at" in body
        and "last_event" in body
        and isinstance(groups, list)
        and all(_is_group(item) for item in groups)
    )
    if not valid:
        raise UnexpectedAnswer("the answer is not an overview")
    return body


def _is_group(item: Any) -> bool:
    if not isinstance(item, dict):
        return False
    count = item.get("count")
    entries = item.get("entries")
    return (
        isinstance(item.get("group"), str)
        and isinstance(count, int)
        and not isinstance(count, bool)
        and isinstance(entries, list)
        and all(
            isinstance(entry, dict) and isinstance(entry.get("card"), dict)
            for entry in entries
        )
    )
