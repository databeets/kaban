"""Everything the command line prints.

Text output is tab-separated, one record per line, for people and for `cut`.
It is not a contract and may change; `--json` is. Failures go to standard
error and nothing is written to standard output when a command fails.
"""

import json
import sys
from collections.abc import Callable
from typing import Any

from kaban_client.errors import UnexpectedAnswer
from kaban_client.shapes import JsonObject

# What could rewrite a terminal or the order of text: control characters, and
# the direction embeddings, overrides and isolates.
_DANGEROUS = set(range(0x20)) | set(range(0x7F, 0xA0))
_DANGEROUS |= set(range(0x202A, 0x202F)) | set(range(0x2066, 0x206A))
# Direction marks (LRM, RLM, ALM) reorder a line; the line and paragraph
# separators can pass for a line break and fake a `name: value` line.
_DANGEROUS |= {0x200E, 0x200F, 0x061C, 0x2028, 0x2029}


def safe(text: str, keep: str = "") -> str:
    """`text` with each dangerous character written as a backslash, `u` and
    four hexadecimal digits (`\\u001b`), except those in `keep`. A lone
    surrogate (not UTF-8) is written out too, so printing never fails. Used
    for text output and error lines only: `--json` passes the API's JSON on."""
    parts: list[str] = []
    for char in text:
        code = ord(char)
        if char not in keep and (code in _DANGEROUS or 0xD800 <= code <= 0xDFFF):
            parts.append(f"\\u{code:04x}")
        else:
            parts.append(char)
    return "".join(parts)


def _field(item: Any, key: str) -> str:
    """One field of a record in an answer, as text that is safe to print."""
    if not isinstance(item, dict) or key not in item:
        raise UnexpectedAnswer(f"an answer lacks the field {key!r}")
    return safe(str(item[key]))


def board_line(board: JsonObject) -> str:
    return f"{_field(board, 'key')}\t{_field(board, 'name')}"


def card_line(card: JsonObject) -> str:
    return f"{_field(card, 'id')}\t{_field(card, 'lane')}\t{_field(card, 'title')}"


# The fields `card show` prints, in the API's order.
SHOWN_FIELDS = (
    "id",
    "board",
    "title",
    "lane",
    "type",
    "goal",
    "impact",
    "urgency",
    "source",
    "repo",
    "change",
    "depends_on",
    "ai_budget_usd",
    "external_ref",
    "revision",
    "lane_revision",
    "created",
    "updated",
)


def _shown_value(card: JsonObject, key: str) -> str:
    """A field's value for `card show`: `-` when it is not set (null, empty or
    missing), a list joined by `, `, a number as Python writes it (`2.5`)."""
    value = card.get(key)
    if isinstance(value, list):
        value = ", ".join(str(item) for item in value)
    if value is None or value == "":
        return "-"
    return safe(str(value))


def card_details(card: JsonObject) -> str:
    """Every field on its own `name: value` line, then, for a card with text,
    an empty line and the whole body. Ends with a line feed; the caller writes
    it as it is."""
    lines = [f"{key}: {_shown_value(card, key)}" for key in SHOWN_FIELDS]
    text = "\n".join(lines) + "\n"
    body = card.get("body")
    if isinstance(body, str) and body != "":
        # Line feeds and tabs are what make a body readable, and neither can
        # rewrite the terminal; a carriage return can, so it is still escaped.
        shown = safe(body, keep="\n\t")
        text += "\n" + shown + ("" if shown.endswith("\n") else "\n")
    return text


def moved_line(card: JsonObject) -> str:
    return (
        f"{_field(card, 'id')}\t{_field(card, 'lane')}\t"
        f"revision {_field(card, 'revision')}"
    )


def edited_line(card: JsonObject, based_on: int) -> str:
    """Like a move's line, plus `unchanged` when the edit left the revision
    where it was: the server judges that, the client only compares."""
    line = moved_line(card)
    return line + "\tunchanged" if card.get("revision") == based_on else line


def waited_line(card: JsonObject) -> str:
    return f"{_field(card, 'id')}\t{_field(card, 'lane')}"


def event_line(event: JsonObject) -> str:
    """A `card.moved` event: when, board, card, from, to, who. A creation has
    no `from`, shown as `-`. A `card.updated` event has the same first three
    columns, then `updated` where a move has its old lane (no lane is called
    that, so the column cannot be mistaken), the lane, who, and the names of
    the changed fields joined by `,`. `cut -f5` is the lane for both. A
    `run.changed` event has the same first three columns, then `run`, the
    run's id, its state, the run's lane and who."""
    head = [_field(event, "at"), _field(event, "board"), _field(event, "card")]
    if event.get("kind") == "run.changed":
        columns = ["run", *(_field(event, key) for key in RUN_EVENT_COLUMNS)]
    elif event.get("kind") == "card.updated":
        names = ",".join(safe(name) for name in event["fields"])
        columns = ["updated", _field(event, "lane"), _field(event, "actor"), names]
    else:
        previous = event.get("from")
        columns = [
            "-" if previous is None else safe(str(previous)),
            _field(event, "lane"),
            _field(event, "actor"),
        ]
    return "\t".join(head + columns)


