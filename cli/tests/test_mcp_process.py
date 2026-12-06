"""`kaban mcp` as a separate process, as a harness starts it (task 5.1): what
goes to which stream, start-up refusals, the end of input, the rate limit, a
silent server, and the token in no output."""

import json
import os
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any

import pytest

from tests.mcphelp import TOKEN, call, line, request
from tests.standin import Reply, Seen, StandIn

MakeStandIn = Callable[..., StandIn]
CARD = {
    "id": "task-0001",
    "board": "alpha",
    "lane": "inbox",
    "title": "A",
    "revision": 1,
    "body": "",
}
START_LINE = b"kaban mcp: serving board alpha as agent:test\n"


def environment(url: str, **extra: str) -> dict[str, str]:
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith("KABAN_") and k != "DATABEETS_CONFIG"
    }
    env.update(
        {
            "KABAN_NO_CONFIG": "1",
            "KABAN_URL": url,
            "KABAN_ACTOR": "agent:test",
            "KABAN_BOARD": "alpha",
        }
    )
    for name, value in extra.items():
        if value == "<unset>":
            env.pop(name, None)
        else:
            env[name] = value
    return env


def start(url: str, *argv: str, **extra: str) -> subprocess.Popen[bytes]:
    return subprocess.Popen(
        [sys.executable, "-m", "kaban_cli", "mcp", *argv],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=environment(url, **extra),
    )


def session(
    url: str, payload: bytes, *argv: str, **extra: str
) -> tuple[int, bytes, bytes, float]:
    """Write everything, close the input, and wait; how long the exit took
    after the close."""
    process = start(url, *argv, **extra)
    assert process.stdin is not None
    process.stdin.write(payload)
    process.stdin.flush()
    out_parts: list[bytes] = []
    reader = threading.Thread(
        target=lambda: out_parts.append(process.stdout.read())  # type: ignore[union-attr]
    )
    reader.start()
    process.stdin.close()
    closed = time.monotonic()
    code = process.wait(timeout=60)
    took = time.monotonic() - closed
    reader.join(timeout=10)
    assert process.stderr is not None
    err = process.stderr.read()
    process.stderr.close()
    process.stdout.close()  # type: ignore[union-attr]
    return code, out_parts[0], err, took


def messages(out: bytes) -> list[dict[str, Any]]:
    assert out == b"" or out.endswith(b"\n")
    parsed = [json.loads(item) for item in out.split(b"\n")[:-1]]
    for message in parsed:
        assert isinstance(message, dict) and message["jsonrpc"] == "2.0"
    return parsed


@contextmanager
def kept_open(url: str, *argv: str, **extra: str) -> Iterator[subprocess.Popen[bytes]]:
    process = start(url, *argv, **extra)
    try:
        yield process
    finally:
        if process.poll() is None:
            process.kill()
        process.wait(timeout=10)
        for stream in (process.stdin, process.stdout, process.stderr):
            if stream is not None:
                stream.close()


def test_a_whole_session_with_refusals(stand_in: MakeStandIn) -> None:
    stand = stand_in(Reply(404, {"error": "no such card"}))
    code, out, err, took = session(
        stand.url,
        line(request("server/discover", 1))
        + line(request("tools/list", 2))
        + line(call("show_card", {"card": "task-999999"}, 3))
        + b"{oops\n"
        + line(request("resources/list", 4)),
    )
    assert code == 0 and took < 2
    found = messages(out)
    assert len(found) == 5
    assert found[2]["result"]["structuredContent"]["status"] == 404
    assert err == START_LINE


def test_ends_with_its_input_and_starts_without_a_server(closed_port: int) -> None:
    code, out, err, took = session(
        f"http://127.0.0.1:{closed_port}",
        line(request("server/discover", 1)) + line(request("tools/list", 2)),
    )
    assert code == 0 and took < 2
    assert all("result" in message for message in messages(out))


