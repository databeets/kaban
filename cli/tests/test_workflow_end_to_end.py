"""The workflow commands against the real server, started as its documented
command. Over HTTP and the data folder only: nothing of the server is imported.
"""

import io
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
from pathlib import Path
from typing import Any

import pytest

from tests.helpers import Run, run

SERVER_PROJECT = Path(__file__).parent.parent.parent / "server"

pytestmark = pytest.mark.skipif(
    shutil.which("uv") is None,
    reason="uv is not on the PATH, so the server cannot start",
)

OWN_LANES = """\
start: todo
lanes:
  - {slug: todo, name: To do, kind: queue}
  - {slug: doing, name: Doing, kind: agent}
  - {slug: done, name: Done, kind: done}
transitions:
  - {from: "*", to: "*", by: [owner]}
"""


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
    capsys: pytest.CaptureFixture[str],
    url: str,
    *argv: str,
    actor: str = "owner",
    board: str | None = None,
) -> Run:
    env = {"KABAN_ACTOR": actor}
    if board is not None:
        env["KABAN_BOARD"] = board
    return run(capsys, *argv, url=url, env=env)


def api(url: str, path: str) -> Any:
    with urllib.request.urlopen(f"{url}/api/v1{path}", timeout=10) as response:
        return json.load(response)


def stored(data_dir: Path, board: str) -> str | None:
    with sqlite3.connect(data_dir / "kaban.db") as conn:
        row = conn.execute(
            "SELECT workflow_json FROM boards WHERE key = ?", (board,)
        ).fetchone()
        assert row is not None
        value: str | None = row[0]
        return value


def slugs(url: str, board: str) -> list[str]:
    return [lane["slug"] for lane in api(url, f"/boards/{board}/workflow")["lanes"]]


def test_a_board_with_lanes_of_its_own_from_a_file(
    capsys: pytest.CaptureFixture[str], server_url: str, tmp_path: Path
) -> None:
    path = tmp_path / "own.yaml"
    path.write_text(OWN_LANES, encoding="utf-8")
    result = kaban(
        capsys,
        server_url,
        "board",
        "create",
        "mine",
        "My board",
        "--workflow-file",
        str(path),
    )
    assert (result.code, result.out) == (0, "mine\tMy board\n"), result.err
    assert api(server_url, "/boards/mine/workflow")["start"] == "todo"
    assert slugs(server_url, "mine") == ["todo", "doing", "done"]