# Runs

RUN_EVENT_COLUMNS = ("run", "state", "lane", "actor")
# The keys `run show` prints, one per line, in the API's order; the note follows.
RUN_SHOWN = (
    "id",
    "board",
    "card",
    "lane",
    "lane_revision",
    "state",
    "skill",
    "runner",
    "claimed_by",
    "reporter",
    "claimed",
    "started",
    "ended",
    "end_reason",
    "ended_by",
    "cost_usd",
    "question",
)


def _run_value(run: JsonObject, key: str) -> str:
    """A run's value for text output: `-` when it is null or missing."""
    value = run.get(key)
    return "-" if value is None else safe(str(value))


def run_line(run: JsonObject) -> str:
    """The result of a claim, a start or a report: card, run, state."""
    return "\t".join(_field(run, key) for key in ("card", "id", "state"))


def run_list_line(run: JsonObject) -> str:
    """One run of `run list`: id, state, lane, runner, claimed_by, claimed."""
    keys = ("id", "state", "lane", "runner", "claimed_by", "claimed")
    return "\t".join(_run_value(run, key) for key in keys)


def open_run_line(run: JsonObject) -> str:
    """One run of `run open`: card, id, state, lane, runner, claimed_by."""
    keys = ("card", "id", "state", "lane", "runner", "claimed_by")
    return "\t".join(_run_value(run, key) for key in keys)


def run_details(run: JsonObject) -> str:
    """Every key but the note on its own `key: value` line, then, when there is
    a note, an empty line and the whole note. Line feeds and tabs in the note
    are kept; every other dangerous character is escaped. Ends with a line
    feed."""
    text = "".join(f"{key}: {_run_value(run, key)}\n" for key in RUN_SHOWN)
    note = run.get("note")
    if isinstance(note, str):
        shown = safe(note, keep="\n\t")
        text += "\n" + shown + ("" if shown.endswith("\n") else "\n")
    return text


def whoami_line(answer: JsonObject) -> str:
    if answer.get("identity") is not True:
        return "identity off"
    return f"identity on\t{_field(answer, 'actor')}"


def sorted_boards(body: JsonObject) -> list[JsonObject]:
    """The boards ordered by key, as the text listing shows them."""
    return sorted(body["boards"], key=lambda board: _field(board, "key"))


def json_text(value: Any) -> str:
    """Compact JSON on one line. Non-ASCII text is written as it is, unless it
    holds a lone surrogate (which JSON allows and UTF-8 does not)."""
    text = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        text = json.dumps(value, ensure_ascii=True, separators=(",", ":"))
    return text


def print_line(line: str) -> None:
    """Write one line to standard output and flush it at once: the reader of
    `watch` is often a pipe into a script."""
    sys.stdout.write(line + "\n")
    sys.stdout.flush()


def print_text(text: str) -> None:
    """Write text that already ends with its line feed, and flush."""
    sys.stdout.write(text)
    sys.stdout.flush()


def print_json(value: Any) -> None:
    print_line(json_text(value))


def print_result(
    body: JsonObject, as_json: bool, text: Callable[[JsonObject], str]
) -> None:
    """A single record: the API's JSON as received, or one text line."""
    if as_json:
        print_json(body)
    else:
        print_line(text(body))


def print_error(
    message: str,
    status: int | None,
    as_json: bool,
    multiline: bool = False,
    card: JsonObject | None = None,
    hint: str | None = None,
    run: JsonObject | None = None,
    lane_revision: bool = False,
) -> None:
    """One line on standard error: `kaban: <message>`, or with `--json` an
    object holding the message and the HTTP status (`null` when there was no
    HTTP answer). A conflict also passes the card as it is now: as a third key
    in JSON, and as its revision at the end of the text line. A `hint` (for a
    refused access token) ends the text line and is left out of JSON. A claim
    refused because the visit already has a run passes that run: as the key
    `run` in JSON, and as its id, state and claimer at the end of the line. A
    move refused for its `--lane-revision` (`lane_revision`) also names the
    card's lane revision in the text line."""
    if as_json:
        error: JsonObject = {"error": message, "status": status}
        if card is not None:
            error["card"] = card  # as received, like every other JSON
        if run is not None:
            error["run"] = run  # as received
        line = json_text(error)
    else:
        line = "kaban: " + safe(message, "\n" if multiline else "")
        if card is not None and "revision" in card:
            now = f"revision {safe(str(card['revision']))}"
            if lane_revision and "lane_revision" in card:
                now += f", lane revision {safe(str(card['lane_revision']))}"
            line += f" (the card is now at {now})"
        if run is not None:
            line += (
                f" (run {_run_value(run, 'id')} is {_run_value(run, 'state')}, "
                f"claimed by {_run_value(run, 'claimed_by')})"
            )
        if hint is not None:
            line += f" ({safe(hint)})"
    sys.stderr.write(line + "\n")
    sys.stderr.flush()
