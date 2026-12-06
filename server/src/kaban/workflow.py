"""A board's workflow: its lanes, start lane, allowed moves and kinds of actor.

A workflow arrives as plain JSON-like data (mappings, lists and strings), from a
request or from a board's `workflow.yaml`. `parse_workflow` is the one place
where every rule of a definition is checked, so a request and a file can never
disagree about what is valid. No Pydantic here: the storage layer uses this too.
"""

import enum
import fnmatch
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from functools import partial
from typing import Any, Literal, cast, get_args

from kaban.lanes import (
    LANE_SLUG_MAX,
    LANE_SLUG_MIN,
    LANES,
    RESERVED_LANE_SLUGS,
    is_lane_slug,
)
from kaban.models import InvalidValue, check_actor
from kaban.text import check_single_line

LaneKind = Literal["queue", "agent", "gate", "waiting", "done"]
LANE_KINDS: tuple[str, ...] = get_args(LaneKind)
Display = Literal["column", "rail"]
DISPLAYS: tuple[str, ...] = get_args(Display)
ActorKind = Literal["owner", "dispatcher", "agent"]
ACTOR_KINDS: tuple[str, ...] = get_args(ActorKind)

EVERY_LANE = "*"  # as `from` or `to`: any lane of the workflow
PREVIOUS_LANE = "@previous"  # as `to` only: the card's `previous_lane`

MIN_LANES = 2
MAX_LANES = 20
MAX_TRANSITIONS = 200
MAX_NAMES_PER_KIND = 50
MAX_LANE_NAME = 40
MAX_SKILL_OR_RUNNER = 100
MAX_SKILL_ROUTES = 50
MAX_CARD_TYPE_PATTERN = 100
MAX_ACTOR_NAME = 100
# Every length is counted in code points (Python's `len` of a `str`), not in
# bytes: 40 emoji are a valid lane name although they take 160 bytes.

DEFAULT_OWNERS: tuple[str, ...] = ("owner",)
DEFAULT_DISPATCHERS: tuple[str, ...] = ("dispatcher",)


@dataclass(frozen=True)
class SkillRoute:
    """One `skills_by_type` route: skill and optional runner override."""

    skill: str
    runner: str | None = None


@dataclass(frozen=True)
class LaneDef:
    slug: str
    name: str
    kind: LaneKind
    display: Display = "column"
    skill: str | None = None  # stored and returned, never interpreted
    runner: str | None = None  # stored and returned, never interpreted
    skills_by_type: tuple[tuple[str, SkillRoute], ...] = ()

    def resolve_skill_runner(
        self, card_type: str | None
    ) -> tuple[str | None, str | None]:
        """Resolve `(skill, runner)` for `card_type`: exact, glob, or lane defaults."""
        if card_type and self.skills_by_type:
            for pattern, route in self.skills_by_type:
                if pattern == card_type:
                    return (
                        route.skill,
                        route.runner if route.runner is not None else self.runner,
                    )
            for pattern, route in self.skills_by_type:
                if fnmatch.fnmatchcase(card_type, pattern):
                    return (
                        route.skill,
                        route.runner if route.runner is not None else self.runner,
                    )
        return (self.skill, self.runner)


@dataclass(frozen=True)
class Transition:
    # `from` is a Python keyword, so the fields are named for what they are.
    source: str  # a lane slug or EVERY_LANE
    target: str  # a lane slug, EVERY_LANE or PREVIOUS_LANE
    by: tuple[ActorKind, ...]


OUTCOME_NAMES: tuple[str, ...] = ("done", "needs-input", "failed")


@dataclass(frozen=True)
class LaneOutcomes:
    """For one `agent` lane: the lane a card goes to after each outcome of a run.

    Stored, validated and returned; the server never acts on it.
    """

    done: str | None = None
    needs_input: str | None = None
    failed: str | None = None

    def targets(self) -> tuple[tuple[str, str | None], ...]:
        """Each outcome's name with its target, in the contract's order."""
        return (
            ("done", self.done),
            ("needs-input", self.needs_input),
            ("failed", self.failed),
        )


