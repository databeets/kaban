"""The domain: boards and cards as plain frozen dataclasses, and their API JSON."""

import math
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any, Literal, TypedDict

from kaban.lanes import is_lane_slug
from kaban.text import check_line, check_single_line, check_text

CARD_ID_PATTERN = re.compile(r"^[a-z]{4}-([0-9]{4,})$")
BOARD_KEY_PATTERN = re.compile(r"^[a-z][a-z0-9]{1,19}$")
CARD_TYPE_PATTERN = re.compile(r"^[a-z0-9][a-z0-9._:-]{0,63}$", re.ASCII)
DATE_PATTERN = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
TIMESTAMP_PATTERN = re.compile(
    r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$"
)
ETA_STATUSES = frozenset({"on-track", "delayed", "stuck", "queued"})
ETA_NOTE_MAX_LENGTH = 200
EtaStatus = Literal["on-track", "delayed", "stuck", "queued"]


class StoreError(Exception):
    """The store cannot start or cannot read what it holds."""


class BoardNotFoundError(StoreError):
    """A board requested by key does not exist or was soft-deleted."""


class InvalidValue(ValueError):
    """A field of a board or card has a value the domain refuses."""


def _check(name: str, check: Callable[[], object]) -> None:
    """Run a check that raises ValueError; re-raise it naming the field."""
    try:
        check()
    except InvalidValue:
        raise  # already names its field
    except ValueError as error:
        raise InvalidValue(f"{name} {error}") from None


def _string(name: str, value: object) -> str:
    if not isinstance(value, str):
        raise InvalidValue(f"{name} must be a string")
    return value


def _optional_line(name: str, value: str | None) -> None:
    if value is not None:
        _check(name, lambda: check_line(_string(name, value)))


def _score(name: str, value: int | None) -> None:
    if value is None:
        return
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= 3:
        raise InvalidValue(f"{name} must be an integer from 1 to 3")


def _check_budget(budget: float | None) -> None:
    """A budget is a finite, non-negative number that fits a float."""
    if budget is None:
        return
    if isinstance(budget, bool) or not isinstance(budget, int | float):
        raise InvalidValue("ai_budget_usd must be a number")
    try:
        number = float(budget)  # an int above about 1e308 does not fit
    except OverflowError:
        raise InvalidValue("ai_budget_usd is too large") from None
    if not math.isfinite(number) or number < 0:
        raise InvalidValue("ai_budget_usd must be a finite number, not negative")


def check_timestamp(name: str, value: str) -> None:
    _string(name, value)
    try:
        datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        raise InvalidValue(f"{name} must be YYYY-MM-DDTHH:MM:SSZ") from None
    if TIMESTAMP_PATTERN.fullmatch(value) is None:
        raise InvalidValue(f"{name} must be YYYY-MM-DDTHH:MM:SSZ")


def check_board_key(value: str) -> None:
    if not isinstance(value, str) or BOARD_KEY_PATTERN.fullmatch(value) is None:
        raise InvalidValue("key must be 2 to 20 lowercase letters or digits")


def check_board_name(value: str) -> str:
    """A board's display name: clean, single-line and not blank."""
    _check("name", lambda: check_single_line(_string("name", value)))
    return value


def check_actor(value: str) -> None:
    """The actor named in a write: a non-blank single line."""
    _check("actor", lambda: check_single_line(_string("actor", value)))


def check_card_type(value: str) -> str:
    """Clean single-token card type: 1..64 chars of [a-z0-9._:-], alphanumeric start."""
    _string("type", value)
    if CARD_TYPE_PATTERN.fullmatch(value) is None:
        raise InvalidValue(
            "type must be 1 to 64 characters of lowercase letters, digits, "
            "'.', '_', ':', or '-', starting with a letter or digit"
        )
    return value


def check_eta(value: str) -> str:
    check_timestamp("eta", value)
    return value


def check_eta_status(value: str) -> str:
    _string("eta_status", value)
    if value not in ETA_STATUSES:
        raise InvalidValue(
            "eta_status must be one of delayed, on-track, queued, stuck"
        )
    return value


def check_eta_note(value: str) -> str:
    _check("eta_note", lambda: check_single_line(_string("eta_note", value)))
    stripped = value.strip()
    if len(stripped) > ETA_NOTE_MAX_LENGTH:
        raise InvalidValue(
            f"eta_note must be at most {ETA_NOTE_MAX_LENGTH} characters"
        )
    return stripped


