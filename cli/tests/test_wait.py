"""`card wait`, against a fake board that can be moved, cut off and silenced."""

import json
import threading
import time
from collections.abc import Callable

import pytest

from kaban_cli.errors import TimedOut
from kaban_cli.wait import wait_for_lane
from tests.fakekaban import FakeKaban
from tests.helpers import Run, run
from tests.standin import Reply, Seen, StandIn, Writer

ENV = {"KABAN_BOARD": "alpha"}


def wait_in_background(
    capsys: pytest.CaptureFixture[str], fake: FakeKaban, *argv: str
) -> tuple[threading.Thread, list[Run]]:
    result: list[Run] = []
    thread = threading.Thread(
        target=lambda: result.append(
            run(capsys, "card", "wait", *argv, url=fake.url, env=ENV)
        )
    )
    thread.start()
    return thread, result


def test_already_in_the_lane_prints_the_card_as_listed(
    capsys: pytest.CaptureFixture[str], fake_kaban: FakeKaban
) -> None:
    fake_kaban.add_card("task-0001", "propose")
    started = time.monotonic()
    result = run(
        capsys,
        "card",
        "wait",
        "task-0001",
        "propose",
        "--json",
        url=fake_kaban.url,
        env=ENV,
    )
    assert result.code == 0 and time.monotonic() - started < 2
    listed = {"id": "task-0001", "lane": "propose", "title": "task-0001", "revision": 1}
    assert json.loads(result.out) == listed


def test_text_output_is_the_id_and_the_lane(
    capsys: pytest.CaptureFixture[str], fake_kaban: FakeKaban
) -> None:
    fake_kaban.add_card("task-0001", "propose")
    result = run(
        capsys, "card", "wait", "task-0001", "PROPOSE", url=fake_kaban.url, env=ENV
    )
    assert (result.code, result.out, result.err) == (0, "task-0001\tpropose\n", "")


def test_other_cards_and_other_lanes_do_not_end_the_wait(
    capsys: pytest.CaptureFixture[str], fake_kaban: FakeKaban
) -> None:
    fake_kaban.add_card("task-0001")
    fake_kaban.add_card("task-0002")
    thread, result = wait_in_background(capsys, fake_kaban, "task-0001", "approve")
    fake_kaban.wait_for_subscribers()
    fake_kaban.move("task-0002", "approve")  # right lane, wrong card
    fake_kaban.move("task-0001", "propose")  # right card, wrong lane
    thread.join(0.5)
    assert thread.is_alive()
    fake_kaban.move("task-0001", "approve")
    thread.join(5)
    assert result[0].code == 0 and result[0].out == "task-0001\tapprove\n"


def test_forgiving_lane_name(
    capsys: pytest.CaptureFixture[str], fake_kaban: FakeKaban
) -> None:
    fake_kaban.add_card("task-0001")
    thread, result = wait_in_background(capsys, fake_kaban, "task-0001", "Needs_Input")
    fake_kaban.wait_for_subscribers()
    fake_kaban.move("task-0001", "needs-input")
    thread.join(5)
    assert result[0].out == "task-0001\tneeds-input\n"


def test_a_card_that_moved_on_is_printed_from_the_full_list(
    capsys: pytest.CaptureFixture[str], fake_kaban: FakeKaban
) -> None:
    fake_kaban.add_card("task-0001")
    thread, result = wait_in_background(capsys, fake_kaban, "task-0001", "propose")
    fake_kaban.wait_for_subscribers()
    # The event says the card entered `propose`, but by the time the list is
    # read it is in `approve`.
    fake_kaban.move("task-0001", "approve", announce=False)
    fake_kaban.announce("task-0001", "inbox", "propose")
    thread.join(5)
    assert result[0].code == 0 and result[0].out == "task-0001\tapprove\n"


def test_an_edit_event_naming_the_lane_does_not_end_the_wait(
    capsys: pytest.CaptureFixture[str], fake_kaban: FakeKaban
) -> None:
    fake_kaban.add_card("task-0001")
    thread, result = wait_in_background(capsys, fake_kaban, "task-0001", "propose")
    fake_kaban.wait_for_subscribers()
    fake_kaban.announce_edit("task-0001", "propose")
    thread.join(1)
    assert thread.is_alive(), "an edit ended the wait"
    fake_kaban.move("task-0001", "propose")
    thread.join(5)
    assert result[0].code == 0 and result[0].out == "task-0001\tpropose\n"


