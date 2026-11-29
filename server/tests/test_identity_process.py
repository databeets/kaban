"""`kaban-server` as a process with identity: the start, the token commands,
changes while it runs, and what it writes on its output (tasks 2.1, 2.7, 3.1 to
3.3). Every token is made at run time, by the commands or by `new_token`."""

import hashlib
import json
import os
import re
import subprocess
import threading
import time
from pathlib import Path
from typing import Any

import httpx
import pytest

from kaban.tokens import new_token
from tests.process_helpers import (
    HEX_RUN,
    SERVER_COMMAND,
    add_token,
    base_env,
    free_port,
    listening,
    mode_of,
    run_server_command,
    running_server,
    start_fails,
    token_command,
)

CARDS = "/api/v1/boards/alpha/cards"


def keys_folder(tmp_path: Path) -> Path:
    folder = tmp_path / "keys"
    folder.mkdir(mode=0o700)
    return folder


def valid_file(path: Path, entries: list[dict[str, str]] | None = None) -> Path:
    path.write_text(json.dumps({"version": 1, "tokens": entries or []}))
    path.chmod(0o600)
    return path


def entry_for(
    token: str, actor: str = "owner", id_: str = "0a1b2c3d"
) -> dict[str, str]:
    return {
        "id": id_,
        "actor": actor,
        "created": "2026-01-02T03:04:05Z",
        "sha256": hashlib.sha256(token.encode("utf-8")).hexdigest(),
    }


