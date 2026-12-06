"""`kaban overview` against the real server, with cards in every group on two
boards of different workflows (task 6.5). Over HTTP only: it imports nothing
from the server. The stuck cards are made by writing older times into the
SQLite database while the server is stopped."""

import json
import os
import shutil
import socket
import sqlite3
import subprocess
import time
import urllib.error
import urllib.request
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from kaban_client.workflow_file import example
from tests.helpers import run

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


@contextmanager
def server(data_dir: Path) -> Iterator[str]:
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
            process.wait(timeout=10)


def call(url: str, method: str, path: str, body: Any = None) -> Any:
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(
        f"{url}/api/v1{path}",
        data=data,
        method=method,
        headers={"Content-Type": "application/json"} if data else {},
    )
    with urllib.request.urlopen(request, timeout=10) as response:
        return json.loads(response.read())


def stamp(moment: datetime) -> str:
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def test_overview_of_two_boards_through_the_client(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    data_dir = tmp_path / "data"
    factory = example("factory")
    factory["aging"] = {"approve": {"stuck_after": "2d"}}
    owner = {"actor": "owner"}
    dispatcher = {"actor": "dispatcher"}
    with server(data_dir) as url:
        call(
            url,
            "POST",
            "/boards",
            {"key": "build", "name": "Build", **owner, "workflow": factory},
        )
        call(
            url,
            "POST",
            "/boards",
            {
                "key": "docs",
                "name": "Design reviews",
                **owner,
                "workflow": example("document-review"),
            },
        )

        def card(board: str, title: str, *moves: tuple[str, dict[str, str]]) -> str:
            made = call(
                url, "POST", f"/boards/{board}/cards", {"title": title, **owner}
            )
            for lane, actor in moves:
                call(
                    url,
                    "POST",
                    f"/boards/{board}/cards/{made['id']}/move",
                    {"lane": lane, **actor},
                )
            card_id: str = made["id"]
            return card_id

        aged = card(
            "build", "Old approval", ("propose", owner), ("approve", dispatcher)
        )
        working = card("build", "Plan it", ("propose", owner))
        call(
            url,
            "POST",
            f"/boards/build/cards/{working}/runs",
            {"lane_revision": 2, **dispatcher},
        )
        call(
            url,
            "POST",
            f"/boards/build/cards/{working}/runs/r1/report",
            {"state": "running", **dispatcher},
        )
        reported = card("build", "Nobody moved me", ("propose", owner))
        call(
            url,
            "POST",
            f"/boards/build/cards/{reported}/runs",
            {"lane_revision": 2, **dispatcher},
        )
        call(
            url,
            "POST",
            f"/boards/build/cards/{reported}/runs/r1/report",
            {"state": "done", **dispatcher},
        )
        done = card("build", "Shipped", ("archive", owner))
        outside = card("docs", "Out for review", ("open-for-comment", owner))
        asked = card(
            "docs",
            "Decide",
            ("open-for-comment", owner),
            ("revising", dispatcher),
            ("awaiting-decision", dispatcher),
        )
        call(
            url,
            "POST",
            f"/boards/docs/cards/{asked}/comments",
            {"kind": "question", "text": "Which one?", "actor": "agent:writer"},
        )
        card("build", "In the inbox")

    # While stopped: the approval entered its lane 3 days ago, the report's run
    # ended 2 minutes ago.
    now = datetime.now(UTC)
    three_days = stamp(now - timedelta(days=3))
    two_minutes = stamp(now - timedelta(minutes=2))
    with sqlite3.connect(data_dir / "kaban.db") as conn:
        conn.execute(
            "UPDATE cards SET lane_entered = ? WHERE board_key = 'build' AND id = ?",
            (three_days, aged),
        )
        conn.execute(
            "UPDATE runs SET ended = ? WHERE board_key = 'build' AND card_id = ?",
            (two_minutes, reported),
        )

    with server(data_dir) as url:
        answer = call(url, "GET", "/overview")
        env = {"KABAN_BOARD": "docs"}
        printed = run(capsys, "overview", "--json", url=url, env=env)
        stuck = run(capsys, "overview", "stuck", url=url, env=env)
        everything = run(capsys, "overview", url=url, env=env)
        counts = run(capsys, "overview", "--counts", url=url, env=env)

    assert printed.code == 0 and printed.out.count("\n") == 1
    shown = json.loads(printed.out)
    assert {**shown, "at": None} == {**answer, "at": None}
    groups = {
        g["group"]: [e["card"]["id"] for e in g["entries"]] for g in shown["groups"]
    }
    assert groups == {
        "waiting-on-me": [aged, asked],
        "agents-working": [working],
        "waiting-outside": [outside],
        "stuck": [aged, reported],
        "recently-done": [done],
    }
    reasons = {e["card"]["id"]: e["reasons"] for e in shown["groups"][3]["entries"]}
    assert reasons == {aged: ["lane-aged"], reported: ["outcome-not-moved"]}
    assert shown["groups"][0]["entries"][1]["board_name"] == "Design reviews"
    assert shown["last_event"] is None

    assert stuck.code == 0
    assert stuck.out.splitlines() == [
        "stuck\t2",
        f"  build\t{aged}\tapprove\tlane-aged\tOld approval",
        f"  build\t{reported}\tpropose\toutcome-not-moved\tNobody moved me",
    ]
    lines = everything.out.splitlines()
    assert lines[0] == "waiting-on-me\t2"
    assert lines[2].startswith(f"  docs\t{asked}\tawaiting-decision\t")
    assert lines[2].endswith("\tquestion\tDecide")
    claimed = shown["groups"][1]["entries"][0]["card"]["run"]["claimed"]
    assert (
        lines[4] == f"  build\t{working}\tpropose\trunning\tplanner\t{claimed}\tPlan it"
    )
    assert counts.out.splitlines() == [
        "waiting-on-me\t2",
        "agents-working\t1",
        "waiting-outside\t1",
        "stuck\t2",
        "recently-done\t1",
    ]
