"""Tokens, their hashes, ids, and the tokens file (tasks 1.1 to 1.4)."""

import hashlib
import hmac
import json
import os
import re
import secrets
import stat
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from kaban import tokens
from kaban.tokens import (
    Entry,
    TokensFileError,
    find_actor,
    new_id,
    new_token,
    read_tokens_file,
    token_hash,
    write_tokens_file,
)

CREATED = "2026-01-02T03:04:05Z"


def entry(actor: str = "owner", token: str | None = None) -> Entry:
    return Entry(
        id=new_id(()),
        actor=actor,
        created=CREATED,
        sha256=token_hash(token or new_token()),
    )


def write_json(path: Path, data: Any, mode: int = 0o600) -> Path:
    path.write_text(json.dumps(data))
    path.chmod(mode)
    return path


def valid_document(*entries: Entry) -> dict[str, Any]:
    return {"version": 1, "tokens": [e.to_json() for e in entries]}


# 1.1 form, hash and ids


def test_tokens_have_the_form_and_are_all_distinct() -> None:
    made = [new_token() for _ in range(1000)]
    assert all(re.fullmatch(r"kaban_[0-9a-f]{64}", token) for token in made)
    assert len(set(made)) == 1000


def test_the_hash_is_sha256_of_the_utf8_text_in_lowercase_hex() -> None:
    token = new_token()
    assert token_hash(token) == hashlib.sha256(token.encode("utf-8")).hexdigest()
    assert re.fullmatch(r"[0-9a-f]{64}", token_hash(token))


def test_ids_have_the_form() -> None:
    assert all(re.fullmatch(r"[0-9a-f]{8}", new_id(())) for _ in range(100))


def test_a_colliding_id_is_drawn_again(monkeypatch: pytest.MonkeyPatch) -> None:
    draws: Iterator[str] = iter(["0a1b2c3d", "0a1b2c3d", "ffffffff"])
    monkeypatch.setattr(secrets, "token_hex", lambda _: next(draws))
    assert new_id(["0a1b2c3d"]) == "ffffffff"


def test_is_token() -> None:
    token = new_token()
    assert tokens.is_token(token)
    assert not tokens.is_token(token + " ")
    assert not tokens.is_token(token.upper())
    assert not tokens.is_token(token[:-1])


# 1.2 reading


def test_a_valid_file_reads_back(tmp_path: Path) -> None:
    first, second = entry(), entry("dispatcher")
    path = write_json(tmp_path / "t.json", valid_document(first, second))
    assert read_tokens_file(path) == [first, second]


def test_an_empty_list_is_valid(tmp_path: Path) -> None:
    path = write_json(tmp_path / "t.json", {"version": 1, "tokens": []})
    assert read_tokens_file(path) == []


def refusal(path: Path) -> str:
    with pytest.raises(TokensFileError) as caught:
        read_tokens_file(path)
    message = str(caught.value)
    assert str(path) in message
    return message


def test_a_missing_file(tmp_path: Path) -> None:
    refusal(tmp_path / "missing.json")


def test_a_folder(tmp_path: Path) -> None:
    folder = tmp_path / "folder"
    folder.mkdir()
    refusal(folder)


def test_a_symbolic_link(tmp_path: Path) -> None:
    target = write_json(tmp_path / "real.json", valid_document(entry()))
    link = tmp_path / "link.json"
    link.symlink_to(target)
    assert "symbolic link" in refusal(link)


@pytest.mark.parametrize("mode", [0o640, 0o604, 0o602, 0o000])
def test_modes_open_to_others_or_unreadable(tmp_path: Path, mode: int) -> None:
    path = write_json(tmp_path / "t.json", valid_document(entry()), mode)
    try:
        refusal(path)
    finally:
        path.chmod(0o600)


def test_a_file_over_the_limit(tmp_path: Path) -> None:
    path = tmp_path / "t.json"
    path.write_bytes(b" " * (tokens.MAX_FILE_BYTES + 1))
    path.chmod(0o600)
    refusal(path)


SECRET_LOOKING = "q" * 20  # a value that must never be echoed


def sample() -> dict[str, Any]:
    return {
        "id": "0a1b2c3d",
        "actor": "owner",
        "created": CREATED,
        "sha256": token_hash(new_token()),
    }


def with_entry(**changes: Any) -> dict[str, Any]:
    item = {**sample(), **changes}
    return {"version": 1, "tokens": [{k: v for k, v in item.items() if v is not ...}]}