# Aging limits (the `overview` spec): a duration is a whole number from 1,
# without leading zeros, and one unit; at most 365 days.
DURATION_UNITS: dict[str, int] = {"m": 60, "h": 3_600, "d": 86_400}
MAX_DURATION_SECONDS = 365 * 86_400
_DURATION = re.compile(r"^[1-9][0-9]*[mhd]$")
AGING_NAMES: tuple[str, ...] = ("stuck_after", "run_stuck_after")


def duration_seconds(text: str) -> int:
    """The seconds of a duration that `parse_duration` accepted."""
    return int(text[:-1]) * DURATION_UNITS[text[-1]]


def parse_duration(path: str, data: object) -> str:
    """A duration such as `2d`, `4h` or `90m`, returned exactly as given.

    Raises `InvalidValue` naming `path` for anything else: a number, another
    unit, a leading zero, a space, or more than 365 days.
    """
    if (
        not isinstance(data, str)
        or _DURATION.fullmatch(data) is None
        # A huge number of digits is refused before it is turned into an int.
        or len(data) > 10
        or duration_seconds(data) > MAX_DURATION_SECONDS
    ):
        raise InvalidValue(
            f"{path} must be a whole number from 1 followed by m, h or d (minutes, "
            'hours or days), at most 365 days, as in "2d"'
        )
    return data


@dataclass(frozen=True)
class LaneAging:
    """For one lane: how long a card may stay in it, and (for an `agent` lane)
    how long a run may stay open in it, before the overview counts it stuck.

    Each is a duration as given (`"2d"`) or None. Stored, validated and
    returned; nothing but the overview reads it.
    """

    stuck_after: str | None = None
    run_stuck_after: str | None = None

    @property
    def stuck_after_seconds(self) -> int | None:
        return None if self.stuck_after is None else duration_seconds(self.stuck_after)

    @property
    def run_stuck_after_seconds(self) -> int | None:
        if self.run_stuck_after is None:
            return None
        return duration_seconds(self.run_stuck_after)

    def limits(self) -> tuple[tuple[str, str | None], ...]:
        """Each limit's name with its duration, in the contract's order."""
        return (
            ("stuck_after", self.stuck_after),
            ("run_stuck_after", self.run_stuck_after),
        )


class MoveCheck(enum.Enum):
    """What the workflow says about a move from one lane to another."""

    ALLOWED = "allowed"
    NO_TRANSITION = "no transition"  # 409: not from where the card is now
    WRONG_KIND = "wrong kind"  # 403: allowed, but not for this kind of actor


@dataclass(frozen=True)
class Workflow:
    """A valid definition. Build one with `parse_workflow`, which checks the rules."""

    start: str
    lanes: tuple[LaneDef, ...]
    transitions: tuple[Transition, ...]
    owners: tuple[str, ...] = ()
    dispatchers: tuple[str, ...] = ()
    # Per `agent` lane, in the order given: where each outcome of a run leads.
    outcomes: tuple[tuple[str, LaneOutcomes], ...] = ()
    # Per lane, in the order given: its aging limits. A lane with none is left out.
    aging: tuple[tuple[str, LaneAging], ...] = ()

    @property
    def slugs(self) -> tuple[str, ...]:
        return tuple(lane.slug for lane in self.lanes)

    def has_lane(self, slug: str) -> bool:
        return slug in self.slugs

    def lane(self, slug: str) -> LaneDef | None:
        """The definition of the lane with this slug, if the workflow has one."""
        return next((lane for lane in self.lanes if lane.slug == slug), None)

    def aging_for(self, slug: str) -> LaneAging | None:
        """The aging limits of the lane with this slug, if it has any."""
        return next((limits for lane, limits in self.aging if lane == slug), None)

    def outcomes_for(self, slug: str) -> LaneOutcomes | None:
        """The outcome targets of the lane with this slug, if it has any."""
        return next((targets for lane, targets in self.outcomes if lane == slug), None)

    def target(self, lane: str, outcome: str) -> str | None:
        """The target lane for `outcome` in `lane`, or None if unset."""
        outcomes = self.outcomes_for(lane)
        if outcomes is None:
            return None
        for name, target in outcomes.targets():
            if name == outcome:
                return target
        return None

    def actor_kind(self, actor: str) -> ActorKind:
        """The kind an actor name counts as: listed names exactly, else `agent`.

        The name is whatever the client sent, so this catches mistakes (an agent
        moving its own card through a gate), not a client that lies.
        """
        if actor in self.owners:
            return "owner"
        if actor in self.dispatchers:
            return "dispatcher"
        return "agent"

    def _outcome_targets(self, slug: str) -> set[str]:
        """Non-unset outcome targets from `slug`, which imply dispatcher moves."""
        outcomes = self.outcomes_for(slug)
        if outcomes is None:
            return set()
        return {target for _, target in outcomes.targets() if target is not None}

    def check_move(
        self, lane: str, target: str, previous_lane: str | None, kind: ActorKind
    ) -> MoveCheck:
        """Whether a card in `lane` may go to `target`, by an actor of `kind`.

        Meant for a move to another lane: a move to the current lane is not a
        transition, and the service never asks. An `owner` may move a card
        between any two distinct lanes of the workflow. Otherwise, outcomes on
        an `agent` lane imply dispatcher moves to those targets, and "no rule
        matches" is answered before "wrong kind", so a move that exists for no
        non-owner rule is a 409 for dispatchers and agents.
        """
        if kind == "owner":
            if lane != target and self.has_lane(lane) and self.has_lane(target):
                return MoveCheck.ALLOWED
            return MoveCheck.NO_TRANSITION
        outcome_allows = target in self._outcome_targets(lane)
        matching = [
            row
            for row in self.transitions
            if row.source in (lane, EVERY_LANE)
            and _target_matches(row.target, target, previous_lane)
        ]
        if not matching and not outcome_allows:
            return MoveCheck.NO_TRANSITION
        if (kind == "dispatcher" and outcome_allows) or any(
            kind in row.by for row in matching
        ):
            return MoveCheck.ALLOWED
        return MoveCheck.WRONG_KIND


