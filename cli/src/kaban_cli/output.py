"""Everything the command line prints.

Text output is tab-separated, one record per line, for people and for `cut`.
It is not a contract and may change; `--json` is. Failures go to standard
error and nothing is written to standard output when a command fails.
"""

import json
import sys
from collections.abc import Callable, Sequence
from typing import Any

from kaban_client.errors import UnexpectedAnswer
from kaban_client.shapes import JsonObject
from kaban_client.text import ESCAPED


def safe(text: str, keep: str = "") -> str:
    """`text` with each dangerous character written as a backslash, `u` and
    four hexadecimal digits (`\\u001b`), except those in `keep`. A lone
    surrogate (not UTF-8) is written out too, so printing never fails. Used
    for text output and error lines only: `--json` passes the API's JSON on."""
    parts: list[str] = []
    for char in text:
        code = ord(char)
        if char not in keep and (code in ESCAPED or 0xD800 <= code <= 0xDFFF):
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


def workflow_line(board: str, workflow: JsonObject) -> str:
    """The board's key, then the lanes' slugs in order, joined by spaces."""
    slugs = " ".join(_field(lane, "slug") for lane in workflow["lanes"])
    return f"{safe(board)}\t{slugs}"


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
    "start_date",
    "due_date",
    "parent_id",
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


def _format_child(child: JsonObject) -> str:
    cid = safe(str(child.get("id", "")))
    lane = safe(str(child.get("lane", "")))
    title = safe(str(child.get("title", "")))
    return f"{cid} ({lane}: {title})" if lane else f"{cid}: {title}"


def card_details(card: JsonObject, children: Sequence[JsonObject] = ()) -> str:
    """Every field on its own `name: value` line, optional child cards if
    present, then, for a card with text, an empty line and the whole body. Ends
    with a line feed; the caller writes it as it is."""
    lines = [f"{key}: {_shown_value(card, key)}" for key in SHOWN_FIELDS]
    if children:
        lines.append(
            "children: " + ", ".join(_format_child(child) for child in children)
        )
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


def eta_line(card: JsonObject) -> str:
    """The card's id, its ETA timestamp (or `-`), its status (or `-`), and its
    note if present."""
    eta = card.get("eta")
    status = card.get("eta_status")
    note = card.get("eta_note")
    parts = [
        _field(card, "id"),
        "-" if eta is None else safe(str(eta)),
        "-" if status is None else safe(str(status)),
    ]
    if note is not None:
        parts.append(safe(str(note)))
    return "\t".join(parts)


def waited_line(card: JsonObject) -> str:
    return f"{_field(card, 'id')}\t{_field(card, 'lane')}"


def event_line(event: JsonObject) -> str:
    """A `card.moved` event: when, board, card, from, to, who. A creation has
    no `from`, shown as `-`. A `card.updated` event has the same first three
    columns, then `updated` where a move has its old lane (no lane is called
    that, so the column cannot be mistaken), the lane, who, and the names of
    the changed fields joined by `,`. `cut -f5` is the lane for both. A
    `card.commented` event: see `comment_event_columns`. A `run.changed`
    event has the same first three columns, then `run`, the run's id, its
    state, the run's lane and who. A `board.deleted` event: when, board, `-`,
    `deleted`, `-`, who. A `board.renamed` event: when, board, `-`, `renamed`,
    name, who."""
    if event.get("kind") == "board.deleted":
        # No card and no lane: `-` keeps the columns where the others have them.
        at, board, actor = (_field(event, key) for key in ("at", "board", "actor"))
        return "\t".join([at, board, "-", "deleted", "-", actor])
    if event.get("kind") == "board.renamed":
        at, board, name, actor = (
            _field(event, key) for key in ("at", "board", "name", "actor")
        )
        return "\t".join([at, board, "-", "renamed", name, actor])
    head = [_field(event, "at"), _field(event, "board"), _field(event, "card")]
    if event.get("kind") == "card.commented":
        return "\t".join(head + comment_event_columns(event))
    if event.get("kind") == "run.changed":
        columns = ["run", *(_field(event, key) for key in RUN_EVENT_COLUMNS)]
    elif event.get("kind") == "card.updated":
        names = ",".join(safe(name) for name in event["fields"])
        columns = ["updated", _field(event, "lane"), _field(event, "actor"), names]
    elif event.get("kind") == "card.eta":
        eta = event.get("eta")
        status = event.get("eta_status")
        columns = [
            "eta",
            _field(event, "lane"),
            _field(event, "actor"),
            "-" if eta is None else safe(str(eta)),
            "-" if status is None else safe(str(status)),
        ]
    else:
        previous = event.get("from")
        columns = [
            "-" if previous is None else safe(str(previous)),
            _field(event, "lane"),
            _field(event, "actor"),
        ]
    return "\t".join(head + columns)


# Comments (add-card-comments)


def deleted_line(answer: JsonObject) -> str:
    """A board delete's answer: the key, how many cards went, and deleted_at."""
    count = answer["cards"]
    cards = "1 card" if count == 1 else f"{safe(str(count))} cards"
    return (
        f"deleted {_field(answer['board'], 'key')}: {cards}, kept in database "
        f"({_field(answer, 'deleted_at')})"
    )


