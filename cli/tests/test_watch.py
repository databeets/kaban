"""`watch`: in-process against a fake board, and as a real process for the
things only a process shows (flushing into a pipe, SIGINT)."""

import json
import os
import signal
import subprocess
import sys
import threading
from collections.abc import Callable

import pytest

from tests.fakekaban import FakeKaban
from tests.helpers import Run, run
from tests.standin import Reply, StandIn, Writer

MakeStandIn = Callable[..., StandIn]


def run_in_background(
    capsys: pytest.CaptureFixture[str],
    *argv: str,
    url: str,
    env: dict[str, str] | None = None,
) -> tuple[threading.Thread, list[Run]]:
    result: list[Run] = []
    thread = threading.Thread(
        target=lambda: result.append(run(capsys, *argv, url=url, env=env))
    )
    thread.start()
    return thread, result


def test_events_as_text_then_exit_3_when_the_stream_ends(
    capsys: pytest.CaptureFixture[str], fake_kaban: FakeKaban
) -> None:
    fake_kaban.add_card("task-0001")
    thread, result = run_in_background(
        capsys, "watch", "--board", "alpha", url=fake_kaban.url
    )
    fake_kaban.wait_for_subscribers()
    fake_kaban.move("task-0001", "propose")
    fake_kaban.drop_streams()
    thread.join(10)
    (outcome,) = result
    assert outcome.code == 3 and "event stream ended" in outcome.err
    (line,) = outcome.out.splitlines()
    assert line.split("\t") == [
        "2026-01-01T00:00:00Z", "alpha", "task-0001", "inbox", "propose", "agent:test",
    ]  # fmt: skip