def _target_matches(row_target: str, target: str, previous_lane: str | None) -> bool:
    if row_target == PREVIOUS_LANE:
        return previous_lane is not None and target == previous_lane
    return row_target in (target, EVERY_LANE)


# Parsing


def parse_workflow(data: object) -> Workflow:
    """Check a definition in the request form and build the `Workflow`.

    Raises `InvalidValue` whose message starts with the path of the field at
    fault, such as `workflow.lanes[2].kind`, so a person can find it in a request
    or a file. Requests and files get the same messages: this is the only layer
    that judges a definition.
    """
    top = _mapping("workflow", data, required=("start", "lanes"))
    _only_keys(
        "workflow",
        top,
        ("start", "lanes", "transitions", "actors", "outcomes", "aging"),
    )
    lanes = _parse_lanes(top["lanes"])
    slugs = tuple(lane.slug for lane in lanes)
    start = _string("workflow.start", top["start"])
    if start not in slugs:
        raise InvalidValue("workflow.start must name a lane of the workflow")
    if next(lane for lane in lanes if lane.slug == start).kind == "done":
        raise InvalidValue("workflow.start must not be a lane of kind done")
    transitions = _parse_transitions(top.get("transitions"), slugs)
    owners, dispatchers = _parse_actors(top.get("actors"))
    workflow = Workflow(
        start=start,
        lanes=lanes,
        transitions=transitions,
        owners=owners,
        dispatchers=dispatchers,
    )
    # Last: an outcome's target is judged by the lanes and transitions above,
    # and an aging limit by the lanes' kinds.
    return replace(
        workflow,
        outcomes=_parse_outcomes(top.get("outcomes"), workflow),
        aging=_parse_aging(top.get("aging"), workflow),
    )


def _parse_lanes(data: object) -> tuple[LaneDef, ...]:
    items = _list("workflow.lanes", data)
    if not MIN_LANES <= len(items) <= MAX_LANES:
        raise InvalidValue(f"workflow.lanes must hold {MIN_LANES} to {MAX_LANES} lanes")
    lanes = tuple(
        _parse_lane(f"workflow.lanes[{index}]", item)
        for index, item in enumerate(items)
    )
    seen: set[str] = set()
    for index, lane in enumerate(lanes):
        if lane.slug in seen:
            raise InvalidValue(
                f"workflow.lanes[{index}].slug repeats the slug {lane.slug}"
            )
        seen.add(lane.slug)
    if not any(lane.kind == "done" for lane in lanes):
        raise InvalidValue("workflow.lanes must include a lane of kind done")
    return lanes


