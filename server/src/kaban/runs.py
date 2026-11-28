"""Runs: one agent attempt on one card in one visit to a lane of kind `agent`.

The domain of runs, importing no web code: the run record and its rules, the
reporter rule, and `RunHistory`, a card's runs, which returns new values and
never changes anything in place. The service calls it under its writer lock.
"""

import math
import re
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from functools import cached_property
from typing import Any, Literal, cast, get_args

from kaban.lanes import is_lane_slug
from kaban.models import (
    CARD_ID_PATTERN,
    InvalidValue,
    StoreError,
    check_actor,
    check_board_key,
    check_timestamp,
)
from kaban.text import check_body, check_single_line
from kaban.workflow import ActorKind

RunState = Literal["claimed", "running", "done", "needs-input", "failed"]
RUN_STATES: tuple[str, ...] = get_args(RunState)
OPEN_STATES: frozenset[str] = frozenset({"claimed", "running"})
Outcome = Literal["done", "needs-input", "failed"]
OUTCOMES: tuple[str, ...] = get_args(Outcome)
ReportState = Literal["running", "done", "needs-input", "failed"]
REPORT_STATES: tuple[str, ...] = get_args(ReportState)
EndReason = Literal["reported", "card-moved"]
END_REASONS: tuple[str, ...] = get_args(EndReason)

MAX_RUNS = 200
MAX_NOTE = 4000
MAX_COST_USD = 100_000
MAX_REPORTER = 100
MAX_SKILL_OR_RUNNER = 100  # as the workflow's lanes allow

RUN_ID_PATTERN = re.compile(r"^r([1-9][0-9]*)$")
COMMENT_ID_PATTERN = re.compile(r"^c[1-9][0-9]*$")

# The eighteen keys of a run, in the contract's order: the API's object, a line
# of the runs file and the shape list answers hold are the same thing.
RUN_KEYS: tuple[str, ...] = (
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
    "note",
)
# The seven keys of a card's `run` and of the `run` of a `run-exists` refusal.
SUMMARY_KEYS: tuple[str, ...] = (
    "id",
    "state",
    "runner",
    "claimed_by",
    "claimed",
    "started",
    "ended",
)

# The `reason` of a refused claim or report, in the claim's order of checks.
NOT_AGENT_LANE = "not-agent-lane"
LANE_REVISION = "lane-revision"
RUN_EXISTS = "run-exists"
BLOCKED = "blocked"
RUNS_FULL = "runs-full"
FILE_CHANGED = "file-changed"
RUN_ENDED = "run-ended"


class RunsFileChanged(StoreError):
    """A card's runs file is not what the store last read or wrote.

    Also when it was deleted, is no longer a regular file, or appeared for a
    card the store holds no runs for. The store refuses to write over it.
    """


class RunRefusal(Exception):
    """A claim or report the state of the card or its runs refuses (a 409).

    `reason` is one of the constants above; `run` is the visit's run for
    `run-exists`, and None otherwise.
    """

    def __init__(self, reason: str, message: str, run: Run | None = None) -> None:
        super().__init__(message)
        self.reason = reason
        self.run = run


# Values


def _string(name: str, value: object) -> str:
    if not isinstance(value, str):
        raise InvalidValue(f"{name} must be a string")
    return value


def _with_name(name: str, check: Any, value: str) -> None:
    try:
        check(value)
    except InvalidValue:
        raise
    except ValueError as error:
        raise InvalidValue(f"{name} {error}") from None


def check_note(value: object) -> str:
    """A note: the card body's character rules, not blank, 1 to 4,000 code points."""
    text = _string("note", value)
    _with_name("note", check_body, text)
    if not text.strip():
        raise InvalidValue("note must not be blank")
    if len(text) > MAX_NOTE:
        raise InvalidValue(f"note must be at most {MAX_NOTE} characters")
    return text


def check_cost(value: object) -> float:
    """A cost in US dollars: a JSON number (not a boolean) from 0 to 100,000.

    An integer stays an integer, so it is written back as the number it was.
    """
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise InvalidValue("cost_usd must be a number")
    if isinstance(value, float) and not math.isfinite(value):
        raise InvalidValue("cost_usd must be a finite number")
    if not 0 <= value <= MAX_COST_USD:
        raise InvalidValue(f"cost_usd must be from 0 to {MAX_COST_USD}")
    if value == 0 and math.copysign(1.0, value) < 0:
        return 0  # -0.0 is stored and answered as 0, never as -0.0
    return value


