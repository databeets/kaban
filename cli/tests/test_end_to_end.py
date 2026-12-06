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
        **{
            k: v
            for k, v in os.environ.items()
            if not k.startswith("KABAN_") and k != "DATABEETS_CONFIG"
        },
        "KABAN_NO_CONFIG": "1",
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
        # The zero width joiner of the emoji is in the escaped set.
        f"{second['id']}\tinbox\tSecond 👩\\u200d💻",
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
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith("KABAN_") and k != "DATABEETS_CONFIG"
    }
    env["KABAN_NO_CONFIG"] = "1"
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
    assert "goal: g1" in lines and "impact: -" in lines and len(lines) == 21 + 2
    assert lines[21:] == ["", "Steps"]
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

    # schedule & parent relationship + child display on parent show
    scheduled = as_json(
        go(
            "card",
            "edit",
            card_id,
            "--latest",
            "--start-date",
            "2026-12-01",
            "--due-date",
            "2026-12-20",
            "--json",
        )
    )
    assert (scheduled["start_date"], scheduled["due_date"]) == (
        "2026-12-01",
        "2026-12-20",
    )
    child = as_json(
        go(
            "card",
            "add",
            "Milestone A",
            "--start-date",
            "2026-12-05",
            "--due-date",
            "2026-12-10",
            "--parent-id",
            card_id,
            "--json",
        )
    )
    assert child["parent_id"] == card_id
    parent_text = go("card", "show", card_id).out
    assert "start_date: 2026-12-01\n" in parent_text
    assert "due_date: 2026-12-20\n" in parent_text
    assert f"children: {child['id']} (inbox: Milestone A)\n" in parent_text
    unscheduled_child = as_json(
        go(
            "card",
            "edit",
            child["id"],
            "--latest",
            "--start-date",
            "",
            "--clear",
            "parent-id",
            "--json",
        )
    )
    assert unscheduled_child["start_date"] is None
    assert unscheduled_child["parent_id"] is None

    same = go("card", "edit", card_id, "--latest", "--title", "New")
    assert same.out == f"{card_id}\tinbox\trevision 5\tunchanged\n"

    # a stale edit: exit 5, and the error holds the card the API has
    stale = go("card", "edit", card_id, "--title", "Late", "--revision", "1", "--json")
    assert (stale.code, stale.out) == (5, "")
    error = json.loads(stale.err)
    assert set(error) == {"error", "status", "card"} and error["status"] == 409
    assert error["card"] == as_json(go("card", "show", card_id, "--json"))
    assert error["card"]["title"] == "New" and error["card"]["revision"] == 5
    text = go("card", "edit", card_id, "--title", "Late", "--revision", "1")
    assert text.code == 5 and "(the card is now at revision 5)" in text.err

    # a stale move, then a current one
    assert go("card", "move", card_id, "propose", "--revision", "4").code == 5
    moved = go("card", "move", card_id, "propose", "--revision", "5")
    assert moved.out == f"{card_id}\tpropose\trevision 6\n"


def test_watch_receives_an_edit_from_the_real_server(
    capsys: pytest.CaptureFixture[str], server_url: str
) -> None:
    kaban(capsys, server_url, "board", "create", "edited", "Edited")
    card = json.loads(
        kaban(capsys, server_url, "card", "add", "E", "--board", "edited", "--json").out
    )
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith("KABAN_") and k != "DATABEETS_CONFIG"
    }
    env["KABAN_NO_CONFIG"] = "1"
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
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith("KABAN_") and k != "DATABEETS_CONFIG"
    }
    env["KABAN_NO_CONFIG"] = "1"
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


def api_get(server_url: str, path: str) -> Any:
    with urllib.request.urlopen(f"{server_url}/api/v1{path}", timeout=10) as reply:
        return json.load(reply)


