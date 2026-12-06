"""Tests for shared Databeets `config.toml`, `secret_ref`, and `kaban auth`."""

import getpass
import io
import json
import re
import secrets
import subprocess
import sys
import tomllib
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from kaban_cli import secret_ref, settings
from kaban_cli.errors import UsageError
from kaban_cli.secret_ref import MACOS_ONLY_KEYCHAIN_ERROR, SecretRefError
from tests.helpers import BOARD_ALPHA, card, run
from tests.standin import Reply, StandIn

MakeStandIn = Callable[..., StandIn]


def made_up_token() -> str:
    return "kaban_" + secrets.token_hex(32)


class _FakeSecurity:
    """In-memory mock for `/usr/bin/security` so tests never touch Keychain."""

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
            assert match is not None, f"unexpected security -i stdin: {input!r}"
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


# --- config.toml resolution, schema, and precedence -------------------------


def test_default_config_never_uses_path_home_when_env_lacks_home_and_xdg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    cfg = tmp_path / "xdg" / "databeets" / "config.toml"
    cfg.parent.mkdir(parents=True)
    cfg.write_text('[client]\nurl = "http://127.0.0.1:4999"\n', encoding="utf-8")
    assert settings.server_address(None, {}) == "http://127.0.0.1:4180"


@pytest.mark.parametrize("flag", ["1", "true", "yes", " YES ", "True"])
def test_kaban_no_config_bypasses_all_config_files(tmp_path: Path, flag: str) -> None:
    cfg = tmp_path / "config.toml"
    cfg.write_text(
        'url = "http://127.0.0.1:4900"\n[client]\nboard = "alpha"\nactor = "owner"\n',
        encoding="utf-8",
    )
    env = {
        "KABAN_NO_CONFIG": flag,
        "KABAN_CONFIG": str(tmp_path / "nonexistent.toml"),
        "DATABEETS_CONFIG": str(cfg),
        "XDG_CONFIG_HOME": str(tmp_path),
        "HOME": str(tmp_path),
    }
    assert settings.server_address(None, env) == "http://127.0.0.1:4180"
    assert settings.optional_board(None, env) is None
    assert settings.optional_actor(None, env) is None
    assert settings.token_from(env) is None


def test_config_path_resolution_order_and_tilde_expansion(tmp_path: Path) -> None:
    home = tmp_path / "home"
    home_cfg = home / ".config" / "databeets" / "config.toml"
    home_cfg.parent.mkdir(parents=True)
    home_cfg.write_text('[client]\nboard = "from-home"\n', encoding="utf-8")

    xdg_cfg = tmp_path / "xdg" / "databeets" / "config.toml"
    xdg_cfg.parent.mkdir(parents=True)
    xdg_cfg.write_text('[client]\nboard = "from-xdg"\n', encoding="utf-8")

    db_cfg = tmp_path / "databeets.toml"
    db_cfg.write_text('[client]\nboard = "from-databeets"\n', encoding="utf-8")

    kb_cfg = home / "custom-kaban.toml"
    kb_cfg.write_text('[client]\nboard = "from-kaban"\n', encoding="utf-8")

    assert settings.optional_board(None, {"HOME": str(home)}) == "from-home"
    assert (
        settings.optional_board(
            None, {"HOME": str(home), "XDG_CONFIG_HOME": str(tmp_path / "xdg")}
        )
        == "from-xdg"
    )
    assert (
        settings.optional_board(
            None,
            {
                "HOME": str(home),
                "XDG_CONFIG_HOME": str(tmp_path / "xdg"),
                "DATABEETS_CONFIG": str(db_cfg),
            },
        )
        == "from-databeets"
    )
    assert (
        settings.optional_board(
            None,
            {
                "HOME": str(home),
                "DATABEETS_CONFIG": str(db_cfg),
                "KABAN_CONFIG": "~/custom-kaban.toml",
            },
        )
        == "from-kaban"
    )


def test_explicit_config_missing_or_invalid_raises_usage_error(tmp_path: Path) -> None:
    for key in ("KABAN_CONFIG", "DATABEETS_CONFIG"):
        with pytest.raises(UsageError):
            settings.server_address(None, {key: str(tmp_path / "missing.toml")})

    bad = tmp_path / "bad.toml"
    bad.write_text("broken = [\n", encoding="utf-8")
    with pytest.raises(UsageError):
        settings.server_address(None, {"KABAN_CONFIG": str(bad)})