def check_reporter(value: object) -> str:
    """The actor a claim names as its reporter: the rules for `actor`, at most 100."""
    name = _string("reporter", value)
    _with_name("reporter", check_single_line, name)
    if len(name) > MAX_REPORTER:
        raise InvalidValue(f"reporter must be at most {MAX_REPORTER} characters")
    return name


def check_question(value: object) -> str:
    """The form of a comment id (`c1`, `c2`, ...); whether it exists is not known
    here."""
    text = _string("question", value)
    if COMMENT_ID_PATTERN.fullmatch(text) is None:
        raise InvalidValue("question must be the id of a comment, such as c1")
    return text


def check_run_id(value: object) -> str:
    text = _string("id", value)
    if RUN_ID_PATTERN.fullmatch(text) is None:
        raise InvalidValue("id must look like r1")
    return text


def run_number(run_id: str) -> int:
    """The number in a run id such as `r12`."""
    match = RUN_ID_PATTERN.fullmatch(run_id)
    if match is None:
        raise ValueError(f"not a run id: {run_id!r}")
    return int(match.group(1))


def _optional[T](value: T | None, check: Any) -> None:
    if value is not None:
        check(value)


def _skill_or_runner(name: str, value: object) -> None:
    text = _string(name, value)
    _with_name(name, check_single_line, text)
    if len(text) > MAX_SKILL_OR_RUNNER:
        raise InvalidValue(f"{name} must be at most {MAX_SKILL_OR_RUNNER} characters")


def _actor(name: str, value: object) -> None:
    text = _string(name, value)
    try:
        check_actor(text)
    except InvalidValue as error:
        raise InvalidValue(f"{name}{str(error).removeprefix('actor')}") from None


def _positive_int(name: str, value: object) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise InvalidValue(f"{name} must be a positive integer")


# The run


@dataclass(frozen=True, kw_only=True)
class Run:
    """One run. Building one checks every value and the consistency table."""

    id: str
    board: str
    card: str
    lane: str
    lane_revision: int
    state: RunState
    skill: str | None
    runner: str | None
    claimed_by: str
    reporter: str | None
    claimed: str
    started: str | None = None
    ended: str | None = None
    end_reason: EndReason | None = None
    ended_by: str | None = None
    cost_usd: float | None = None
    question: str | None = None
    note: str | None = None

    def __post_init__(self) -> None:
        check_run_id(self.id)
        check_board_key(_string("board", self.board))
        if CARD_ID_PATTERN.fullmatch(_string("card", self.card)) is None:
            raise InvalidValue("card must look like task-0001")
        if not is_lane_slug(self.lane):
            raise InvalidValue("lane must be a lane slug")
        _positive_int("lane_revision", self.lane_revision)
        if self.state not in RUN_STATES:
            raise InvalidValue(f"state must be one of {', '.join(RUN_STATES)}")
        _optional(self.skill, lambda value: _skill_or_runner("skill", value))
        _optional(self.runner, lambda value: _skill_or_runner("runner", value))
        _actor("claimed_by", self.claimed_by)
        _optional(self.reporter, check_reporter)
        check_timestamp("claimed", self.claimed)
        _optional(self.started, lambda value: check_timestamp("started", value))
        _optional(self.ended, lambda value: check_timestamp("ended", value))
        if self.end_reason is not None and self.end_reason not in END_REASONS:
            raise InvalidValue(f"end_reason must be one of {', '.join(END_REASONS)}")
        _optional(self.ended_by, lambda value: _actor("ended_by", value))
        _optional(self.cost_usd, check_cost)
        _optional(self.question, check_question)
        _optional(self.note, check_note)
        self._check_consistency()

    @property
    def is_open(self) -> bool:
        return self.state in OPEN_STATES

    def _check_consistency(self) -> None:
        """Which values a run of each state has (design, decision 1)."""
        ending = (self.ended, self.end_reason, self.ended_by)
        if self.state == "claimed" and self.started is not None:
            raise InvalidValue("a claimed run has no started")
        if self.state == "running" and self.started is None:
            raise InvalidValue("a running run has started")
        if self.is_open:
            if any(value is not None for value in ending):
                raise InvalidValue("an open run has no ended, end_reason or ended_by")
            if self.note is not None or self.cost_usd is not None:
                raise InvalidValue("an open run has no note or cost_usd")
        elif any(value is None for value in ending):
            raise InvalidValue("an ended run has ended, end_reason and ended_by")
        if self.question is not None and self.state != "needs-input":
            raise InvalidValue("only a needs-input run has a question")
        if self.end_reason == "card-moved" and self.state != "failed":
            raise InvalidValue("end_reason card-moved goes only with state failed")


