"""The overview across all boards (the `overview` spec): a pure function.

It groups cards by what they wait on, from each board's workflow (lane kinds,
lane names and aging limits), each card's lane entry time and the run of its
current visit, at one moment `now`. It reads no file, stores nothing and
imports no web code: the service gathers what it needs in one step and calls
`compute_overview`.
"""

import calendar
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from kaban.models import Board, Card, card_number, format_timestamp
from kaban.runs import Run
from kaban.workflow import Workflow

GROUPS: tuple[str, ...] = (
    "waiting-on-me",
    "agents-working",
    "waiting-outside",
    "stuck",
    "recently-done",
)
REASONS: tuple[str, ...] = (
    "run-failed",
    "run-stalled",
    "run-aged",
    "outcome-not-moved",
    "lane-aged",
)

# A run that ended `done` or `needs-input` this long ago, on a card still in its
# lane, means no dispatcher made the workflow's move.
OUTCOME_GRACE_S = 60
# A card in a `done` lane is recently done for this long after it entered it.
RECENTLY_DONE_S = 7 * 86_400
DUE_SOON_DAYS = 3
DEFAULT_LIMIT = 100
MAX_LIMIT = 500

_OPEN = ("claimed", "running")
_OUTCOMES = ("done", "needs-input")


@dataclass(frozen=True)
class HeldCard:
    """One card as the server holds it, with what the overview reads about it.

    `entry` builds the card's entry in the board's card list (every card field,
    no body), which an overview entry carries as `card`. It is called only for
    the entries an answer returns, so a counts-only read builds none. `run` is
    the run of the card's current visit to its lane, open or ended, or None.
    """

    board: Board
    workflow: Workflow
    card: Card
    entry: Callable[[], dict[str, Any]]
    run: Run | None
    has_open_questions: bool = False


def seconds(timestamp: str) -> int:
    """Seconds since the epoch of a timestamp in the cards' form (UTC).

    Read by position, not with `strptime`: every card is read once per answer,
    and the value was checked when it was stored."""
    return calendar.timegm(
        (
            int(timestamp[0:4]),
            int(timestamp[5:7]),
            int(timestamp[8:10]),
            int(timestamp[11:13]),
            int(timestamp[14:16]),
            int(timestamp[17:19]),
            0,
            0,
            0,
        )
    )


def stuck_reasons(held: HeldCard, now: int) -> list[str]:
    """The card's stuck reasons at `now` (whole seconds), in the contract's order.

    A time after `now` counts as no time passed: no limit is reached by it.
    """
    card, run = held.card, held.run
    limits = held.workflow.aging_for(card.lane)
    reasons: list[str] = []
    if run is not None and run.state == "failed":
        reasons.append("run-failed")
    if card.eta_status == "stuck":
        reasons.append("run-stalled")
    if run is not None and run.state in _OPEN and limits is not None:
        limit = limits.run_stuck_after_seconds
        if limit is not None and now >= seconds(run.claimed) + limit:
            reasons.append("run-aged")
    if (
        run is not None
        and run.state in _OUTCOMES
        and run.ended is not None
        and held.workflow.target(card.lane, run.state) is not None
        and now >= seconds(run.ended) + OUTCOME_GRACE_S
    ):
        reasons.append("outcome-not-moved")
    if limits is not None:
        limit = limits.stuck_after_seconds
        if limit is not None and now >= seconds(card.lane_entered) + limit:
            reasons.append("lane-aged")
    return reasons


@dataclass(frozen=True)
class _Computed:
    """What membership and order need about one card; no entry is built yet."""

    held: HeldCard
    kind: str | None
    lane_name: str
    entered: int
    reasons: list[str]
    overdue: bool = False
    due_soon: bool = False

    @property
    def tie(self) -> tuple[str, int]:
        return (self.held.board.key, card_number(self.held.card.id))

    @property
    def run(self) -> Run | None:
        return self.held.run

    @property
    def has_open_questions(self) -> bool:
        return self.held.has_open_questions

    def entry(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "card": self.held.entry(),
            "board_name": self.held.board.name,
            "lane_name": self.lane_name,
            "lane_entered": self.held.card.lane_entered,
            "reasons": self.reasons,
        }
        if self.overdue:
            data["overdue"] = True
        elif self.due_soon:
            data["due_soon"] = True
        return data