@pytest.mark.parametrize(
    "document",
    [
        {"version": 2, "tokens": []},
        {"version": True, "tokens": []},
        {"version": 1.0, "tokens": []},
        {"version": "1", "tokens": []},
        {"version": 1},
        {"version": 1, "tokens": [], SECRET_LOOKING: 1},
        {"version": 1, "tokens": {}},
        [],
        {"version": 1, "tokens": [{**sample(), SECRET_LOOKING: "x"}]},
        with_entry(created=...),
        with_entry(id=SECRET_LOOKING),
        with_entry(id="0A1B2C3D"),
        with_entry(id="0a1b2c3"),
        with_entry(actor=""),
        with_entry(actor="   "),
        with_entry(actor="a\nb"),
        with_entry(actor=7),
        with_entry(created="2026-13-02T03:04:05Z"),
        with_entry(created=SECRET_LOOKING),
        with_entry(sha256="abc"),
        with_entry(sha256="A" * 64),
        with_entry(sha256=None),
    ],
)
def test_each_rule(tmp_path: Path, document: Any) -> None:
    path = write_json(tmp_path / "t.json", document)
    message = refusal(path)
    assert SECRET_LOOKING not in message
    assert "a\nb" not in message


def test_a_repeated_id(tmp_path: Path) -> None:
    first, second = sample(), sample()
    second["id"] = first["id"]
    path = write_json(tmp_path / "t.json", {"version": 1, "tokens": [first, second]})
    assert first["sha256"] not in refusal(path)


def test_a_repeated_sha256(tmp_path: Path) -> None:
    first, second = sample(), sample()
    second["id"], second["sha256"] = "ffffffff", first["sha256"]
    path = write_json(tmp_path / "t.json", {"version": 1, "tokens": [first, second]})
    assert first["sha256"] not in refusal(path)


@pytest.mark.parametrize(
    "text",
    [
        "{",
        "",
        '{"version": 1, "version": 1, "tokens": []}',
        '{"version": 1, "tokens": [{"id": "0a1b2c3d", "id": "0a1b2c3d"}]}',
    ],
)
def test_invalid_json_and_repeated_keys(tmp_path: Path, text: str) -> None:
    path = tmp_path / "t.json"
    path.write_text(text)
    path.chmod(0o600)
    refusal(path)


def test_invalid_utf8(tmp_path: Path) -> None:
    path = tmp_path / "t.json"
    path.write_bytes(b'{"version": 1, "tokens": ["\xff"]}')
    path.chmod(0o600)
    refusal(path)


# 1.3 writing


