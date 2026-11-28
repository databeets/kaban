"""The argument checker and the tool schemas (task 4.1)."""

from typing import Any

import pytest

from kaban_mcp.schema import check, coerce, unknown_keywords
from kaban_mcp.tools import build_tools
from tests.mcphelp import make_session

OBJECT = {
    "type": "object",
    "properties": {
        "title": {"type": "string", "minLength": 1},
        "impact": {"type": "integer", "minimum": 1, "maximum": 3},
        "cost": {"type": "number", "minimum": 0, "maximum": 100000},
        "limit": {"type": "integer", "minimum": 0, "maximum": 500},
        "outcome": {"type": "string", "enum": ["done", "failed"]},
        "ids": {
            "type": "array",
            "items": {"type": "string", "minLength": 1},
            "uniqueItems": True,
        },
        "goal": {"type": ["string", "null"]},
    },
    "required": ["title"],
    "additionalProperties": False,
}


@pytest.mark.parametrize(
    ("value", "words"),
    [
        ({}, "title: required argument missing"),
        ({"title": "A", "colour": "red"}, "colour: unknown argument"),
        ({"title": 5}, "title: must be a string"),
        ({"title": ""}, "title: must not be empty"),
        ({"title": "A", "impact": 4}, "impact: must be an integer from 1 to 3"),
        ({"title": "A", "impact": 0}, "impact: must be an integer from 1 to 3"),
        ({"title": "A", "impact": "2"}, "impact: must be an integer from 1 to 3"),
        ({"title": "A", "impact": 1.5}, "impact: must be an integer"),
        ({"title": "A", "impact": True}, "impact: must be an integer"),
        ({"title": "A", "cost": -1}, "cost: must be a number from 0 to 100000"),
        ({"title": "A", "cost": 100001}, "cost: must be a number"),
        ({"title": "A", "cost": False}, "cost: must be a number"),
        ({"title": "A", "outcome": "Done"}, 'outcome: must be one of "done"'),
        ({"title": "A", "ids": ["a", "a"]}, "ids: must not hold the same value"),
        ({"title": "A", "ids": ["a", ""]}, "ids[1]: must not be empty"),
        ({"title": "A", "ids": "a"}, "ids: must be a list"),
        ({"title": "A", "goal": 3}, "goal: must be a string or null"),
    ],
)
def test_refusals_name_the_argument(value: Any, words: str) -> None:
    problem = check(value, OBJECT)
    assert problem is not None and problem.startswith(words), problem


@pytest.mark.parametrize(
    "value",
    [
        {"title": "A"},
        {"title": "A", "impact": 3, "cost": 0, "limit": 0},
        {"title": "A", "impact": 2.0, "cost": 0.25, "outcome": "done"},
        {"title": "A", "ids": [], "goal": None},
        {"title": "😀"},
    ],
)
def test_values_that_fit(value: Any) -> None:
    assert check(value, OBJECT) is None


def test_whole_numbers_become_integers() -> None:
    coerced = coerce({"title": "A", "impact": 2.0, "cost": 2.0}, OBJECT)
    assert coerced == {"title": "A", "impact": 2, "cost": 2.0}
    assert isinstance(coerced["impact"], int) and isinstance(coerced["cost"], float)


def test_every_tool_schema_uses_only_the_checked_subset() -> None:
    for session in (
        make_session(),
        make_session(card="task-0001"),
        make_session(card="task-0001", run="r1"),
        make_session(board=None),
    ):
        for tool in build_tools(session):
            assert unknown_keywords(tool.input_schema) == [], tool.name


def test_the_walk_finds_other_keywords() -> None:
    found = unknown_keywords(
        {"type": "object", "properties": {"a": {"pattern": "x"}}, "anyOf": []}
    )
    assert sorted(found) == [".a: pattern", "<root>: anyOf"]