def make_alpha(url: str, token: str) -> None:
    response = httpx.post(
        f"{url}/api/v1/boards",
        json={"key": "alpha", "name": "Alpha"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 201, response.text


def create(url: str, title: str, token: str | None = None) -> httpx.Response:
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    return httpx.post(f"{url}{CARDS}", json={"title": title}, headers=headers)


def titles(url: str) -> list[str]:
    return [c["title"] for c in httpx.get(f"{url}{CARDS}").json()["cards"]]


# 2.1 the start


def test_tokens_file_setting_switches_identity_on(tmp_path: Path) -> None:
    tokens = keys_folder(tmp_path) / "tokens.json"
    add_token(tokens, "owner")
    env = base_env(KABAN_DATA_DIR=tmp_path / "data", KABAN_TOKENS_FILE=tokens)
    with running_server(tmp_path, env) as server:
        response = httpx.post(
            f"{server.url}/api/v1/boards",
            json={"key": "other", "name": "Other", "actor": "owner"},
        )
        assert response.status_code == 401
        listed = httpx.get(f"{server.url}/api/v1/boards")
        assert listed.status_code == 200 and listed.json()["boards"] == []


def test_relative_setting(tmp_path: Path) -> None:
    work = tmp_path / "work"
    (work / "keys").mkdir(parents=True)
    owner = add_token(work / "keys" / "tokens.json", "owner")
    env = base_env(
        KABAN_DATA_DIR=tmp_path / "data", KABAN_TOKENS_FILE="keys/tokens.json"
    )
    with running_server(tmp_path, env, cwd=work) as server:
        response = httpx.post(
            f"{server.url}/api/v1/boards",
            json={"key": "other", "name": "Other"},
            headers={"Authorization": f"Bearer {owner}"},
        )
        assert response.status_code == 201


def test_no_setting_no_identity(tmp_path: Path) -> None:
    with running_server(tmp_path, base_env(KABAN_DATA_DIR=tmp_path / "d")) as server:
        response = httpx.post(
            f"{server.url}/api/v1/boards",
            json={"key": "other", "name": "Other", "actor": "owner"},
        )
        assert response.status_code == 201
    # Identity off writes nothing new to the output.
    assert "identity" not in server.output()


def test_empty_setting(tmp_path: Path) -> None:
    result = start_fails(base_env(KABAN_DATA_DIR=tmp_path, KABAN_TOKENS_FILE=""))
    assert result.status != 0
    assert "KABAN_TOKENS_FILE" in result.stderr
    assert len(result.stderr.strip().splitlines()) == 1


def test_missing_tokens_file(tmp_path: Path) -> None:
    path = keys_folder(tmp_path) / "tokens.json"
    result = start_fails(
        base_env(KABAN_DATA_DIR=tmp_path / "data", KABAN_TOKENS_FILE=path)
    )
    assert result.status == 2 and str(path) in result.stderr
    assert not os.path.lexists(path)


@pytest.mark.parametrize("mode", [0o640, 0o604, 0o000])
def test_tokens_file_open_to_others_or_unreadable(tmp_path: Path, mode: int) -> None:
    path = valid_file(keys_folder(tmp_path) / "tokens.json", [entry_for(new_token())])
    before = path.read_bytes()
    path.chmod(mode)
    try:
        result = start_fails(
            base_env(KABAN_DATA_DIR=tmp_path / "data", KABAN_TOKENS_FILE=path)
        )
        assert result.status == 2 and str(path) in result.stderr
        assert mode_of(path) == mode
    finally:
        path.chmod(0o600)
    assert path.read_bytes() == before


def test_tokens_file_is_a_symbolic_link(tmp_path: Path) -> None:
    folder = keys_folder(tmp_path)
    target = valid_file(folder / "real.json", [entry_for(new_token())])
    link = folder / "tokens.json"
    link.symlink_to(target)
    result = start_fails(
        base_env(KABAN_DATA_DIR=tmp_path / "data", KABAN_TOKENS_FILE=link)
    )
    assert result.status == 2 and str(link) in result.stderr


def test_tokens_file_is_not_valid(tmp_path: Path) -> None:
    path = keys_folder(tmp_path) / "tokens.json"
    text = (
        '{"version": 1, "tokens": [{"id": "0a1b2c3d", "actor": "owner", '
        '"created": "2026-01-02T03:04:05Z", "sha256": "abc"}]}'
    )
    path.write_text(text)
    path.chmod(0o600)
    result = start_fails(
        base_env(KABAN_DATA_DIR=tmp_path / "data", KABAN_TOKENS_FILE=path)
    )
    assert result.status == 2 and str(path) in result.stderr
    assert path.read_text() == text and mode_of(path) == 0o600


def test_tokens_file_in_the_data_directory(tmp_path: Path) -> None:
    data = tmp_path / "data"
    data.mkdir()
    path = valid_file(data / "tokens.json")
    before = sorted(p.name for p in data.iterdir())
    result = start_fails(base_env(KABAN_DATA_DIR=data, KABAN_TOKENS_FILE=path))
    assert result.status == 2 and "KABAN_TOKENS_FILE" in result.stderr
    assert sorted(p.name for p in data.iterdir()) == before


def test_tokens_file_in_the_data_directory_through_a_link(tmp_path: Path) -> None:
    data = tmp_path / "data"
    data.mkdir()
    (tmp_path / "alias").symlink_to(data)
    path = valid_file(data / "tokens.json")
    result = start_fails(
        base_env(KABAN_DATA_DIR=data, KABAN_TOKENS_FILE=tmp_path / "alias" / path.name)
    )
    assert result.status == 2


def test_tokens_file_in_the_web_app_folder(tmp_path: Path) -> None:
    web = tmp_path / "web"
    web.mkdir()
    (web / "index.html").write_text("<!doctype html>")
    path = valid_file(web / "tokens.json")
    result = start_fails(
        base_env(
            KABAN_DATA_DIR=tmp_path / "data",
            KABAN_WEB_DIR=web,
            KABAN_TOKENS_FILE=path,
        )
    )
    assert result.status == 2 and "KABAN_WEB_DIR" in result.stderr


def test_tokens_file_beside_the_data_directory(tmp_path: Path) -> None:
    (tmp_path / "data").mkdir()
    path = valid_file(tmp_path / "tokens.json", [entry_for(new_token())])
    before = path.read_bytes()
    env = base_env(KABAN_DATA_DIR=tmp_path / "data", KABAN_TOKENS_FILE=path)
    with running_server(tmp_path, env) as server:
        assert httpx.get(f"{server.url}/api/v1/boards").status_code == 200
    assert path.read_bytes() == before and mode_of(path) == 0o600


def test_tokens_file_without_tokens(tmp_path: Path) -> None:
    path = valid_file(keys_folder(tmp_path) / "tokens.json")
    env = base_env(KABAN_DATA_DIR=tmp_path / "data", KABAN_TOKENS_FILE=path)
    with running_server(tmp_path, env) as server:
        assert httpx.get(f"{server.url}/api/v1/boards").status_code == 200
        response = httpx.post(
            f"{server.url}/api/v1/boards",
            json={"key": "other", "name": "Other", "actor": "owner"},
        )
        assert response.status_code == 401
    assert "every write will be refused" in server.output()


def test_the_start_line_names_the_actors(tmp_path: Path) -> None:
    path = keys_folder(tmp_path) / "tokens.json"
    for actor in ("owner", "dispatcher", "owner"):
        add_token(path, actor)
    env = base_env(KABAN_DATA_DIR=tmp_path / "data", KABAN_TOKENS_FILE=path)
    with running_server(tmp_path, env) as server:
        pass
    assert "actor identity is on: 3 tokens (dispatcher, owner)" in server.output()


# 2.7 nothing token-shaped on the output


def read_stream(url: str, events: list[str], ready: threading.Event) -> None:
    with httpx.stream("GET", f"{url}/api/v1/events/stream", timeout=10) as stream:
        for line in stream.iter_lines():
            if line.startswith(": connected"):
                ready.set()
            if line.startswith("data:"):
                events.append(line)
                if len(events) == 2:
                    return


def test_tokens_are_never_shown(tmp_path: Path) -> None:
    tokens = keys_folder(tmp_path) / "tokens.json"
    owner = add_token(tokens, "owner")
    unknown = new_token()
    data = tmp_path / "data"
    env = base_env(KABAN_DATA_DIR=data, KABAN_TOKENS_FILE=tokens)
    answers: list[str] = []
    events: list[str] = []
    with running_server(tmp_path, env) as server:
        url = server.url
        make_alpha(url, owner)
        ready = threading.Event()
        reader = threading.Thread(target=read_stream, args=(url, events, ready))
        reader.start()
        assert ready.wait(10)
        made = create(url, "A", owner)
        card = made.json()
        edited = httpx.patch(
            f"{url}{CARDS}/{card['id']}",
            json={"revision": 1, "title": "B"},
            headers={"Authorization": f"Bearer {owner}"},
        )
        refused = create(url, "C", unknown)
        in_address = httpx.post(
            f"{url}/api/v1/boards?access_token={unknown}",
            json={"key": "other", "name": "Other", "actor": "owner"},
        )
        encoded = "".join(f"%{ord(c):02x}" for c in unknown)
        read = httpx.get(f"{url}/api/v1/boards?t={unknown}&u={encoded}")
        in_path = httpx.post(
            f"{url}/api/v1/boards/{unknown}/cards",
            json={"title": "A"},
            headers={"Authorization": f"Bearer {unknown}"},
        )
        reader.join(10)
        answers = [r.text for r in (made, edited, refused, in_address, read, in_path)]
        statuses = [made.status_code, edited.status_code, refused.status_code]
        assert statuses == [201, 200, 401]
        assert in_address.status_code == 401 and read.status_code == 200
        assert in_path.status_code == 401
    assert len(events) == 2  # the stream needs no token
    output = server.output()
    assert "write refused: no valid access token (unknown)" in output
    recorded = [output, *answers, *events]
    recorded += [
        p.read_bytes().decode("latin-1") for p in data.rglob("*") if p.is_file()
    ]
    recorded.append(tokens.read_text())
    for token in (owner, unknown):
        for text in recorded:
            assert token not in text and token.removeprefix("kaban_") not in text
    assert HEX_RUN.search(output) is None
    assert re.search(r"[0-9a-f]{64}", "\n".join([*answers, *events])) is None


# 3.1 the arguments of the server command


def test_the_documented_command_starts_the_server(tmp_path: Path) -> None:
    with running_server(tmp_path, base_env(KABAN_DATA_DIR=tmp_path / "d")) as server:
        assert httpx.get(f"{server.url}/api/v1/boards").status_code == 200


def test_a_token_command_starts_no_server(tmp_path: Path) -> None:
    port = free_port()
    env = base_env(
        KABAN_DATA_DIR=tmp_path / "data",
        KABAN_PORT=str(port),
        KABAN_TOKENS_FILE=keys_folder(tmp_path) / "tokens.json",
    )
    started = time.monotonic()
    result = run_server_command(["token", "list"], env)
    assert result.status == 0 and time.monotonic() - started < 10
    assert not listening(port)
    assert not (tmp_path / "data").exists()


@pytest.mark.parametrize(
    "arguments",
    [["serve"], ["token", "frobnicate"], ["--help"], ["token"], ["token", "add"]],
)
def test_an_unknown_argument_starts_nothing(
    tmp_path: Path, arguments: list[str]
) -> None:
    port = free_port()
    env = base_env(KABAN_DATA_DIR=tmp_path / "data", KABAN_PORT=str(port))
    result = run_server_command(arguments, env)
    assert result.status == 2
    assert result.stdout == ""
    assert "kaban-server" in result.stderr and "token" in result.stderr
    assert not listening(port)


# 3.2 the token commands


def test_form_of_a_new_token_and_output(tmp_path: Path) -> None:
    path = keys_folder(tmp_path) / "tokens.json"
    first = token_command(path, "add", "owner")
    second = token_command(path, "add", "owner")
    for result in (first, second):
        assert result.status == 0
        assert re.fullmatch(r"kaban_[0-9a-f]{64}\n", result.stdout)
    assert first.stdout != second.stdout


def test_token_printed_once_with_its_id_on_standard_error(tmp_path: Path) -> None:
    path = keys_folder(tmp_path) / "tokens.json"
    result = token_command(path, "add", "dispatcher")
    [entry] = json.loads(path.read_text())["tokens"]
    assert result.status == 0
    assert len(result.stderr.splitlines()) == 1
    assert "dispatcher" in result.stderr and entry["id"] in result.stderr
    assert "only now" in result.stderr
    assert result.stdout.removesuffix("\n") not in result.stderr


def test_only_the_hash_is_stored(tmp_path: Path) -> None:
    path = keys_folder(tmp_path) / "tokens.json"
    token = add_token(path, "owner")
    text = path.read_text()
    data: dict[str, Any] = json.loads(text)
    assert set(data) == {"version", "tokens"} and data["version"] == 1
    [entry] = data["tokens"]
    assert set(entry) == {"id", "actor", "created", "sha256"}
    assert entry["actor"] == "owner"
    assert re.fullmatch(r"[0-9a-f]{8}", entry["id"])
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", entry["created"])
    assert entry["sha256"] == hashlib.sha256(token.encode("utf-8")).hexdigest()
    assert token not in text and token.removeprefix("kaban_") not in text


def test_created_for_the_owner_only(tmp_path: Path) -> None:
    path = keys_folder(tmp_path) / "tokens.json"
    add_token(path, "owner")
    assert path.is_file() and not path.is_symlink()
    assert mode_of(path) == 0o600
    add_token(path, "dispatcher")
    assert mode_of(path) == 0o600
    names = sorted(p.name for p in path.parent.iterdir())
    assert names == ["tokens.json", "tokens.json.lock"]
    assert mode_of(path.parent / "tokens.json.lock") == 0o600


def test_empty_actor(tmp_path: Path) -> None:
    path = keys_folder(tmp_path) / "tokens.json"
    for actor in ("", "   "):
        result = token_command(path, "add", actor)
        assert result.status == 2 and result.stdout == "" and result.stderr
        assert not path.exists()


def test_actor_with_a_line_break_or_control(tmp_path: Path) -> None:
    path = keys_folder(tmp_path) / "tokens.json"
    add_token(path, "owner")
    before = path.read_bytes()
    for actor in ("a\nb", "a" + chr(0x2028) + "b", "a" + chr(0x1B) + "b"):
        result = token_command(path, "add", actor)
        assert result.status == 2 and result.stdout == ""
        assert path.read_bytes() == before


def test_two_tokens_for_the_owner(tmp_path: Path) -> None:
    path = keys_folder(tmp_path) / "tokens.json"
    first, second = add_token(path, "owner"), add_token(path, "owner")
    entries = json.loads(path.read_text())["tokens"]
    assert [e["actor"] for e in entries] == ["owner", "owner"]
    assert entries[0]["id"] != entries[1]["id"]
    env = base_env(KABAN_DATA_DIR=tmp_path / "data", KABAN_TOKENS_FILE=path)
    with running_server(tmp_path, env) as server:
        make_alpha(server.url, first)
        assert create(server.url, "A", first).status_code == 201
        assert create(server.url, "B", second).status_code == 201


def test_listed_in_the_order_added(tmp_path: Path) -> None:
    path = keys_folder(tmp_path) / "tokens.json"
    owner, dispatcher = add_token(path, "owner"), add_token(path, "dispatcher")
    entries = json.loads(path.read_text())["tokens"]
    result = token_command(path, "list")
    assert result.status == 0
    lines = result.stdout.splitlines()
    assert lines == [f"{e['id']}\t{e['actor']}\t{e['created']}" for e in entries]
    assert lines[0].startswith(f"{entries[0]['id']}\towner")
    assert lines[1].startswith(f"{entries[1]['id']}\tdispatcher")
    for secret in (owner, dispatcher, *(e["sha256"] for e in entries)):
        assert secret not in result.stdout + result.stderr


def test_no_tokens_file_yet(tmp_path: Path) -> None:
    path = keys_folder(tmp_path) / "tokens.json"
    result = token_command(path, "list")
    assert (result.status, result.stdout) == (0, "")
    assert not path.exists()


def test_remove_one_of_two(tmp_path: Path) -> None:
    path = keys_folder(tmp_path) / "tokens.json"
    add_token(path, "owner")
    add_token(path, "dispatcher")
    owner_entry, dispatcher_entry = json.loads(path.read_text())["tokens"]
    result = token_command(path, "remove", dispatcher_entry["id"])
    assert result.status == 0
    assert dispatcher_entry["id"] in result.stderr and "dispatcher" in result.stderr
    assert json.loads(path.read_text())["tokens"] == [owner_entry]
    assert mode_of(path) == 0o600


def test_unknown_id(tmp_path: Path) -> None:
    path = keys_folder(tmp_path) / "tokens.json"
    add_token(path, "owner")
    before = path.read_bytes()
    result = token_command(path, "remove", "ffffffff")
    assert result.status == 1 and result.stderr
    assert path.read_bytes() == before


def test_setting_not_set(tmp_path: Path) -> None:
    for env in (base_env(), base_env(KABAN_TOKENS_FILE="")):
        result = run_server_command(["token", "add", "owner"], env, cwd=tmp_path)
        assert result.status == 2 and result.stdout == "" and result.stderr
    assert list(tmp_path.iterdir()) == []


def test_folder_does_not_exist(tmp_path: Path) -> None:
    result = token_command(tmp_path / "missing" / "tokens.json", "add", "owner")
    assert result.status == 2 and result.stdout == ""
    assert not (tmp_path / "missing").exists()


def test_file_readable_by_others(tmp_path: Path) -> None:
    path = keys_folder(tmp_path) / "tokens.json"
    add_token(path, "owner")
    path.chmod(0o604)
    before = path.read_bytes()
    for arguments in (["add", "owner"], ["list"], ["remove", "ffffffff"]):
        result = token_command(path, *arguments)
        assert result.status == 2 and result.stdout == ""
        assert str(path) in result.stderr
    assert path.read_bytes() == before and mode_of(path) == 0o604


def test_invalid_file(tmp_path: Path) -> None:
    path = keys_folder(tmp_path) / "tokens.json"
    path.write_text('{"version": 1, "tokens": [{"id": "0a1b2c3d", "actor": "owner"}]}')
    path.chmod(0o600)
    before = path.read_bytes()
    result = token_command(path, "add", "dispatcher")
    assert result.status == 2 and result.stdout == "" and str(path) in result.stderr
    assert path.read_bytes() == before


def test_symbolic_link(tmp_path: Path) -> None:
    folder = keys_folder(tmp_path)
    target = folder / "real.json"
    add_token(target, "owner")
    before = target.read_bytes()
    link = folder / "tokens.json"
    link.symlink_to(target)
    for arguments in (["list"], ["add", "owner"]):
        result = token_command(link, *arguments)
        assert result.status == 2 and result.stdout == ""
    assert target.read_bytes() == before and link.is_symlink()


# 3.3 changes while the server runs


def test_token_added_and_removed_while_running(tmp_path: Path) -> None:
    path = keys_folder(tmp_path) / "tokens.json"
    owner = add_token(path, "owner")
    env = base_env(KABAN_DATA_DIR=tmp_path / "data", KABAN_TOKENS_FILE=path)
    with running_server(tmp_path, env) as server:
        make_alpha(server.url, owner)
        dispatcher = add_token(path, "dispatcher")
        assert create(server.url, "A", dispatcher).status_code == 201
        entry = json.loads(path.read_text())["tokens"][1]
        assert entry["actor"] == "dispatcher"
        assert token_command(path, "remove", entry["id"]).status == 0
        assert create(server.url, "B", dispatcher).status_code == 401
        assert "B" not in titles(server.url)


def test_a_file_written_by_hand_is_accepted(tmp_path: Path) -> None:
    made_up = new_token()
    path = valid_file(keys_folder(tmp_path) / "tokens.json", [entry_for(made_up)])
    env = base_env(KABAN_DATA_DIR=tmp_path / "data", KABAN_TOKENS_FILE=path)
    with running_server(tmp_path, env) as server:
        make_alpha(server.url, made_up)
        assert create(server.url, "A", made_up).status_code == 201


def test_the_old_name_starts_no_server(tmp_path: Path) -> None:
    # The server's installation has no `kaban` command at all.
    old = Path(SERVER_COMMAND[0]).with_name("kaban")
    assert not old.exists()
    port = free_port()
    env = base_env(KABAN_DATA_DIR=tmp_path / "data", KABAN_PORT=str(port))
    with pytest.raises(FileNotFoundError):
        subprocess.run([str(old)], env=env, timeout=10, check=False)
    assert not listening(port)


# Messages name the tokens file by the path KABAN_TOKENS_FILE gave, exactly.

GIVEN_FORMS = [
    "./keys//tokens.json",
    "keys/../keys/tokens.json",
    "./keys/two  spaces.json",
]


@pytest.mark.parametrize("given", GIVEN_FORMS)
def test_a_refused_start_names_the_path_as_given(tmp_path: Path, given: str) -> None:
    keys_folder(tmp_path)
    path = tmp_path / given
    path.write_text('{"version": 2, "tokens": []}')
    path.chmod(0o600)
    env = base_env(KABAN_DATA_DIR=tmp_path / "data", KABAN_TOKENS_FILE=given)
    result = start_fails(env, cwd=tmp_path)
    assert result.status == 2 and given in result.stderr
    assert str(tmp_path) not in result.stderr  # not a resolved or absolute form


@pytest.mark.parametrize("given", GIVEN_FORMS)
def test_a_missing_file_at_start_names_the_path_as_given(
    tmp_path: Path, given: str
) -> None:
    keys_folder(tmp_path)
    env = base_env(KABAN_DATA_DIR=tmp_path / "data", KABAN_TOKENS_FILE=given)
    result = start_fails(env, cwd=tmp_path)
    assert result.status == 2 and given in result.stderr


@pytest.mark.parametrize("given", GIVEN_FORMS)
def test_token_commands_name_the_path_as_given(tmp_path: Path, given: str) -> None:
    keys_folder(tmp_path)
    path = tmp_path / given
    path.write_text("{}")
    path.chmod(0o604)
    env = base_env(KABAN_TOKENS_FILE=given)
    for arguments in (["add", "owner"], ["list"], ["remove", "ffffffff"]):
        result = run_server_command(["token", *arguments], env, cwd=tmp_path)
        assert result.status == 2 and given in result.stderr, result.stderr
        assert str(tmp_path) not in result.stderr


def test_a_missing_folder_is_named_as_given(tmp_path: Path) -> None:
    given = "./missing//tokens.json"
    env = base_env(KABAN_TOKENS_FILE=given)
    result = run_server_command(["token", "add", "owner"], env, cwd=tmp_path)
    assert result.status == 2 and given in result.stderr
    assert not (tmp_path / "missing").exists()


def test_a_relative_setting_works_for_commands_and_server(tmp_path: Path) -> None:
    keys_folder(tmp_path)
    given = "./keys//tokens.json"
    env = base_env(KABAN_TOKENS_FILE=given)
    added = run_server_command(["token", "add", "owner"], env, cwd=tmp_path)
    assert added.status == 0
    owner = added.stdout.removesuffix("\n")
    server_env = base_env(KABAN_DATA_DIR=tmp_path / "data", KABAN_TOKENS_FILE=given)
    with running_server(tmp_path, server_env, cwd=tmp_path) as server:
        make_alpha(server.url, owner)
        (tmp_path / "keys" / "tokens.json").chmod(0o644)
        assert create(server.url, "A", owner).status_code == 503
    assert given in server.output()


# Review fixes: a FIFO never blocks, containment by file identity, hard links


def test_a_fifo_at_the_tokens_path_stops_the_start_at_once(tmp_path: Path) -> None:
    path = keys_folder(tmp_path) / "tokens.json"
    os.mkfifo(path, 0o600)
    started = time.monotonic()
    result = start_fails(
        base_env(KABAN_DATA_DIR=tmp_path / "data", KABAN_TOKENS_FILE=path)
    )
    assert result.status == 2 and str(path) in result.stderr
    assert time.monotonic() - started < 10


def test_a_fifo_while_running_refuses_writes_and_reads_go_on(tmp_path: Path) -> None:
    path = keys_folder(tmp_path) / "tokens.json"
    owner = add_token(path, "owner")
    env = base_env(KABAN_DATA_DIR=tmp_path / "data", KABAN_TOKENS_FILE=path)
    with running_server(tmp_path, env) as server:
        make_alpha(server.url, owner)
        path.rename(path.with_name("away.json"))
        os.mkfifo(path, 0o600)
        for _ in range(2):
            refused = httpx.post(
                f"{server.url}{CARDS}",
                json={"title": "A"},
                headers={"Authorization": f"Bearer {owner}"},
                timeout=5,
            )
            assert refused.status_code == 503
            assert (
                httpx.get(f"{server.url}/api/v1/boards", timeout=5).status_code == 200
            )


def test_a_tokens_file_in_the_data_directory_spelled_in_other_case(
    tmp_path: Path,
) -> None:
    data = tmp_path / "Data"
    data.mkdir()
    other = tmp_path / "dATA"
    if not other.exists():
        pytest.skip("this file system tells letter case apart")
    path = valid_file(other / "tokens.json")
    result = start_fails(base_env(KABAN_DATA_DIR=data, KABAN_TOKENS_FILE=path))
    assert result.status == 2 and "KABAN_DATA_DIR" in result.stderr


def test_a_tokens_file_hard_linked_into_the_web_folder(tmp_path: Path) -> None:
    web = tmp_path / "web"
    web.mkdir()
    (web / "index.html").write_text("<!doctype html>")
    path = valid_file(keys_folder(tmp_path) / "tokens.json", [entry_for(new_token())])
    os.link(path, web / "tokens.json")
    result = start_fails(
        base_env(
            KABAN_DATA_DIR=tmp_path / "data", KABAN_WEB_DIR=web, KABAN_TOKENS_FILE=path
        )
    )
    assert result.status == 2 and "hard link" in result.stderr


def test_a_hard_link_made_while_running_refuses_writes(tmp_path: Path) -> None:
    path = keys_folder(tmp_path) / "tokens.json"
    owner = add_token(path, "owner")
    env = base_env(KABAN_DATA_DIR=tmp_path / "data", KABAN_TOKENS_FILE=path)
    with running_server(tmp_path, env) as server:
        make_alpha(server.url, owner)
        os.link(path, tmp_path / "copy.json")
        assert create(server.url, "A", owner).status_code == 503
        (tmp_path / "copy.json").unlink()
        assert create(server.url, "B", owner).status_code == 201


# Review fixes: concurrent adds, actor names


def test_a_dozen_concurrent_adds_all_store_their_token(tmp_path: Path) -> None:
    path = keys_folder(tmp_path) / "tokens.json"
    env = base_env(KABAN_TOKENS_FILE=path)
    processes = [
        subprocess.Popen(
            [*SERVER_COMMAND, "token", "add", f"agent:{n}"],
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        for n in range(12)
    ]
    printed = []
    for process in processes:
        out, _ = process.communicate(timeout=30)
        assert process.returncode == 0
        printed.append(out.removesuffix("\n"))
    stored = {e["sha256"] for e in json.loads(path.read_text())["tokens"]}
    assert len(stored) == 12
    for token in printed:
        assert hashlib.sha256(token.encode()).hexdigest() in stored
    leftovers = [p.name for p in path.parent.iterdir() if p.name.endswith(".tmp")]
    assert leftovers == []
    owner = add_token(path, "owner")
    env = base_env(KABAN_DATA_DIR=tmp_path / "data", KABAN_TOKENS_FILE=path)
    with running_server(tmp_path, env) as server:
        make_alpha(server.url, owner)
        assert all(create(server.url, "A", t).status_code == 201 for t in printed)


def test_a_token_actor_of_101_code_points_is_refused(tmp_path: Path) -> None:
    path = keys_folder(tmp_path) / "tokens.json"
    result = token_command(path, "add", "x" * 101)
    assert result.status == 2 and result.stdout == "" and not path.exists()
    assert token_command(path, "add", "x" * 100).status == 0


def test_actor_names_are_printed_escaped(tmp_path: Path) -> None:
    path = keys_folder(tmp_path) / "tokens.json"
    rlo, esc_like = chr(0x202E), chr(0x2066)
    name = f"agent{rlo}evil{esc_like}"
    added = token_command(path, "add", name)
    assert added.status == 0
    listed = token_command(path, "list")
    removed_id = json.loads(path.read_text())["tokens"][0]["id"]
    removed = token_command(path, "remove", removed_id)
    for text in (added.stderr, listed.stdout, removed.stderr):
        assert rlo not in text and esc_like not in text
        assert "agent\\u202eevil\\u2066" in text


def test_request_text_reaches_the_log_escaped_and_not_decoded(tmp_path: Path) -> None:
    path = keys_folder(tmp_path) / "tokens.json"
    owner = add_token(path, "owner")
    env = base_env(KABAN_DATA_DIR=tmp_path / "data", KABAN_TOKENS_FILE=path)
    query = "?q=x%0Aforged-line%1B%5B31m"
    every = "".join(f"%{ord(c):02x}" for c in owner)  # all 70 characters escaped
    with running_server(tmp_path, env) as server:
        make_alpha(server.url, owner)
        for target in (
            f"/api/v1/boards{query}",
            "/api/v1/boards/x%0Aforged-line%1B%5B31m/cards",
            f"/api/v1/boards{query}&t={every}",
            f"/api/v1/boards/{every}/cards{query}",
        ):
            httpx.get(f"{server.url}{target}")
            httpx.post(f"{server.url}{target}", json={"title": "A"})
    output = server.output()
    assert chr(0x1B) not in output
    assert not any(line.startswith("forged-line") for line in output.splitlines())
    assert "%0Aforged-line%1B%5B31m" in output  # written as sent, not decoded
    assert owner.removeprefix("kaban_") not in output and every not in output
    assert HEX_RUN.search(output) is None


@pytest.mark.parametrize("kind", ["fifo", "device", "folder", "link"])
def test_a_tokens_path_that_is_no_regular_file(tmp_path: Path, kind: str) -> None:
    folder = keys_folder(tmp_path)
    path = folder / "tokens.json"
    if kind == "fifo":
        os.mkfifo(path, 0o600)
    elif kind == "device":
        path = Path("/dev/null")
    elif kind == "folder":
        path.mkdir(mode=0o700)
    else:
        path.symlink_to(valid_file(folder / "real.json"))
    started = time.monotonic()
    result = start_fails(
        base_env(KABAN_DATA_DIR=tmp_path / "data", KABAN_TOKENS_FILE=path)
    )
    assert result.status != 0 and time.monotonic() - started < 5


# Review round 2: the lock file


def test_a_lock_file_that_cannot_be_locked_is_one_line_and_exit_2(
    tmp_path: Path,
) -> None:
    path = keys_folder(tmp_path) / "tokens.json"
    lock = f"{path}.lock"
    os.mkfifo(lock, 0o600)
    for arguments in (["add", "owner"], ["remove", "0a1b2c3d"]):
        result = token_command(path, *arguments)
        assert result.status == 2 and result.stdout == ""
        assert len(result.stderr.splitlines()) == 1 and lock in result.stderr
        assert "Traceback" not in result.stderr
    assert not path.exists()


def test_a_held_lock_is_given_up_after_10_seconds(tmp_path: Path) -> None:
    import fcntl

    path = keys_folder(tmp_path) / "tokens.json"
    add_token(path, "owner")
    before = path.read_bytes()
    lock = f"{path}.lock"
    holder = os.open(lock, os.O_RDWR)
    try:
        fcntl.flock(holder, fcntl.LOCK_EX)
        started = time.monotonic()
        done = subprocess.run(
            [*SERVER_COMMAND, "token", "add", "dispatcher"],
            env=base_env(KABAN_TOKENS_FILE=path),
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        waited = time.monotonic() - started
    finally:
        os.close(holder)
    assert done.returncode == 2 and done.stdout == ""
    assert len(done.stderr.splitlines()) == 1 and lock in done.stderr
    assert 9 <= waited < 20
    assert path.read_bytes() == before