def _computed(held: HeldCard, now: int, today: str, soon_cutoff: str) -> _Computed:
    lane = held.workflow.lane(held.card.lane)
    kind = None if lane is None else lane.kind
    due = held.card.due_date
    active = kind != "done" and due is not None
    overdue = active and due is not None and due < today
    due_soon = active and due is not None and not overdue and due <= soon_cutoff
    return _Computed(
        held=held,
        kind=kind,
        # The store never holds a card in a lane its workflow lacks; if it did,
        # the slug stands in for the name.
        lane_name=held.card.lane if lane is None else lane.name,
        entered=seconds(held.card.lane_entered),
        reasons=stuck_reasons(held, now),
        overdue=overdue,
        due_soon=due_soon,
    )


def _is_open(item: _Computed) -> bool:
    return item.held.run is not None and item.held.run.state in _OPEN


def _claimed(item: _Computed) -> int:
    run = item.held.run
    assert run is not None  # only open runs are in that group
    return seconds(run.claimed)


# Each group: who is in it, and the time it is ordered by (ascending; the
# board key and the card number break ties, both ascending).
_RULES: dict[
    str, tuple[Callable[[_Computed, int], bool], Callable[[_Computed], int]]
] = {
    "waiting-on-me": (
        lambda item, now: item.kind == "gate"
        or (
            item.kind != "done"
            and (
                item.has_open_questions
                or (
                    item.run is not None
                    and item.run.state in ("needs-input", "failed")
                )
            )
        ),
        lambda i: i.entered,
    ),
    "agents-working": (lambda item, now: _is_open(item), _claimed),
    "waiting-outside": (lambda item, now: item.kind == "waiting", lambda i: i.entered),
    "stuck": (lambda item, now: bool(item.reasons), lambda i: i.entered),
    # Newest first.
    "recently-done": (
        lambda item, now: item.kind == "done" and item.entered >= now - RECENTLY_DONE_S,
        lambda i: -i.entered,
    ),
}


def compute_overview(
    cards: Iterable[HeldCard],
    now: datetime,
    last_event: str | None,
    group: str | None = None,
    limit: int = DEFAULT_LIMIT,
) -> dict[str, Any]:
    """The overview's answer at `now`: `at`, `last_event` and the groups.

    `group` names the one group to answer, or None for all five in their
    order; `limit` caps each group's entries after ordering, while `count`
    stays the number of cards in the group.
    """
    if group is not None and group not in GROUPS:
        raise ValueError(f"not a group: {group!r}")
    if not 0 <= limit <= MAX_LIMIT:
        raise ValueError(f"not a limit: {limit!r}")
    at = format_timestamp(now)
    moment = seconds(at)  # whole seconds, the same for every rule
    today_date = datetime.strptime(at[:10], "%Y-%m-%d").date()
    today_str = today_date.isoformat()
    soon_cutoff = (today_date + timedelta(days=DUE_SOON_DAYS)).isoformat()
    computed = [_computed(held, moment, today_str, soon_cutoff) for held in cards]
    groups = []
    for name in GROUPS if group is None else (group,):
        member, time_of = _RULES[name]
        members = sorted(
            (item for item in computed if member(item, moment)),
            key=lambda item: (time_of(item), item.tie),
        )
        groups.append(
            {
                "group": name,
                "count": len(members),
                # Entries are built only for what the answer returns.
                "entries": [item.entry() for item in members[:limit]],
            }
        )
    answer: dict[str, Any] = {"at": at, "last_event": last_event, "groups": groups}
    if group is None:
        overdue_items = sorted(
            (item for item in computed if item.overdue),
            key=lambda item: (item.held.card.due_date or "", item.tie),
        )
        if overdue_items:
            answer["overdue"] = (
                [] if limit == 0 else [item.entry() for item in overdue_items[:limit]]
            )
    return answer