def parse_run(data: object) -> Run:
    """A run from parsed JSON: exactly the eighteen keys, each value valid."""
    if not isinstance(data, Mapping):
        raise InvalidValue("a run must be a JSON object")
    keys = set(data)
    if keys != set(RUN_KEYS):
        missing = sorted(set(RUN_KEYS) - keys)
        extra = sorted(str(key) for key in keys - set(RUN_KEYS))
        problem = f"has no key {missing[0]}" if missing else f"has the key {extra[0]}"
        raise InvalidValue(f"a run {problem}")
    values = dict(data)
    state = values["state"]
    if not isinstance(state, str) or state not in RUN_STATES:
        raise InvalidValue(f"state must be one of {', '.join(RUN_STATES)}")
    reason = values["end_reason"]
    if reason is not None and not (isinstance(reason, str) and reason in END_REASONS):
        raise InvalidValue(f"end_reason must be one of {', '.join(END_REASONS)}")
    return Run(**values)


def run_json(run: Run) -> dict[str, Any]:
    """A run as the API returns it, keys in the contract's order."""
    return {key: getattr(run, key) for key in RUN_KEYS}


def run_summary(run: Run) -> dict[str, Any]:
    """The seven keys a card's `run` (and a `run-exists` refusal's) holds."""
    return {key: getattr(run, key) for key in SUMMARY_KEYS}


# Reports


def check_report(state: str, note: object, cost_usd: object, question: object) -> None:
    """The body rules of a report that depend on its state (all 400s).

    `note` and `cost_usd` come only with an outcome, `question` only with
    `needs-input`. `None` is "not given".
    """
    if state not in REPORT_STATES:
        raise InvalidValue(f"state must be one of {', '.join(REPORT_STATES)}")
    if state == "running":
        for name, value in (("note", note), ("cost_usd", cost_usd)):
            if value is not None:
                raise InvalidValue(f"{name} is given only with an outcome")
    if question is not None and state != "needs-input":
        raise InvalidValue("question is given only with needs-input")
    _optional(note, check_note)
    _optional(cost_usd, check_cost)
    _optional(question, check_question)


def may_report(run: Run, actor: str, state: str, kind: ActorKind) -> bool:
    """The reporter rule (design, decision 2), names compared exactly.

    The claimer and the run's reporter may report anything; for `failed`, so may
    any actor that counts as owner or dispatcher (`kind`, under the board's
    current workflow), which is how a stuck run is cleared.
    """
    if actor == run.claimed_by:
        return True
    if run.reporter is not None and actor == run.reporter:
        return True
    return state == "failed" and kind in ("owner", "dispatcher")


# A card's runs


@dataclass(frozen=True)
class Claim:
    """What a new run is made from, besides the card's own values."""

    board: str
    card: str
    lane: str
    lane_revision: int
    skill: str | None
    runner: str | None
    claimed_by: str
    reporter: str | None
    claimed: str