def test_a_run_from_claim_to_outcome_move_against_the_real_server(
    capsys: pytest.CaptureFixture[str],
    server_url: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Task 6.8: claim, a refused second claim, start, a needs-input report with
    a note from standard input and a cost, the watch lines, the lists, the move
    with --lane-revision, and whoami."""
    board = ("--board", "runs")

    def go(*argv: str, actor: str = "dispatcher") -> Run:
        return run(capsys, *argv, *board, url=server_url, env={"KABAN_ACTOR": actor})

    assert go("board", "create", "runs", "Runs").code == 0
    card = as_json(go("card", "add", "Parse the logs", "--json", actor="owner"))
    moved = as_json(go("card", "move", card["id"], "propose", "--json", actor="owner"))
    visit = str(moved["lane_revision"])
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith("KABAN_") and k != "DATABEETS_CONFIG"
    }
    env["KABAN_NO_CONFIG"] = "1"
    env["KABAN_URL"] = server_url
    watcher = subprocess.Popen(
        [sys.executable, "-m", "kaban_cli", "watch", *board, "--json"],
        stdout=subprocess.PIPE,
        text=True,
        env=env,
    )
    lines: list[dict[str, Any]] = []

    def read() -> None:
        assert watcher.stdout is not None
        for line in watcher.stdout:
            lines.append(json.loads(line))

    reader = threading.Thread(target=read, daemon=True)
    reader.start()
    try:
        # Edit a second card until `watch` reports it: then it has subscribed.
        sentinel = as_json(go("card", "add", "Sentinel", "--json", actor="owner"))
        deadline = time.monotonic() + 20
        number = 0
        while not lines and time.monotonic() < deadline:
            number += 1
            title = f"Sentinel {number}"
            go("card", "edit", sentinel["id"], "--latest", "--title", title)
            reader.join(0.3)
        assert lines, "watch printed nothing"
        seen = len(lines)

        # 1. claim with --json; 2. the same claim again is exit 5 with the run
        claimed = go(
            "run", "claim", card["id"], "--lane-revision", visit,
            "--reporter", "agent:e2e", "--json",
        )  # fmt: skip
        assert claimed.code == 0, claimed.err
        first = as_json(claimed)
        runs_path = f"/boards/runs/cards/{card['id']}/runs"
        assert first == api_get(server_url, f"{runs_path}/r1")
        again = go("run", "claim", card["id"], "--lane-revision", visit, "--json")
        assert (again.code, again.out) == (5, "")
        refusal = json.loads(again.err)
        assert set(refusal) == {"error", "status", "run"}
        assert (refusal["run"]["id"], refusal["run"]["state"]) == ("r1", "claimed")

        # 3. start, then needs-input with a note from standard input and a cost
        assert go("run", "start", card["id"], "r1", actor="agent:e2e").code == 0
        monkeypatch.setattr(
            "sys.stdin", io.TextIOWrapper(io.BytesIO(b"Which store?\n\tFiles or db"))
        )
        reported = go(
            "run", "report", card["id"], "r1", "Needs_Input",
            "--note-file", "-", "--cost-usd", "0.25", actor="agent:e2e",
        )  # fmt: skip
        assert (reported.code, reported.out) == (0, f"{card['id']}\tr1\tneeds-input\n")
        run_now = api_get(server_url, f"{runs_path}/r1")
        assert run_now["note"] == "Which store?\n\tFiles or db"
        assert run_now["cost_usd"] == 0.25 and run_now["ended_by"] == "agent:e2e"

        # 4. watch printed the three run.changed lines
        deadline = time.monotonic() + 5
        while len(lines) < seen + 3 and time.monotonic() < deadline:
            reader.join(0.1)
        run_lines = [line for line in lines[seen:] if line["kind"] == "run.changed"]
        assert [line["state"] for line in run_lines] == [
            "claimed",
            "running",
            "needs-input",
        ]
        assert all("note" not in line for line in run_lines)

        # 5. run list and run open equal the API
        listed = go("run", "list", card["id"], "--json")
        assert json.loads(listed.out) == api_get(server_url, runs_path)
        open_runs = go("run", "open", "--json")
        assert json.loads(open_runs.out) == api_get(
            server_url, "/boards/runs/open-runs"
        )
        assert json.loads(open_runs.out) == {"runs": []}
        shown = go("run", "show", card["id"], "r1")
        assert shown.out.endswith("\nWhich store?\n\tFiles or db\n")

        # 6. the outcome move with --lane-revision, and the same move again
        outcome_move = go(
            "card", "move", card["id"], "needs-input", "--lane-revision", visit
        )
        assert outcome_move.code == 0, outcome_move.err
        stale = go("card", "move", card["id"], "approve", "--lane-revision", visit)
        assert (stale.code, stale.out) == (5, "")
        assert api_get(server_url, f"/boards/runs/cards/{card['id']}")["run"] is None
    finally:
        watcher.terminate()
        watcher.communicate(timeout=10)

    # 7. whoami with identity off
    whoami = run(capsys, "whoami", "--json", url=server_url, env={})
    assert whoami.code == 0
    assert json.loads(whoami.out) == {"identity": False, "actor": None}
    assert run(capsys, "whoami", url=server_url, env={}).out == "identity off\n"
