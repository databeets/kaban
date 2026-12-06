"""The `run` commands, `whoami` and `card move --lane-revision`, against stand-ins."""

import json
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from kaban_client.client import Client, JsonNumber
from kaban_client.errors import UnexpectedAnswer
from kaban_client.stream import parse_events
from tests.fakekaban import FakeKaban
from tests.helpers import Run, run
from tests.standin import Reply, StandIn, Writer

MakeStandIn = Callable[..., StandIn]
ENV = {"KABAN_ACTOR": "agent:test", "KABAN_BOARD": "alpha"}
TOKEN = "kaban_" + "ab" * 32

RUN: dict[str, Any] = {
    "id": "r1",
    "board": "alpha",
    "card": "task-0001",
    "lane": "propose",
    "lane_revision": 2,
    "state": "claimed",
    "skill": None,
    "runner": None,
    "claimed_by": "dispatcher",
    "reporter": None,
    "claimed": "2026-11-28T10:00:00Z",
    "started": None,
    "ended": None,
    "end_reason": None,
    "ended_by": None,
    "cost_usd": None,
    "question": None,
    "note": None,
}
RUNS_PATH = "/api/v1/boards/alpha/cards/task-0001/runs"


def kaban(
    capsys: pytest.CaptureFixture[str],
    server: StandIn,
    *argv: str,
    env: dict[str, str] | None = None,
) -> Run:
    return run(capsys, *argv, url=server.url, env=ENV if env is None else env)


# 6.2 the client's calls and bodies


def test_exactly_the_claim_is_sent(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(201, RUN))
    result = run(
        capsys,
        "run", "claim", "task-0001", "--lane-revision", "2", "--reporter",
        "agent:planner", "--board", "alpha", "--actor", "dispatcher",
        "--url", server.url,
    )  # fmt: skip
    assert result.code == 0, result.err
    (seen,) = server.seen
    assert (seen.method, seen.target) == ("POST", RUNS_PATH)
    assert seen.json() == {
        "actor": "dispatcher",
        "lane_revision": 2,
        "reporter": "agent:planner",
    }
    assert result.out.split() == ["task-0001", "r1", "claimed"]


def test_a_claim_without_a_reporter_sends_none(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(201, RUN))
    result = kaban(capsys, server, "run", "claim", "task-0001", "--lane-revision", "3")
    assert result.code == 0
    assert server.seen[0].json() == {"actor": "agent:test", "lane_revision": 3}


def test_exactly_the_outcome_is_sent(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(200, {**RUN, "state": "needs-input"}))
    result = kaban(
        capsys, server, "run", "report", "task-0001", "r1", "Needs_Input",
        "--question", "c2", "--cost-usd", "0.25",
    )  # fmt: skip
    assert result.code == 0, result.err
    (seen,) = server.seen
    assert seen.target == f"{RUNS_PATH}/r1/report"
    assert seen.json() == {
        "actor": "agent:test",
        "state": "needs-input",
        "question": "c2",
        "cost_usd": 0.25,
    }


@pytest.mark.parametrize(
    ("typed", "sent"),
    [("0.10", b'"cost_usd": 0.10'), ("007", b'"cost_usd": 7'), ("-0.5", b"-0.5")],
)
def test_the_cost_is_sent_with_the_digits_as_typed(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn, typed: str, sent: bytes
) -> None:
    server = stand_in(Reply(200, {**RUN, "state": "done"}))
    result = kaban(
        capsys, server, "run", "report", "task-0001", "r1", "done", "--cost-usd", typed
    )
    assert result.code == 0
    assert sent in server.seen[0].body
    assert isinstance(server.seen[0].json()["cost_usd"], int | float)


def test_a_report_without_options_sends_only_actor_and_state(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(200, {**RUN, "state": "failed"}))
    result = kaban(capsys, server, "run", "report", "task-0001", "r1", "FAILED")
    assert result.code == 0
    assert server.seen[0].json() == {"actor": "agent:test", "state": "failed"}