def test_shared_config_forward_compat_and_url_precedence(tmp_path: Path) -> None:
    cfg = tmp_path / "config.toml"
    cfg.write_text(
        """
url = "http://127.0.0.1:4190"
org_brain = "~/obsidian"
repos_dir = "~/repos"
skills = ["triage"]

[agents]
default = "claude"

[runners.worker]
cmd = "claude"

[dispatcher]
poll_seconds = 5

[inlets]
slack = true

[amy]
enabled = true

[server]
port = 4199
data_dir = "./data"
workflows_dir = "./workflows"

[client]
board = "factory"
actor = "owner"
""",
        encoding="utf-8",
    )
    env = {"KABAN_CONFIG": str(cfg)}
    # Top-level `url` is used when `[client].url` and `[client].port` are unset.
    assert settings.server_address(None, env) == "http://127.0.0.1:4190"
    assert settings.board_key(None, env) == "factory"
    assert settings.actor_name(None, env) == "owner"

    # `[client].port` beats top-level `url`.
    cfg.write_text(
        'url = "http://127.0.0.1:4190"\n[client]\nport = 4195\n', encoding="utf-8"
    )
    assert settings.server_address(None, env) == "http://127.0.0.1:4195"

    # `[client].url` beats `[client].port` and top-level `url`.
    cfg.write_text(
        'url = "http://127.0.0.1:4190"\n'
        '[client]\nurl = "https://kaban.example"\nport = 4195\n',
        encoding="utf-8",
    )
    assert settings.server_address(None, env) == "https://kaban.example"

    # `KABAN_PORT` beats `[client].url`; `KABAN_URL` beats `KABAN_PORT`; `--url` wins.
    assert (
        settings.server_address(None, {**env, "KABAN_PORT": "4201"})
        == "http://127.0.0.1:4201"
    )
    assert (
        settings.server_address(
            None, {**env, "KABAN_PORT": "4201", "KABAN_URL": "http://127.0.0.1:4202"}
        )
        == "http://127.0.0.1:4202"
    )
    assert (
        settings.server_address(
            "http://127.0.0.1:4203",
            {**env, "KABAN_PORT": "4201", "KABAN_URL": "http://127.0.0.1:4202"},
        )
        == "http://127.0.0.1:4203"
    )


@pytest.mark.parametrize(
    "toml_text",
    [
        'token = "kaban_abc"\n',
        '[server]\ntoken = "kaban_abc"\n',
        '[client]\ntoken = "kaban_abc"\n',
    ],
)
def test_plaintext_token_rejected_with_token_ref_hint(
    tmp_path: Path, toml_text: str
) -> None:
    cfg = tmp_path / "config.toml"
    cfg.write_text(toml_text, encoding="utf-8")
    with pytest.raises(UsageError) as caught:
        settings.server_address(None, {"KABAN_CONFIG": str(cfg)})
    assert "token_ref" in str(caught.value)


@pytest.mark.parametrize(
    "toml_text",
    [
        "[server]\nunknown = 1\n",
        "[client]\nunknown = 1\n",
        "[client]\nport = true\n",
        "[client]\nport = 0\n",
        '[client]\nboard = ""\n',
        "client = 42\n",
    ],
)
def test_unknown_or_invalid_keys_inside_server_or_client_rejected(
    tmp_path: Path, toml_text: str
) -> None:
    cfg = tmp_path / "config.toml"
    cfg.write_text(toml_text, encoding="utf-8")
    with pytest.raises(UsageError):
        settings.server_address(None, {"KABAN_CONFIG": str(cfg)})


# --- secret_ref, KABAN_TOKEN_REF, and [client].token_ref --------------------


