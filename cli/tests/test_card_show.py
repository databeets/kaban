"""`card show` through `main()`: the text layout, JSON, errors and escaping."""

import json
from collections.abc import Callable
from typing import Any

import pytest

from tests.helpers import run
from tests.standin import Reply, StandIn

MakeStandIn = Callable[..., StandIn]

ENV = {"KABAN_BOARD": "alpha"}  # no actor: showing needs none
PATH = "/api/v1/boards/alpha/cards/task-0042"

FULL: dict[str, Any] = {
    "id": "task-0042",
    "board": "alpha",
    "title": "Decide the storage format",
    "lane": "needs-input",
    "type": "duty:triage",
    "goal": "g2",
    "impact": 2,
    "urgency": 3,
    "source": "agent",
    "repo": "kaban",
    "change": "add-x",
    "depends_on": ["task-0040", "task-0041"],
    "ai_budget_usd": 2.5,
    "external_ref": "ABC-123",
    "start_date": "2026-12-01",
    "due_date": "2026-12-15",
    "parent_id": "task-0001",
    "revision": 5,
    "lane_revision": 4,
    "created": "2026-11-28T09:00:00Z",
    "updated": "2026-11-28T10:12:03Z",
    "body": "Question: files or a database?\n",
}

FULL_FIELD_LINES = (
    "id: task-0042\n"
    "board: alpha\n"
    "title: Decide the storage format\n"
    "lane: needs-input\n"
    "type: duty:triage\n"
    "goal: g2\n"
    "impact: 2\n"
    "urgency: 3\n"
    "source: agent\n"
    "repo: kaban\n"
    "change: add-x\n"
    "depends_on: task-0040, task-0041\n"
    "ai_budget_usd: 2.5\n"
    "external_ref: ABC-123\n"
    "start_date: 2026-12-01\n"
    "due_date: 2026-12-15\n"
    "parent_id: task-0001\n"
    "revision: 5\n"
    "lane_revision: 4\n"
    "created: 2026-11-28T09:00:00Z\n"
    "updated: 2026-11-28T10:12:03Z\n"
)


def show(
    capsys: pytest.CaptureFixture[str],
    stand_in: MakeStandIn,
    card: dict[str, Any],
    board_cards: list[dict[str, Any]] | None = None,
) -> tuple[str, StandIn]:
    def handle(seen: Any) -> Reply:
        if seen.target == "/api/v1/boards/alpha/cards":
            return Reply(200, {"cards": board_cards or []})
        return Reply(200, card)

    server = stand_in(handle)
    result = run(capsys, "card", "show", "task-0042", url=server.url, env=ENV)
    assert (result.code, result.err) == (0, "")
    return result.out, server


