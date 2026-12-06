"""The moves an actor may make from a card's lane, from the board's workflow
(design decision 12, "Which moves are listed" in the `mcp-tools` spec).

This reflects the workflow's rules, not the moment: the server still judges
every move.
"""

from typing import Any

from kaban_client.errors import UnexpectedAnswer
from kaban_client.shapes import JsonObject

_DEFAULT_ACTORS: dict[str, list[str]] = {
    "owner": ["owner"],
    "dispatcher": ["dispatcher"],
}


def actor_kind(actor: str, workflow: JsonObject) -> str:
    """`owner` or `dispatcher` when the workflow lists exactly that name for
    the kind (defaulting omitted `actors` / omitted kinds to `owner` and
    `dispatcher`), else `agent`."""
    actors = workflow.get("actors")
    if actors is None:
        actors_map: dict[str, Any] = _DEFAULT_ACTORS
    elif isinstance(actors, dict):
        actors_map = actors
    else:
        raise UnexpectedAnswer("the workflow's actors are not an object", 200)
    for kind in ("owner", "dispatcher"):
        raw = actors_map.get(kind)
        names = _DEFAULT_ACTORS[kind] if raw is None else raw
        if not isinstance(names, list):
            raise UnexpectedAnswer("the workflow's actors are not lists", 200)
        if actor in names:
            return kind
    return "agent"


def _lanes(workflow: JsonObject) -> list[JsonObject]:
    lanes = workflow.get("lanes")
    if not isinstance(lanes, list) or not all(
        isinstance(item, dict) and isinstance(item.get("slug"), str) for item in lanes
    ):
        raise UnexpectedAnswer("the workflow's lanes are not readable", 200)
    return lanes


def _transitions(workflow: JsonObject) -> list[JsonObject]:
    transitions = workflow.get("transitions")
    if transitions is None:
        return []
    if not isinstance(transitions, list) or not all(
        isinstance(item, dict)
        and isinstance(item.get("from"), str)
        and isinstance(item.get("to"), str)
        and isinstance(item.get("by"), list)
        for item in transitions
    ):
        raise UnexpectedAnswer("the workflow's transitions are not readable", 200)
    return transitions


def _outcome_targets(workflow: JsonObject, lane: Any) -> set[str]:
    outcomes = workflow.get("outcomes")
    if outcomes is None:
        return set()
    if not isinstance(outcomes, dict):
        raise UnexpectedAnswer("the workflow's outcomes are not readable", 200)
    if not isinstance(lane, str):
        return set()
    lane_outcomes = outcomes.get(lane)
    if lane_outcomes is None:
        return set()
    if not isinstance(lane_outcomes, dict):
        raise UnexpectedAnswer("the workflow's outcomes are not readable", 200)
    targets: set[str] = set()
    for name in ("done", "needs-input", "failed"):
        target = lane_outcomes.get(name)
        if target is None:
            continue
        if not isinstance(target, str):
            raise UnexpectedAnswer("the workflow's outcomes are not readable", 200)
        targets.add(target)
    return targets


def allowed_moves(
    board: str, card: JsonObject, workflow: JsonObject, actor: str
) -> JsonObject:
    """The answer of `allowed_moves`: the card's place, the actor, its kind,
    and the lanes it may move the card to, in board order."""
    lane: Any = card.get("lane")
    previous: Any = card.get("previous_lane")
    lanes = _lanes(workflow)
    transitions = _transitions(workflow)
    kind = actor_kind(actor, workflow)
    every = kind == "owner" and any(item["slug"] == lane for item in lanes)
    targets: set[str] = set()
    if not every:
        if kind == "dispatcher":
            targets.update(_outcome_targets(workflow, lane))
        for transition in transitions:
            if transition["from"] not in (lane, "*") or kind not in transition["by"]:
                continue
            to = transition["to"]
            if to == "*":
                every = True
            elif to == "@previous":
                if isinstance(previous, str):
                    targets.add(previous)
            else:
                targets.add(to)
    moves = [
        {
            "lane": item["slug"],
            "name": item.get("name") if item.get("name") is not None else item["slug"],
            "kind": item.get("kind"),
        }
        for item in lanes
        if item["slug"] != lane and (every or item["slug"] in targets)
    ]
    return {
        "board": board,
        "card": card.get("id"),
        "lane": lane,
        "previous_lane": previous,
        "revision": card.get("revision"),
        "lane_revision": card.get("lane_revision"),
        "actor": actor,
        "kind": kind,
        "moves": moves,
    }