def comment_event_columns(event: JsonObject) -> list[str]:
    """After the time, board and card of a `card.commented` event: `commented`
    where a move has its old lane, the comment's id and kind, `answers <id>`
    for an answer (`-` otherwise, so the columns stay put), and who."""
    answers = "-"
    if event.get("comment_kind") == "answer":
        answers = f"answers {_field(event, 'answers')}"
    return [
        "commented",
        _field(event, "comment"),
        _field(event, "comment_kind"),
        answers,
        _field(event, "actor"),
    ]


def comment_added_line(card_id: str, comment: JsonObject) -> str:
    """The card's id, the new comment's id and its kind."""
    return f"{safe(card_id)}\t{_field(comment, 'id')}\t{_field(comment, 'kind')}"


def comments_text(body: JsonObject) -> str:
    """Each comment, oldest first: a header line, then its whole text with two
    spaces before each line, and one empty line between comments. Line feeds
    and tabs in a text are kept; every other unsafe character is escaped. No
    comments print nothing."""
    comments: list[JsonObject] = body["comments"]
    answered = {c.get("answers") for c in comments if c.get("kind") == "answer"}
    blocks = []
    for comment in comments:
        header = [
            _field(comment, "id"),
            _field(comment, "created"),
            _field(comment, "author"),
            _field(comment, "kind"),
        ]
        if comment.get("kind") == "answer":
            header.append(f"answers {_field(comment, 'answers')}")
        elif comment.get("kind") == "question" and comment.get("id") not in answered:
            header.append("open")
        text = safe(_field_text(comment), keep="\n\t").removesuffix("\n")
        # The header is tab-separated, like every other text line; the text is indented.
        lines = ["\t".join(header), *("  " + line for line in text.split("\n"))]
        blocks.append("\n".join(lines) + "\n")
    return "\n".join(blocks)


def _field_text(comment: JsonObject) -> str:
    text = comment.get("text")
    if not isinstance(text, str):
        raise UnexpectedAnswer("an answer lacks the field 'text'")
    return text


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


# The overview (add-overview)


def overview_text(answer: JsonObject, counts_only: bool) -> str:
    """For each group: a header line with its id and count, then (unless
    `counts_only`) one line per entry, two spaces first, and `and <n> more`
    when the server sent fewer entries than the count. Ends with a line feed."""
    lines: list[str] = []
    for group in answer["groups"]:
        name = group["group"]
        lines.append(f"{safe(name)}\t{_field(group, 'count')}")
        if counts_only:
            continue
        entries = group["entries"]
        lines.extend("  " + overview_entry_line(name, entry) for entry in entries)
        left = group["count"] - len(entries)
        if left > 0:
            lines.append(f"  and {left} more")
    return "".join(line + "\n" for line in lines)


def overview_entry_line(group: str, entry: JsonObject) -> str:
    """Board key, card id, lane; then what the group needs (the run's state,
    runner and claim time for `agents-working`, the reasons joined by `,` for
    `stuck`, the time the card entered its lane otherwise); `question` when the
    card has an open question; and the title."""
    card = entry["card"]
    columns = [_field(card, "board"), _field(card, "id"), _field(card, "lane")]
    if group == "agents-working":
        run = card.get("run")
        if not isinstance(run, dict):
            raise UnexpectedAnswer("an answer lacks the field 'run'")
        runner = _field(run, "runner")  # a run without the key is exit 6
        columns += [
            _field(run, "state"),
            "-" if run["runner"] is None else runner,
            _field(run, "claimed"),
        ]
    elif group == "stuck":
        reasons = entry.get("reasons")
        if not isinstance(reasons, list):
            raise UnexpectedAnswer("an answer lacks the field 'reasons'")
        columns.append(",".join(safe(str(reason)) for reason in reasons))
    else:
        columns.append(_field(entry, "lane_entered"))
    if card.get("open_questions"):
        columns.append("question")
    columns.append(_field(card, "title"))
    return "\t".join(columns)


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
    lanes: list[str] | None = None,
    run: JsonObject | None = None,
    lane_revision: bool = False,
) -> None:
    """One line on standard error: `kaban: <message>`, or with `--json` an
    object holding the message and the HTTP status (`null` when there was no
    HTTP answer). A conflict also passes the card as it is now: as a third key
    in JSON, and as its revision at the end of the text line. A `hint` (for a
    refused access token) ends the text line and is left out of JSON. A
    conflict over lanes that hold cards names them: as a key in JSON, and at
    the end of the text line. A claim refused because the visit already has a
    run passes that run: as the key `run` in JSON, and as its id, state and
    claimer at the end of the line. A move refused for its `--lane-revision`
    (`lane_revision`) also names the card's lane revision in the text line."""
    if as_json:
        error: JsonObject = {"error": message, "status": status}
        if card is not None:
            error["card"] = card  # as received, like every other JSON
        if lanes is not None:
            error["lanes"] = lanes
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
        if lanes:
            shown = ", ".join(safe(lane) for lane in lanes)
            line += f" (lanes that hold cards: {shown})"
        if hint is not None:
            line += f" ({safe(hint)})"
    sys.stderr.write(line + "\n")
    sys.stderr.flush()
