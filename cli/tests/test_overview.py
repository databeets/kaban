"""The `overview` command against stand-ins (tasks 6.1 to 6.3)."""

import json
from collections.abc import Callable
from typing import Any
from urllib.parse import parse_qsl, urlsplit

import pytest

from kaban_cli.output import overview_text
from tests.helpers import Run, run
from tests.standin import Reply, StandIn

MakeStandIn = Callable[..., StandIn]
GROUPS = [
    "waiting-on-me",
    "agents-working",
    "waiting-outside",
    "stuck",
    "recently-done",
]


def empty(groups: list[str] = GROUPS) -> dict[str, Any]:
    return {
        "at": "2026-11-28T10:00:00Z",
        "last_event": None,
        "groups": [{"group": g, "count": 0, "entries": []} for g in groups],
    }


def entry(
    card_id: str = "task-0001",
    lane: str = "approve",
    title: str = "Pick a store",
    *,
    questions: list[str] | None = None,
    run_: dict[str, Any] | None = None,
    reasons: list[str] | None = None,
) -> dict[str, Any]:
    return {
        "card": {
            "id": card_id,
            "board": "alpha",
            "title": title,
            "lane": lane,
            "revision": 2,
            "open_questions": questions or [],
            "comment_count": len(questions or []),
            "run": run_,
        },
        "board_name": "Alpha project",
        "lane_name": lane.title(),
        "lane_entered": "2026-11-27T09:00:00Z",
        "reasons": reasons or [],
    }


def with_group(name: str, count: int, entries: list[dict[str, Any]]) -> dict[str, Any]:
    body = empty()
    for item in body["groups"]:
        if item["group"] == name:
            item["count"] = count
            item["entries"] = entries
    return body


def kaban(capsys: pytest.CaptureFixture[str], server: StandIn, *argv: str) -> Run:
    return run(capsys, "overview", *argv, url=server.url, env={})


def queries(server: StandIn) -> list[list[tuple[str, str]]]:
    found = []
    for seen in server.seen:
        assert seen.method == "GET"
        parts = urlsplit(seen.target)
        assert parts.path == "/api/v1/overview"
        found.append(parse_qsl(parts.query, keep_blank_values=True))
    return found


# 6.1 the request and the shape


def test_exactly_the_request(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(200, empty()))
    for argv in ([], ["stuck"], ["--counts"], ["waiting-on-me", "--counts"]):
        assert kaban(capsys, server, *argv).code == 0
    assert queries(server) == [
        [],
        [("group", "stuck")],
        [("limit", "0")],
        [("group", "waiting-on-me"), ("limit", "0")],
    ]


@pytest.mark.parametrize(
    "body",
    [
        {"boards": []},
        {"at": "x", "last_event": None},
        {"at": "x", "last_event": None, "groups": {}},
        {"at": "x", "last_event": None, "groups": [{"group": "stuck", "count": 0}]},
        {
            "at": "x",
            "last_event": None,
            "groups": [{"group": "stuck", "count": True, "entries": []}],
        },
        {
            "at": "x",
            "last_event": None,
            "groups": [{"group": "stuck", "count": 1, "entries": [{"reasons": []}]}],
        },
        {
            "last_event": None,
            "groups": [],
        },
    ],
)
def test_an_answer_that_is_not_an_overview(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn, body: Any
) -> None:
    server = stand_in(Reply(200, body))
    result = kaban(capsys, server)
    assert (result.code, result.out) == (6, "")
    result = kaban(capsys, server, "--json")
    assert (result.code, result.out) == (6, "")
    assert json.loads(result.err)["status"] == 200


def test_a_server_without_the_overview(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(404, {"error": "not found"}))
    result = kaban(capsys, server)
    assert (result.code, result.out) == (4, "")
    assert "not found" in result.err


def test_nothing_listens(capsys: pytest.CaptureFixture[str], closed_port: int) -> None:
    result = run(capsys, "overview", url=f"http://127.0.0.1:{closed_port}", env={})
    assert (result.code, result.out) == (3, "")


# 6.2 the group argument and the settings


@pytest.mark.parametrize(
    ("given", "sent"),
    [
        ("Recently done", "recently-done"),
        ("Waiting_On_Me", "waiting-on-me"),
        ("AGENTS-WORKING", "agents-working"),
    ],
)
def test_forgiving_group_names(
    capsys: pytest.CaptureFixture[str],
    stand_in: MakeStandIn,
    given: str,
    sent: str,
) -> None:
    server = stand_in(Reply(200, empty([sent])))
    assert kaban(capsys, server, given).code == 0
    assert queries(server) == [[("group", sent)]]


@pytest.mark.parametrize(
    "argv", [["waiting"], ["stuck", "recently-done"], [""], ["--counts", "x"]]
)
def test_unknown_or_two_groups(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn, argv: list[str]
) -> None:
    server = stand_in(Reply(200, empty()))
    result = kaban(capsys, server, *argv)
    assert result.code == 2
    assert result.out == "" and result.err
    assert server.seen == []


def test_board_and_actor_are_neither_needed_nor_used(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(200, empty()))
    env = {"KABAN_BOARD": "beta", "KABAN_ACTOR": "agent:x"}
    result = run(capsys, "overview", "--board", "alpha", url=server.url, env=env)
    assert result.code == 0
    result = run(capsys, "--board", "alpha", "overview", "--json", url=server.url)
    assert result.code == 0
    assert queries(server) == [[], []]
    assert all("authorization" not in seen.headers for seen in server.seen)