def check_date(name: str, value: str) -> str:
    """Validate an ISO calendar date in strict YYYY-MM-DD form."""
    _string(name, value)
    if DATE_PATTERN.fullmatch(value) is None:
        raise InvalidValue(f"{name} must be YYYY-MM-DD")
    try:
        date.fromisoformat(value)
    except ValueError:
        raise InvalidValue(f"{name} must be YYYY-MM-DD") from None
    return value


def check_schedule(start_date: str | None, due_date: str | None) -> None:
    """Ensure `start_date <= due_date` when both are set."""
    if (
        start_date is not None
        and due_date is not None
        and date.fromisoformat(start_date) > date.fromisoformat(due_date)
    ):
        raise InvalidValue("start_date must be on or before due_date")


def check_parent_id(value: str) -> str:
    """Validate a parent card id format (`task-0001`)."""
    _string("parent_id", value)
    if CARD_ID_PATTERN.fullmatch(value) is None:
        raise InvalidValue("parent_id must look like task-0001")
    return value


def utc_now() -> datetime:
    """The current time, in UTC."""
    return datetime.now(UTC)


def format_timestamp(moment: datetime) -> str:
    """Format a time as `YYYY-MM-DDTHH:MM:SSZ`, in UTC with whole seconds."""
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def card_number(card_id: str) -> int:
    """The number in a card id such as `task-0042`, as an integer."""
    match = CARD_ID_PATTERN.fullmatch(card_id)
    if match is None:
        raise ValueError(f"not a card id: {card_id!r}")
    return int(match.group(1))


def format_card_id(number: int) -> str:
    """The card id for a number: `task-` and at least four digits."""
    return f"task-{number:04d}"


@dataclass(frozen=True)
class Board:
    key: str
    name: str
    created: str

    def __post_init__(self) -> None:
        check_board_key(self.key)
        check_board_name(self.name)
        check_timestamp("created", self.created)


@dataclass(frozen=True)
class NewCard:
    """What a client may set when creating a card."""

    title: str
    body: str = ""
    type: str | None = None
    goal: str | None = None
    impact: int | None = None
    urgency: int | None = None
    source: str | None = None
    repo: str | None = None
    change: str | None = None
    depends_on: tuple[str, ...] = ()
    ai_budget_usd: float | None = None
    external_ref: str | None = None
    start_date: str | None = None
    due_date: str | None = None
    parent_id: str | None = None


# The card fields an edit may name. `CardChanges` and the HTTP edit model must hold
# exactly these (a test fails if they drift apart).
EDITABLE_FIELDS = (
    "title",
    "body",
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
)


class CardChanges(TypedDict, total=False):
    """The fields an edit names, with their new values.

    A key that is present is replaced; a key that is absent is left alone. `None`
    clears an optional field, so presence cannot be told from the value.
    """

    title: str
    body: str
    type: str | None
    goal: str | None
    impact: int | None
    urgency: int | None
    source: str | None
    repo: str | None
    change: str | None
    depends_on: tuple[str, ...]
    ai_budget_usd: float | None
    external_ref: str | None
    start_date: str | None
    due_date: str | None
    parent_id: str | None


