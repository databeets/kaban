"""The moves an actor may make from a card's lane, from the board's workflow
(design decision 12, "Which moves are listed" in the `mcp-tools` spec).

This reflects the workflow's rules, not the moment: the server still judges
every move.
"""

from typing import Any

from kaban_client.errors import UnexpectedAnswer
from kaban_client.shapes import JsonObject


def actor_kind(actor: str, workflow: JsonObject) -> str:
    """`owner` or `dispatcher` when the workflow lists exactly that name for
    the kind, else `agent`."""
    actors = workflow.get("actors")
    if not isinstance(actors, dict):
        raise UnexpectedAnswer("the workflow has no actors", 200)
    for kind in ("owner", "dispatcher"):
        names = actors.get(kind, [])
        if not isinstance(names, list):
            raise UnexpectedAnswer("the workflow's actors are not lists", 200)
        if actor in names:
            return kind
    return "agent"


def _transitions(workflow: JsonObject) -> list[JsonObject]:
    transitions = workflow.get("transitions")
    if not isinstance(transitions, list) or not all(
        isinstance(item, dict)
        and isinstance(item.get("from"), str)
        and isinstance(item.get("to"), str)
        and isinstance(item.get("by"), list)
        for item in transitions
    ):
        raise UnexpectedAnswer("the workflow's transitions are not readable", 200)
    return transitions


def allowed_moves(
    board: str, card: JsonObject, workflow: JsonObject, actor: str
) -> JsonObject:
    """The answer of `allowed_moves`: the card's place, the actor, its kind,
    and the lanes it may move the card to, in board order."""
    lane: Any = card.get("lane")
    previous: Any = card.get("previous_lane")
    kind = actor_kind(actor, workflow)
    every = False
    targets: set[str] = set()
    for transition in _transitions(workflow):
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
        {"lane": item["slug"], "name": item.get("name"), "kind": item.get("kind")}
        for item in workflow["lanes"]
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