def test_a_malformed_edit_event_does_not_end_the_wait_with_exit_6(
    capsys: pytest.CaptureFixture[str], stand_in: Callable[..., StandIn]
) -> None:
    moved = {
        "kind": "card.moved", "at": "t", "board": "alpha", "card": "task-0001",
        "from": "inbox", "lane": "propose", "actor": "x",
    }  # fmt: skip
    state = {"lane": "inbox"}

    def handler(seen: Seen) -> Reply:
        if seen.target.startswith("/api/v1/events/stream"):

            def script(write: Writer) -> None:
                write(b"event: card.updated\ndata: {oops\n\n")
                write(b'event: card.updated\ndata: {"kind": "card.updated"}\n\n')
                time.sleep(0.3)
                state["lane"] = "propose"
                write(f"event: card.moved\ndata: {json.dumps(moved)}\n\n".encode())

            return Reply(200, content_type="text/event-stream", stream=script)
        card = {"id": "task-0001", "lane": state["lane"], "title": "A", "revision": 1}
        in_lane = "lane=propose" not in seen.target or state["lane"] == "propose"
        return Reply(200, {"cards": [card] if in_lane else []})

    server = stand_in(handler)
    result = run(
        capsys, "card", "wait", "task-0001", "propose", url=server.url, env=ENV
    )
    assert (result.code, result.out) == (0, "task-0001\tpropose\n")


def test_an_event_after_a_reconnect_is_heard(fake_kaban: FakeKaban) -> None:
    fake_kaban.add_card("task-0001")
    found: list[dict[str, object]] = []
    thread = threading.Thread(
        target=lambda: found.append(
            wait_for_lane(fake_kaban.url, "alpha", "task-0001", "verify", None, 0.05)
        )
    )
    thread.start()
    fake_kaban.wait_for_subscribers()
    fake_kaban.drop_streams()
    fake_kaban.wait_for_opens(2)  # the wait has noticed and reconnected
    fake_kaban.move("task-0001", "verify")
    thread.join(5)
    assert found and found[0]["lane"] == "verify"


def test_a_move_made_while_disconnected_is_found_after_reconnecting(
    fake_kaban: FakeKaban,
) -> None:
    fake_kaban.add_card("task-0001")
    found: list[dict[str, object]] = []
    thread = threading.Thread(
        target=lambda: found.append(
            wait_for_lane(fake_kaban.url, "alpha", "task-0001", "verify", None, 0.05)
        )
    )
    thread.start()
    fake_kaban.wait_for_subscribers()
    fake_kaban.move("task-0001", "verify", announce=False)  # nobody hears of it
    fake_kaban.drop_streams()
    thread.join(5)
    assert found and found[0]["lane"] == "verify"


def test_a_server_that_cannot_be_reached_at_the_start_is_exit_3(
    capsys: pytest.CaptureFixture[str], closed_port: int
) -> None:
    started = time.monotonic()
    for extra in ((), ("--timeout", "30")):
        result = run(
            capsys, "card", "wait", "c", "verify", *extra,
            url=f"http://127.0.0.1:{closed_port}", env=ENV,
        )  # fmt: skip
        assert (result.code, result.out) == (3, "")
        assert f"127.0.0.1:{closed_port}" in result.err
    assert time.monotonic() - started < 5


def test_after_the_first_answer_a_gone_server_is_retried_until_time_is_up(
    fake_kaban: FakeKaban,
) -> None:
    fake_kaban.add_card("task-0001")
    outcome: list[BaseException] = []

    def wait() -> None:
        try:
            wait_for_lane(fake_kaban.url, "alpha", "task-0001", "verify", 1.5, 0.05)
        except BaseException as error:
            outcome.append(error)

    thread = threading.Thread(target=wait)
    thread.start()
    fake_kaban.wait_for_subscribers()
    fake_kaban.close()  # the server goes away for good
    thread.join(10)
    assert len(outcome) == 1 and isinstance(outcome[0], TimedOut)


def test_time_runs_out_with_exit_7_and_nothing_on_stdout(
    capsys: pytest.CaptureFixture[str], fake_kaban: FakeKaban
) -> None:
    fake_kaban.add_card("task-0001")
    started = time.monotonic()
    result = run(
        capsys,
        "card",
        "wait",
        "task-0001",
        "archive",
        "--timeout",
        "1",
        url=fake_kaban.url,
        env=ENV,
    )
    assert (result.code, result.out) == (7, "")
    assert result.err.startswith("kaban: ") and "task-0001" in result.err
    assert 0.9 < time.monotonic() - started < 3