def _parse_lane(path: str, data: object) -> LaneDef:
    lane = _mapping(path, data, required=("slug", "kind"))
    _only_keys(
        path,
        lane,
        ("slug", "name", "kind", "display", "skill", "runner", "skills_by_type"),
    )
    slug = _slug(f"{path}.slug", lane["slug"])
    raw_name = lane.get("name")
    name = slug if raw_name is None else _text(f"{path}.name", raw_name, MAX_LANE_NAME)
    kind = cast(LaneKind, _one_of(f"{path}.kind", lane["kind"], LANE_KINDS))
    display: Display = "column"
    if lane.get("display") is not None:
        display = cast(Display, _one_of(f"{path}.display", lane["display"], DISPLAYS))
    raw_routes = lane.get("skills_by_type")
    if raw_routes is not None and kind != "agent":
        raise InvalidValue(
            f"{path}.skills_by_type may be set only for a lane of kind agent"
        )
    return LaneDef(
        slug=slug,
        name=name,
        kind=kind,
        display=display,
        skill=_optional_text(f"{path}.skill", lane.get("skill")),
        runner=_optional_text(f"{path}.runner", lane.get("runner")),
        skills_by_type=_parse_skills_by_type(f"{path}.skills_by_type", raw_routes),
    )


def _parse_skills_by_type(
    path: str, data: object
) -> tuple[tuple[str, SkillRoute], ...]:
    """Per-type skill routing on an `agent` lane; left out or null is none."""
    if data is None:
        return ()
    routes = _mapping(path, data, required=())
    if len(routes) > MAX_SKILL_ROUTES:
        raise InvalidValue(f"{path} must hold at most {MAX_SKILL_ROUTES} entries")
    parsed: list[tuple[str, SkillRoute]] = []
    for pattern, raw_route in routes.items():
        entry_path = f"{path}.{pattern}" if pattern else path
        _text(entry_path, pattern, MAX_CARD_TYPE_PATTERN)
        if isinstance(raw_route, str):
            skill = _text(entry_path, raw_route, MAX_SKILL_OR_RUNNER)
            parsed.append((pattern, SkillRoute(skill=skill)))
        elif isinstance(raw_route, Mapping):
            route_map = _mapping(entry_path, raw_route, required=("skill",))
            _only_keys(entry_path, route_map, ("skill", "runner"))
            skill = _text(
                f"{entry_path}.skill", route_map["skill"], MAX_SKILL_OR_RUNNER
            )
            runner = _optional_text(f"{entry_path}.runner", route_map.get("runner"))
            parsed.append((pattern, SkillRoute(skill=skill, runner=runner)))
        else:
            raise InvalidValue(f"{entry_path} must be a string or an object")
    return tuple(parsed)


def _optional_text(path: str, data: object) -> str | None:
    """A skill or runner name: left out or null is unset."""
    return None if data is None else _text(path, data, MAX_SKILL_OR_RUNNER)


def _parse_transitions(data: object, slugs: tuple[str, ...]) -> tuple[Transition, ...]:
    if data is None:
        return ()
    items = _list("workflow.transitions", data)
    if len(items) > MAX_TRANSITIONS:
        raise InvalidValue(
            f"workflow.transitions must hold at most {MAX_TRANSITIONS} moves"
        )
    transitions: list[Transition] = []
    seen: set[tuple[str, str]] = set()
    for index, item in enumerate(items):
        path = f"workflow.transitions[{index}]"
        row = _parse_transition(path, item, slugs)
        if (row.source, row.target) in seen:
            raise InvalidValue(
                f"{path} repeats the move from {row.source} to {row.target}"
            )
        seen.add((row.source, row.target))
        transitions.append(row)
    return tuple(transitions)


