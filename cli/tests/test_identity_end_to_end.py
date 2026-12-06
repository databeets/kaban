"""The client's token against the real server with identity on (tasks 4.1,
4.4 and 4.5). The server and its tokens come from its documented commands;
nothing is imported from the server."""

import json
import os
import secrets
import shutil
import subprocess
import time
import urllib.error
import urllib.request
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest

from tests.helpers import Run, run
from tests.test_end_to_end import SERVER_PROJECT, free_port

pytestmark = pytest.mark.skipif(
    shutil.which("uv") is None,
    reason="uv is not on the PATH, so the server cannot start",
)
SERVER = ["uv", "run", "--project", str(SERVER_PROJECT), "kaban-server"]


def clean_env(**settings: str) -> dict[str, str]:
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith("KABAN_") and k != "DATABEETS_CONFIG"
    }
    return {**env, "KABAN_NO_CONFIG": "1", **settings}


@dataclass
class Identity:
    url: str
    owner: str
    dispatcher: str
    folder: Path


def add_token(tokens_file: Path, actor: str) -> str:
    done = subprocess.run(
        [*SERVER, "token", "add", actor],
        env=clean_env(KABAN_TOKENS_FILE=str(tokens_file)),
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
    )
    return done.stdout.removesuffix("\n")


@pytest.fixture(scope="module")
def identity(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Identity]:
    folder = tmp_path_factory.mktemp("identity")
    keys = folder / "keys"
    keys.mkdir(mode=0o700)
    tokens_file = keys / "tokens.json"
    owner, dispatcher = (
        add_token(tokens_file, "owner"),
        add_token(tokens_file, "dispatcher"),
    )
    port = free_port()
    env = clean_env(
        KABAN_DATA_DIR=str(folder / "data"),
        KABAN_PORT=str(port),
        KABAN_TOKENS_FILE=str(tokens_file),
    )
    process = subprocess.Popen(
        SERVER, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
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
        yield Identity(url, owner, dispatcher, folder)
    finally:
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()


def kaban(capsys: pytest.CaptureFixture[str], url: str, *argv: str, **env: str) -> Run:
    return run(capsys, *argv, url=url, env=env)


def titles(url: str, board: str) -> list[str]:
    with urllib.request.urlopen(f"{url}/api/v1/boards/{board}/cards") as answer:
        return [card["title"] for card in json.load(answer)["cards"]]


def new_board(capsys: pytest.CaptureFixture[str], identity: Identity) -> str:
    key = "b" + secrets.token_hex(4)
    made = kaban(
        capsys,
        identity.url,
        "board",
        "create",
        key,
        "Board",
        KABAN_TOKEN=identity.owner,
    )
    assert made.code == 0, made.err
    return key


def test_token_from_the_setting(
    capsys: pytest.CaptureFixture[str], identity: Identity
) -> None:
    board = new_board(capsys, identity)
    result = kaban(
        capsys, identity.url, "card", "add", "A", "--board", board,
        KABAN_TOKEN=identity.owner,
    )  # fmt: skip
    assert result.code == 0, result.err
    assert titles(identity.url, board) == ["A"]


def test_token_from_a_file(
    capsys: pytest.CaptureFixture[str], identity: Identity
) -> None:
    board = new_board(capsys, identity)
    path = identity.folder / "owner-token"
    path.write_text(identity.owner + "\n")
    path.chmod(0o600)
    result = kaban(
        capsys, identity.url, "card", "add", "A", "--board", board,
        KABAN_TOKEN_FILE=str(path),
    )  # fmt: skip
    assert result.code == 0, result.err
    assert titles(identity.url, board) == ["A"]


def test_a_card_walked_with_the_token_alone(
    capsys: pytest.CaptureFixture[str], identity: Identity
) -> None:
    board = new_board(capsys, identity)
    env = {"KABAN_TOKEN": identity.dispatcher, "KABAN_BOARD": board}
    added = json.loads(
        kaban(capsys, identity.url, "card", "add", "A", "--json", **env).out
    )
    card_id = added["id"]
    moved = kaban(capsys, identity.url, "card", "move", card_id, "propose", **env)
    edited = kaban(
        capsys, identity.url, "card", "edit", card_id, "--goal", "g", "--latest", **env
    )
    assert (moved.code, edited.code) == (0, 0), (moved.err, edited.err)


def test_no_token_for_a_server_that_needs_one(
    capsys: pytest.CaptureFixture[str], identity: Identity
) -> None:
    board = new_board(capsys, identity)
    result = kaban(
        capsys, identity.url, "card", "add", "A", "--board", board, KABAN_ACTOR="owner"
    )
    assert result.code == 1 and result.out == ""
    [line] = result.err.splitlines()
    assert "access token" in line
    assert "KABAN_TOKEN " in line and "KABAN_TOKEN_FILE" in line
    as_json = kaban(
        capsys, identity.url, "card", "add", "A", "--board", board, "--json",
        KABAN_ACTOR="owner",
    )  # fmt: skip
    assert as_json.code == 1 and as_json.out == ""
    error = json.loads(as_json.err)
    assert set(error) == {"error", "status"} and error["status"] == 401
    assert error["error"] in line
    assert titles(identity.url, board) == []


def test_token_refused_as_text_and_as_json(
    capsys: pytest.CaptureFixture[str], identity: Identity
) -> None:
    board = new_board(capsys, identity)
    unknown = "kaban_" + secrets.token_hex(32)
    for extra in ([], ["--json"]):
        result = kaban(
            capsys, identity.url, "card", "add", "A", "--board", board, *extra,
            KABAN_TOKEN=unknown,
        )  # fmt: skip
        assert result.code == 1
        for text in (result.out, result.err):
            assert unknown not in text and unknown.removeprefix("kaban_") not in text
    assert "KABAN_TOKEN" in result.err or "status" in result.err
    text_run = kaban(
        capsys, identity.url, "card", "add", "A", "--board", board, KABAN_TOKEN=unknown
    )
    [line] = text_run.err.splitlines()
    assert "KABAN_TOKEN" in line and "was refused" in line


def test_a_token_with_an_actor_sends_both(
    capsys: pytest.CaptureFixture[str], identity: Identity
) -> None:
    board = new_board(capsys, identity)
    result = kaban(
        capsys, identity.url, "card", "add", "A", "--board", board, "--actor", "owner",
        KABAN_TOKEN=identity.dispatcher,
    )  # fmt: skip
    assert result.code == 1 and "dispatcher" in result.err
    assert titles(identity.url, board) == []
