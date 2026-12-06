"""Tool results, tool errors and their hints, and the one serialisation that
every protocol message and every result text goes through (design decisions
10 and 11)."""

import json
import re
from typing import Any

from kaban_client.errors import ApiRefused, ClientError, Unreachable
from kaban_client.shapes import JsonObject
from kaban_client.text import ESCAPED

# JSON already writes U+0000 to U+001F as escapes; the rest of the set, and
# lone surrogates (which are not UTF-8), are written here.
_TABLE = {
    code: f"\\u{code:04x}"
    for code in [*sorted(ESCAPED), *range(0xD800, 0xE000)]
    if code >= 0x20
}


def dump(value: Any) -> str:
    """`value` as compact JSON text on one line, with every character of the
    escaped set written as a `\\uXXXX` escape. Such characters can only occur
    inside JSON strings, so the text still parses to exactly `value`."""
    text = json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    return text.translate(_TABLE)


def plain(text: str) -> str:
    """`text` for a line on standard error: every character of the escaped set,
    and each lone surrogate, written as a `\\uXXXX` escape."""
    return "".join(
        f"\\u{ord(char):04x}"
        if ord(char) in ESCAPED or 0xD800 <= ord(char) <= 0xDFFF
        else char
        for char in text
    )


def _whole(text: str) -> str:
    return "".join("\ufffd" if 0xD800 <= ord(char) <= 0xDFFF else char for char in text)


def clean(value: Any) -> Any:
    """`value` with each lone surrogate in a string or key (which a JSON escape
    from the server can give, and strict JSON parsers refuse) replaced by
    U+FFFD, so that a result holds only Unicode text."""
    if isinstance(value, str):
        return _whole(value)
    if isinstance(value, list):
        return [clean(item) for item in value]
    if isinstance(value, dict):
        return {_whole(key): clean(item) for key, item in value.items()}
    return value


def success(value: JsonObject) -> JsonObject:
    value = clean(value)
    return {
        "content": [{"type": "text", "text": dump(value)}],
        "structuredContent": value,
        "isError": False,
    }


def tool_error(error: str, status: int | None, hint: str, **extra: Any) -> JsonObject:
    value: JsonObject = clean({"error": error, "status": status, "hint": hint, **extra})
    return {
        "content": [{"type": "text", "text": dump(value)}],
        "structuredContent": value,
        "isError": True,
    }


class ArgumentError(Exception):
    """The program refused a call's arguments itself, before any request."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class NoActor(Exception):
    """`allowed_moves` with a token and identity off: nobody to judge."""


RUN_TOOLS = frozenset({"start_run", "report_run"})

HINT_TOKEN = (
    "The token this program was started with was refused, or none was set. "
    "The person who runs it must fix KABAN_TOKEN, KABAN_TOKEN_FILE, or "
    "KABAN_TOKEN_REF."
)
HINT_FILE_CHANGED = (
    "A file of this card was changed by hand on the server, which will not "
    "write it again before a restart. Tell the person who runs it."
)
HINT_MOVES = "Call allowed_moves to see the moves you may make from the card's lane."
HINT_RUN_FORBIDDEN = (
    "Only the run's claimer or its reporter may report this run; see show_run."
)
HINT_STATE = (
    "The server refused this in the current state; read the card or run again "
    "before retrying."
)
HINT_VALUE = "The server refused a value; its message says which."
HINT_OTHER = "The server refused the request; its message says why."
HINT_UNREACHABLE = (
    "The Kaban server did not answer. Try again later, or tell the person who runs it."
)
HINT_UNEXPECTED = (
    "Something answered that is not the Kaban API; the address the program was "
    "started with may be wrong."
)
HINT_RATE = "Too many calls at once; wait a second and call again."
RATE_ERROR = "rate limit: at most 10 tool calls per second"


def argument_hint(tool: str, schema: JsonObject) -> str:
    """Names the tool's arguments, required ones marked."""
    required = set(schema.get("required", []))
    names = [
        f"{name} (required)" if name in required else name
        for name in schema.get("properties", {})
    ]
    takes = ", ".join(names) if names else "no arguments"
    return f"Check the arguments against the input schema of {tool}; it takes: {takes}."