def test_secret_ref_env_and_file_and_keychain(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = _FakeSecurity()
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(subprocess, "run", fake)

    tok_env = made_up_token()
    found_env = settings.token_from(
        {"KABAN_TOKEN_REF": "env:MY_KABAN_TOK", "MY_KABAN_TOK": tok_env}
    )
    assert found_env is not None
    assert (found_env.value, found_env.source) == (tok_env, "KABAN_TOKEN_REF")

    # `file:` via config.toml resolves relative to config parent and enforces 0600.
    cfg_dir = tmp_path / "cfg"
    cfg_dir.mkdir()
    tok_file = made_up_token()
    secret_path = cfg_dir / "owner.secret"
    secret_path.write_text(f"  {tok_file}\n", encoding="utf-8")
    secret_path.chmod(0o600)
    cfg = cfg_dir / "config.toml"
    cfg.write_text('[client]\ntoken_ref = "file:owner.secret"\n', encoding="utf-8")

    found_cfg = settings.token_from({"KABAN_CONFIG": str(cfg)})
    assert found_cfg is not None
    assert (found_cfg.value, found_cfg.source) == (tok_file, "config.toml")

    secret_path.chmod(0o644)
    with pytest.raises(UsageError, match="0600"):
        settings.token_from({"KABAN_CONFIG": str(cfg)})

    # `keychain:` via config.toml
    tok_kc = made_up_token()
    fake.items[("databeets.kaban", "owner")] = tok_kc
    cfg.write_text(
        '[client]\ntoken_ref = "keychain:databeets.kaban/owner"\n', encoding="utf-8"
    )
    found_kc = settings.token_from({"KABAN_CONFIG": str(cfg)})
    assert found_kc is not None
    assert (found_kc.value, found_kc.source) == (tok_kc, "config.toml")

    # Env var overrides `[client].token_ref`.
    override = made_up_token()
    found_override = settings.token_from(
        {"KABAN_CONFIG": str(cfg), "KABAN_TOKEN_REF": "env:OVR", "OVR": override}
    )
    assert found_override is not None
    assert (found_override.value, found_override.source) == (
        override,
        "KABAN_TOKEN_REF",
    )


def test_multiple_token_env_vars_rejected(tmp_path: Path) -> None:
    tok = made_up_token()
    path = tmp_path / "tok"
    path.write_text(tok, encoding="utf-8")
    path.chmod(0o600)
    combos: list[dict[str, str]] = [
        {"KABAN_TOKEN": tok, "KABAN_TOKEN_REF": "env:T", "T": tok},
        {"KABAN_TOKEN_FILE": str(path), "KABAN_TOKEN_REF": "env:T", "T": tok},
        {
            "KABAN_TOKEN": tok,
            "KABAN_TOKEN_FILE": str(path),
            "KABAN_TOKEN_REF": "env:T",
            "T": tok,
        },
    ]
    for env in combos:
        with pytest.raises(UsageError):
            settings.token_from(env)


def test_token_ref_non_macos_and_transport_and_reads_ignore(
    capsys: pytest.CaptureFixture[str],
    stand_in: MakeStandIn,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Reads ignore invalid KABAN_TOKEN_REF (including non-UTF-8 surrogates).
    server = stand_in(Reply(200, {"boards": [BOARD_ALPHA]}))
    for bad_ref in ("unsupported:x", "\udcff"):
        res = run(
            capsys, "board", "list", url=server.url, env={"KABAN_TOKEN_REF": bad_ref}
        )
        assert res.code == 0, res.err

    # Non-macOS keychain error message
    monkeypatch.setattr(sys, "platform", "linux")
    with pytest.raises(UsageError) as caught:
        settings.token_from({"KABAN_TOKEN_REF": "keychain:databeets.kaban/owner"})
    assert str(caught.value) == MACOS_ONLY_KEYCHAIN_ERROR

    # Plain HTTP to non-loopback refused even when token came from token_ref.
    tok = made_up_token()
    res_plain = run(
        capsys,
        "card",
        "add",
        "A",
        "--board",
        "alpha",
        "--url",
        "http://kaban.example:4180",
        env={"KABAN_TOKEN_REF": "env:TOK", "TOK": tok},
    )
    assert res_plain.code == 2 and tok not in res_plain.err

    # Successful write sends Bearer header from config.toml token_ref.
    write_server = stand_in(Reply(201, card()))
    cfg = tmp_path / "config.toml"
    cfg.write_text(
        '[client]\nboard = "alpha"\ntoken_ref = "env:TOK"\n', encoding="utf-8"
    )
    res_write = run(
        capsys,
        "card",
        "add",
        "A",
        url=write_server.url,
        env={"KABAN_CONFIG": str(cfg), "TOK": tok},
    )
    assert res_write.code == 0, res_write.err
    assert write_server.seen[0].headers["authorization"] == f"Bearer {tok}"


def test_mcp_session_uses_config_toml_and_token_ref(tmp_path: Path) -> None:
    tok = made_up_token()
    cfg = tmp_path / "config.toml"
    cfg.write_text(
        'url = "http://127.0.0.1:4190"\n'
        '[client]\nboard = "alpha"\ntoken_ref = "env:MCP_TOK"\n',
        encoding="utf-8",
    )
    sess = settings.mcp_session(
        url=None,
        board=None,
        all_boards=False,
        card=None,
        run=None,
        actor=None,
        env={"KABAN_CONFIG": str(cfg), "MCP_TOK": tok},
    )
    assert sess.address == "http://127.0.0.1:4190"
    assert sess.board == "alpha"
    assert sess.actor is None
    assert sess.token is not None
    assert sess.token.value == tok
    assert sess.token.source == "config.toml"

    # Transport safety applies in mcp_session too.
    with pytest.raises(UsageError):
        settings.mcp_session(
            url="http://kaban.example:4180",
            board=None,
            all_boards=False,
            card=None,
            run=None,
            actor=None,
            env={"KABAN_CONFIG": str(cfg), "MCP_TOK": tok},
        )


# --- kaban auth login | status | logout --------------------------------------


def test_auth_login_stdin_and_write_config_preserves_other_sections(
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = _FakeSecurity()
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(subprocess, "run", fake)

    cfg = tmp_path / "databeets" / "config.toml"
    cfg.parent.mkdir(mode=0o700)
    original_toml = """# Shared Databeets configuration
url = "http://127.0.0.1:4180"
org_brain = "~/obsidian"
repos_dir = "~/repos"
skills = [
  ["triage", "inbox"],
  "review",
]

[agents]
default = "claude"

[server]
port = 4180
data_dir = "./data"

[client]
board = "factory"
# keep actor comment
actor = "owner"

[dispatcher]
poll_seconds = 5
"""
    cfg.write_text(original_toml, encoding="utf-8")
    cfg.chmod(0o644)

    tok = made_up_token()
    monkeypatch.setattr(
        "sys.stdin", io.TextIOWrapper(io.BytesIO((tok + "\n").encode()))
    )
    res = run(
        capsys,
        "auth",
        "login",
        "--token-stdin",
        "--write-config",
        env={"KABAN_CONFIG": str(cfg)},
    )
    assert res.code == 0, res.err
    assert "keychain:databeets.kaban/owner" in res.out
    assert tok not in res.out + res.err
    assert tok.removeprefix("kaban_") not in res.out + res.err

    # Secret stored via security -i stdin, never in argv.
    assert fake.items[("databeets.kaban", "owner")] == tok
    write_args, write_stdin = fake.calls[0]
    assert write_args == ["/usr/bin/security", "-i"]
    assert tok not in " ".join(write_args)
    assert write_stdin is not None and f"-w {tok}\n" in write_stdin

    # Config file updated with mode 0600 and all unrelated content preserved.
    assert (cfg.stat().st_mode & 0o777) == 0o600
    updated_text = cfg.read_text(encoding="utf-8")
    assert "# Shared Databeets configuration" in updated_text
    assert "# keep actor comment" in updated_text
    parsed: dict[str, Any] = tomllib.loads(updated_text)
    assert parsed["url"] == "http://127.0.0.1:4180"
    assert parsed["org_brain"] == "~/obsidian"
    assert parsed["skills"] == [["triage", "inbox"], "review"]
    assert parsed["agents"] == {"default": "claude"}
    assert parsed["dispatcher"] == {"poll_seconds": 5}
    assert parsed["server"] == {"port": 4180, "data_dir": "./data"}
    assert parsed["client"] == {
        "board": "factory",
        "actor": "owner",
        "token_ref": "keychain:databeets.kaban/owner",
    }

    # Updating again with custom service/account replaces token_ref cleanly.
    tok2 = made_up_token()
    monkeypatch.setattr("sys.stdin", io.StringIO(tok2))
    res2 = run(
        capsys,
        "auth",
        "login",
        "--service",
        "custom.kaban",
        "--account",
        "agent/ci",
        "--token-stdin",
        "--write-config",
        env={"KABAN_CONFIG": str(cfg)},
    )
    assert res2.code == 0, res2.err
    assert fake.items[("custom.kaban", "agent/ci")] == tok2
    parsed2: dict[str, Any] = tomllib.loads(cfg.read_text(encoding="utf-8"))
    assert parsed2["client"]["token_ref"] == "keychain:custom.kaban/agent/ci"
    assert parsed2["dispatcher"] == {"poll_seconds": 5}


def test_auth_login_creates_new_config_file_with_0600_and_supports_getpass(
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = _FakeSecurity()
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(subprocess, "run", fake)

    tok = made_up_token()
    monkeypatch.setattr(getpass, "getpass", lambda _prompt="": tok)
    home = tmp_path / "home"
    home.mkdir()

    res = run(
        capsys,
        "auth",
        "login",
        "--write-config",
        "--json",
        env={"HOME": str(home)},
    )
    assert res.code == 0, res.err
    payload = json.loads(res.out)
    cfg = home / ".config" / "databeets" / "config.toml"
    assert payload == {
        "service": "databeets.kaban",
        "account": "owner",
        "token_ref": "keychain:databeets.kaban/owner",
        "config": str(cfg),
    }
    assert cfg.is_file() and (cfg.stat().st_mode & 0o777) == 0o600
    assert tomllib.loads(cfg.read_text(encoding="utf-8")) == {
        "client": {"token_ref": "keychain:databeets.kaban/owner"}
    }


def test_auth_login_rejects_bad_token_without_echoing(
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = _FakeSecurity()
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(subprocess, "run", fake)
    monkeypatch.setattr("sys.stdin", io.StringIO("kaban_secret-typo\n"))

    res = run(
        capsys,
        "auth",
        "login",
        "--token-stdin",
        "--write-config",
        env={"HOME": str(tmp_path)},
    )
    assert res.code == 2
    assert "secret-typo" not in res.err + res.out
    assert fake.calls == []
    assert not (tmp_path / ".config" / "databeets" / "config.toml").exists()


def test_auth_login_write_config_refused_when_kaban_no_config(
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = _FakeSecurity()
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(subprocess, "run", fake)
    tok = made_up_token()
    monkeypatch.setattr("sys.stdin", io.StringIO(tok))
    res = run(
        capsys,
        "auth",
        "login",
        "--token-stdin",
        "--write-config",
        env={"KABAN_NO_CONFIG": "1", "HOME": str(tmp_path)},
    )
    assert res.code == 2
    assert "KABAN_NO_CONFIG" in res.err


def test_auth_status_and_logout(
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = _FakeSecurity()
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(subprocess, "run", fake)

    # Disabled via KABAN_NO_CONFIG
    res_off = run(
        capsys,
        "auth",
        "status",
        "--json",
        env={"KABAN_NO_CONFIG": "1", "HOME": str(tmp_path)},
    )
    assert res_off.code == 0, res_off.err
    assert json.loads(res_off.out) == {
        "config": "disabled via KABAN_NO_CONFIG",
        "config_exists": False,
        "url": "http://127.0.0.1:4180",
        "token_source": "none",
        "token_ref": None,
        "service": "databeets.kaban",
        "account": "owner",
        "stored": False,
    }

    # With config.toml + keychain entry stored (secret never printed)
    tok = made_up_token()
    fake.items[("databeets.kaban", "owner")] = tok
    cfg = tmp_path / "config.toml"
    cfg.write_text(
        '[client]\nurl = "http://127.0.0.1:4191"\n'
        'token_ref = "keychain:databeets.kaban/owner"\n',
        encoding="utf-8",
    )
    res_on = run(capsys, "auth", "status", "--json", env={"KABAN_CONFIG": str(cfg)})
    assert res_on.code == 0, res_on.err
    assert tok not in res_on.out + res_on.err
    assert json.loads(res_on.out) == {
        "config": str(cfg),
        "config_exists": True,
        "url": "http://127.0.0.1:4191",
        "token_source": "config.toml",
        "token_ref": "keychain:databeets.kaban/owner",
        "service": "databeets.kaban",
        "account": "owner",
        "stored": True,
    }

    # Text output also reports all fields cleanly without secrets
    res_text = run(capsys, "auth", "status", env={"KABAN_CONFIG": str(cfg)})
    assert res_text.code == 0
    assert tok not in res_text.out
    assert "http://127.0.0.1:4191" in res_text.out
    assert "token_source: config.toml" in res_text.out
    assert "stored: true" in res_text.out

    # Other token sources: KABAN_TOKEN, KABAN_TOKEN_FILE, KABAN_TOKEN_REF
    tok_file = tmp_path / "t"
    tok_file.write_text(tok, encoding="utf-8")
    for source, extra in (
        ("KABAN_TOKEN", {"KABAN_TOKEN": tok}),
        ("KABAN_TOKEN_FILE", {"KABAN_TOKEN_FILE": str(tok_file)}),
        ("KABAN_TOKEN_REF", {"KABAN_TOKEN_REF": "env:T"}),
    ):
        res_src = run(capsys, "auth", "status", "--json", env=extra)
        assert res_src.code == 0
        assert json.loads(res_src.out)["token_source"] == source
        assert tok not in res_src.out + res_src.err

    # Logout deletes keychain entry, and a second logout fails cleanly (not found).
    res_logout = run(capsys, "auth", "logout", env={})
    assert res_logout.code == 0, res_logout.err
    assert "databeets.kaban/owner" in res_logout.out
    assert ("databeets.kaban", "owner") not in fake.items

    res_logout2 = run(capsys, "auth", "logout", env={})
    assert res_logout2.code == 2
    assert "not found" in res_logout2.err


def test_write_config_handles_inline_client_table_and_dotted_keys(
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = _FakeSecurity()
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(subprocess, "run", fake)
    tok = made_up_token()

    # Inline table
    inline_cfg = tmp_path / "inline.toml"
    inline_cfg.write_text(
        'client = { board = "alpha" }\n\n[agents]\nx = "y"\n', encoding="utf-8"
    )
    monkeypatch.setattr("sys.stdin", io.StringIO(tok))
    assert (
        run(
            capsys,
            "auth",
            "login",
            "--token-stdin",
            "--write-config",
            env={"KABAN_CONFIG": str(inline_cfg)},
        ).code
        == 0
    )
    parsed_inline = tomllib.loads(inline_cfg.read_text(encoding="utf-8"))
    assert parsed_inline["client"] == {
        "board": "alpha",
        "token_ref": "keychain:databeets.kaban/owner",
    }
    assert parsed_inline["agents"] == {"x": "y"}

    # Dotted keys
    dotted_cfg = tmp_path / "dotted.toml"
    dotted_cfg.write_text(
        'client.board = "beta"\n[server]\nport = 4180\n', encoding="utf-8"
    )
    monkeypatch.setattr("sys.stdin", io.StringIO(tok))
    assert (
        run(
            capsys,
            "auth",
            "login",
            "--token-stdin",
            "--write-config",
            env={"KABAN_CONFIG": str(dotted_cfg)},
        ).code
        == 0
    )
    parsed_dotted = tomllib.loads(dotted_cfg.read_text(encoding="utf-8"))
    assert parsed_dotted["client"] == {
        "board": "beta",
        "token_ref": "keychain:databeets.kaban/owner",
    }
    assert parsed_dotted["server"] == {"port": 4180}


def test_secret_ref_rejects_empty_file_and_bad_env_var(tmp_path: Path) -> None:
    empty = tmp_path / "empty"
    empty.write_text("   \n", encoding="utf-8")
    empty.chmod(0o600)
    with pytest.raises(SecretRefError):
        secret_ref.resolve_secret_ref(f"file:{empty}", env={})
    with pytest.raises(SecretRefError):
        secret_ref.resolve_secret_ref("env:1BAD", env={"1BAD": "x"})