def test_a_silent_server_and_a_short_time_limit_is_exit_7(
    capsys: pytest.CaptureFixture[str], stand_in: Callable[..., StandIn]
) -> None:
    server = stand_in(Reply(hang=True))
    started = time.monotonic()
    result = run(
        capsys,
        "card",
        "wait",
        "c",
        "archive",
        "--timeout",
        "1",
        url=server.url,
        env=ENV,
    )
    assert (result.code, result.out) == (7, "")
    assert 0.9 < time.monotonic() - started < 4


def test_a_silent_server_without_a_shorter_limit_is_exit_3_after_10_seconds(
    capsys: pytest.CaptureFixture[str], stand_in: Callable[..., StandIn]
) -> None:
    server = stand_in(Reply(hang=True))
    started = time.monotonic()
    result = run(
        capsys,
        "card",
        "wait",
        "c",
        "archive",
        "--timeout",
        "60",
        url=server.url,
        env=ENV,
    )
    assert (result.code, result.out) == (3, "")
    assert 9.5 < time.monotonic() - started < 15


def test_time_runs_out_as_json_with_null_status(
    capsys: pytest.CaptureFixture[str], fake_kaban: FakeKaban
) -> None:
    fake_kaban.add_card("task-0001")
    result = run(
        capsys, "card", "wait", "task-0001", "archive", "--timeout", "0.3", "--json",
        url=fake_kaban.url, env=ENV,
    )  # fmt: skip
    assert result.code == 7 and json.loads(result.err)["status"] is None


@pytest.mark.parametrize("timeout", ["0", "-1", "soon", "nan", "inf"])
def test_bad_timeouts_are_usage_errors_with_no_request(
    capsys: pytest.CaptureFixture[str], fake_kaban: FakeKaban, timeout: str
) -> None:
    result = run(
        capsys, "card", "wait", "task-0001", "archive", "--timeout", timeout,
        url=fake_kaban.url, env=ENV,
    )  # fmt: skip
    assert (result.code, result.out) == (2, "")
    assert fake_kaban.server.seen == []


def test_unknown_card_is_exit_4(
    capsys: pytest.CaptureFixture[str], fake_kaban: FakeKaban
) -> None:
    started = time.monotonic()
    result = run(
        capsys, "card", "wait", "task-999999", "propose", url=fake_kaban.url, env=ENV
    )
    assert (result.code, result.out) == (4, "")
    assert "task-999999" in result.err and time.monotonic() - started < 5


def test_unknown_board_is_exit_4(
    capsys: pytest.CaptureFixture[str], fake_kaban: FakeKaban
) -> None:
    result = run(
        capsys, "card", "wait", "t", "propose", "--board", "nosuch", url=fake_kaban.url
    )
    assert (result.code, result.out) == (4, "")


def test_a_lane_the_server_refuses_is_exit_1_before_waiting(
    capsys: pytest.CaptureFixture[str], fake_kaban: FakeKaban
) -> None:
    fake_kaban.add_card("task-0001")
    started = time.monotonic()
    result = run(
        capsys, "card", "wait", "task-0001", "done", url=fake_kaban.url, env=ENV
    )
    assert (result.code, result.out) == (1, "")
    assert "done is not a lane" in result.err and time.monotonic() - started < 5


def test_no_board_is_a_usage_error(
    capsys: pytest.CaptureFixture[str], fake_kaban: FakeKaban
) -> None:
    result = run(capsys, "card", "wait", "t", "propose", url=fake_kaban.url)
    assert result.code == 2 and fake_kaban.server.seen == []


def test_the_time_limit_holds_against_a_stream_that_trickles(
    capsys: pytest.CaptureFixture[str], stand_in: Callable[..., StandIn]
) -> None:
    def handler(seen: Seen) -> Reply:
        if seen.target.startswith("/api/v1/events/stream"):

            def endless(write: Writer) -> None:
                for _ in range(400):  # a comment byte every 0.05 s, for 20 s
                    write(b":")
                    time.sleep(0.05)

            return Reply(200, content_type="text/event-stream", stream=endless)
        if "lane=" in seen.target:
            return Reply(200, {"cards": []})
        return Reply(200, {"cards": [{"id": "c", "lane": "inbox", "title": "c"}]})

    server = stand_in(handler)
    started = time.monotonic()
    result = run(
        capsys,
        "card",
        "wait",
        "c",
        "archive",
        "--timeout",
        "1",
        url=server.url,
        env=ENV,
    )
    assert (result.code, result.out) == (7, "")
    assert time.monotonic() - started < 4