def not_found_hint(all_boards: bool) -> str:
    hint = (
        "Check the id: list_cards lists the board's cards, list_runs a card's "
        "runs, list_comments its comments."
    )
    if all_boards:
        hint += " list_boards lists the boards."
    return hint


_SLUG = re.compile(r"[a-z][a-z0-9]*(-[a-z0-9]+)*")


def _revision(card: JsonObject) -> str | None:
    """The card's revision as JSON, only when it is a positive integer."""
    value = card.get("revision")
    if isinstance(value, int) and not isinstance(value, bool) and value >= 1:
        return json.dumps(value)
    return None


def _lane(card: JsonObject) -> str | None:
    """The card's lane as a JSON string, only when it has a lane slug's form."""
    value = card.get("lane")
    if isinstance(value, str) and 2 <= len(value) <= 30 and _SLUG.fullmatch(value):
        return json.dumps(value)
    return None


def _now(card: JsonObject, lane: bool = True) -> str:
    """Where the card is now, from checked values only: no other text from the
    server ever enters a hint. Empty when neither value passes."""
    parts = []
    revision = _revision(card)
    if revision is not None:
        parts.append(f"at revision {revision}")
    slug = _lane(card) if lane else None
    if slug is not None:
        parts.append(f"in lane {slug}")
    return f" (now {', '.join(parts)})" if parts else ""


def refusal(tool: str, error: ApiRefused, all_boards: bool) -> JsonObject:
    """A tool error for the server's 4xx, with the hint the table of decision
    10 gives for it, in that table's order."""
    status = error.status
    card = error.card if status == 409 else None
    extra: JsonObject = {} if card is None else {"card": card}
    if status == 401:
        hint = HINT_TOKEN
    elif status == 409 and error.reason == "file-changed":
        hint = HINT_FILE_CHANGED
    elif card is not None and tool == "move_card":
        hint = (
            f"The card has moved on{_now(card)}. Read it with show_card and call "
            "allowed_moves before moving it again."
        )
    elif card is not None:
        revision = _revision(card)
        retry = (
            "the revision show_card gives"
            if revision is None
            else (f"revision {revision}")
        )
        hint = (
            f"The card has changed{_now(card, lane=False)}. Read it with "
            f"show_card, decide again, and retry with {retry}."
        )
    elif status in (403, 409) and tool == "move_card":
        hint = HINT_MOVES
    elif status == 403 and tool in RUN_TOOLS:
        hint = HINT_RUN_FORBIDDEN
    elif status == 404:
        hint = not_found_hint(all_boards)
    elif status == 409:
        hint = HINT_STATE
    elif status == 400:
        hint = HINT_VALUE
    else:
        hint = HINT_OTHER
    return tool_error(error.message, status, hint, **extra)


# For a write whose request may have reached the server: what to read before
# trying again, since the change may have been made.
WRITE_CHECKS = {
    "create_card": "list_cards, then show_card, to see whether the card was created",
    "edit_card": "show_card, to see whether the card holds the change",
    "move_card": "show_card, to see the card's lane",
    "add_comment": "list_comments, to see whether the comment was added",
    "ask_question": "list_comments, to see whether the question was added",
    "answer_question": "list_comments, to see whether the answer was added",
    "start_run": "show_run, to see the run's state",
    "report_run": "show_run, to see whether the report was made",
}


def unanswered_write_hint(tool: str) -> str:
    return (
        "The Kaban server did not answer in time, but it may have received "
        f"the request, so the change may have been made. Call {WRITE_CHECKS[tool]}"
        ", and decide from what it shows."
    )


def client_failure(tool: str, error: ClientError, all_boards: bool) -> JsonObject:
    """A tool error for any failure of the client core."""
    if isinstance(error, ApiRefused):
        return refusal(tool, error, all_boards)
    if isinstance(error, Unreachable):
        if error.sent and tool in WRITE_CHECKS:
            return tool_error(error.message, None, unanswered_write_hint(tool))
        return tool_error(error.message, None, HINT_UNREACHABLE)
    return tool_error(error.message, error.status, HINT_UNEXPECTED)