def test_start_sends_exactly_running(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(200, {**RUN, "state": "running"}))
    result = kaban(capsys, server, "run", "start", "task-0001", "r1", "--json")
    assert result.code == 0
    assert server.seen[0].json() == {"actor": "agent:test", "state": "running"}
    assert json.loads(result.out)["state"] == "running"


@pytest.mark.parametrize(
    ("argv", "target"),
    [
        (("run", "list", "task-0001"), RUNS_PATH),
        (("run", "show", "task-0001", "r1"), f"{RUNS_PATH}/r1"),
        (("run", "open"), "/api/v1/boards/alpha/open-runs"),
    ],
)
def test_reads_send_one_get_and_need_no_actor(
    capsys: pytest.CaptureFixture[str],
    stand_in: MakeStandIn,
    argv: tuple[str, ...],
    target: str,
) -> None:
    answer = RUN if argv[1] == "show" else {"runs": [RUN]}
    server = stand_in(Reply(200, answer))
    result = kaban(capsys, server, *argv, "--json", env={"KABAN_BOARD": "alpha"})
    assert result.code == 0, result.err
    (seen,) = server.seen
    assert (seen.method, seen.target) == ("GET", target)
    assert "authorization" not in seen.headers
    assert json.loads(result.out) == answer


@pytest.mark.parametrize(
    "answer",
    [
        {"id": "r1", "card": "task-0001"},
        {**RUN, "state": 3},
        {**RUN, "runner": ["x"]},
        {**RUN, "note": 1},
        {"runs": [{"id": 1}]},
        {"runs": "none"},
    ],
)
def test_a_malformed_run_answer_is_exit_6(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn, answer: Any
) -> None:
    server = stand_in(Reply(200, answer))
    command = "list" if "runs" in answer else "show"
    argv = ("run", command, "task-0001") + (("r1",) if command == "show" else ())
    result = kaban(capsys, server, *argv)
    assert result.code == 6 and result.out == ""


def test_the_client_methods_send_nothing_unasked(stand_in: MakeStandIn) -> None:
    server = stand_in(Reply(200, RUN))
    client = Client(server.url)
    client.report_run("alpha", "task-0001", "r1", "agent:x", "done")
    client.report_run(
        "alpha", "task-0001", "r1", None, "done", "n", JsonNumber("1.50"), "c1"
    )
    assert server.seen[0].json() == {"actor": "agent:x", "state": "done"}
    assert server.seen[1].json() == {
        "state": "done",
        "note": "n",
        "cost_usd": 1.5,
        "question": "c1",
    }
    assert b"1.50" in server.seen[1].body
    with pytest.raises(UnexpectedAnswer):
        Client(stand_in(Reply(200, {"runs": None})).url).open_runs("alpha")


def test_a_note_that_looks_like_the_number_placeholder_stays_text(
    stand_in: MakeStandIn,
) -> None:
    server = stand_in(Reply(200, RUN))
    sneaky = '"kaban-number-0000000000000000-0"'
    Client(server.url).report_run(
        "alpha", "task-0001", "r1", "a", "done", sneaky, JsonNumber("2")
    )
    assert server.seen[0].json()["note"] == sneaky


# 6.3 usage errors, each exit 2 without a request


def usage(
    capsys: pytest.CaptureFixture[str],
    stand_in: MakeStandIn,
    *argv: str,
    env: dict[str, str] | None = None,
    stdin: bytes | None = None,
    monkeypatch: pytest.MonkeyPatch | None = None,
) -> Run:
    server = stand_in(Reply(200, RUN))
    if stdin is not None and monkeypatch is not None:
        import io

        monkeypatch.setattr("sys.stdin", io.TextIOWrapper(io.BytesIO(stdin)))
    result = kaban(capsys, server, *argv, env=env)
    assert result.code == 2, (argv, result.err)
    assert result.err and result.out == ""
    assert server.seen == []
    return result


