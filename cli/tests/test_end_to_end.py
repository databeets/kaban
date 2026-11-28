"""Every command against the real server, started as its documented command.

This is the builder's own check, over HTTP only; it imports nothing from the
server. It is the only place that proves the keys the client reads from
response bodies, which the OpenAPI document does not describe.
"""

import io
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
from typing import Any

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
def data_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return tmp_path_factory.mktemp("data")


@pytest.fixture(scope="module")
def server_url(data_dir: Path) -> Iterator[str]:
    port = free_port()
    env = {
        **{k: v for k, v in os.environ.items() if not k.startswith("KABAN_")},
        "KABAN_DATA_DIR": str(data_dir),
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


def as_json(result: Run) -> dict[str, Any]:
    parsed: dict[str, Any] = json.loads(result.out)
    return parsed


def test_show_and_edit_against_the_real_server(
    capsys: pytest.CaptureFixture[str],
    server_url: str,
    data_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def go(*argv: str) -> Run:
        return kaban(capsys, server_url, *argv, "--board", "editing")

    assert kaban(capsys, server_url, "board", "create", "editing", "Editing").code == 0
    added = as_json(
        go("card", "add", "Old", "--goal", "g1", "--body", "Steps", "--json")
    )
    card_id = added["id"]

    # card show: text, then JSON equal to what the API holds
    shown = go("card", "show", card_id)
    assert shown.code == 0
    lines = shown.out.splitlines()
    assert lines[:4] == [
        f"id: {card_id}",
        "board: editing",
        "title: Old",
        "lane: inbox",
    ]
    assert "goal: g1" in lines and "impact: -" in lines and len(lines) == 18 + 2
    assert lines[18:] == ["", "Steps"]
    shown_json = as_json(go("card", "show", card_id, "--json"))
    assert shown_json == {**added, "body": "Steps"}
    assert go("card", "show", "task-999999").code == 4

    # an edit at a stated revision
    first = go("card", "edit", card_id, "--title", "New", "--revision", "1")
    assert first.out == f"{card_id}\tinbox\trevision 2\n"

    # an edit at the latest revision, with the body from standard input
    monkeypatch.setattr(
        "sys.stdin", io.TextIOWrapper(io.BytesIO(b"Decision: use files.\n"))
    )
    second = go("card", "edit", card_id, "--latest", "--body-file", "-", "--json")
    assert second.code == 0 and as_json(second)["revision"] == 3
    assert as_json(go("card", "show", card_id, "--json"))["body"] == (
        "Decision: use files.\n"
    )

    # a clear, and an edit that changes nothing
    cleared = as_json(
        go("card", "edit", card_id, "--latest", "--clear", "goal", "--json")
    )
    assert cleared["goal"] is None and cleared["revision"] == 4
    same = go("card", "edit", card_id, "--latest", "--title", "New")
    assert same.out == f"{card_id}\tinbox\trevision 4\tunchanged\n"

    # a stale edit: exit 5, and the error holds the card the API has
    stale = go("card", "edit", card_id, "--title", "Late", "--revision", "1", "--json")
    assert (stale.code, stale.out) == (5, "")
    error = json.loads(stale.err)
    assert set(error) == {"error", "status", "card"} and error["status"] == 409
    assert error["card"] == as_json(go("card", "show", card_id, "--json"))
    assert error["card"]["title"] == "New" and error["card"]["revision"] == 4
    text = go("card", "edit", card_id, "--title", "Late", "--revision", "1")
    assert text.code == 5 and "(the card is now at revision 4)" in text.err

    # a stale move, then a current one
    assert go("card", "move", card_id, "propose", "--revision", "3").code == 5
    moved = go("card", "move", card_id, "propose", "--revision", "4")
    assert moved.out == f"{card_id}\tpropose\trevision 5\n"

    # a card file changed by hand: 409 with no card in the error
    other = as_json(go("card", "add", "Hand", "--body", "x", "--json"))
    file = data_dir / "boards" / "editing" / "cards" / f"{other['id']}.md"
    file.write_text(file.read_text(encoding="utf-8") + "by hand\n", encoding="utf-8")
    conflict = go(
        "card", "edit", other["id"], "--title", "X", "--revision", "1", "--json"
    )
    assert (conflict.code, conflict.out) == (5, "")
    assert set(json.loads(conflict.err)) == {"error", "status"}


def test_watch_receives_an_edit_from_the_real_server(
    capsys: pytest.CaptureFixture[str], server_url: str
) -> None:
    kaban(capsys, server_url, "board", "create", "edited", "Edited")
    card = json.loads(
        kaban(capsys, server_url, "card", "add", "E", "--board", "edited", "--json").out
    )
    env = {k: v for k, v in os.environ.items() if not k.startswith("KABAN_")}
    env["KABAN_URL"] = server_url
    process = subprocess.Popen(
        [sys.executable, "-m", "kaban_cli", "watch", "--board", "edited", "--json"],
        stdout=subprocess.PIPE,
        text=True,
        env=env,
    )
    lines: list[str] = []
    assert process.stdout is not None
    reader = threading.Thread(target=lambda: lines.append(process.stdout.readline()))  # type: ignore[union-attr]
    reader.start()
    try:
        # As above: keep editing until `watch` has subscribed and reports one.
        deadline = time.monotonic() + 20
        number = 0
        while not lines and time.monotonic() < deadline:
            number += 1
            edited = kaban(
                capsys, server_url, "card", "edit", card["id"], "--latest",
                "--title", f"E{number}", "--board", "edited",
            )  # fmt: skip
            assert edited.code == 0
            reader.join(0.3)
        assert lines, "watch printed nothing"
        event = json.loads(lines[0])
        assert event["kind"] == "card.updated" and event["card"] == card["id"]
        assert event["fields"] == ["title"] and event["actor"] == "agent:e2e"
    finally:
        process.terminate()
        process.communicate()


def test_ask_answer_watch_and_list_against_the_real_server(
    capsys: pytest.CaptureFixture[str], server_url: str
) -> None:
    """add-card-comments: an agent asks, the owner answers, the agent sees the
    answer arrive on `watch --json` and reads both with `card comments`."""
    board = ("--board", "asked")
    kaban(capsys, server_url, "board", "create", "asked", "Asked")
    card = as_json(kaban(capsys, server_url, "card", "add", "Q", *board, "--json"))
    probe = as_json(kaban(capsys, server_url, "card", "add", "P", *board, "--json"))
    assert (card["comment_count"], card["open_questions"]) == (0, [])
    env = {k: v for k, v in os.environ.items() if not k.startswith("KABAN_")}
    env["KABAN_URL"] = server_url
    process = subprocess.Popen(
        [sys.executable, "-m", "kaban_cli", "watch", "--board", "asked", "--json"],
        stdout=subprocess.PIPE,
        text=True,
        env=env,
    )
    lines: list[str] = []
    assert process.stdout is not None
    stdout = process.stdout

    def read_all() -> None:
        for line in stdout:
            lines.append(line)

    reader = threading.Thread(target=read_all, daemon=True)
    reader.start()
    try:
        # Comment on another card until `watch` has subscribed and reports one.
        deadline = time.monotonic() + 20
        while not lines and time.monotonic() < deadline:
            noted = kaban(
                capsys, server_url, "card", "comment", probe["id"], "--text", "ping",
                *board,
            )  # fmt: skip
            assert noted.code == 0
            reader.join(0.3)
        assert lines, "watch printed nothing"
        asked = as_json(
            kaban(
                capsys, server_url, "card", "comment", card["id"], "--question",
                "--text", "Which store?", *board, "--json", actor="agent:writer",
            )
        )  # fmt: skip
        assert (asked["id"], asked["kind"], asked["author"]) == (
            "c1",
            "question",
            "agent:writer",
        )
        read = as_json(kaban(capsys, server_url, "card", "show", card["id"], *board,
                             "--json"))  # fmt: skip
        assert (read["comment_count"], read["open_questions"]) == (1, ["c1"])
        answered = as_json(
            kaban(
                capsys, server_url, "card", "comment", card["id"], "--answers", "c1",
                "--text", "Files.", *board, "--json", actor="owner",
            )
        )  # fmt: skip
        assert (answered["kind"], answered["answers"]) == ("answer", "c1")
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            events = [json.loads(line) for line in lines]
            answers = [e for e in events if e.get("comment_kind") == "answer"]
            if answers:
                break
            time.sleep(0.05)
        (event,) = answers
        assert event["kind"] == "card.commented" and event["card"] == card["id"]
        assert (event["answers"], event["open_questions"]) == ("c1", [])
        listed = kaban(capsys, server_url, "card", "comments", card["id"], *board,
                       "--json")  # fmt: skip
        assert listed.code == 0
        assert json.loads(listed.out) == {"comments": [asked, answered]}
        text = kaban(capsys, server_url, "card", "comments", card["id"], *board)
        assert text.out.splitlines()[0].startswith("c1")
        assert "  Which store?" in text.out.splitlines()
        again = kaban(
            capsys, server_url, "card", "comment", card["id"], "--answers", "c1",
            "--text", "Again", *board,
        )  # fmt: skip
        assert (again.code, again.out) == (5, "")
        listed_cards = as_json(kaban(capsys, server_url, "card", "list", *board,
                                     "--json"))  # fmt: skip
        entry = next(c for c in listed_cards["cards"] if c["id"] == card["id"])
        assert (entry["comment_count"], entry["open_questions"]) == (2, [])
    finally:
        process.terminate()
        process.communicate(timeout=10)


def test_the_saved_api_description_is_what_the_real_server_serves(
    server_url: str,
) -> None:
    """Fails when the server's API has changed and the snapshot was not
    refreshed with `scripts/snapshot_openapi.py`."""
    with urllib.request.urlopen(f"{server_url}/api/openapi.json", timeout=10) as reply:
        served = json.load(reply)
    saved = json.loads(
        (Path(__file__).parent / "openapi.snapshot.json").read_text(encoding="utf-8")
    )
    assert served == saved