def test_a_created_card_has_no_previous_lane_shown_as_dash(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    event = {
        "at": "t",
        "board": "alpha",
        "card": "c",
        "from": None,
        "lane": "inbox",
        "actor": "owner",
    }

    def script(write: Writer) -> None:
        write(b": open\n\n")
        write(f"event: card.moved\ndata: {json.dumps(event)}\n\n".encode())

    server = stand_in(Reply(200, content_type="text/event-stream", stream=script))
    result = run(capsys, "watch", "--all-boards", url=server.url)
    assert result.out == "t\talpha\tc\t-\tinbox\towner\n"


def test_json_lines_equal_the_event_data(
    capsys: pytest.CaptureFixture[str], fake_kaban: FakeKaban
) -> None:
    fake_kaban.add_card("task-0001")
    thread, result = run_in_background(
        capsys, "watch", "--all-boards", "--json", url=fake_kaban.url
    )
    fake_kaban.wait_for_subscribers()
    fake_kaban.move("task-0001", "propose")
    fake_kaban.move("task-0001", "approve")
    fake_kaban.drop_streams()
    thread.join(10)
    lines = result[0].out.splitlines()
    assert [json.loads(line)["lane"] for line in lines] == ["propose", "approve"]
    assert set(json.loads(lines[0])) >= {"id", "at", "kind", "board", "card", "actor"}


def test_board_filter_from_flag_setting_and_all_boards(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(
        Reply(
            200,
            content_type="text/event-stream",
            stream=lambda write: write(b": x\n\n"),
        )
    )
    run(
        capsys, "watch", "--board", "beta", url=server.url, env={"KABAN_BOARD": "alpha"}
    )
    run(capsys, "watch", url=server.url, env={"KABAN_BOARD": "alpha"})
    run(capsys, "watch", "--all-boards", url=server.url, env={"KABAN_BOARD": "alpha"})
    run(capsys, "watch", url=server.url)
    assert [seen.target for seen in server.seen] == [
        "/api/v1/events/stream?board=beta",
        "/api/v1/events/stream?board=alpha",
        "/api/v1/events/stream",
        "/api/v1/events/stream",
    ]


def test_unknown_board_is_exit_4_with_nothing_on_stdout(
    capsys: pytest.CaptureFixture[str], fake_kaban: FakeKaban
) -> None:
    result = run(capsys, "watch", "--board", "nosuch", url=fake_kaban.url)
    assert (result.code, result.out) == (4, "")
    assert "no such board" in result.err


def test_nothing_is_printed_for_comment_lines(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(
        Reply(
            200,
            content_type="text/event-stream",
            stream=lambda write: write(b": a\n\n: b\n\n"),
        )
    )
    result = run(capsys, "watch", "--all-boards", url=server.url)
    assert result.out == ""


def test_watch_needs_no_actor(
    capsys: pytest.CaptureFixture[str], fake_kaban: FakeKaban
) -> None:
    thread, result = run_in_background(
        capsys, "watch", "--all-boards", url=fake_kaban.url, env={}
    )
    fake_kaban.wait_for_subscribers()
    fake_kaban.drop_streams()
    thread.join(10)
    assert result[0].code == 3  # the stream ended, not a usage error


# As a process


def start_watch(url: str, *extra: str) -> subprocess.Popen[str]:
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith("KABAN_") and k != "DATABEETS_CONFIG"
    }
    env["KABAN_NO_CONFIG"] = "1"
    env["KABAN_URL"] = url
    return subprocess.Popen(
        [sys.executable, "-m", "kaban_cli", "watch", "--all-boards", *extra],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=env,
    )


def test_a_line_arrives_in_a_pipe_before_the_next_event_and_sigint_exits_0(
    fake_kaban: FakeKaban,
) -> None:
    fake_kaban.add_card("task-0001")
    process = start_watch(fake_kaban.url)
    guard = threading.Timer(20, process.kill)
    guard.start()
    try:
        fake_kaban.wait_for_subscribers()
        fake_kaban.move("task-0001", "propose")
        assert process.stdout is not None
        first = process.stdout.readline()  # blocks until flushed: no more events yet
        assert "task-0001" in first and "propose" in first
        process.send_signal(signal.SIGINT)
        assert process.wait(timeout=5) == 0
    finally:
        guard.cancel()
        process.kill()
        process.communicate()


def test_sigint_exits_0_even_when_the_shell_started_it_ignoring_sigint(
    fake_kaban: FakeKaban,
) -> None:
    # A shell's background job starts with SIGINT ignored.
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith("KABAN_") and k != "DATABEETS_CONFIG"
    }
    env["KABAN_NO_CONFIG"] = "1"
    env["KABAN_URL"] = fake_kaban.url
    process = subprocess.Popen(
        [sys.executable, "-m", "kaban_cli", "watch", "--all-boards"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=env,
        preexec_fn=lambda: signal.signal(signal.SIGINT, signal.SIG_IGN),
    )
    guard = threading.Timer(20, process.kill)
    guard.start()
    try:
        fake_kaban.wait_for_subscribers()
        process.send_signal(signal.SIGINT)
        assert process.wait(timeout=5) == 0
    finally:
        guard.cancel()
        process.kill()
        process.communicate()


# Edit events share the stream with moves


def message(kind: str, data: dict[str, object]) -> bytes:
    return f"event: {kind}\ndata: {json.dumps(data)}\n\n".encode()


MOVED: dict[str, object] = {
    "kind": "card.moved",
    "at": "2026-11-28T10:12:03Z",
    "board": "factory",
    "card": "task-0042",
    "from": "inbox",
    "lane": "propose",
    "actor": "agent:triage",
}
UPDATED: dict[str, object] = {
    "kind": "card.updated",
    "at": "2026-11-28T10:13:40Z",
    "board": "factory",
    "card": "task-0042",
    "lane": "propose",
    "actor": "agent:orchestrator",
    "fields": ["body", "goal"],
}
# A kind this client does not know. It was `card.commented` until the
# add-card-comments change made that one known (and printed).
UNKNOWN: dict[str, object] = {
    "kind": "card.archived",
    "board": "factory",
    "card": "task-0042",
}


def mixed_stream(stand_in: MakeStandIn) -> StandIn:
    def script(write: Writer) -> None:
        write(b": open\n\n")
        write(message("card.moved", MOVED))
        write(message("card.archived", UNKNOWN))
        write(message("card.updated", UPDATED))

    return stand_in(Reply(200, content_type="text/event-stream", stream=script))


def test_an_edit_is_a_line_with_updated_where_a_move_has_its_old_lane(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    result = run(capsys, "watch", "--all-boards", url=mixed_stream(stand_in).url)
    moved, edited = (line.split("\t") for line in result.out.splitlines())
    assert moved == [
        "2026-11-28T10:12:03Z", "factory", "task-0042", "inbox", "propose",
        "agent:triage",
    ]  # fmt: skip
    assert edited == [
        "2026-11-28T10:13:40Z", "factory", "task-0042", "updated", "propose",
        "agent:orchestrator", "body,goal",
    ]  # fmt: skip
    assert result.out.count("\n") == 2  # nothing for the unknown kind


def test_json_lines_are_the_events_as_received_in_stream_order(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = mixed_stream(stand_in)
    result = run(capsys, "watch", "--all-boards", "--json", url=server.url)
    assert [json.loads(line) for line in result.out.splitlines()] == [MOVED, UPDATED]


def test_a_field_name_in_an_edit_line_is_escaped(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    edit = UPDATED | {"fields": [f"a{chr(0x1B)}"]}

    def script(write: Writer) -> None:
        write(message("card.updated", edit))

    server = stand_in(Reply(200, content_type="text/event-stream", stream=script))
    result = run(capsys, "watch", "--all-boards", url=server.url)
    assert chr(0x1B) not in result.out and result.out.endswith("\ta\\u001b\n")