@pytest.mark.parametrize(
    ("argv", "extra"),
    [
        ((), {"KABAN_BOARD": "<unset>"}),
        ((), {"KABAN_BOARD": ""}),
        (("--board", "alpha", "--all-boards"), {}),
        (("--url", "http://127.0.0.1:{port}/api/v1"), {}),
        (("--colour", "red"), {}),
        ((), {"KABAN_RUN": "r1"}),
        (("--all-boards", "--card", "task-0001"), {}),
        (("--all-boards",), {"KABAN_CARD": "task-0001"}),
        (("--actor", ""), {}),
        ((), {"KABAN_TOKEN": "kaban_secret-typo"}),
        ((), {"KABAN_TOKEN_FILE": "/nonexistent/token"}),
        ((), {"KABAN_TOKEN": TOKEN, "KABAN_TOKEN_FILE": "/nonexistent/token"}),
        ((), {"KABAN_TOKEN": TOKEN, "KABAN_URL": "http://kaban.example:4180"}),
        (("--json",), {}),
    ],
)
def test_start_up_refusals(
    stand_in: MakeStandIn, argv: tuple[str, ...], extra: dict[str, str]
) -> None:
    stand = stand_in(Reply(200, {"cards": []}))
    argv = tuple(item.replace("{port}", str(stand.port)) for item in argv)
    with kept_open(stand.url, *argv, **extra) as process:  # input stays open
        code = process.wait(timeout=5)
        assert process.stdout is not None and process.stderr is not None
        out, err = process.stdout.read(), process.stderr.read()
    assert (code, out) == (2, b"")
    # With --json the client writes its error as a JSON object, on standard
    # error too.
    assert err.count(b"\n") == 1, err
    assert err.startswith(b'{"error"' if "--json" in argv else b"kaban: "), err
    assert b"secret" not in err and TOKEN.encode() not in err
    assert stand.seen == []


def test_a_token_is_never_shown(stand_in: MakeStandIn) -> None:
    def handle(seen: Seen) -> Reply:
        return Reply(401, {"error": "no valid access token"})

    stand = stand_in(handle)
    code, out, err, _ = session(
        stand.url,
        line(call("whoami", {}, 1)) + line(call("create_card", {"title": "A"}, 2)),
        KABAN_TOKEN=TOKEN,
        KABAN_ACTOR="<unset>",
    )
    assert code == 0
    found = messages(out)
    assert [m["result"]["structuredContent"]["status"] for m in found] == [401, 401]
    for stream in (out, err):
        assert TOKEN.encode() not in stream and TOKEN[6:].encode() not in stream
    assert err == b"kaban mcp: serving board alpha as the token's actor\n"
    assert [s.headers.get("authorization") for s in stand.seen] == [
        f"Bearer {TOKEN}"
    ] * 2


def test_default_actor_starts_cleanly_as_owner(stand_in: MakeStandIn) -> None:
    stand = stand_in(Reply(200, {"identity": False, "actor": None}))
    code, out, err, _ = session(
        stand.url,
        line(call("whoami", {}, 1)),
        KABAN_ACTOR="<unset>",
    )
    assert code == 0
    assert messages(out)[0]["result"]["structuredContent"]["actor"] == "owner"
    assert err == b"kaban mcp: serving board alpha as owner\n"


def test_malformed_and_over_long_lines(closed_port: int) -> None:
    padded = b'{"jsonrpc": "2.0", "id": 1, "method": "ping"}'
    padded += b" " * (5 * 1024 * 1024 - len(padded))
    code, out, err, _ = session(
        f"http://127.0.0.1:{closed_port}",
        padded
        + b"\n"
        + b'{"jsonrpc": "2.0", "id": 2, "method": "ping", "x": "\xff"}\n'
        + b"[]\n"
        + line({"jsonrpc": "2.0", "id": 9, "method": "ping"}),
    )
    found = messages(out)
    assert [m.get("error", {}).get("code") for m in found] == [
        -32600,
        -32700,
        -32600,
        None,
    ]
    assert found[3]["id"] == 9 and code == 0


def test_twenty_calls_in_one_write(stand_in: MakeStandIn) -> None:
    times: list[float] = []

    def handle(seen: Seen) -> Reply:
        times.append(time.monotonic())
        return Reply(200, {"cards": []})

    stand = stand_in(handle)
    payload = b"".join(line(call("list_cards", {}, n)) for n in range(20))
    code, out, _, _ = session(stand.url, payload)
    found = messages(out)
    assert len(found) == 20 and code == 0
    limited = [
        m["result"]["structuredContent"] for m in found if m["result"]["isError"]
    ]
    assert limited and all(e["status"] is None and "wait" in e["hint"] for e in limited)
    for index, first in enumerate(times):
        assert sum(1 for t in times[index:] if t - first < 1) <= 10


def test_a_request_during_a_slow_call_is_answered_after_it(
    stand_in: MakeStandIn,
) -> None:
    def handle(seen: Seen) -> Reply:
        time.sleep(1)
        return Reply(200, {"cards": []})

    stand = stand_in(handle)
    code, out, _, _ = session(
        stand.url,
        line(call("list_cards", {}, 1))
        + line({"jsonrpc": "2.0", "id": 2, "method": "ping"}),
    )
    assert [m["id"] for m in messages(out)] == [1, 2]