def test_a_card_with_every_field(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    out, server = show(capsys, stand_in, FULL)
    assert out == FULL_FIELD_LINES + "\nQuestion: files or a database?\n"
    assert [(s.method, s.target) for s in server.seen] == [
        ("GET", PATH),
        ("GET", "/api/v1/boards/alpha/cards"),
    ]


def test_unset_fields_show_a_dash(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    card = {"id": "task-0042", "title": "T", "lane": "inbox", "revision": 1}
    card |= {"type": None, "depends_on": [], "goal": "", "body": ""}
    out, _ = show(capsys, stand_in, card)
    lines = out.splitlines()
    assert len(lines) == 21
    assert lines[0] == "id: task-0042" and lines[1] == "board: -"
    for name in (
        "type",
        "goal",
        "impact",
        "depends_on",
        "start_date",
        "due_date",
        "parent_id",
        "lane_revision",
        "updated",
    ):
        assert f"{name}: -" in lines


def test_child_cards_are_shown_when_present(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    board_cards = [
        {
            "id": "task-0043",
            "title": "Sub 1",
            "lane": "inbox",
            "parent_id": "task-0042",
        },
        {
            "id": "task-0044",
            "title": "Other",
            "lane": "propose",
            "parent_id": "task-0001",
        },
        {
            "id": "task-0045",
            "title": "Sub 2",
            "lane": "propose",
            "parent_id": "task-0042",
        },
    ]
    out, _ = show(capsys, stand_in, FULL, board_cards=board_cards)
    expected = (
        FULL_FIELD_LINES
        + "children: task-0043 (inbox: Sub 1), task-0045 (propose: Sub 2)\n"
        + "\nQuestion: files or a database?\n"
    )
    assert out == expected


@pytest.mark.parametrize(
    ("body", "text"),
    [
        ("one\ntwo", "\none\ntwo\n"),  # a line feed is added
        ("one\ntwo\n", "\none\ntwo\n"),  # and not added twice
        ("one\n\n", "\none\n\n"),
        ("", ""),  # nothing after the fields, not even an empty line
    ],
    ids=["no-final-lf", "final-lf", "empty-line-at-end", "empty"],
)
def test_the_body_follows_one_empty_line(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn, body: str, text: str
) -> None:
    out, _ = show(capsys, stand_in, FULL | {"body": body})
    assert out == FULL_FIELD_LINES + text


@pytest.mark.parametrize("flags", [(), ("--json",)], ids=["text", "json"])
def test_a_card_read_without_a_body_is_an_unexpected_answer(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn, flags: tuple[str, ...]
) -> None:
    card = {k: v for k, v in FULL.items() if k != "body"}
    server = stand_in(Reply(200, card))
    result = run(capsys, "card", "show", "task-0042", *flags, url=server.url, env=ENV)
    assert (result.code, result.out) == (6, "")


@pytest.mark.parametrize("revision", [True, 0, -1, 1.5, "1", None])
def test_a_card_whose_revision_is_not_a_positive_integer_is_unexpected(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn, revision: object
) -> None:
    server = stand_in(Reply(200, FULL | {"revision": revision}))
    result = run(capsys, "card", "show", "task-0042", url=server.url, env=ENV)
    assert (result.code, result.out) == (6, "")


@pytest.mark.parametrize("code", [0x200E, 0x200F, 0x061C, 0x2028, 0x2029], ids=hex)
def test_marks_and_line_separators_in_a_field_cannot_fake_a_line(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn, code: int
) -> None:
    title = f"A{chr(code)}lane: done"
    out, _ = show(capsys, stand_in, FULL | {"title": title})
    assert chr(code) not in out
    assert f"title: A\\u{code:04x}lane: done\n" in out
    assert len(out.split("\n\n")[0].splitlines()) == 21


def test_a_body_keeps_its_line_feeds_and_tabs_only(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    cr, esc = chr(0x0D), chr(0x1B)
    body = f"one\n\ttwo{cr}\nZ{esc}[31m"
    out, _ = show(capsys, stand_in, FULL | {"body": body})
    shown = out.removeprefix(FULL_FIELD_LINES + "\n")
    assert shown == "one\n\ttwo\\u000d\nZ\\u001b[31m\n"
    assert cr not in out and esc not in out


def test_field_values_are_escaped_as_before(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    title = f"A{chr(0x1B)}B{chr(0x202E)}C\tD\nE"
    out, _ = show(capsys, stand_in, FULL | {"title": title})
    assert "title: A\\u001bB\\u202eC\\u0009D\\u000aE\n" in out


def test_json_is_the_answer_as_received(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(200, FULL))
    result = run(capsys, "card", "show", "task-0042", "--json", url=server.url, env=ENV)
    assert result.code == 0 and json.loads(result.out) == FULL


def test_json_output_is_not_escaped(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    body = f"a{chr(0x1B)}b"
    server = stand_in(Reply(200, FULL | {"body": body}))
    result = run(capsys, "card", "show", "task-0042", "--json", url=server.url, env=ENV)
    assert json.loads(result.out)["body"] == body


def test_an_unknown_card_is_exit_4_with_nothing_on_stdout(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(404, {"error": "no such card"}))
    result = run(capsys, "card", "show", "task-0042", url=server.url, env=ENV)
    assert (result.code, result.out) == (4, "")
    assert "no such card" in result.err


def test_no_board_is_exit_2_without_a_request(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(200, FULL))
    result = run(capsys, "card", "show", "task-0042", url=server.url, env={})
    assert (result.code, result.out) == (2, "")
    assert server.seen == []


def test_the_id_is_literal_after_a_double_dash(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(200, FULL))
    result = run(capsys, "card", "show", "--", "-x", url=server.url, env=ENV)
    assert result.code == 0
    assert server.seen[0].target == "/api/v1/boards/alpha/cards/-x"


def test_a_line_separator_cannot_forge_a_goal_line(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    title = f"T{chr(0x2028)}goal: forged"
    out, _ = show(capsys, stand_in, FULL | {"goal": "g2", "title": title})
    assert [line for line in out.splitlines() if line.startswith("goal: ")] == [
        "goal: g2"
    ]


def test_an_unusable_read_is_a_json_error_with_status_200(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(200, FULL | {"revision": True}))
    result = run(capsys, "card", "show", "task-0042", "--json", url=server.url, env=ENV)
    assert (result.code, result.out) == (6, "")
    assert json.loads(result.err)["status"] == 200
