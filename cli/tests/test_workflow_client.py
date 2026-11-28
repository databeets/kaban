"""The client's three workflow calls, and the conflict that names lanes."""

import json
from collections.abc import Callable
from typing import Any

import pytest

from kaban_client.client import Client
from kaban_client.errors import ApiRefused, UnexpectedAnswer
from tests.standin import Reply, StandIn

MakeStandIn = Callable[..., StandIn]

BOARD = {"key": "alpha", "name": "Alpha", "created": "2026-01-02T03:04:05Z"}
WORKFLOW: dict[str, Any] = {
    "start": "todo",
    "lanes": [{"slug": "todo", "name": "To do", "kind": "queue", "skill": None}],
    "transitions": [],
    "actors": None,
}


def test_create_board_without_a_workflow_sends_exactly_key_name_actor(
    stand_in: MakeStandIn,
) -> None:
    server = stand_in(Reply(201, BOARD))
    Client(server.url).create_board("alpha", "Alpha", "owner")
    (seen,) = server.seen
    assert seen.json() == {"key": "alpha", "name": "Alpha", "actor": "owner"}


def test_create_board_with_a_workflow_sends_it_whole_and_in_order(
    stand_in: MakeStandIn,
) -> None:
    server = stand_in(Reply(201, BOARD))
    definition = {"zz": {"b": None, "a": [1, True]}, **WORKFLOW}
    Client(server.url).create_board("alpha", "Alpha", "owner", definition)
    (seen,) = server.seen
    assert (seen.method, seen.target) == ("POST", "/api/v1/boards")
    assert list(seen.json()) == ["key", "name", "actor", "workflow"]
    assert seen.json()["workflow"] == definition
    assert json.loads(seen.body, object_pairs_hook=list)[3][1][0][0] == "zz"


def test_get_workflow(stand_in: MakeStandIn) -> None:
    server = stand_in(Reply(200, WORKFLOW))
    assert Client(server.url).get_workflow("alpha") == WORKFLOW
    (seen,) = server.seen
    assert (seen.method, seen.target, seen.body) == (
        "GET",
        "/api/v1/boards/alpha/workflow",
        b"",
    )


def test_replace_workflow_sends_exactly_actor_and_workflow(
    stand_in: MakeStandIn,
) -> None:
    server = stand_in(Reply(200, WORKFLOW))
    definition = {**WORKFLOW, "aging": {"approve": {"stuck_after": "2d"}}, "n": [2]}
    assert Client(server.url).replace_workflow("alpha", definition, "owner") == WORKFLOW
    (seen,) = server.seen
    assert (seen.method, seen.target) == ("PUT", "/api/v1/boards/alpha/workflow")
    assert list(seen.json()) == ["actor", "workflow"]
    assert seen.json() == {"actor": "owner", "workflow": definition}
    assert list(seen.json()["workflow"]) == list(definition)


def test_the_board_key_cannot_change_the_path(stand_in: MakeStandIn) -> None:
    server = stand_in(Reply(200, WORKFLOW))
    Client(server.url).get_workflow("a/b?c")
    assert server.seen[0].target == "/api/v1/boards/a%2Fb%3Fc/workflow"


def test_a_token_goes_on_the_put_and_not_on_the_get(stand_in: MakeStandIn) -> None:
    server = stand_in(Reply(200, WORKFLOW))
    client = Client(server.url, token="secret")
    client.get_workflow("alpha")
    client.replace_workflow("alpha", WORKFLOW, None)
    get, put = server.seen
    assert "authorization" not in get.headers
    assert put.headers["authorization"] == "Bearer secret"
    assert put.json() == {"workflow": WORKFLOW}


@pytest.mark.parametrize(
    "answer",
    [{"start": "inbox"}, {"lanes": [{"slug": 1}]}, {"lanes": {}}, {"lanes": [3]}, []],
)
def test_an_unusable_answer_is_unexpected_with_the_status(
    stand_in: MakeStandIn, answer: Any
) -> None:
    server = stand_in(Reply(200, json.dumps(answer)))
    client = Client(server.url)
    with pytest.raises(UnexpectedAnswer) as got:
        client.get_workflow("alpha")
    assert got.value.status == 200
    with pytest.raises(UnexpectedAnswer) as put:
        client.replace_workflow("alpha", WORKFLOW, "owner")
    assert put.value.status == 200


def test_other_keys_of_the_answer_are_not_checked(stand_in: MakeStandIn) -> None:
    body = {"lanes": [{"slug": "todo"}], "start": ["odd"]}
    server = stand_in(Reply(200, body))
    assert Client(server.url).get_workflow("alpha") == body


def refusal(stand_in: MakeStandIn, status: int, body: dict[str, Any]) -> ApiRefused:
    server = stand_in(Reply(status, body))
    with pytest.raises(ApiRefused) as got:
        Client(server.url).replace_workflow("alpha", WORKFLOW, "owner")
    return got.value


def test_a_409_with_lanes_carries_them(stand_in: MakeStandIn) -> None:
    error = refusal(stand_in, 409, {"error": "in use", "lanes": ["implement", "x"]})
    assert (error.status, error.message) == (409, "in use")
    assert error.lanes == ["implement", "x"] and error.card is None


def test_an_empty_list_of_lanes_is_a_list_of_strings(stand_in: MakeStandIn) -> None:
    assert refusal(stand_in, 409, {"error": "e", "lanes": []}).lanes == []


@pytest.mark.parametrize("lanes", ["implement", ["a", 1], {"a": "b"}, None, [["a"]]])
def test_a_409_whose_lanes_are_not_a_list_of_strings_has_none(
    stand_in: MakeStandIn, lanes: Any
) -> None:
    assert refusal(stand_in, 409, {"error": "e", "lanes": lanes}).lanes is None


def test_a_409_without_lanes_has_none(stand_in: MakeStandIn) -> None:
    assert refusal(stand_in, 409, {"error": "by hand"}).lanes is None


def test_lanes_in_a_400_are_ignored(stand_in: MakeStandIn) -> None:
    assert refusal(stand_in, 400, {"error": "bad", "lanes": ["inbox"]}).lanes is None


def test_a_409_with_a_card_and_lanes_keeps_both(stand_in: MakeStandIn) -> None:
    card = {"id": "task-0001"}
    error = refusal(stand_in, 409, {"error": "e", "card": card, "lanes": ["a"]})
    assert error.card == card and error.lanes == ["a"]