@pytest.mark.parametrize("value", [None, "0", "1.5", "two", "-1", ""])
def test_missing_or_bad_lane_revision(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn, value: str | None
) -> None:
    extra = () if value is None else ("--lane-revision", value)
    usage(capsys, stand_in, "run", "claim", "task-0001", *extra)


@pytest.mark.parametrize("outcome", ["finished", "running", "claimed", "Done!"])
def test_unknown_outcome(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn, outcome: str
) -> None:
    usage(capsys, stand_in, "run", "report", "task-0001", "r1", outcome)


def test_refused_note_sources(
    capsys: pytest.CaptureFixture[str],
    stand_in: MakeStandIn,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    readable = tmp_path / "note.txt"
    readable.write_text("A note")
    bad = tmp_path / "bad.txt"
    bad.write_bytes(b"\xff\xfe")
    big = tmp_path / "big.txt"
    big.write_bytes(b"a" * 1_048_577)
    empty = tmp_path / "empty.txt"
    empty.write_bytes(b"")
    base = ("run", "report", "task-0001", "r1", "done")
    usage(capsys, stand_in, *base, "--note", "x", "--note-file", str(readable))
    usage(capsys, stand_in, *base, "--note-file", str(tmp_path / "missing"))
    usage(capsys, stand_in, *base, "--note-file", str(bad))
    usage(capsys, stand_in, *base, "--note-file", str(big))
    usage(capsys, stand_in, *base, "--note-file", str(empty))
    usage(
        capsys, stand_in, *base, "--note-file", "-", stdin=b"", monkeypatch=monkeypatch
    )


@pytest.mark.parametrize("cost", ["1e3", "NaN", "$2", "inf", "1.", ".5", "1,5"])
def test_cost_that_is_not_a_number(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn, cost: str
) -> None:
    usage(
        capsys, stand_in, "run", "report", "task-0001", "r1", "done", "--cost-usd", cost
    )


@pytest.mark.parametrize(
    "argv",
    [
        ("run", "claim", "task-0001", "--lane-revision", "2"),
        ("run", "start", "task-0001", "r1"),
        ("run", "report", "task-0001", "r1", "done"),
        ("run", "list", "task-0001"),
        ("run", "show", "task-0001", "r1"),
        ("run", "open"),
    ],
)
def test_no_board_for_the_run_commands(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn, argv: tuple[str, ...]
) -> None:
    usage(capsys, stand_in, *argv, env={"KABAN_ACTOR": "a"})


@pytest.mark.parametrize(
    "argv",
    [
        ("run", "report", "task-0001", "r1", "done"),
        ("run", "claim", "task-0001", "--lane-revision", "2"),
        ("run", "start", "task-0001", "r1"),
    ],
)
def test_a_write_defaults_to_owner_and_refuses_empty_actor_flag(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn, argv: tuple[str, ...]
) -> None:
    server = stand_in(Reply(201, RUN))
    result = kaban(capsys, server, *argv, env={"KABAN_BOARD": "alpha"})
    assert result.code == 0 and server.seen[0].json()["actor"] == "owner"
    usage(capsys, stand_in, *argv, "--actor", "", env={"KABAN_BOARD": "alpha"})


def test_a_token_stands_in_for_the_actor(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(201, RUN))
    env = {"KABAN_BOARD": "alpha", "KABAN_TOKEN": TOKEN}
    result = kaban(
        capsys, server, "run", "claim", "task-0001", "--lane-revision", "2", env=env
    )
    assert result.code == 0
    assert server.seen[0].json() == {"lane_revision": 2}
    assert server.seen[0].headers["authorization"] == f"Bearer {TOKEN}"


# 6.4 text output


def test_one_line_for_a_claim_start_and_report(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(200, {**RUN, "state": "done"}))
    result = kaban(capsys, server, "run", "report", "task-0001", "r1", "done")
    assert result.out == "task-0001\tr1\tdone\n"


def test_runs_as_text(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    newer = {**RUN, "id": "r2", "lane_revision": 4}
    older = {**RUN, "state": "failed", "runner": "planner"}
    server = stand_in(Reply(200, {"runs": [newer, older]}))
    result = kaban(capsys, server, "run", "list", "task-0001")
    assert result.out.splitlines() == [
        "r2\tclaimed\tpropose\t-\tdispatcher\t2026-11-28T10:00:00Z",
        "r1\tfailed\tpropose\tplanner\tdispatcher\t2026-11-28T10:00:00Z",
    ]
    empty = stand_in(Reply(200, {"runs": []}))
    assert kaban(capsys, empty, "run", "list", "task-0001").out == ""


def test_open_runs_as_text(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(200, {"runs": [RUN]}))
    result = kaban(capsys, server, "run", "open")
    assert result.out == "task-0001\tr1\tclaimed\tpropose\t-\tdispatcher\n"


def test_a_shown_run_as_text(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    shown = {
        **RUN,
        "state": "failed",
        "ended": "2026-11-28T10:05:00Z",
        "end_reason": "reported",
        "ended_by": "dispatcher",
        "note": "Tests fail.\nSee log.",
    }
    server = stand_in(Reply(200, shown))
    result = kaban(capsys, server, "run", "show", "task-0001", "r1")
    lines = result.out.split("\n")
    assert lines[:17] == [
        "id: r1", "board: alpha", "card: task-0001", "lane: propose",
        "lane_revision: 2", "state: failed", "skill: -", "runner: -",
        "claimed_by: dispatcher", "reporter: -", "claimed: 2026-11-28T10:00:00Z",
        "started: -", "ended: 2026-11-28T10:05:00Z", "end_reason: reported",
        "ended_by: dispatcher", "cost_usd: -", "question: -",
    ]  # fmt: skip
    assert lines[17:] == ["", "Tests fail.", "See log.", ""]
    without = stand_in(Reply(200, RUN))
    assert (
        len(kaban(capsys, without, "run", "show", "task-0001", "r1").out.split("\n"))
        == 18
    )


def test_a_notes_line_feeds_and_tabs_only_are_kept(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    shown = {key: None for key in RUN} | {
        "id": "r1",
        "card": "task-0001",
        "state": "failed",
        "note": "one\n\ttwo\r\nZ\u001b[31m",
    }
    server = stand_in(Reply(200, shown))
    result = kaban(capsys, server, "run", "show", "task-0001", "r1")
    assert result.code == 0
    lines = result.out.split("\n")
    assert "one" in lines and "\ttwo\\u000d" in lines
    assert "\r" not in result.out and "\u001b" not in result.out
    assert "Z\\u001b[31m" in result.out


def test_values_in_run_lines_are_escaped(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(200, {"runs": [{**RUN, "claimed_by": "a\u001bb"}]}))
    result = kaban(capsys, server, "run", "open")
    assert "\u001b" not in result.out and "a\\u001bb" in result.out


# 6.5 refusals


@pytest.mark.parametrize(("status", "code"), [(409, 5), (404, 4), (400, 1), (403, 1)])
@pytest.mark.parametrize(
    "argv",
    [
        ("run", "claim", "task-0001", "--lane-revision", "2"),
        ("run", "start", "task-0001", "r1"),
        ("run", "report", "task-0001", "r1", "done"),
    ],
)
def test_refusals_take_the_usual_exit_codes(
    capsys: pytest.CaptureFixture[str],
    stand_in: MakeStandIn,
    status: int,
    code: int,
    argv: tuple[str, ...],
) -> None:
    body = {"error": "refused here", "reason": "not-agent-lane"}
    server = stand_in(Reply(status, body))
    result = kaban(capsys, server, *argv)
    assert (result.code, result.out) == (code, "")
    assert "refused here" in result.err
    as_json = kaban(capsys, server, *argv, "--json")
    assert json.loads(as_json.err) == {"error": "refused here", "status": status}


def test_a_refused_claim_names_the_visits_run(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    visit = {
        "id": "r1",
        "state": "failed",
        "runner": None,
        "claimed_by": "dispatcher",
        "claimed": "2026-11-28T10:00:00Z",
        "started": None,
        "ended": "2026-11-28T10:05:00Z",
    }
    body = {"error": "the visit has run r1", "reason": "run-exists", "run": visit}
    server = stand_in(Reply(409, body))
    argv = ("run", "claim", "task-0001", "--lane-revision", "2")
    text = kaban(capsys, server, *argv)
    assert (text.code, text.out) == (5, "")
    assert len(text.err.splitlines()) == 1
    assert all(word in text.err for word in ("r1", "failed", "dispatcher"))
    as_json = kaban(capsys, server, *argv, "--json")
    assert as_json.code == 5 and as_json.out == ""
    assert json.loads(as_json.err) == {
        "error": "the visit has run r1",
        "status": 409,
        "run": visit,
    }


# 6.6 card move --lane-revision and whoami


def test_lane_revision_in_the_move(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    answer = {"id": "task-0001", "board": "alpha", "title": "A", "lane": "approve"}
    server = stand_in(Reply(200, {**answer, "revision": 4}))
    result = run(
        capsys,
        "card", "move", "task-0001", "approve", "--lane-revision", "2",
        "--board", "alpha", "--actor", "dispatcher", "--url", server.url,
    )  # fmt: skip
    assert result.code == 0, result.err
    assert server.seen[0].json() == {
        "lane": "approve",
        "actor": "dispatcher",
        "lane_revision": 2,
    }
    both = kaban(
        capsys, server, "card", "move", "task-0001", "approve",
        "--revision", "3", "--lane-revision", "2",
    )  # fmt: skip
    assert both.code == 0
    assert server.seen[1].json() == {
        "lane": "approve",
        "actor": "agent:test",
        "revision": 3,
        "lane_revision": 2,
    }


@pytest.mark.parametrize("value", ["0", "1.5", "two"])
def test_bad_lane_revisions_on_a_move(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn, value: str
) -> None:
    usage(
        capsys,
        stand_in,
        "card",
        "move",
        "task-0001",
        "approve",
        "--lane-revision",
        value,
    )


def test_a_stale_lane_revision_is_a_conflict_with_the_card(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    card = {"id": "task-0001", "lane": "propose", "title": "A", "revision": 4,
            "lane_revision": 4, "body": ""}  # fmt: skip
    server = stand_in(Reply(409, {"error": "stale", "card": card}))
    result = kaban(
        capsys, server, "card", "move", "task-0001", "approve",
        "--lane-revision", "2", "--json",
    )  # fmt: skip
    assert result.code == 5 and result.out == ""
    error = json.loads(result.err)
    assert (error["card"]["lane"], error["card"]["lane_revision"]) == ("propose", 4)


def test_help_names_the_run_commands_and_whoami(
    capsys: pytest.CaptureFixture[str],
) -> None:
    result = run(capsys, "--help")
    assert result.code == 0
    for name in ("run claim", "run start", "run report", "run list", "run show",
                 "run open", "whoami"):  # fmt: skip
        assert name in result.out


def test_whoami_as_text_and_json(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    off = stand_in(Reply(200, {"identity": False, "actor": None}))
    text = kaban(capsys, off, "whoami", env={})
    assert (text.code, text.out) == (0, "identity off\n")
    (seen,) = off.seen
    assert (seen.method, seen.target) == ("GET", "/api/v1/whoami")
    assert "authorization" not in seen.headers
    on = stand_in(Reply(200, {"identity": True, "actor": "dispatcher"}))
    as_json = kaban(capsys, on, "whoami", "--json", env={"KABAN_TOKEN": TOKEN})
    assert json.loads(as_json.out) == {"identity": True, "actor": "dispatcher"}


def test_whoami_sends_the_token(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(200, {"identity": True, "actor": "owner"}))
    result = kaban(capsys, server, "whoami", env={"KABAN_TOKEN": TOKEN})
    assert result.code == 0 and "owner" in result.out
    (seen,) = server.seen
    assert seen.method == "GET" and seen.headers["authorization"] == f"Bearer {TOKEN}"


def test_whoami_refuses_a_value_that_is_not_a_token(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    result = usage(capsys, stand_in, "whoami", env={"KABAN_TOKEN": "kaban_secret-typo"})
    assert "secret-typo" not in result.err


def test_whoami_will_not_send_a_token_over_plain_http_elsewhere(
    capsys: pytest.CaptureFixture[str],
) -> None:
    result = run(
        capsys, "whoami", url="http://example.invalid:1", env={"KABAN_TOKEN": TOKEN}
    )
    assert result.code == 2 and result.out == ""


def test_whoami_refused(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(
        Reply(
            401,
            {"error": "a valid access token is needed"},
            headers={"WWW-Authenticate": 'Bearer realm="kaban"'},
        )
    )
    result = kaban(capsys, server, "whoami", env={})
    assert (result.code, result.out) == (1, "")
    assert len(result.err.splitlines()) == 1
    assert "KABAN_TOKEN" in result.err and "KABAN_TOKEN_FILE" in result.err
    for status, code in ((404, 4), (500, 6)):
        other = stand_in(Reply(status, {"error": "x"}))
        assert kaban(capsys, other, "whoami", env={}).code == code


def test_a_malformed_whoami_answer_is_exit_6(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    for answer in ({"identity": "yes"}, {"identity": True, "actor": None}, {}):
        server = stand_in(Reply(200, answer))
        assert kaban(capsys, server, "whoami", env={}).code == 6


# 6.7 watch and wait


RUN_EVENT = {
    "id": "e9",
    "at": "2026-11-28T10:00:00Z",
    "source": "board",
    "kind": "run.changed",
    "board": "alpha",
    "card": "task-0001",
    "run": "r1",
    "lane": "propose",
    "lane_revision": 2,
    "state": "claimed",
    "skill": None,
    "runner": None,
    "claimed_by": "dispatcher",
    "reporter": None,
    "end_reason": None,
    "cost_usd": None,
    "question": None,
    "key": "task-0001:run:r1:claimed",
    "actor": "dispatcher",
}
MOVED_EVENT = {
    "id": "e10",
    "at": "2026-11-28T10:00:01Z",
    "source": "board",
    "kind": "card.moved",
    "board": "alpha",
    "card": "task-0001",
    "lane": "inbox",
    "from": "propose",
    "revision": 3,
    "key": "task-0001:inbox:3",
    "actor": "owner",
}


def stream_of(*messages: tuple[str, dict[str, Any]]) -> Reply:
    def script(write: Writer) -> None:
        write(b": open\n\n")
        for event_type, data in messages:
            write(f"event: {event_type}\ndata: {json.dumps(data)}\n\n".encode())

    return Reply(200, content_type="text/event-stream", stream=script)


def test_a_claim_as_a_watch_line(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(stream_of(("run.changed", RUN_EVENT)))
    result = run(capsys, "watch", "--all-boards", url=server.url)
    assert result.out == (
        "2026-11-28T10:00:00Z\talpha\ttask-0001\trun\tr1\tclaimed\tpropose\tdispatcher\n"
    )


def test_an_outcome_is_passed_through_as_json(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    done = {**RUN_EVENT, "state": "done", "cost_usd": 1.5, "actor": "agent:planner"}
    server = stand_in(stream_of(("run.changed", done)))
    result = run(capsys, "watch", "--all-boards", "--json", url=server.url)
    assert [json.loads(line) for line in result.out.splitlines()] == [done]


def test_a_run_ended_by_a_move_then_the_move(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    ended = {
        **RUN_EVENT,
        "state": "failed",
        "end_reason": "card-moved",
        "actor": "owner",
    }
    server = stand_in(
        stream_of(
            ("card.archived", {"id": "e0", "kind": "card.archived"}),
            ("run.changed", ended),
            ("card.moved", MOVED_EVENT),
        )
    )
    as_json = run(capsys, "watch", "--all-boards", "--json", url=server.url)
    lines = [json.loads(line) for line in as_json.out.splitlines()]
    assert [(line["kind"], line.get("state")) for line in lines] == [
        ("run.changed", "failed"),
        ("card.moved", None),
    ]
    text = run(capsys, "watch", "--all-boards", url=server.url)
    first, second = text.out.splitlines()
    assert first.split("\t")[3:6] == ["run", "r1", "failed"]
    assert second.split("\t")[3:5] == ["propose", "inbox"]


def test_a_run_event_without_its_keys_is_exit_6(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    broken = {key: value for key, value in RUN_EVENT.items() if key != "run"}
    server = stand_in(stream_of(("run.changed", broken)))
    assert run(capsys, "watch", "--all-boards", url=server.url).code == 6


def test_a_run_event_does_not_end_a_wait(
    capsys: pytest.CaptureFixture[str], fake_kaban: FakeKaban
) -> None:
    fake_kaban.add_card("task-0001", "propose")
    result: list[Run] = []
    thread = threading.Thread(
        target=lambda: result.append(
            run(
                capsys,
                "card",
                "wait",
                "task-0001",
                "approve",
                url=fake_kaban.url,
                env={"KABAN_BOARD": "alpha"},
            )  # fmt: skip
        )
    )
    thread.start()
    fake_kaban.wait_for_subscribers()
    data = json.dumps({**RUN_EVENT, "lane": "approve"})
    fake_kaban._send(f"event: run.changed\ndata: {data}\n\n".encode())
    thread.join(1)
    assert thread.is_alive()
    fake_kaban.move("task-0001", "approve")
    thread.join(5)
    assert result[0].code == 0 and result[0].out == "task-0001\tapprove\n"


def test_a_stale_lane_revision_line_names_the_cards_lane_revision(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    card = {"id": "task-0001", "lane": "propose", "title": "A", "revision": 5,
            "lane_revision": 4, "body": ""}  # fmt: skip
    server = stand_in(Reply(409, {"error": "stale visit", "card": card}))
    argv = ("card", "move", "task-0001", "approve", "--lane-revision", "2")
    result = kaban(capsys, server, *argv)
    assert (result.code, result.out) == (5, "")
    (line,) = result.err.splitlines()
    assert "stale visit" in line and "revision 5" in line
    assert "lane revision 4" in line
    # Without --lane-revision, the line is as before.
    plain = kaban(
        capsys, server, "card", "move", "task-0001", "approve", "--revision", "1"
    )
    assert "lane revision" not in plain.err and "revision 5" in plain.err
    as_json = kaban(capsys, server, *argv, "--json")
    assert json.loads(as_json.err) == {
        "error": "stale visit",
        "status": 409,
        "card": card,
    }


COMMENT_EVENT = {
    "id": "e11",
    "at": "2026-11-28T10:00:02Z",
    "source": "board",
    "kind": "card.commented",
    "board": "alpha",
    "card": "task-0001",
    "lane": "propose",
    "comment": "c1",
    "comment_kind": "question",
    "answers": None,
    "comment_count": 1,
    "open_questions": ["c1"],
    "key": "task-0001:comment:c1",
    "actor": "agent:planner",
}


def test_watch_prints_comment_and_run_lines_in_stream_order(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(
        stream_of(("card.commented", COMMENT_EVENT), ("run.changed", RUN_EVENT))
    )
    text = run(capsys, "watch", "--all-boards", url=server.url)
    first, second = text.out.splitlines()
    assert first.split("\t")[3:5] == ["commented", "c1"]
    assert second.split("\t")[3:6] == ["run", "r1", "claimed"]
    as_json = run(capsys, "watch", "--all-boards", "--json", url=server.url)
    kinds = [json.loads(line)["kind"] for line in as_json.out.splitlines()]
    assert kinds == ["card.commented", "run.changed"]


def test_question_is_a_flag_for_comments_and_takes_a_value_for_reports(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(200, {**RUN, "state": "needs-input"}))
    reported = kaban(
        capsys, server, "run", "report", "task-0001", "r1", "needs-input",
        "--question", "c1",
    )  # fmt: skip
    assert reported.code == 0 and server.seen[-1].json()["question"] == "c1"
    comment = {
        "id": "c1",
        "kind": "question",
        "answers": None,
        "author": "agent:test",
        "created": "2026-11-28T10:00:00Z",
        "text": "Why?",
    }
    asked_server = stand_in(Reply(201, comment))
    asked = kaban(
        capsys,
        asked_server,
        "card",
        "comment",
        "task-0001",
        "--question",
        "--text",
        "Why?",
    )
    assert asked.code == 0, asked.err
    assert asked_server.seen[-1].json()["kind"] == "question"


PING_EVENT = {"kind": "stream.ping", "at": "2026-11-28T10:00:00Z"}


def test_watch_prints_run_lines_and_no_ping(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    done = {**RUN_EVENT, "state": "done"}
    server = stand_in(
        stream_of(
            ("stream.ping", PING_EVENT),
            ("run.changed", RUN_EVENT),
            ("stream.ping", PING_EVENT),
            ("run.changed", done),
            ("stream.ping", PING_EVENT),
        )
    )
    text = run(capsys, "watch", "--all-boards", url=server.url)
    assert [line.split("\t")[5] for line in text.out.splitlines()] == [
        "claimed",
        "done",
    ]
    as_json = run(capsys, "watch", "--all-boards", "--json", url=server.url)
    assert [json.loads(line) for line in as_json.out.splitlines()] == [RUN_EVENT, done]


def test_a_reader_of_run_events_gets_them_in_order_between_pings() -> None:
    def message(kind: str, data: dict[str, Any]) -> list[bytes]:
        return [
            f"event: {kind}\n".encode(),
            f"data: {json.dumps(data)}\n".encode(),
            b"\n",
        ]

    lines = [
        *message("stream.ping", PING_EVENT),
        *message("run.changed", RUN_EVENT),
        *message("stream.ping", PING_EVENT),
        *message("run.changed", {**RUN_EVENT, "state": "running"}),
    ]
    states = [event["state"] for event in parse_events(lines, ("run.changed",))]
    assert states == ["claimed", "running"]


def test_pings_and_run_events_do_not_end_a_wait(
    capsys: pytest.CaptureFixture[str], fake_kaban: FakeKaban
) -> None:
    fake_kaban.add_card("task-0001", "propose")
    result: list[Run] = []
    thread = threading.Thread(
        target=lambda: result.append(
            run(
                capsys,
                "card",
                "wait",
                "task-0001",
                "approve",
                url=fake_kaban.url,
                env={"KABAN_BOARD": "alpha"},
            )  # fmt: skip
        )
    )
    thread.start()
    fake_kaban.wait_for_subscribers()
    for _ in range(3):
        fake_kaban._send(
            f"event: stream.ping\ndata: {json.dumps(PING_EVENT)}\n\n".encode()
        )
        data = json.dumps({**RUN_EVENT, "lane": "approve"})
        fake_kaban._send(f"event: run.changed\ndata: {data}\n\n".encode())
    thread.join(1)
    assert thread.is_alive()
    fake_kaban.move("task-0001", "approve")
    thread.join(5)
    assert result[0].code == 0 and result[0].out == "task-0001\tapprove\n"