@dataclass(frozen=True, kw_only=True)
class Card:
    id: str
    board: str
    title: str
    lane: str
    revision: int
    created: str
    updated: str
    # The revision at which the card entered its current lane: 1 on create, the
    # move's new revision on a lane change, never touched by an edit.
    lane_revision: int
    # The lane the card was in before it entered its current one, or None if it
    # has not changed lane since it was created. Set by moves only, so a
    # workflow's "back to where it came from" (`@previous`) survives a restart.
    previous_lane: str | None = None
    # When the card entered its current lane: `created` on create, the move's
    # time on a lane change, never touched by an edit, a comment or a run. Not a
    # key of the card object; the overview shows it. Left empty, it is `updated`
    # (a card file without the key). Beware: code that builds a card and forgets
    # this field silently gets `updated`; a create and a lane-changing move must
    # set it.
    lane_entered: str = ""
    body: str = ""
    type: str | None = None
    goal: str | None = None
    impact: int | None = None
    urgency: int | None = None
    source: str | None = None
    repo: str | None = None
    change: str | None = None
    depends_on: tuple[str, ...] = ()
    ai_budget_usd: float | None = None
    external_ref: str | None = None
    eta: str | None = None
    eta_status: str | None = None
    eta_note: str | None = None
    eta_updated: str | None = None
    start_date: str | None = None
    due_date: str | None = None
    parent_id: str | None = None

    def __post_init__(self) -> None:
        if CARD_ID_PATTERN.fullmatch(_string("id", self.id)) is None:
            raise InvalidValue("id must look like task-0001")
        check_board_key(self.board)
        _check("title", lambda: check_single_line(_string("title", self.title)))
        # Only the form: which lanes exist is up to the board's workflow, which
        # the card does not know. The service checks it for writes, the store
        # for loads.
        if not is_lane_slug(self.lane):
            raise InvalidValue("lane must be a lane slug")
        if self.previous_lane is not None and not is_lane_slug(self.previous_lane):
            raise InvalidValue("previous_lane must be a lane slug or null")
        if (
            isinstance(self.revision, bool)
            or not isinstance(self.revision, int)
            or self.revision < 1
        ):
            raise InvalidValue("revision must be an integer from 1")
        if (
            isinstance(self.lane_revision, bool)
            or not isinstance(self.lane_revision, int)
            or not 1 <= self.lane_revision <= self.revision
        ):
            raise InvalidValue("lane_revision must be an integer from 1 to revision")
        check_timestamp("created", self.created)
        check_timestamp("updated", self.updated)
        if self.lane_entered == "":
            object.__setattr__(self, "lane_entered", self.updated)
        check_timestamp("lane_entered", self.lane_entered)
        _check("body", lambda: check_text(_string("body", self.body), multiline=True))
        if self.type is not None:
            check_card_type(self.type)
        for name in ("goal", "source", "repo", "change", "external_ref"):
            _optional_line(name, getattr(self, name))
        _score("impact", self.impact)
        _score("urgency", self.urgency)
        _check_budget(self.ai_budget_usd)
        self._check_depends_on()
        if self.eta is not None:
            check_timestamp("eta", self.eta)
        if self.eta_status is not None:
            check_eta_status(self.eta_status)
        if self.eta_note is not None:
            check_eta_note(self.eta_note)
        if self.eta_updated is not None:
            check_timestamp("eta_updated", self.eta_updated)
        if self.start_date is not None:
            check_date("start_date", self.start_date)
        if self.due_date is not None:
            check_date("due_date", self.due_date)
        check_schedule(self.start_date, self.due_date)
        if self.parent_id is not None:
            check_parent_id(self.parent_id)
            if self.parent_id == self.id:
                raise InvalidValue("parent_id cannot refer to the card itself")

    def _check_depends_on(self) -> None:
        if not isinstance(self.depends_on, tuple):
            raise InvalidValue("depends_on must be a tuple of card ids")
        for card_id in self.depends_on:
            if (
                not isinstance(card_id, str)
                or CARD_ID_PATTERN.fullmatch(card_id) is None
            ):
                raise InvalidValue("depends_on must hold card ids")
        if len(set(self.depends_on)) != len(self.depends_on):
            raise InvalidValue("depends_on must not repeat an id")


def board_json(board: Board) -> dict[str, Any]:
    return {"key": board.key, "name": board.name, "created": board.created}


def card_json(card: Card, *, with_body: bool) -> dict[str, Any]:
    """A card as the API returns it; unset optional fields are null."""
    data: dict[str, Any] = {
        "id": card.id,
        "board": card.board,
        "title": card.title,
        "lane": card.lane,
        "type": card.type,
        "goal": card.goal,
        "impact": card.impact,
        "urgency": card.urgency,
        "source": card.source,
        "repo": card.repo,
        "change": card.change,
        "depends_on": list(card.depends_on),
        "ai_budget_usd": card.ai_budget_usd,
        "external_ref": card.external_ref,
        "eta": card.eta,
        "eta_status": card.eta_status,
        "eta_note": card.eta_note,
        "eta_updated": card.eta_updated,
        "start_date": card.start_date,
        "due_date": card.due_date,
        "parent_id": card.parent_id,
        "revision": card.revision,
        "lane_revision": card.lane_revision,
        "previous_lane": card.previous_lane,
        "created": card.created,
        "updated": card.updated,
    }
    if with_body:
        data["body"] = card.body
    return data
