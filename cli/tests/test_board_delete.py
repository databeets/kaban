"""`board delete`, and `watch` and `card wait` when a board is deleted
(`add-board-delete`), against stand-ins."""

import json
import sys
import threading
import time
from collections.abc import Callable
from typing import Any

import pytest

from kaban_cli.errors import BoardGone
from kaban_cli.wait import wait_for_lane
from kaban_client.client import Client
from kaban_client.errors import ApiRefused, UnexpectedAnswer
from tests.fakekaban import FakeKaban
from tests.helpers import BOARD_ALPHA, Run, run
from tests.standin import Reply, Seen, StandIn, Writer

MakeStandIn = Callable[..., StandIn]
TOKEN = "kaban_" + "ab" * 32
DELETED_AT = "2026-11-28T09:30:05Z"
ANSWER = {
    "board": BOARD_ALPHA,
    "cards": 2,
    "deleted_at": DELETED_AT,
}


class NoInput:
    """A standard input that fails the test if anything reads it."""

    def read(self, *args: Any) -> str:
        raise AssertionError("standard input was read")

    readline = read
    buffer = property(lambda self: self)

    def isatty(self) -> bool:
        return True


@pytest.fixture(autouse=True)
def no_input(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "stdin", NoInput())


# The request


def test_the_request(capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn) -> None:
    server = stand_in(Reply(200, ANSWER))
    result = run(
        capsys, "board", "delete", "alpha", "--confirm", "alpha", "--actor", "owner",
        url=server.url,
    )  # fmt: skip
    assert result.code == 0 and result.err == ""
    (seen,) = server.seen
    assert (seen.method, seen.target) == ("POST", "/api/v1/boards/alpha/delete")
    assert seen.json() == {"actor": "owner", "confirm": "alpha"}
    assert seen.headers["content-type"] == "application/json"
    assert "authorization" not in seen.headers
    assert result.out == f"deleted alpha: 2 cards, kept in database ({DELETED_AT})\n"


def test_the_actor_from_the_environment(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(200, ANSWER))
    result = run(
        capsys, "board", "delete", "alpha", "--confirm", "alpha",
        url=server.url, env={"KABAN_ACTOR": "desk"},
    )  # fmt: skip
    assert result.code == 0
    assert server.seen[0].json() == {"actor": "desk", "confirm": "alpha"}


def test_with_a_token_and_no_actor(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(200, ANSWER))
    result = run(
        capsys, "board", "delete", "alpha", "--confirm", "alpha",
        url=server.url, env={"KABAN_TOKEN": TOKEN},
    )  # fmt: skip
    assert result.code == 0, result.err
    (seen,) = server.seen
    assert seen.json() == {"confirm": "alpha"}
    assert seen.headers["authorization"] == f"Bearer {TOKEN}"
    assert TOKEN not in result.out + result.err


def test_with_a_token_and_an_actor(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(200, ANSWER))
    run(
        capsys, "board", "delete", "alpha", "--confirm", "alpha", "--actor", "owner",
        url=server.url, env={"KABAN_TOKEN": TOKEN},
    )  # fmt: skip
    assert server.seen[0].json() == {"actor": "owner", "confirm": "alpha"}


@pytest.mark.parametrize(
    ("count", "words"), [(0, "0 cards"), (1, "1 card"), (2, "2 cards")]
)
def test_the_text_line(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn, count: int, words: str
) -> None:
    server = stand_in(Reply(200, {**ANSWER, "cards": count}))
    result = run(
        capsys, "board", "delete", "alpha", "--confirm", "alpha", "--actor", "owner",
        url=server.url,
    )  # fmt: skip
    assert result.out == f"deleted alpha: {words}, kept in database ({DELETED_AT})\n"