def _parse_transition(path: str, data: object, slugs: tuple[str, ...]) -> Transition:
    row = _mapping(path, data, required=("from", "to", "by"))
    _only_keys(path, row, ("from", "to", "by"))
    source = _string(f"{path}.from", row["from"])
    if source != EVERY_LANE and source not in slugs:
        raise InvalidValue(f'{path}.from must be a lane of the workflow or "*"')
    target = _string(f"{path}.to", row["to"])
    if target not in (EVERY_LANE, PREVIOUS_LANE) and target not in slugs:
        raise InvalidValue(
            f'{path}.to must be a lane of the workflow, "*" or "@previous"'
        )
    # `"*"` to `"*"` is allowed: "between any two different lanes".
    if source == target and source != EVERY_LANE:
        raise InvalidValue(f"{path} must not lead from a lane to itself")
    by = _list(f"{path}.by", row["by"])
    if not by:
        raise InvalidValue(f"{path}.by must name at least one kind of actor")
    kinds = tuple(
        cast(ActorKind, _one_of(f"{path}.by[{position}]", kind, ACTOR_KINDS))
        for position, kind in enumerate(by)
    )
    if len(set(kinds)) != len(kinds):
        raise InvalidValue(f"{path}.by must not repeat a kind of actor")
    return Transition(source=source, target=target, by=kinds)


def _parse_actors(data: object) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """The names listed as owner and as dispatcher.

    When `actors` or one of its keys is left out or null, it defaults to
    `("owner",)` / `("dispatcher",)`. An explicit empty list stays empty.
    """
    if data is None:
        return DEFAULT_OWNERS, DEFAULT_DISPATCHERS
    actors = _mapping("workflow.actors", data, required=())
    # There is no `agent` list: every name not listed already counts as agent.
    _only_keys("workflow.actors", actors, ("owner", "dispatcher"))
    raw_owners = actors.get("owner")
    raw_dispatchers = actors.get("dispatcher")
    owners = (
        DEFAULT_OWNERS
        if raw_owners is None
        else _names("workflow.actors.owner", raw_owners)
    )
    dispatchers = (
        DEFAULT_DISPATCHERS
        if raw_dispatchers is None
        else _names("workflow.actors.dispatcher", raw_dispatchers)
    )
    seen: set[str] = set()
    for path, names in (
        ("workflow.actors.owner", owners),
        ("workflow.actors.dispatcher", dispatchers),
    ):
        for name in names:
            if name in seen:
                raise InvalidValue(f"{path} repeats the name {name}")
            seen.add(name)
    return owners, dispatchers


def _parse_outcomes(
    data: object, workflow: Workflow
) -> tuple[tuple[str, LaneOutcomes], ...]:
    """Per `agent` lane, the lane each outcome leads to; left out or null is none.

    Each target must be another lane of the workflow, and automatically implies
    an allowed dispatcher move from the agent lane. A lane whose outcomes are
    all unset is left out, so the request form and the full form say the same
    thing.
    """
    if data is None:
        return ()
    outcomes = _mapping("workflow.outcomes", data, required=())
    parsed: list[tuple[str, LaneOutcomes]] = []
    for slug, value in outcomes.items():
        path = f"workflow.outcomes.{slug}"
        lane = workflow.lane(slug)
        if lane is None or lane.kind != "agent":
            raise InvalidValue(f"{path} must name a lane of kind agent")
        targets = _mapping(path, value, required=())
        _only_keys(path, targets, OUTCOME_NAMES)
        for outcome in OUTCOME_NAMES:
            _check_outcome_target(
                f"{path}.{outcome}", targets.get(outcome), slug, workflow
            )
        lane_outcomes = LaneOutcomes(
            done=targets.get("done"),
            needs_input=targets.get("needs-input"),
            failed=targets.get("failed"),
        )
        if any(target is not None for _, target in lane_outcomes.targets()):
            parsed.append((slug, lane_outcomes))
    return tuple(parsed)


def _parse_aging(data: object, workflow: Workflow) -> tuple[tuple[str, LaneAging], ...]:
    """Per lane, its aging limits; left out or null is none.

    The lane must exist; `stuck_after` is not for a `done` lane and
    `run_stuck_after` only for an `agent` lane. A lane whose limits are both
    unset is left out, so the request form and the full form say the same.
    """
    if data is None:
        return ()
    aging = _mapping("workflow.aging", data, required=())
    parsed: list[tuple[str, LaneAging]] = []
    for slug, value in aging.items():
        path = f"workflow.aging.{slug}"
        lane = workflow.lane(slug)
        if lane is None:
            raise InvalidValue(f"{path} must name a lane of the workflow")
        limits = _mapping(path, value, required=())
        _only_keys(path, limits, AGING_NAMES)
        durations = {
            name: None
            if limits.get(name) is None
            else parse_duration(f"{path}.{name}", limits[name])
            for name in AGING_NAMES
        }
        if durations["stuck_after"] is not None and lane.kind == "done":
            raise InvalidValue(
                f"{path}.stuck_after must not be set for a lane of kind done"
            )
        if durations["run_stuck_after"] is not None and lane.kind != "agent":
            raise InvalidValue(
                f"{path}.run_stuck_after may be set only for a lane of kind agent"
            )
        lane_aging = LaneAging(**durations)
        if any(duration is not None for _, duration in lane_aging.limits()):
            parsed.append((slug, lane_aging))
    return tuple(parsed)