def test_help_names_the_overview(capsys: pytest.CaptureFixture[str]) -> None:
    result = run(capsys, "--help")
    assert result.code == 0
    assert "overview" in result.out
    for command in ("whoami", "workflow show", "run claim", "card comment"):
        assert command in result.out


# 6.3 the text


def test_headers_and_entries(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    body = with_group(
        "waiting-on-me", 2, [entry(), entry("task-0002", "verify", "Check it")]
    )
    result = kaban(capsys, stand_in(Reply(200, body)))
    assert result.code == 0
    assert result.out.splitlines() == [
        "waiting-on-me\t2",
        "  alpha\ttask-0001\tapprove\t2026-11-27T09:00:00Z\tPick a store",
        "  alpha\ttask-0002\tverify\t2026-11-27T09:00:00Z\tCheck it",
        "agents-working\t0",
        "waiting-outside\t0",
        "stuck\t0",
        "recently-done\t0",
    ]


def test_a_question_is_marked(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    body = with_group("waiting-on-me", 1, [entry(questions=["c1"])])
    lines = kaban(capsys, stand_in(Reply(200, body))).out.splitlines()
    assert lines[1].split("\t") == [
        "  alpha",
        "task-0001",
        "approve",
        "2026-11-27T09:00:00Z",
        "question",
        "Pick a store",
    ]


def test_an_agent_working(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    claimed = {
        "id": "r1",
        "state": "claimed",
        "runner": None,
        "claimed_by": "dispatcher",
        "claimed": "2026-11-28T09:30:00Z",
        "started": None,
        "ended": None,
    }
    running = {**claimed, "state": "running", "runner": "planner"}
    body = with_group(
        "agents-working",
        2,
        [
            entry(lane="propose", title="Plan it", run_=claimed),
            entry("task-0002", "implement", "Build it", run_=running),
        ],
    )
    lines = kaban(capsys, stand_in(Reply(200, body))).out.splitlines()
    assert lines[2] == (
        "  alpha\ttask-0001\tpropose\tclaimed\t-\t2026-11-28T09:30:00Z\tPlan it"
    )
    assert lines[3] == (
        "  alpha\ttask-0002\timplement\trunning\tplanner\t2026-11-28T09:30:00Z"
        "\tBuild it"
    )


def test_stuck_with_its_reasons(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    body = with_group(
        "stuck",
        1,
        [entry("task-0007", "propose", "Slow", reasons=["run-aged", "lane-aged"])],
    )
    body["groups"] = [g for g in body["groups"] if g["group"] == "stuck"]
    result = kaban(capsys, stand_in(Reply(200, body)), "stuck")
    assert result.code == 0
    assert result.out.splitlines() == [
        "stuck\t1",
        "  alpha\ttask-0007\tpropose\trun-aged,lane-aged\tSlow",
    ]


def test_entries_left_out(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    entries = [entry(f"task-{n:04d}") for n in range(1, 101)]
    body = with_group("waiting-on-me", 103, entries)
    body["groups"] = body["groups"][:1]
    lines = kaban(capsys, stand_in(Reply(200, body)), "waiting-on-me").out.splitlines()
    assert len(lines) == 102
    assert lines[0] == "waiting-on-me\t103"
    assert lines[-1] == "  and 3 more"


def test_counts_only(capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn) -> None:
    # A server that sends entries anyway: --counts still prints headers only.
    body = with_group("waiting-on-me", 3, [entry()])
    result = kaban(capsys, stand_in(Reply(200, body)), "--counts")
    assert result.out.splitlines() == [
        "waiting-on-me\t3",
        "agents-working\t0",
        "waiting-outside\t0",
        "stuck\t0",
        "recently-done\t0",
    ]


def test_dangerous_characters_are_escaped(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    title = "Evil \u001b[2J title\u202e"
    body = with_group("waiting-on-me", 1, [entry(title=title)])
    out = kaban(capsys, stand_in(Reply(200, body))).out
    assert "\u001b" not in out and "\u202e" not in out
    assert "Evil \\u001b[2J title\\u202e" in out


def test_json_is_the_answer_on_one_line(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    body = with_group("waiting-on-me", 1, [entry(title="Evil \u001b")])
    result = kaban(capsys, stand_in(Reply(200, body)), "--json")
    assert result.code == 0
    assert result.out.count("\n") == 1
    assert json.loads(result.out) == body


def test_an_entry_missing_a_printed_key_is_exit_6(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    broken = entry()
    del broken["lane_entered"]
    body = with_group("waiting-on-me", 1, [broken])
    result = kaban(capsys, stand_in(Reply(200, body)))
    assert (result.code, result.out) == (6, "")
    # JSON does not read the entry's keys.
    assert kaban(capsys, stand_in(Reply(200, body)), "--json").code == 0


def test_overview_text_ends_with_a_line_feed() -> None:
    assert overview_text(empty(), counts_only=False).endswith("recently-done\t0\n")


@pytest.mark.parametrize("key", ["runner", "state", "claimed"])
def test_a_working_run_missing_a_printed_key_is_exit_6(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn, key: str
) -> None:
    claimed = {
        "id": "r1",
        "state": "claimed",
        "runner": None,
        "claimed_by": "dispatcher",
        "claimed": "2026-11-28T09:30:00Z",
        "started": None,
        "ended": None,
    }
    del claimed[key]
    body = with_group("agents-working", 1, [entry(lane="propose", run_=claimed)])
    result = kaban(capsys, stand_in(Reply(200, body)), "agents-working")
    assert (result.code, result.out) == (6, "")