def test_show_edit_replace_loop_with_the_document_review_example(
    capsys: pytest.CaptureFixture[str],
    server_url: str,
    data_dir: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    created = kaban(
        capsys,
        server_url,
        "board",
        "create",
        "docs",
        "Design reviews",
        "--example",
        "document-review",
    )
    assert created.code == 0, created.err
    shown = kaban(capsys, server_url, "workflow", "show", board="docs")
    assert shown.code == 0 and shown.err == ""
    as_json = kaban(capsys, server_url, "workflow", "show", "--json", board="docs")
    assert json.loads(as_json.out) == api(server_url, "/boards/docs/workflow")

    # Shown text, unchanged, writes nothing: the stored file stays the same.
    before = stored(data_dir, "docs")
    path = tmp_path / "docs.yaml"
    path.write_text(shown.out, encoding="utf-8")
    same = kaban(
        capsys, server_url, "workflow", "replace", "--workflow-file", str(path),
        board="docs",
    )  # fmt: skip
    assert same.code == 0, same.err
    assert (
        same.out
        == "docs\tdrafted open-for-comment revising awaiting-decision decided\n"
    )
    assert stored(data_dir, "docs") == before
    # The same for the JSON, nulls and all.
    path.write_text(as_json.out, encoding="utf-8")
    assert kaban(
        capsys, server_url, "workflow", "replace", "--workflow-file", str(path),
        board="docs",
    ).code == 0  # fmt: skip
    assert stored(data_dir, "docs") == before

    # Change a name in the text, from a file and then from standard input.
    path.write_text(shown.out.replace("Revising", "Rewriting"), encoding="utf-8")
    changed = kaban(
        capsys, server_url, "workflow", "replace", "--workflow-file", str(path),
        board="docs",
    )  # fmt: skip
    assert changed.code == 0, changed.err
    lanes = {x["slug"]: x for x in api(server_url, "/boards/docs/workflow")["lanes"]}
    assert lanes["revising"]["name"] == "Rewriting"
    monkeypatch.setattr(
        "sys.stdin",
        io.TextIOWrapper(io.BytesIO(shown.out.replace("Drafted", "First").encode())),
    )
    piped = kaban(
        capsys, server_url, "workflow", "replace", "--workflow-file", "-",
        board="docs",
    )  # fmt: skip
    assert piped.code == 0, piped.err
    lanes = {x["slug"]: x for x in api(server_url, "/boards/docs/workflow")["lanes"]}
    assert (lanes["drafted"]["name"], lanes["revising"]["name"]) == (
        "First",
        "Revising",
    )


def test_awkward_names_survive_show_and_replace(
    capsys: pytest.CaptureFixture[str], server_url: str, data_dir: Path, tmp_path: Path
) -> None:
    names = [
        "No",
        "y",
        "12",
        "Null",
        "*",
        "@previous",
        "x: y # z",
        "Été 日本語 \U0001f642",
        "bidi \u202e\u2066 end",
        " leading",
        "trailing ",
        "\ufeffmark",
        'back\\slash "quoted"',
        "Plain words",
    ]
    lanes = [
        {"slug": f"l{i}", "name": name, "kind": "queue"} for i, name in enumerate(names)
    ]
    lanes.append({"slug": "end", "name": "End", "kind": "done"})
    names.append("End")
    transitions = [{"from": "*", "to": "*", "by": ["owner"]}]
    definition = {
        "start": "l0",
        "lanes": lanes,
        "transitions": transitions,
        "actors": {"owner": ["owner"]},
    }
    body = json.dumps(
        {"key": "odd", "name": "Odd", "actor": "owner", "workflow": definition}
    )
    request = urllib.request.Request(
        f"{server_url}/api/v1/boards",
        data=body.encode(),
        headers={"Content-Type": "application/json"},
    )
    urllib.request.urlopen(request, timeout=10).close()
    before = stored(data_dir, "odd")

    shown = kaban(capsys, server_url, "workflow", "show", board="odd")
    assert shown.code == 0, shown.err
    assert not any(c in shown.out for c in "\x1b\x07\u202e\u2066\t")
    path = tmp_path / "odd.yaml"
    path.write_text(shown.out, encoding="utf-8")
    result = kaban(
        capsys, server_url, "workflow", "replace", "--workflow-file", str(path),
        board="odd",
    )  # fmt: skip
    assert result.code == 0, result.err
    assert stored(data_dir, "odd") == before
    got = api(server_url, "/boards/odd/workflow")["lanes"]
    assert [lane["name"] for lane in got] == names


def test_refusals(
    capsys: pytest.CaptureFixture[str],
    server_url: str,
    data_dir: Path,
    tmp_path: Path,
) -> None:
    assert kaban(
        capsys, server_url, "board", "create", "build", "Build", "--example", "factory"
    ).code == 0  # fmt: skip
    before = stored(data_dir, "build")

    # An actor who is not an owner.
    forbidden = kaban(
        capsys, server_url, "workflow", "replace", "--example", "document-review",
        actor="agent:writer", board="build",
    )  # fmt: skip
    assert (forbidden.code, forbidden.out) == (1, "") and forbidden.err != ""
    as_json = kaban(
        capsys, server_url, "workflow", "replace", "--example", "document-review",
        "--json", actor="agent:writer", board="build",
    )  # fmt: skip
    assert json.loads(as_json.err)["status"] == 403

    # Lanes that hold cards.
    card = kaban(capsys, server_url, "card", "add", "A", board="build")
    assert card.code == 0, card.err
    held = kaban(
        capsys, server_url, "workflow", "replace", "--example", "document-review",
        "--json", board="build",
    )  # fmt: skip
    assert (held.code, held.out) == (5, "")
    assert json.loads(held.err)["lanes"] == ["inbox"]
    text = kaban(
        capsys, server_url, "workflow", "replace", "--example", "document-review",
        board="build",
    )  # fmt: skip
    assert text.code == 5 and text.err.count("\n") == 1 and "inbox" in text.err
    assert stored(data_dir, "build") == before

    # A kind the server does not know: the server's words, with the path.
    bad = tmp_path / "robot.yaml"
    bad.write_text(
        (
            Path(__file__).parent.parent
            / "src/kaban_client/examples/document-review.yaml"
        )
        .read_text(encoding="utf-8")
        .replace("kind: agent", "kind: robot"),
        encoding="utf-8",
    )
    robot = kaban(
        capsys, server_url, "board", "create", "docs2", "Docs", "--workflow-file",
        str(bad),
    )  # fmt: skip
    assert (robot.code, robot.out) == (1, "") and "lanes[2].kind" in robot.err
    listed = [b["key"] for b in api(server_url, "/boards")["boards"]]
    assert "docs2" not in listed

    # An unknown key is the server's refusal, and nothing is written.
    extra = tmp_path / "extra.yaml"
    extra.write_text(OWN_LANES + "colour: Red\n", encoding="utf-8")
    colour = kaban(
        capsys, server_url, "workflow", "replace", "--workflow-file", str(extra),
        board="build",
    )  # fmt: skip
    assert colour.code == 1 and "colour" in colour.err
    assert stored(data_dir, "build") == before

    # A board that does not exist, and a key that is taken.
    missing = kaban(
        capsys, server_url, "workflow", "replace", "--example", "factory",
        board="nosuch",
    )  # fmt: skip
    assert missing.code == 4
    taken = kaban(
        capsys, server_url, "board", "create", "build", "Other", "--example", "factory"
    )
    assert taken.code == 5
    assert stored(data_dir, "build") == before


def test_a_file_the_client_refuses_never_reaches_the_server(
    capsys: pytest.CaptureFixture[str], server_url: str, tmp_path: Path
) -> None:
    anchored = tmp_path / "anchor.yaml"
    anchored.write_text(OWN_LANES.replace("name: To do", "name: &n To do"))
    result = kaban(
        capsys, server_url, "board", "create", "never", "Never", "--workflow-file",
        str(anchored),
    )  # fmt: skip
    assert result.code == 2 and "line 3" in result.err
    assert "never" not in [b["key"] for b in api(server_url, "/boards")["boards"]]