def _check_outcome_target(
    path: str, data: object, lane: str, workflow: Workflow
) -> None:
    if data is None:
        return
    target = _string(path, data)
    if not workflow.has_lane(target):
        raise InvalidValue(f"{path} must name a lane of the workflow")
    if target == lane:
        raise InvalidValue(f"{path} must not be the lane {lane} itself")


def _names(path: str, data: object) -> tuple[str, ...]:
    if data is None:
        return ()
    items = _list(path, data)
    if len(items) > MAX_NAMES_PER_KIND:
        raise InvalidValue(f"{path} must hold at most {MAX_NAMES_PER_KIND} names")
    names: list[str] = []
    for index, item in enumerate(items):
        name = _string(f"{path}[{index}]", item)
        _with_path(f"{path}[{index}]", partial(check_actor, name))
        if len(name) > MAX_ACTOR_NAME:
            raise InvalidValue(
                f"{path}[{index}] must be at most {MAX_ACTOR_NAME} characters"
            )
        names.append(name)
    return tuple(names)


# Small checks that name the field at fault


def _with_path(path: str, check: Callable[[], object]) -> None:
    """Run a check whose message names a generic field; name the real path."""
    try:
        check()
    except ValueError as error:
        message = str(error).removeprefix("actor ")
        raise InvalidValue(f"{path} {message}") from None


def _mapping(path: str, data: object, required: tuple[str, ...]) -> Mapping[str, Any]:
    if not isinstance(data, Mapping) or not all(isinstance(key, str) for key in data):
        raise InvalidValue(f"{path} must be an object")
    for key in required:
        if key not in data:
            raise InvalidValue(f"{path}.{key} is required")
    return data


def _only_keys(path: str, data: Mapping[str, Any], allowed: tuple[str, ...]) -> None:
    """Refuse any key the format does not define, whatever its value, null too."""
    unknown = sorted(set(data) - set(allowed))
    if unknown:
        raise InvalidValue(f"{path}.{unknown[0]} is not allowed")


def _list(path: str, data: object) -> list[object]:
    if not isinstance(data, list | tuple):
        raise InvalidValue(f"{path} must be a list")
    return list(data)


def _string(path: str, data: object) -> str:
    if not isinstance(data, str):
        raise InvalidValue(f"{path} must be a string")
    return data


def _text(path: str, data: object, longest: int) -> str:
    """A non-blank single line of at most `longest` characters."""
    value = _string(path, data)
    _with_path(path, lambda: check_single_line(value))
    if len(value) > longest:
        raise InvalidValue(f"{path} must be at most {longest} characters")
    return value


def _slug(path: str, data: object) -> str:
    value = _string(path, data)
    if value in RESERVED_LANE_SLUGS:
        raise InvalidValue(f"{path} must not be {value}")
    if not is_lane_slug(value):
        raise InvalidValue(
            f"{path} must be {LANE_SLUG_MIN} to {LANE_SLUG_MAX} lowercase letters "
            "or digits, in words joined by single hyphens, starting with a letter"
        )
    return value


def _one_of(path: str, data: object, choices: tuple[str, ...]) -> str:
    if not isinstance(data, str) or data not in choices:
        raise InvalidValue(f"{path} must be one of {', '.join(choices)}")
    return data


# The two forms


