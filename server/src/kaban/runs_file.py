"""A card's runs file, `cards/<id>.runs.jsonl`: JSON Lines, one run per line.

Each line is one JSON object equal to the run as the API returns it, keys in the
contract's order, oldest run first. Text is UTF-8 with non-ASCII characters as
they are; every control character, and U+2028 and U+2029, is written as a JSON
escape, so the only raw control character is the line feed ending each line.
"""

import json
from typing import Any

from kaban.frontmatter import FileFormatError
from kaban.models import InvalidValue
from kaban.runs import MAX_RUNS, Run, RunHistory, parse_run, run_json, run_number

RUNS_SUFFIX = ".runs.jsonl"


def run_line(run: Run) -> str:
    """One line of the file, with its line feed."""
    text = json.dumps(
        run_json(run), ensure_ascii=False, allow_nan=False, separators=(",", ":")
    )
    # `json.dumps` escapes U+0000 to U+001F; these two are line breaks to some
    # readers, and U+007F to U+009F never reach a run (the note refuses them).
    return text.replace("\u2028", "\\u2028").replace("\u2029", "\\u2029") + "\n"


def runs_to_bytes(history: RunHistory) -> bytes:
    return "".join(run_line(run) for run in history.runs).encode("utf-8")


class _RepeatedKey(ValueError):
    pass


def _no_repeats(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    if len({key for key, _ in pairs}) != len(pairs):
        raise _RepeatedKey
    return dict(pairs)


def _refuse_constant(name: str) -> object:
    raise ValueError(f"{name} is not a JSON number")


def runs_from_bytes(
    data: bytes, *, board: str, card: str, lane: str, lane_revision: int
) -> RunHistory:
    """Read a runs file of the card (`board`, `card`), now in `lane` at
    `lane_revision`. Any fault raises `FileFormatError` naming the line.

    An empty file is valid and holds no runs.
    """
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        raise FileFormatError("the file is not valid UTF-8 text") from None
    if text and not text.endswith("\n"):
        raise FileFormatError("the last line does not end with a line feed")
    lines = text.split("\n")[:-1] if text else []
    if len(lines) > MAX_RUNS:
        raise FileFormatError(f"the file holds more than {MAX_RUNS} runs")
    runs: list[Run] = []
    visits: dict[int, str] = {}
    for number, line in enumerate(lines, start=1):
        run = _parse_line(number, line, board, card)
        if runs and run_number(run.id) <= run_number(runs[-1].id):
            raise FileFormatError(
                f"line {number}: run ids must increase, and {run.id} comes after "
                f"{runs[-1].id}"
            )
        if run.lane_revision in visits:
            raise FileFormatError(
                f"line {number}: {run.id} has lane_revision {run.lane_revision}, as "
                f"{visits[run.lane_revision]} has: a visit has at most one run"
            )
        _check_visit(number, run, lane, lane_revision)
        visits[run.lane_revision] = run.id
        runs.append(run)
    try:
        history = RunHistory.of(tuple(runs))
        history.check_against_card(lane, lane_revision)
    except InvalidValue as error:
        raise FileFormatError(str(error)) from None
    return history


def _check_visit(number: int, run: Run, lane: str, lane_revision: int) -> None:
    """A run belongs to a visit the card has made: none after its current one,
    and the current one is in the card's lane."""
    if run.lane_revision > lane_revision:
        raise FileFormatError(
            f"line {number}: {run.id} has lane_revision {run.lane_revision}, later "
            f"than the card's {lane_revision}"
        )
    if run.lane_revision == lane_revision and run.lane != lane:
        raise FileFormatError(
            f"line {number}: {run.id} is in {run.lane} at the card's lane_revision "
            f"{lane_revision}, but the card is in {lane}"
        )


def _parse_line(number: int, line: str, board: str, card: str) -> Run:
    where = f"line {number}"
    try:
        value = json.loads(
            line, object_pairs_hook=_no_repeats, parse_constant=_refuse_constant
        )
    except _RepeatedKey:
        raise FileFormatError(f"{where}: a key is given twice") from None
    except ValueError, RecursionError:
        raise FileFormatError(f"{where}: not a JSON object") from None
    try:
        run = parse_run(value)
    except InvalidValue as error:
        raise FileFormatError(f"{where}: {error}") from None
    if (run.board, run.card) != (board, card):
        raise FileFormatError(
            f"{where}: board and card must be {board} and {card}, the file's own"
        )
    return run
