"""What the MCP program needs of the client core (tasks 2.1 and 2.2)."""

from collections.abc import Callable

import pytest

from kaban_cli.output import safe
from kaban_client.client import Client, JsonNumber
from kaban_client.errors import ApiRefused
from kaban_client.text import ESCAPED
from tests.standin import Reply, StandIn

MakeStandIn = Callable[..., StandIn]
RUN = {"id": "r1", "card": "task-0001", "state": "done"}


def test_a_conflict_keeps_its_reason(stand_in: MakeStandIn) -> None:
    server = stand_in(Reply(409, {"error": "changed", "reason": "file-changed"}))
    with pytest.raises(ApiRefused) as caught:
        Client(server.url).move_card("alpha", "task-0001", "inbox", "a")
    assert (caught.value.status, caught.value.reason) == (409, "file-changed")


def test_a_reason_outside_a_conflict_is_ignored(stand_in: MakeStandIn) -> None:
    server = stand_in(Reply(400, {"error": "bad", "reason": "file-changed"}))
    with pytest.raises(ApiRefused) as caught:
        Client(server.url).move_card("alpha", "task-0001", "inbox", "a")
    assert caught.value.reason is None


@pytest.mark.parametrize(
    ("cost", "sent"), [(0.25, b"0.25"), (3, b"3"), (JsonNumber("0.10"), b"0.10")]
)
def test_a_report_sends_every_optional_key(
    stand_in: MakeStandIn, cost: float | JsonNumber, sent: bytes
) -> None:
    server = stand_in(Reply(200, RUN))
    Client(server.url).report_run(
        "alpha", "task-0001", "r1", "agent:x", "needs-input", "n", cost, "c2"
    )
    (seen,) = server.seen
    assert (seen.method, seen.target) == (
        "POST",
        "/api/v1/boards/alpha/cards/task-0001/runs/r1/report",
    )
    assert seen.json() == {
        "actor": "agent:x",
        "state": "needs-input",
        "note": "n",
        "cost_usd": seen.json()["cost_usd"],
        "question": "c2",
    }
    assert b'"cost_usd": ' + sent in seen.body


def test_get_workflow(stand_in: MakeStandIn) -> None:
    workflow = {"lanes": [{"slug": "inbox"}], "transitions": [], "actors": {}}
    server = stand_in(Reply(200, workflow))
    assert Client(server.url).get_workflow("alpha") == workflow
    assert server.seen[0].target == "/api/v1/boards/alpha/workflow"


def test_the_escaped_set_is_what_safe_escapes() -> None:
    for code in range(0x3000):
        char = chr(code)
        if 0xD800 <= code <= 0xDFFF:
            continue
        assert (safe(char) != char) == (code in ESCAPED), hex(code)


def test_invisible_format_characters_in_text_output(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    from tests.helpers import run

    title = "A‍B⁢C﻿D"
    card = {"id": "task-0001", "board": "alpha", "lane": "inbox", "revision": 1}
    server = stand_in(Reply(200, {"cards": [{**card, "title": title}]}))
    done = run(capsys, "card", "list", "--board", "alpha", url=server.url)
    assert done.code == 0
    assert not {"‍", "⁢", "﻿"} & set(done.out)
    assert "A\\u200dB\\u2062C\\ufeffD" in done.out


def test_the_escaped_set_holds_the_invisible_characters() -> None:
    invisible = {0x200B, 0x200C, 0x200D, 0x2060, 0x2061, 0x2062, 0x2063, 0x2064}
    assert invisible | {0xFEFF} <= ESCAPED
    assert 0x2065 not in ESCAPED and 0x200A not in ESCAPED
