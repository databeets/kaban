"""Tests for secret_ref helpers and `kaban-server token add --save-keychain`."""

import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from kaban import token_commands
from kaban.secret_ref import (
    MACOS_ONLY_KEYCHAIN_ERROR,
    SecretRefError,
    delete_keychain_secret,
    has_keychain_secret,
    parse_keychain_ref,
    resolve_secret_ref,
    store_keychain_secret,
)
from kaban.tokens import new_token, token_hash


class _FakeSecurity:
    """In-memory mock for `/usr/bin/security`, never touching the real Keychain."""

    def __init__(self, fail_write: bool = False) -> None:
        self.calls: list[tuple[list[str], str | None]] = []
        self.items: dict[tuple[str, str], str] = {}
        self.fail_write = fail_write

    def __call__(
        self,
        args: list[str],
        *,
        input: str | None = None,
        text: bool = False,
        capture_output: bool = False,
        timeout: float | None = None,
        check: bool = False,
    ) -> subprocess.CompletedProcess[str]:
        self.calls.append((list(args), input))
        if args == ["/usr/bin/security", "-i"]:
            if self.fail_write:
                return subprocess.CompletedProcess(args, 1, "", "keychain error\n")
            assert input is not None
            match = re.fullmatch(
                r"add-generic-password -U -a (\S+) -s (\S+) -w (\S+)\n",
                input,
            )
            assert match is not None, f"unexpected security -i input: {input!r}"
            account, service, secret = match.groups()
            self.items[(service, account)] = secret
            return subprocess.CompletedProcess(args, 0, "", "")
        if args[:2] == ["/usr/bin/security", "find-generic-password"]:
            service = args[args.index("-s") + 1]
            account = args[args.index("-a") + 1]
            if (service, account) not in self.items:
                return subprocess.CompletedProcess(args, 44, "", "not found\n")
            stdout = f"{self.items[(service, account)]}\n" if "-w" in args else ""
            return subprocess.CompletedProcess(args, 0, stdout, "")
        if args[:2] == ["/usr/bin/security", "delete-generic-password"]:
            service = args[args.index("-s") + 1]
            account = args[args.index("-a") + 1]
            if (service, account) not in self.items:
                return subprocess.CompletedProcess(args, 44, "", "not found\n")
            del self.items[(service, account)]
            return subprocess.CompletedProcess(args, 0, "", "")
        raise AssertionError(f"unexpected security command: {args!r}")


@pytest.mark.parametrize(
    ("ref", "expected"),
    [
        ("keychain:databeets.kaban/owner", ("databeets.kaban", "owner")),
        (
            "keychain:svc_1:prod/team/agent@host-1",
            ("svc_1:prod", "team/agent@host-1"),
        ),
    ],
)
def test_parse_keychain_ref_valid(ref: str, expected: tuple[str, str]) -> None:
    assert parse_keychain_ref(ref) == expected


@pytest.mark.parametrize(
    "ref",
    [
        "keychain:noslash",
        "keychain:/owner",
        "keychain:svc/",
        "keychain:bad svc/owner",
        "keychain:svc/bad owner",
        "keychain:svc/a\nb",
        "keychain:svc/a'b",
        'keychain:svc/a"b',
        "keychain:a/b/c" if False else "keychain:svc$bad/owner",
    ],
)
def test_parse_keychain_ref_invalid(ref: str) -> None:
    with pytest.raises(SecretRefError):
        parse_keychain_ref(ref)