@dataclass(frozen=True)
class RunHistory:
    """A card's runs in id order, and the number of the next one.

    Every method that changes something returns a new history; the runs tuple is
    never changed in place, so a history the store holds stays as it was until
    the store is given the new one.
    """

    runs: tuple[Run, ...] = ()
    next_number: int = 1
    # Derived once per history: the run of each visit (`lane_revision`).
    _by_visit: dict[int, Run] = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        by_visit: dict[int, Run] = {}
        previous = 0
        for run in self.runs:
            number = run_number(run.id)
            if number <= previous:
                raise InvalidValue(f"run ids must increase: {run.id} after r{previous}")
            previous = number
            if run.lane_revision in by_visit:
                raise InvalidValue(
                    f"two runs ({by_visit[run.lane_revision].id} and {run.id}) have "
                    f"lane_revision {run.lane_revision}"
                )
            by_visit[run.lane_revision] = run
        if self.next_number <= previous:
            raise InvalidValue("next_number must be above every run id")
        if len(self.runs) > MAX_RUNS:
            raise InvalidValue(f"a card holds at most {MAX_RUNS} runs")
        object.__setattr__(self, "_by_visit", by_visit)

    @classmethod
    def of(cls, runs: tuple[Run, ...]) -> RunHistory:
        """A history whose next id is one above the highest it holds."""
        highest = max((run_number(run.id) for run in runs), default=0)
        return cls(runs=runs, next_number=highest + 1)

    @property
    def next_id(self) -> str:
        return f"r{self.next_number}"

    @cached_property
    def open_run(self) -> Run | None:
        """The open run, if any. There is at most one: see `check_against_card`."""
        return next((run for run in reversed(self.runs) if run.is_open), None)

    @property
    def is_full(self) -> bool:
        return len(self.runs) >= MAX_RUNS

    def run_for(self, lane_revision: int) -> Run | None:
        """The run of the visit that started at `lane_revision`, open or ended."""
        return self._by_visit.get(lane_revision)

    def get(self, run_id: str) -> Run | None:
        return next((run for run in self.runs if run.id == run_id), None)

    def newest_first(self) -> list[Run]:
        return list(reversed(self.runs))

    def claim(self, claim: Claim) -> tuple[RunHistory, Run]:
        """A new `claimed` run for the claim's visit.

        Refused with `run-exists` when the visit already has a run, whatever its
        state, and `runs-full` at the limit. The service checks these first, in
        the order of checks; they are repeated here so no caller can break them.
        """
        existing = self.run_for(claim.lane_revision)
        if existing is not None:
            raise RunRefusal(
                RUN_EXISTS,
                f"{claim.card} already has run {existing.id} ({existing.state}) "
                f"for this visit to {claim.lane}, at lane_revision "
                f"{claim.lane_revision}; another attempt needs a new visit",
                existing,
            )
        if self.is_full:
            raise RunRefusal(
                RUNS_FULL, f"{claim.card} already holds {MAX_RUNS} runs, the most"
            )
        run = Run(
            id=self.next_id,
            board=claim.board,
            card=claim.card,
            lane=claim.lane,
            lane_revision=claim.lane_revision,
            state="claimed",
            skill=claim.skill,
            runner=claim.runner,
            claimed_by=claim.claimed_by,
            reporter=claim.reporter,
            claimed=claim.claimed,
        )
        return self._with(run, number=self.next_number + 1), run

    def report(
        self,
        run_id: str,
        state: str,
        *,
        actor: str,
        at: str,
        note: str | None = None,
        cost_usd: float | None = None,
        question: str | None = None,
    ) -> tuple[RunHistory, Run, bool]:
        """The history after a report, the run after it, and whether it changed.

        `running` comes only from `claimed`; on a `running` run it changes
        nothing. An outcome ends an open run. A report on an ended run is
        refused with `run-ended`.
        """
        check_report(state, note, cost_usd, question)
        run = self.get(run_id)
        if run is None:
            raise InvalidValue(f"the card has no run {run_id}")
        if not run.is_open:
            raise RunRefusal(
                RUN_ENDED,
                f"run {run.id} has ended ({run.state}) and is never reopened; "
                "another attempt is a new run in a new visit to the lane",
            )
        if state == "running":
            if run.state == "running":
                return self, run, False
            changed = replace(run, state="running", started=at)
        else:
            changed = replace(
                run,
                state=cast(RunState, state),
                ended=at,
                end_reason="reported",
                ended_by=actor,
                note=note,
                cost_usd=cost_usd,
                question=question,
            )
        return self._with(changed), changed, True

    def end_for_move(self, actor: str, at: str) -> tuple[RunHistory, Run] | None:
        """End the open run because the card leaves its lane; None if none is open."""
        run = self.open_run
        if run is None:
            return None
        ended = replace(
            run, state="failed", ended=at, end_reason="card-moved", ended_by=actor
        )
        return self._with(ended), ended

    def check_against_card(self, lane: str, lane_revision: int) -> None:
        """The start rule: every open run belongs to the card's current visit."""
        for run in self.runs:
            if run.is_open and (run.lane, run.lane_revision) != (lane, lane_revision):
                raise InvalidValue(
                    f"run {run.id} is open in {run.lane} at lane_revision "
                    f"{run.lane_revision}, but the card is in {lane} at "
                    f"lane_revision {lane_revision}"
                )

    def _with(self, run: Run, number: int | None = None) -> RunHistory:
        """A new history with `run` added, or put in place of its old version."""
        runs = tuple(item for item in self.runs if item.id != run.id)
        ordered = tuple(sorted((*runs, run), key=lambda item: run_number(item.id)))
        return RunHistory(
            runs=ordered,
            next_number=self.next_number if number is None else number,
        )


EMPTY_HISTORY = RunHistory()