def mode_of(path: Path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


def test_a_written_file_reads_back_equal_with_mode_600(tmp_path: Path) -> None:
    path = tmp_path / "t.json"
    entries = [entry(), entry("dispatcher")]
    write_tokens_file(path, entries)
    assert read_tokens_file(path) == entries
    assert mode_of(path) == 0o600
    assert path.read_text().endswith("\n")


def test_a_replaced_file_keeps_mode_600(tmp_path: Path) -> None:
    path = tmp_path / "t.json"
    write_tokens_file(path, [entry()])
    inode = path.stat().st_ino
    write_tokens_file(path, [entry(), entry()])
    assert mode_of(path) == 0o600
    assert path.stat().st_ino != inode
    assert len(read_tokens_file(path)) == 2


def test_mode_600_whatever_the_umask(tmp_path: Path) -> None:
    previous = os.umask(0o777)
    try:
        write_tokens_file(tmp_path / "t.json", [entry()])
    finally:
        os.umask(previous)
    assert mode_of(tmp_path / "t.json") == 0o600


def test_a_write_into_a_missing_folder_creates_nothing(tmp_path: Path) -> None:
    with pytest.raises(TokensFileError):
        write_tokens_file(tmp_path / "missing" / "t.json", [entry()])
    assert not (tmp_path / "missing").exists()


def test_stray_temporary_files_are_removed(tmp_path: Path) -> None:
    stray = tmp_path / ".tokens-0123.tmp"
    stray.write_text("partial")
    other = tmp_path / "keep.tmp"
    other.write_text("not ours")
    write_tokens_file(tmp_path / "t.json", [])
    assert stray.exists()  # a plain write leaves it: it may be another's write
    with tokens.tokens_file_lock(tmp_path / "t.json"):
        tokens.remove_stray_temporaries(tmp_path / "t.json")
    assert not stray.exists() and other.exists()
    names = sorted(p.name for p in tmp_path.iterdir())
    assert names == ["keep.tmp", "t.json", "t.json.lock"]
    assert stat.S_IMODE((tmp_path / "t.json.lock").stat().st_mode) == 0o600


def test_the_file_holds_no_token(tmp_path: Path) -> None:
    token = new_token()
    write_tokens_file(tmp_path / "t.json", [entry(token=token)])
    text = (tmp_path / "t.json").read_text()
    assert token not in text and token.removeprefix("kaban_") not in text


# 1.4 finding the actor


def test_a_match() -> None:
    token = new_token()
    assert find_actor([entry("dispatcher"), entry("owner", token)], token) == "owner"


def test_no_match() -> None:
    assert find_actor([entry(), entry()], new_token()) is None
    assert find_actor([], new_token()) is None


def test_one_character_off() -> None:
    token = new_token()
    last = "0" if token[-1] != "0" else "1"
    assert find_actor([entry(token=token)], token[:-1] + last) is None


def test_two_entries_for_one_actor() -> None:
    first, second = new_token(), new_token()
    entries = [entry("owner", first), entry("owner", second)]
    assert find_actor(entries, first) == "owner"
    assert find_actor(entries, second) == "owner"


def test_every_entry_is_compared(monkeypatch: pytest.MonkeyPatch) -> None:
    token = new_token()
    entries = [entry("owner", token), entry(), entry()]
    calls: list[tuple[bytes, bytes]] = []
    real = hmac.compare_digest

    def counting(a: bytes, b: bytes) -> bool:
        calls.append((a, b))
        return bool(real(a, b))

    monkeypatch.setattr(hmac, "compare_digest", counting)
    assert find_actor(entries, token) == "owner"
    assert len(calls) == 3


def test_a_fifo_is_refused_without_waiting(tmp_path: Path) -> None:
    path = tmp_path / "t.json"
    os.mkfifo(path, 0o600)
    assert "not a regular file" in refusal(path)


def test_a_second_hard_link_is_refused(tmp_path: Path) -> None:
    path = write_json(tmp_path / "t.json", valid_document(entry()))
    os.link(path, tmp_path / "other.json")
    assert "hard link" in refusal(path)


def test_lies_inside_judges_by_identity(tmp_path: Path) -> None:
    data = tmp_path / "data"
    (data / "sub").mkdir(parents=True)
    (tmp_path / "alias").symlink_to(data)
    assert tokens.lies_inside(data / "sub" / "t.json", data)
    assert tokens.lies_inside(tmp_path / "alias" / "t.json", data)
    assert tokens.lies_inside(data / "sub" / ".." / "t.json", data)
    assert not tokens.lies_inside(tmp_path / "t.json", data)
    assert not tokens.lies_inside(data / "t.json", tmp_path / "missing")


def test_an_actor_name_of_more_than_100_code_points_is_refused(tmp_path: Path) -> None:
    long_name = "a" * 101
    path = write_json(tmp_path / "t.json", valid_document(entry(actor=long_name)))
    assert long_name not in refusal(path)
    write_json(tmp_path / "ok.json", valid_document(entry(actor="a" * 100)))
    assert read_tokens_file(tmp_path / "ok.json")[0].actor == "a" * 100


def test_the_lock_gives_up_after_the_stated_time(tmp_path: Path) -> None:
    import fcntl
    import time

    path = tmp_path / "t.json"
    with tokens.tokens_file_lock(path):
        started = time.monotonic()
        with (
            pytest.raises(TokensFileError) as caught,
            tokens.tokens_file_lock(path, wait_seconds=0.3),
        ):
            pass
        assert 0.3 <= time.monotonic() - started < 3
    assert f"{path}.lock" in str(caught.value)
    holder = os.open(f"{path}.lock", os.O_RDWR)
    try:
        fcntl.flock(
            holder, fcntl.LOCK_EX | fcntl.LOCK_NB
        )  # released by the block above
    finally:
        os.close(holder)


def test_a_lock_on_a_named_pipe_is_a_tokens_file_error(tmp_path: Path) -> None:
    path = tmp_path / "t.json"
    os.mkfifo(f"{path}.lock", 0o600)
    with (
        pytest.raises(TokensFileError, match="cannot be locked"),
        tokens.tokens_file_lock(path),
    ):
        pass
