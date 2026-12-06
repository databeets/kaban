"""`board delete`, `watch` and `card wait` against the real server, started as
its documented command (`add-board-delete`). HTTP only: nothing of the server
is imported."""

import json
import os
import shutil
import sqlite3
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from typing import Any

import pytest

from tests.helpers import Run, run
from tests.test_end_to_end import data_dir, server_url  # noqa: F401 - fixtures

pytestmark = pytest.mark.skipif(
    shutil.which("uv") is None,
    reason="uv is not on the PATH, so the server cannot start",
)


def kaban(
    capsys: pytest.CaptureFixture[str], url: str, *argv: str, actor: str = "owner"
) -> Run:
    return run(capsys, *argv, url=url, env={"KABAN_ACTOR": actor})


def api(url: str, method: str, path: str, body: Any = None) -> Any:
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(
        f"{url}{path}",
        data=data,
        method=method,
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=10) as answer:
        return json.loads(answer.read())


def keys(url: str) -> list[str]:
    return [board["key"] for board in api(url, "GET", "/api/v1/boards")["boards"]]


def started(url: str, *argv: str) -> subprocess.Popen[str]:
    """`kaban` as its own process, so its output is its own."""
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith("KABAN_") and k != "DATABEETS_CONFIG"
    }
    env["KABAN_NO_CONFIG"] = "1"
    return subprocess.Popen(
        [sys.executable, "-m", "kaban_cli", *argv],
        env={**env, "KABAN_URL": url},
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )


def finished(process: subprocess.Popen[str], timeout: float) -> tuple[int, str, str]:
    out, err = process.communicate(timeout=timeout)
    return process.returncode, out, err


def stop(process: subprocess.Popen[str]) -> tuple[str, str]:
    """Stop a process this test started, by its handle, and read its output."""
    process.terminate()
    out, err = process.communicate(timeout=10)
    return out, err


def test_board_delete_against_the_real_server(
    capsys: pytest.CaptureFixture[str],
    server_url: str,  # noqa: F811
    data_dir: Path,  # noqa: F811
) -> None:
    url = server_url
    for key in ("alpha", "beta", "gamma", "delta"):
        assert kaban(capsys, url, "board", "create", key, key.title()).code == 0
    a = json.loads(kaban(capsys, url, "card", "add", "A", "-b", "alpha", "--json").out)
    kaban(capsys, url, "card", "add", "B", "-b", "alpha")

    # Usage errors send nothing; the board is still there.
    missing = kaban(capsys, url, "board", "delete", "alpha")
    assert (missing.code, missing.out) == (2, "")
    assert kaban(capsys, url, "board", "delete", "alpha", "--confirm", "beta").code == 2
    assert "alpha" in keys(url)

    # Not an owner: exit 1.
    agent = kaban(
        capsys, url, "board", "delete", "alpha", "--confirm", "alpha", actor="agent:x"
    )
    assert (agent.code, agent.out) == (1, "")

    # A claimed run: exit 5 with the card in the message, as text and as JSON.
    kaban(capsys, url, "card", "move", a["id"], "propose", "-b", "alpha")
    claimed = kaban(
        capsys, url, "run", "claim", a["id"], "--lane-revision", "2", "-b", "alpha",
        actor="dispatcher",
    )  # fmt: skip
    assert claimed.code == 0, claimed.err
    busy = kaban(capsys, url, "board", "delete", "alpha", "--confirm", "alpha")
    assert (busy.code, busy.out) == (5, "") and a["id"] in busy.err
    busy_json = kaban(
        capsys, url, "board", "delete", "alpha", "--confirm", "alpha", "--json"
    )
    error = json.loads(busy_json.err)
    assert (busy_json.code, error["status"]) == (5, 409) and a["id"] in error["error"]
    ended = kaban(capsys, url, "run", "report", a["id"], "r1", "failed", "-b", "alpha")
    assert ended.code == 0, ended.err

    # Unknown board: exit 4.
    unknown = kaban(capsys, url, "board", "delete", "nosuch", "--confirm", "nosuch")
    assert (unknown.code, unknown.out) == (4, "")

    # watch --board alpha ends with 4; watch --all-boards goes on; card wait
    # on alpha ends with 4.
    one = started(url, "watch", "--board", "alpha")
    every = started(url, "watch", "--all-boards", "--json")
    waiter = started(url, "card", "wait", a["id"], "archive", "--board", "alpha")
    try:
        time.sleep(2)
        deleted = kaban(capsys, url, "board", "delete", "alpha", "--confirm", "alpha")
        answered = time.monotonic()
        assert deleted.code == 0 and deleted.err == ""
        (line,) = deleted.out.splitlines()
        assert line.startswith("deleted alpha: 2 cards, kept in database (")
        assert "alpha" not in keys(url)
        # Rows are preserved in SQLite with deleted_at set.
        with sqlite3.connect(data_dir / "kaban.db") as conn:
            row = conn.execute(
                "SELECT deleted_at FROM boards WHERE key = 'alpha'"
            ).fetchone()
            assert row is not None and row[0] is not None
            assert (
                conn.execute(
                    "SELECT COUNT(*) FROM cards WHERE board_key = 'alpha'"
                ).fetchone()[0]
                == 2
            )
        code, out, err = finished(one, 5)
        assert code == 4 and "alpha" in err
        (printed,) = out.splitlines()
        assert printed.split("\t")[1:] == ["alpha", "-", "deleted", "-", "owner"]
        code, out, err = finished(waiter, 5)
        assert (code, out) == (4, "") and "alpha" in err
        assert time.monotonic() - answered < 4
        assert every.poll() is None

        # As JSON, with KABAN_BOARD naming another board, which does not choose it.
        kaban(capsys, url, "card", "add", "D", "-b", "delta")
        as_json = run(
            capsys, "board", "delete", "delta", "--confirm", "delta", "--json",
            url=url, env={"KABAN_ACTOR": "owner", "KABAN_BOARD": "beta"},
        )  # fmt: skip
        assert as_json.code == 0
        answer = json.loads(as_json.out)
        assert set(answer) == {"board", "cards", "deleted_at"}
        assert (answer["board"]["key"], answer["cards"]) == ("delta", 1)
        assert keys(url) == ["beta", "gamma"]

        # The all-boards watch printed both deletes and goes on: a card on
        # beta reaches it too.
        kaban(capsys, url, "card", "add", "E", "-b", "beta")
        time.sleep(1)
        assert every.poll() is None
    finally:
        for process in (one, waiter):
            if process.poll() is None:
                stop(process)
        out, _ = stop(every)
    kinds = [(e["kind"], e["board"]) for e in map(json.loads, out.splitlines())]
    assert kinds[-4:] == [
        ("board.deleted", "alpha"),
        ("card.moved", "delta"),
        ("board.deleted", "delta"),
        ("card.moved", "beta"),
    ]