def test_keychain_operations_use_security_i_stdin_and_never_put_secret_in_argv(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = _FakeSecurity()
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(subprocess, "run", fake)

    secret = new_token()
    ref = store_keychain_secret("databeets.kaban", "owner", secret)
    assert ref == "keychain:databeets.kaban/owner"
    assert has_keychain_secret("databeets.kaban", "owner") is True
    assert resolve_secret_ref(ref, env={}) == secret

    write_args, write_stdin = fake.calls[0]
    assert write_args == ["/usr/bin/security", "-i"]
    assert secret not in " ".join(write_args)
    assert (
        write_stdin
        == f"add-generic-password -U -a owner -s databeets.kaban -w {secret}\n"
    )

    read_args, _ = fake.calls[2]
    assert read_args == [
        "/usr/bin/security",
        "find-generic-password",
        "-s",
        "databeets.kaban",
        "-a",
        "owner",
        "-w",
    ]

    delete_keychain_secret("databeets.kaban", "owner")
    assert has_keychain_secret("databeets.kaban", "owner") is False
    with pytest.raises(SecretRefError, match="not found"):
        resolve_secret_ref(ref, env={})


def test_store_keychain_rejects_unsafe_secret_characters(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = _FakeSecurity()
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(subprocess, "run", fake)

    for bad in ("", "has space", "line\nbreak", "has\ttab", 'has"quote', "has\\slash"):
        with pytest.raises(SecretRefError):
            store_keychain_secret("databeets.kaban", "owner", bad)
    assert fake.calls == []


def test_keychain_on_non_macos_errors_clearly(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(sys, "platform", "linux")
    for call in (
        lambda: store_keychain_secret("databeets.kaban", "owner", new_token()),
        lambda: resolve_secret_ref("keychain:databeets.kaban/owner", env={}),
        lambda: delete_keychain_secret("databeets.kaban", "owner"),
    ):
        with pytest.raises(SecretRefError) as caught:
            call()
        assert str(caught.value) == MACOS_ONLY_KEYCHAIN_ERROR
    assert has_keychain_secret("databeets.kaban", "owner") is False


def test_file_secret_ref_enforces_mode_0600_and_resolves_relative_and_tilde(
    tmp_path: Path,
) -> None:
    token = new_token()
    home = tmp_path / "home"
    home.mkdir()
    tilde_file = home / "tok"
    tilde_file.write_text(f"  {token}\n", encoding="utf-8")
    tilde_file.chmod(0o600)
    assert resolve_secret_ref("file:~/tok", env={"HOME": str(home)}) == token

    cfg_dir = tmp_path / "cfg"
    cfg_dir.mkdir()
    rel_file = cfg_dir / "owner.token"
    rel_file.write_text(f"{token}\n", encoding="utf-8")
    rel_file.chmod(0o600)
    assert resolve_secret_ref("file:owner.token", env={}, base_dir=cfg_dir) == token

    for bad_mode in (0o640, 0o604, 0o644):
        rel_file.chmod(bad_mode)
        with pytest.raises(SecretRefError, match="0600"):
            resolve_secret_ref("file:owner.token", env={}, base_dir=cfg_dir)

    fifo = tmp_path / "pipe"
    os.mkfifo(fifo, 0o600)
    with pytest.raises(SecretRefError, match="regular file"):
        resolve_secret_ref(f"file:{fifo}", env={})


def test_env_secret_ref_and_unknown_scheme() -> None:
    token = new_token()
    assert resolve_secret_ref("env:MY_TOK", env={"MY_TOK": token}) == token
    for env in ({}, {"MY_TOK": ""}):
        with pytest.raises(SecretRefError, match="MY_TOK"):
            resolve_secret_ref("env:MY_TOK", env=env)

    secret_shaped = new_token()
    with pytest.raises(SecretRefError) as caught:
        resolve_secret_ref(secret_shaped, env={})
    assert secret_shaped not in str(caught.value)


def test_token_add_save_keychain_stores_secret_and_prints_ref_only(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    fake = _FakeSecurity()
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(subprocess, "run", fake)

    keys = tmp_path / "keys"
    keys.mkdir(mode=0o700)
    tokens_file = keys / "tokens.json"

    status = token_commands.run(
        ["add", "owner", "--save-keychain"],
        env={"KABAN_NO_CONFIG": "1", "KABAN_TOKENS_FILE": str(tokens_file)},
    )
    captured = capsys.readouterr()
    assert status == 0, captured.err
    assert captured.out == "keychain:databeets.kaban/owner\n"
    stored_token = fake.items[("databeets.kaban", "owner")]
    assert stored_token.startswith("kaban_") and len(stored_token) == 70
    assert stored_token not in captured.out + captured.err
    assert stored_token.removeprefix("kaban_") not in captured.out + captured.err

    data: dict[str, Any] = json.loads(tokens_file.read_text(encoding="utf-8"))
    assert len(data["tokens"]) == 1
    assert data["tokens"][0]["actor"] == "owner"
    assert data["tokens"][0]["sha256"] == token_hash(stored_token)

    # Custom --keychain-service and --keychain-account
    status2 = token_commands.run(
        [
            "add",
            "agent:planner",
            "--save-keychain",
            "--keychain-service",
            "custom.svc",
            "--keychain-account",
            "planner/prod",
        ],
        env={"KABAN_NO_CONFIG": "1", "KABAN_TOKENS_FILE": str(tokens_file)},
    )
    captured2 = capsys.readouterr()
    assert status2 == 0, captured2.err
    assert captured2.out == "keychain:custom.svc/planner/prod\n"
    assert ("custom.svc", "planner/prod") in fake.items


def test_token_add_save_keychain_failure_does_not_modify_tokens_file(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    fake = _FakeSecurity(fail_write=True)
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(subprocess, "run", fake)

    keys = tmp_path / "keys"
    keys.mkdir(mode=0o700)
    tokens_file = keys / "tokens.json"

    status = token_commands.run(
        ["add", "owner", "--save-keychain"],
        env={"KABAN_NO_CONFIG": "1", "KABAN_TOKENS_FILE": str(tokens_file)},
    )
    captured = capsys.readouterr()
    assert status == 2 and captured.out == "" and captured.err
    assert not tokens_file.exists()


def test_token_add_keychain_flags_without_save_keychain_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    keys = tmp_path / "keys"
    keys.mkdir(mode=0o700)
    tokens_file = keys / "tokens.json"
    status = token_commands.run(
        ["add", "owner", "--keychain-service", "custom.svc"],
        env={"KABAN_NO_CONFIG": "1", "KABAN_TOKENS_FILE": str(tokens_file)},
    )
    assert status == 2 and capsys.readouterr().out == ""


def test_token_commands_honor_tokens_file_from_config_toml(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    cfg_dir = tmp_path / "cfg"
    cfg_dir.mkdir(mode=0o700)
    cfg = cfg_dir / "config.toml"
    cfg.write_text('[server]\ntokens_file = "tokens.json"\n', encoding="utf-8")

    env = {"KABAN_CONFIG": str(cfg)}
    assert token_commands.run(["add", "owner"], env=env) == 0
    added = capsys.readouterr()
    assert added.out.startswith("kaban_")
    assert (cfg_dir / "tokens.json").is_file()

    assert token_commands.run(["list"], env=env) == 0
    listed = capsys.readouterr()
    assert "\towner\t" in listed.out
