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


def check_card(body: JsonObject) -> JsonObject:
    if not _record(body, CARD, ("revision",)):
        raise UnexpectedAnswer("the answer is not a card")
    return body


def check_event(body: JsonObject) -> JsonObject:
    if not _record(body, EVENT, ("from",)):
        raise UnexpectedAnswer("a stream message is not a card event")
    return body