def test_a_server_that_never_answers(stand_in: MakeStandIn) -> None:
    stand = stand_in(Reply(hang=True))
    with kept_open(stand.url) as process:
        assert process.stdin is not None and process.stdout is not None
        process.stdin.write(line(call("list_cards", {}, 1)))
        process.stdin.flush()
        sent = time.monotonic()
        answer = json.loads(process.stdout.readline())
        took = time.monotonic() - sent
        process.stdin.write(line({"jsonrpc": "2.0", "id": 2, "method": "ping"}))
        process.stdin.flush()
        assert json.loads(process.stdout.readline())["result"] == {}
        process.stdin.close()
        assert process.wait(timeout=5) == 0
    error = answer["result"]["structuredContent"]
    assert error["status"] is None and 10 <= took < 15


STRAY = """
import os, sys
from kaban_cli.settings import Session
from kaban_mcp import serve, tools

def noisy(context, board, args):
    print("stray print")
    os.write(1, b"stray write\\n")
    sys.stdout.write("stray stdout\\n")
    return {"ok": True}

tools.SPECS = tuple(
    tools._Spec(**{**spec.__dict__, "handler": noisy}) if spec.name == "whoami"
    else spec
    for spec in tools.SPECS
)
serve.run(Session("http://127.0.0.1:9", "alpha", False, None, None, "a", None))
"""


def test_nothing_else_reaches_the_protocol_channel() -> None:
    process = subprocess.run(
        [sys.executable, "-c", STRAY],
        input=line(call("whoami", {}, 1)),
        capture_output=True,
        timeout=30,
    )
    assert process.returncode == 0, process.stderr
    (answer,) = messages(process.stdout)
    assert answer["result"]["structuredContent"] == {"ok": True}
    for words in (b"stray print", b"stray write", b"stray stdout"):
        assert words in process.stderr


def test_a_closed_output_ends_the_program_quietly(stand_in: MakeStandIn) -> None:
    stand = stand_in(Reply(200, {"cards": []}))
    with kept_open(stand.url) as process:
        assert process.stdin is not None and process.stdout is not None
        process.stdout.close()
        try:
            for n in range(50):
                process.stdin.write(line({"jsonrpc": "2.0", "id": n, "method": "ping"}))
                process.stdin.flush()
        except BrokenPipeError:
            pass
        assert process.wait(timeout=10) == 0
        assert process.stderr is not None
        assert process.stderr.read() == START_LINE


def test_a_closed_standard_error_stops_nothing(stand_in: MakeStandIn) -> None:
    stand = stand_in(Reply(200, {"cards": []}))
    read_end, write_end = os.pipe()
    os.close(read_end)  # the harness stopped reading before anything was sent
    try:
        process = subprocess.Popen(
            [sys.executable, "-m", "kaban_cli", "mcp"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=write_end,
            env=environment(stand.url),
        )
    finally:
        os.close(write_end)
    out, _ = process.communicate(
        line(request("server/discover", 1)) + line(call("list_cards", {}, 2)),
        timeout=30,
    )
    found = messages(out)
    assert [m["id"] for m in found] == [1, 2]
    assert "result" in found[0] and found[1]["result"]["isError"] is False
    assert process.returncode == 0


def test_several_slow_requests_share_one_time_limit(stand_in: MakeStandIn) -> None:
    workflow = {
        "start": "inbox",
        "lanes": [{"slug": "inbox", "name": "Inbox", "kind": "queue"}],
        "transitions": [],
        "actors": {"owner": ["owner"], "dispatcher": ["dispatcher"]},
    }

    def slow(seen: Seen) -> Reply:
        time.sleep(6)
        if seen.target.endswith("/workflow"):
            return Reply(200, workflow)
        return Reply(200, CARD)

    stand = stand_in(slow)
    with kept_open(stand.url) as process:
        assert process.stdin is not None and process.stdout is not None
        process.stdin.write(line(call("allowed_moves", {"card": "task-0001"}, 1)))
        process.stdin.flush()
        sent = time.monotonic()
        answer = json.loads(process.stdout.readline())
        took = time.monotonic() - sent
        process.stdin.close()
        assert process.wait(timeout=10) == 0
    found = answer["result"]
    assert found["isError"] is True and found["structuredContent"]["status"] is None
    assert 10 <= took < 15
