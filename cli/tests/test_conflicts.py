"""A conflict hands over the card as it is now, in the error output."""

import json
from collections.abc import Callable
from typing import Any

import pytest

from tests.helpers import run
from tests.standin import Reply, StandIn

MakeStandIn = Callable[..., StandIn]

ENV = {"KABAN_BOARD": "alpha", "KABAN_ACTOR": "agent:test"}
NOW: dict[str, Any] = {
    "id": "task-0001",
    "board": "alpha",
    "title": "Now",
    "lane": "propose",
    "revision": 4,
    "lane_revision": 2,
    "body": "Text",
}
EDIT = ("card", "edit", "task-0001", "--title", "X", "--revision", "3")


def test_json_error_holds_the_card_as_received(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(409, {"error": "stale revision", "card": NOW}))
    result = run(capsys, *EDIT, "--json", url=server.url, env=ENV)
    assert (result.code, result.out) == (5, "")
    assert result.err.count("\n") == 1
    error = json.loads(result.err)
    assert set(error) == {"error", "status", "card"}
    assert error == {"error": "stale revision", "status": 409, "card": NOW}


def test_text_error_names_the_current_revision_on_one_line(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(409, {"error": "stale revision", "card": NOW}))
    result = run(capsys, *EDIT, url=server.url, env=ENV)
    assert (result.code, result.out) == (5, "")
    assert result.err == "kaban: stale revision (the card is now at revision 4)\n"


def test_a_stale_move_carries_its_card_too(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(409, {"error": "stale revision", "card": NOW}))
    result = run(
        capsys,
        "card",
        "move",
        "task-0001",
        "implement",
        "--revision",
        "3",
        "--json",
        url=server.url,
        env=ENV,
    )
    assert result.code == 5 and json.loads(result.err)["card"] == NOW


def test_the_revision_in_the_text_line_is_escaped_like_other_answer_text(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    revision = f"4{chr(0x1B)}[31m"
    card = NOW | {"revision": revision}
    server = stand_in(Reply(409, {"error": "stale", "card": card}))
    result = run(capsys, *EDIT, url=server.url, env=ENV)
    assert chr(0x1B) not in result.err
    assert result.err == "kaban: stale (the card is now at revision 4\\u001b[31m)\n"


def test_a_card_without_a_revision_leaves_the_parenthesis_out(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    card = {k: v for k, v in NOW.items() if k != "revision"}
    server = stand_in(Reply(409, {"error": "stale", "card": card}))
    result = run(capsys, *EDIT, url=server.url, env=ENV)
    assert (result.code, result.err) == (5, "kaban: stale\n")


@pytest.mark.parametrize(
    "reply",
    [
        Reply(409, {"error": "card file changed"}),
        Reply(409, {"error": "changed", "card": "task-0001"}),
        Reply(400, {"error": "bad", "card": NOW}),
        Reply(404, {"error": "no card", "card": NOW}),
    ],
    ids=["409-no-card", "409-string-card", "400-with-card", "404-with-card"],
)
def test_every_other_error_has_exactly_error_and_status(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn, reply: Reply
) -> None:
    server = stand_in(reply)
    as_json = run(capsys, *EDIT, "--json", url=server.url, env=ENV)
    as_text = run(capsys, *EDIT, url=server.url, env=ENV)
    assert set(json.loads(as_json.err)) == {"error", "status"}
    assert "revision" not in as_text.err and as_text.err.count("\n") == 1
    assert as_json.out == as_text.out == ""
    assert as_json.code == as_text.code