def test_control_characters_in_the_answer_are_escaped(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    answer = {**ANSWER, "deleted_at": "2026-\x1b[2Jx\u202e"}
    server = stand_in(Reply(200, answer))
    result = run(
        capsys, "board", "delete", "alpha", "--confirm", "alpha", "--actor", "owner",
        url=server.url,
    )  # fmt: skip
    assert result.code == 0
    assert "\x1b" not in result.out and "\u202e" not in result.out
    assert "2026-\\u001b[2Jx\\u202e" in result.out


def test_as_json_the_answer_as_it_is(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    answer = {**ANSWER, "extra": [1, 2]}
    server = stand_in(Reply(200, answer))
    result = run(
        capsys, "board", "delete", "alpha", "--confirm", "alpha", "--actor", "owner",
        "--json", url=server.url,
    )  # fmt: skip
    assert result.code == 0
    (line,) = result.out.splitlines()
    assert json.loads(line) == answer


@pytest.mark.parametrize(
    "answer",
    [
        {k: v for k, v in ANSWER.items() if k != "deleted_at"},
        {**ANSWER, "cards": "2"},
        {**ANSWER, "cards": True},
        {**ANSWER, "cards": -1},
        {**ANSWER, "board": {"key": "alpha"}},
        {**ANSWER, "deleted_at": None},
    ],
)
def test_bad_answer_is_exit_6(
    capsys: pytest.CaptureFixture[str],
    stand_in: MakeStandIn,
    answer: dict[str, Any],
) -> None:
    server = stand_in(Reply(200, answer))
    result = run(
        capsys, "board", "delete", "alpha", "--confirm", "alpha", "--actor", "owner",
        url=server.url,
    )  # fmt: skip
    assert result.code == 6 and result.out == ""


# Usage errors (exit 2, no request)


@pytest.mark.parametrize(
    "argv",
    [
        ("board", "delete", "alpha", "--actor", "owner"),
        ("board", "delete", "alpha", "--confirm", "beta", "--actor", "owner"),
        ("board", "delete", "alpha", "--confirm", "Alpha", "--actor", "owner"),
        ("board", "delete", "alpha", "--confirm", " alpha", "--actor", "owner"),
        ("board", "delete", "--confirm", "alpha", "--actor", "owner"),
        (
            "board",
            "delete",
            "alpha",
            "--confirm",
            "alpha",
            "--board",
            "alpha",
            "--actor",
            "owner",
        ),
        ("board", "delete", "alpha", "--confirm", "alpha", "--actor", ""),
    ],
)
def test_usage_errors_send_nothing(
    capsys: pytest.CaptureFixture[str],
    stand_in: MakeStandIn,
    argv: tuple[str, ...],
) -> None:
    server = stand_in(Reply(200, ANSWER))
    result = run(capsys, *argv, url=server.url, env={})
    assert result.code == 2 and result.out == "" and result.err != ""
    assert server.seen == []


def test_delete_without_actor_defaults_to_owner(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(200, ANSWER))
    result = run(
        capsys, "board", "delete", "alpha", "--confirm", "alpha", url=server.url, env={}
    )
    assert result.code == 0 and server.seen[0].json() == {
        "actor": "owner",
        "confirm": "alpha",
    }


def test_kaban_board_env_does_not_choose_or_break_delete(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(200, ANSWER))
    result = run(
        capsys, "board", "delete", "alpha", "--confirm", "alpha",
        url=server.url, env={"KABAN_ACTOR": "owner", "KABAN_BOARD": "beta"},
    )  # fmt: skip
    assert result.code == 0
    assert server.seen[0].target == "/api/v1/boards/alpha/delete"


def test_help_names_board_delete_and_confirm(
    capsys: pytest.CaptureFixture[str],
) -> None:
    top = run(capsys, "--help")
    assert top.code == 0 and "board delete" in top.out
    sub = run(capsys, "board", "delete", "--help")
    assert sub.code == 0 and "--confirm" in sub.out


# Refusals


@pytest.mark.parametrize(
    ("status", "code", "body"),
    [
        (403, 1, {"error": "only an owner may delete alpha"}),
        (404, 4, {"error": "board not found"}),
        (409, 5, {"error": "busy on task-0001", "cards": ["task-0001"]}),
        (500, 6, {"error": "could not delete board alpha"}),
    ],
)
def test_refusal_exit_codes(
    capsys: pytest.CaptureFixture[str],
    stand_in: MakeStandIn,
    status: int,
    code: int,
    body: dict[str, Any],
) -> None:
    server = stand_in(Reply(status, body))
    result = run(
        capsys, "board", "delete", "alpha", "--confirm", "alpha", "--actor", "owner",
        url=server.url,
    )  # fmt: skip
    assert result.code == code and result.out == ""
    if status < 500:
        assert body["error"] in result.err
    else:
        assert "500" in result.err


def test_client_delete_board_directly(stand_in: MakeStandIn) -> None:
    server = stand_in(Reply(200, ANSWER))
    result = Client(server.url).delete_board("alpha", "alpha", "owner")
    assert result == ANSWER
    with pytest.raises(ApiRefused) as err:
        bad = stand_in(Reply(409, {"error": "busy", "cards": ["task-0001"]}))
        Client(bad.url).delete_board("alpha", "alpha", "owner")
    assert err.value.status == 409
    with pytest.raises(UnexpectedAnswer):
        weird = stand_in(Reply(200, {"board": BOARD_ALPHA, "cards": 0}))
        Client(weird.url).delete_board("alpha", "alpha", "owner")


# watch & card wait on board.deleted


def _stream_server(stand_in: MakeStandIn, chunks: list[bytes | None]) -> StandIn:
    def stream(writer: Writer) -> None:
        for chunk in chunks:
            if chunk is None:
                return
            writer(chunk)

    def handle(seen: Seen) -> Reply:
        return Reply(
            200, content_type="text/event-stream; charset=utf-8", stream=stream
        )

    return stand_in(handle)


def _deleted_sse(board: str = "alpha", actor: str = "owner") -> bytes:
    payload = {
        "id": "0000000000001-000000",
        "at": DELETED_AT,
        "source": "board",
        "kind": "board.deleted",
        "board": board,
        "actor": actor,
    }
    data = json.dumps(payload)
    return f"event: board.deleted\nid: {payload['id']}\ndata: {data}\n\n".encode()


def test_watch_single_board_exits_4_after_printing_delete(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = _stream_server(stand_in, [_deleted_sse("alpha", "owner"), None])
    result: Run = run(capsys, "watch", "--board", "alpha", url=server.url)
    assert result.code == 4
    assert result.out == f"{DELETED_AT}\talpha\t-\tdeleted\t-\towner\n"
    assert "alpha" in result.err


def test_watch_single_board_json_exits_4(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = _stream_server(stand_in, [_deleted_sse("alpha", "owner"), None])
    result = run(capsys, "watch", "--board", "alpha", "--json", url=server.url)
    assert result.code == 4
    (line,) = result.out.splitlines()
    assert json.loads(line)["kind"] == "board.deleted"
    err = json.loads(result.err)
    assert err["status"] is None and "alpha" in err["error"]


def test_watch_all_boards_prints_delete_and_keeps_going(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    moved = {
        "id": "0000000000002-000000",
        "at": DELETED_AT,
        "source": "board",
        "kind": "card.moved",
        "board": "beta",
        "card": "task-0001",
        "lane": "inbox",
        "from": None,
        "revision": 1,
        "key": "task-0001:inbox:1",
        "actor": "owner",
    }
    moved_sse = (
        f"event: card.moved\nid: {moved['id']}\ndata: {json.dumps(moved)}\n\n".encode()
    )
    server = _stream_server(stand_in, [_deleted_sse("alpha", "owner"), moved_sse, None])
    # Stream ends after both events -> exit 3 (lost stream), having printed both.
    result = run(capsys, "watch", "--all-boards", url=server.url)
    assert result.code == 3
    lines = result.out.splitlines()
    assert len(lines) == 2
    assert lines[0] == f"{DELETED_AT}\talpha\t-\tdeleted\t-\towner"
    assert "beta" in lines[1]


def test_card_wait_exits_4_on_board_deleted_event(fake_kaban: FakeKaban) -> None:
    fake_kaban.add_card("task-0001", "inbox")

    def trigger() -> None:
        deadline = time.monotonic() + 5
        while fake_kaban.opens < 1 and time.monotonic() < deadline:
            time.sleep(0.02)
        time.sleep(0.05)
        fake_kaban.delete_board(announce=True)

    t = threading.Thread(target=trigger, daemon=True)
    t.start()
    with pytest.raises(BoardGone) as gone:
        wait_for_lane(fake_kaban.url, "alpha", "task-0001", "archive", timeout=5)
    t.join(timeout=2)
    assert gone.value.board == "alpha"


def test_card_wait_exits_4_when_board_gone_after_reconnect(
    fake_kaban: FakeKaban,
) -> None:
    fake_kaban.add_card("task-0001", "inbox")

    def trigger() -> None:
        deadline = time.monotonic() + 5
        while fake_kaban.opens < 1 and time.monotonic() < deadline:
            time.sleep(0.02)
        time.sleep(0.05)
        # Board vanishes silently while stream drops; reconnect gets 404.
        fake_kaban.delete_board(announce=False)

    t = threading.Thread(target=trigger, daemon=True)
    t.start()
    with pytest.raises(BoardGone) as gone:
        wait_for_lane(
            fake_kaban.url, "alpha", "task-0001", "archive", timeout=5, retry_delay=0.05
        )
    t.join(timeout=2)
    assert gone.value.board == "alpha"
    assert gone.value.status == 404
