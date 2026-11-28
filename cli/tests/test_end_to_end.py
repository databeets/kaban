"""Every command against the real server, started as its documented command.

This is the builder's own check, over HTTP only; it imports nothing from the
server. It is the only place that proves the keys the client reads from
response bodies, which the OpenAPI document does not describe.
"""

import json
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Iterator
from pathlib import Path

import pytest

from tests.helpers import Run, run

SERVER_PROJECT = Path(__file__).parent.parent.parent / "server"

pytestmark = pytest.mark.skipif(
    shutil.which("uv") is None,
    reason="uv is not on the PATH, so the server cannot start",
)


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port: int = sock.getsockname()[1]
        return port


@pytest.fixture(scope="module")
def server_url(tmp_path_factory: pytest.TempPathFactory) -> Iterator[str]:
    port = free_port()
    env = {
        **{k: v for k, v in os.environ.items() if not k.startswith("KABAN_")},
        "KABAN_DATA_DIR": str(tmp_path_factory.mktemp("data")),
        "KABAN_PORT": str(port),
    }
    process = subprocess.Popen(
        ["uv", "run", "--project", str(SERVER_PROJECT), "kaban-server"],
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    url = f"http://127.0.0.1:{port}"
    try:
        deadline = time.monotonic() + 60
        while True:
            try:
                urllib.request.urlopen(f"{url}/api/v1/boards", timeout=2).close()
                break
            except urllib.error.URLError, OSError:
                assert process.poll() is None, "the server exited"
                assert time.monotonic() < deadline, "the server did not start"
                time.sleep(0.2)
        yield url
    finally:
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()


def kaban(
    capsys: pytest.CaptureFixture[str], url: str, *argv: str, actor: str = "agent:e2e"
) -> Run:
    return run(
        capsys, *argv, url=url, env={"KABAN_ACTOR": actor, "KABAN_BOARD": "alpha"}
    )


def test_every_command_against_the_real_server(
    capsys: pytest.CaptureFixture[str], server_url: str
) -> None:
    # board create / board list
    created = kaban(capsys, server_url, "board", "create", "alpha", "Alpha project")
    assert (created.code, created.out) == (0, "alpha\tAlpha project\n")
    assert kaban(capsys, server_url, "board", "create", "alpha", "Again").code == 5
    listed = json.loads(kaban(capsys, server_url, "board", "list", "--json").out)
    assert [board["key"] for board in listed["boards"]] == ["alpha"]
    assert kaban(capsys, server_url, "board", "list").out == "alpha\tAlpha project\n"

    # card add: plain, then with every option
    first = json.loads(kaban(capsys, server_url, "card", "add", "First", "--json").out)
    assert first["lane"] == "inbox" and first["revision"] == 1
    second = json.loads(
        kaban(
            capsys, server_url, "card", "add", "Second 👩‍💻",
            "--type", "duty:triage", "--goal", "g2", "--impact", "2", "--urgency", "3",
            "--source", "agent", "--repo", "kaban", "--change", "add-x",
            "--depends-on", first["id"], "--ai-budget-usd", "2.5",
            "--external-ref", "ABC-123", "--body", "Line one\n\tLine two\r\n", "--json",
        ).out
    )  # fmt: skip
    assert second["title"] == "Second 👩‍💻"
    assert second["depends_on"] == [first["id"]] and second["ai_budget_usd"] == 2.5
    assert second["body"] == "Line one\n\tLine two\r\n"
    refused = kaban(capsys, server_url, "card", "add", "X", "--impact", "5")
    assert refused.code == 1 and refused.out == "" and refused.err.startswith("kaban: ")

    # card list, with and without a lane
    text = kaban(capsys, server_url, "card", "list").out.splitlines()
    assert text == [
        f"{first['id']}\tinbox\tFirst",
        f"{second['id']}\tinbox\tSecond 👩‍💻",
    ]

    # card move with a forgiving lane name
    moved = kaban(capsys, server_url, "card", "move", second["id"], "needs_input")
    assert moved.out == f"{second['id']}\tneeds-input\trevision 2\n"
    in_lane = json.loads(
        kaban(capsys, server_url, "card", "list", "--lane", "Needs_Input", "--json").out
    )
    assert [card["id"] for card in in_lane["cards"]] == [second["id"]]
    assert kaban(capsys, server_url, "card", "move", first["id"], "done").code == 1
    assert kaban(capsys, server_url, "card", "move", "task-999999", "propose").code == 4

    # card wait: already there, then a lane it reaches while waited for
    there = kaban(capsys, server_url, "card", "wait", second["id"], "needs-input")
    assert there.out == f"{second['id']}\tneeds-input\n"
    result: list[Run] = []
    waiter = threading.Thread(
        target=lambda: result.append(
            kaban(
                capsys,
                server_url,
                "card",
                "wait",
                first["id"],
                "verify",
                "--timeout",
                "20",
            )
        )
    )
    waiter.start()
    time.sleep(1)
    kaban(capsys, server_url, "card", "move", first["id"], "propose")
    kaban(capsys, server_url, "card", "move", first["id"], "verify")
    waiter.join(15)
    assert result[0].out == f"{first['id']}\tverify\n"
    timed_out = kaban(
        capsys, server_url, "card", "wait", first["id"], "archive", "--timeout", "1"
    )
    assert (timed_out.code, timed_out.out) == (7, "")


def test_watch_receives_a_move_from_the_real_server(
    capsys: pytest.CaptureFixture[str], server_url: str
) -> None:
    kaban(capsys, server_url, "board", "create", "watched", "Watched")
    card = json.loads(
        kaban(
            capsys, server_url, "card", "add", "W", "--board", "watched", "--json"
        ).out
    )
    env = {k: v for k, v in os.environ.items() if not k.startswith("KABAN_")}
    env["KABAN_URL"] = server_url
    process = subprocess.Popen(
        [sys.executable, "-m", "kaban_cli", "watch", "--board", "watched", "--json"],
        stdout=subprocess.PIPE,
        text=True,
        env=env,
    )
    lines: list[str] = []
    assert process.stdout is not None
    reader = threading.Thread(target=lambda: lines.append(process.stdout.readline()))  # type: ignore[union-attr]
    reader.start()
    try:
        # There is no way to know when `watch` has subscribed, so keep moving
        # the card until it reports one.
        deadline = time.monotonic() + 20
        lane = "propose"
        while not lines and time.monotonic() < deadline:
            kaban(
                capsys,
                server_url,
                "card",
                "move",
                card["id"],
                lane,
                "--board",
                "watched",
            )
            lane = "approve" if lane == "propose" else "propose"
            reader.join(0.3)
        assert lines, "watch printed nothing"
        event = json.loads(lines[0])
        assert event["card"] == card["id"] and event["board"] == "watched"
        assert event["actor"] == "agent:e2e" and event["kind"] == "card.moved"
    finally:
        process.terminate()
        process.communicate()