def workflow_json(workflow: Workflow) -> dict[str, Any]:
    """The full form the API returns: every key present, unset values null."""
    return {
        "start": workflow.start,
        "lanes": [
            {
                "slug": lane.slug,
                "name": lane.name,
                "kind": lane.kind,
                "display": lane.display,
                "skill": lane.skill,
                "runner": lane.runner,
                "skills_by_type": (
                    {
                        pat: {"skill": route.skill, "runner": route.runner}
                        for pat, route in lane.skills_by_type
                    }
                    if lane.skills_by_type
                    else None
                ),
            }
            for lane in workflow.lanes
        ],
        "transitions": [_transition_data(row) for row in workflow.transitions],
        "actors": {
            "owner": list(workflow.owners),
            "dispatcher": list(workflow.dispatchers),
        },
        "outcomes": {
            slug: dict(lane_outcomes.targets())
            for slug, lane_outcomes in workflow.outcomes
        },
        "aging": {slug: dict(limits.limits()) for slug, limits in workflow.aging},
    }


def workflow_data(workflow: Workflow) -> dict[str, Any]:
    """The request form, as short as it can be: what the file holds.

    Lane `name` is left out when it equals `slug`; `display` when it is
    `column`; `skill`, `runner`, and `skills_by_type` when unset; `transitions`
    when empty; actor lists (and `actors` itself) when they equal the defaults;
    unset outcomes, and `outcomes` itself when there are none; the same for
    `aging`.
    """
    lanes: list[dict[str, Any]] = []
    for lane in workflow.lanes:
        item: dict[str, Any] = {"slug": lane.slug}
        if lane.name != lane.slug:
            item["name"] = lane.name
        item["kind"] = lane.kind
        if lane.display != "column":
            item["display"] = lane.display
        if lane.skill is not None:
            item["skill"] = lane.skill
        if lane.runner is not None:
            item["runner"] = lane.runner
        if lane.skills_by_type:
            item["skills_by_type"] = {
                pat: (
                    route.skill
                    if route.runner is None
                    else {"skill": route.skill, "runner": route.runner}
                )
                for pat, route in lane.skills_by_type
            }
        lanes.append(item)
    data: dict[str, Any] = {
        "start": workflow.start,
        "lanes": lanes,
    }
    if workflow.transitions:
        data["transitions"] = [_transition_data(row) for row in workflow.transitions]
    actors = {
        kind: list(names)
        for kind, names, default in (
            ("owner", workflow.owners, DEFAULT_OWNERS),
            ("dispatcher", workflow.dispatchers, DEFAULT_DISPATCHERS),
        )
        if names != default
    }
    if actors:
        data["actors"] = actors
    outcomes = {
        slug: {name: target for name, target in lane_outcomes.targets() if target}
        for slug, lane_outcomes in workflow.outcomes
    }
    if outcomes:
        data["outcomes"] = outcomes
    aging = {
        slug: {name: value for name, value in limits.limits() if value is not None}
        for slug, limits in workflow.aging
    }
    if aging:
        data["aging"] = aging
    return data


def _transition_data(row: Transition) -> dict[str, Any]:
    return {"from": row.source, "to": row.target, "by": list(row.by)}


# The default workflow: eight lanes (collapsible Backlog rail on the left, six
# columns, collapsible Archive rail on the right), every move allowed to every
# actor. It goes through the same parser as any other definition, so it cannot
# be invalid.
_DEFAULT_LANES: tuple[tuple[str, str, str], ...] = (
    ("Backlog", "queue", "rail"),
    ("Inbox", "queue", "column"),
    ("Propose", "agent", "column"),
    ("Approve", "gate", "column"),
    ("Implement", "agent", "column"),
    ("Verify", "gate", "column"),
    ("Needs input", "gate", "column"),
    ("Archive", "done", "rail"),
)

DEFAULT_WORKFLOW_DATA: dict[str, Any] = {
    "start": "inbox",
    "lanes": [
        {"slug": slug, "name": name, "kind": kind, "display": display}
        for slug, (name, kind, display) in zip(LANES, _DEFAULT_LANES, strict=True)
    ],
    "transitions": [
        {"from": EVERY_LANE, "to": EVERY_LANE, "by": ["owner", "dispatcher", "agent"]}
    ],
    "actors": {"owner": ["owner"], "dispatcher": ["dispatcher"]},
}

DEFAULT_WORKFLOW: Workflow = parse_workflow(DEFAULT_WORKFLOW_DATA)
