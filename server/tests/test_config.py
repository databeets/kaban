import os
from pathlib import Path

import pytest

from kaban.config import ConfigError, load_settings, tokens_file_setting


def test_defaults() -> None:
    settings = load_settings({})
    assert settings.data_dir == Path("./data")
    assert settings.storage == "sqlite"
    assert settings.port == 4180
    assert settings.web_dir is None
    assert settings.tokens_file is None
    assert settings.workflows_dir is None


def test_set_values() -> None:
    env = {"KABAN_DATA_DIR": "/x/y", "KABAN_STORAGE": "sqlite", "KABAN_PORT": "4999"}
    settings = load_settings(env)
    assert settings.data_dir == Path("/x/y")
    assert settings.port == 4999


@pytest.mark.parametrize(
    "port", ["notaport", "0", "65536", "-1", "", "1.5", " 80", "+80"]
)
def test_bad_port(port: str) -> None:
    with pytest.raises(ConfigError):
        load_settings({"KABAN_PORT": port})


def test_port_limits() -> None:
    assert load_settings({"KABAN_PORT": "1"}).port == 1
    assert load_settings({"KABAN_PORT": "65535"}).port == 65535


def test_unknown_storage() -> None:
    with pytest.raises(ConfigError):
        load_settings({"KABAN_STORAGE": "markdown"})


def test_web_dir_unset_is_none() -> None:
    assert load_settings({}).web_dir is None


def test_web_dir_empty_is_an_error() -> None:
    with pytest.raises(ConfigError):
        load_settings({"KABAN_WEB_DIR": ""})


def test_web_dir_absolute_and_relative() -> None:
    assert load_settings({"KABAN_WEB_DIR": "/x/web"}).web_dir == Path("/x/web")
    assert load_settings({"KABAN_WEB_DIR": "web/dist"}).web_dir == Path("web/dist")


def test_default_config_not_loaded_when_env_lacks_home_and_xdg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    cfg = tmp_path / "xdg" / "databeets" / "config.toml"
    cfg.parent.mkdir(parents=True)
    cfg.write_text("[server]\nport = 4999\n", encoding="utf-8")
    # Passing an empty env ignores os.environ / Path.home() completely.
    assert load_settings({}).port == 4180


@pytest.mark.parametrize("flag", ["1", "true", "yes", " TRUE ", "Yes"])
def test_kaban_no_config_bypasses_all_config_sources(tmp_path: Path, flag: str) -> None:
    cfg = tmp_path / "config.toml"
    cfg.write_text("[server]\nport = 4999\n", encoding="utf-8")
    env = {
        "KABAN_NO_CONFIG": flag,
        "KABAN_CONFIG": str(tmp_path / "missing.toml"),
        "DATABEETS_CONFIG": str(cfg),
        "XDG_CONFIG_HOME": str(tmp_path),
        "HOME": str(tmp_path),
    }
    assert load_settings(env).port == 4180
    assert tokens_file_setting(env) is None


def test_kaban_no_config_falsy_values_still_load_config(tmp_path: Path) -> None:
    cfg = tmp_path / "config.toml"
    cfg.write_text("[server]\nport = 4321\n", encoding="utf-8")
    for flag in ("0", "false", "no", ""):
        settings = load_settings({"KABAN_NO_CONFIG": flag, "KABAN_CONFIG": str(cfg)})
        assert settings.port == 4321


def test_config_path_resolution_precedence(tmp_path: Path) -> None:
    home_cfg = tmp_path / "home" / ".config" / "databeets" / "config.toml"
    home_cfg.parent.mkdir(parents=True)
    home_cfg.write_text("[server]\nport = 4111\n", encoding="utf-8")

    xdg_cfg = tmp_path / "xdg" / "databeets" / "config.toml"
    xdg_cfg.parent.mkdir(parents=True)
    xdg_cfg.write_text("[server]\nport = 4222\n", encoding="utf-8")

    databeets_cfg = tmp_path / "databeets.toml"
    databeets_cfg.write_text("[server]\nport = 4333\n", encoding="utf-8")

    kaban_cfg = tmp_path / "kaban.toml"
    kaban_cfg.write_text("[server]\nport = 4444\n", encoding="utf-8")

    home_dir = str(tmp_path / "home")
    xdg_dir = str(tmp_path / "xdg")

    assert load_settings({"HOME": home_dir}).port == 4111
    assert load_settings({"HOME": home_dir, "XDG_CONFIG_HOME": xdg_dir}).port == 4222
    assert (
        load_settings(
            {
                "HOME": home_dir,
                "XDG_CONFIG_HOME": xdg_dir,
                "DATABEETS_CONFIG": str(databeets_cfg),
            }
        ).port
        == 4333
    )
    assert (
        load_settings(
            {
                "HOME": home_dir,
                "XDG_CONFIG_HOME": xdg_dir,
                "DATABEETS_CONFIG": str(databeets_cfg),
                "KABAN_CONFIG": str(kaban_cfg),
            }
        ).port
        == 4444
    )


def test_explicit_config_missing_or_invalid_raises(tmp_path: Path) -> None:
    missing = tmp_path / "missing.toml"
    for key in ("KABAN_CONFIG", "DATABEETS_CONFIG"):
        with pytest.raises(ConfigError):
            load_settings({key: str(missing)})

    broken = tmp_path / "broken.toml"
    broken.write_text("not = [valid\n", encoding="utf-8")
    with pytest.raises(ConfigError):
        load_settings({"KABAN_CONFIG": str(broken)})


def test_missing_default_config_is_silently_skipped(tmp_path: Path) -> None:
    settings = load_settings(
        {"HOME": str(tmp_path), "XDG_CONFIG_HOME": str(tmp_path / "xdg")}
    )
    assert settings.port == 4180


def test_shared_config_ignores_other_tools_and_resolves_server_paths(
    tmp_path: Path,
) -> None:
    home = tmp_path / "home"
    cfg_dir = home / ".config" / "databeets"
    cfg_dir.mkdir(parents=True)
    cfg = cfg_dir / "config.toml"
    cfg.write_text(
        """
url = "http://127.0.0.1:4190"
org_brain = "~/obsidian"
repos_dir = "~/repos"
skills = ["triage", "review"]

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
port = 4195
data_dir = "../kaban-data"
storage = "sqlite"
web_dir = "~/built-web"
tokens_file = "tokens.json"

[client]
url = "http://127.0.0.1:4195"
board = "factory"
actor = "owner"
token_ref = "keychain:databeets.kaban/owner"
""",
        encoding="utf-8",
    )
    settings = load_settings({"HOME": str(home)})
    assert settings.port == 4195
    assert settings.data_dir == Path(os.path.normpath(cfg_dir / "../kaban-data"))
    assert settings.storage == "sqlite"
    assert settings.web_dir == home / "built-web"
    assert settings.tokens_file == str(cfg_dir / "tokens.json")
    assert tokens_file_setting({"HOME": str(home)}) == str(cfg_dir / "tokens.json")


def test_env_overrides_config_toml(tmp_path: Path) -> None:
    cfg = tmp_path / "config.toml"
    cfg.write_text(
        """
[server]
port = 4195
data_dir = "cfg-data"
web_dir = "cfg-web"
tokens_file = "cfg-tokens.json"
""",
        encoding="utf-8",
    )
    env = {
        "KABAN_CONFIG": str(cfg),
        "KABAN_PORT": "4299",
        "KABAN_DATA_DIR": "/env/data",
        "KABAN_WEB_DIR": "/env/web",
        "KABAN_TOKENS_FILE": "rel-tokens.json",
    }
    settings = load_settings(env)
    assert settings.port == 4299
    assert settings.data_dir == Path("/env/data")
    assert settings.web_dir == Path("/env/web")
    assert settings.tokens_file == "rel-tokens.json"
    assert tokens_file_setting(env) == "rel-tokens.json"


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
    with pytest.raises(ConfigError) as caught:
        load_settings({"KABAN_CONFIG": str(cfg)})
    assert "token_ref" in str(caught.value)


@pytest.mark.parametrize(
    "toml_text",
    [
        "[server]\nunknown_key = 1\n",
        "[client]\nunknown_key = 1\n",
        "[server]\nport = true\n",
        "[server]\nport = 70000\n",
        '[server]\nstorage = "postgres"\n',
        '[server]\ndata_dir = ""\n',
        "server = 123\n",
        "client = 123\n",
    ],
)
def test_invalid_server_or_client_section_rejected(
    tmp_path: Path, toml_text: str
) -> None:
    cfg = tmp_path / "config.toml"
    cfg.write_text(toml_text, encoding="utf-8")
    with pytest.raises(ConfigError):
        load_settings({"KABAN_CONFIG": str(cfg)})


def test_top_level_loopback_url_sets_server_port(tmp_path: Path) -> None:
    cfg = tmp_path / "config.toml"
    cfg.write_text('url = "http://127.0.0.1:4199"\n', encoding="utf-8")
    assert load_settings({"KABAN_CONFIG": str(cfg)}).port == 4199

    cfg.write_text('url = "http://localhost:4201"\n', encoding="utf-8")
    assert load_settings({"KABAN_CONFIG": str(cfg)}).port == 4201

    # Explicit [server].port overrides top-level url.
    cfg.write_text(
        'url = "http://127.0.0.1:4199"\n[server]\nport = 4210\n', encoding="utf-8"
    )
    assert load_settings({"KABAN_CONFIG": str(cfg)}).port == 4210

    # Remote url does not hijack local server bind port.
    cfg.write_text('url = "https://kaban.example.com:8443"\n', encoding="utf-8")
    assert load_settings({"KABAN_CONFIG": str(cfg)}).port == 4180


def test_workflows_dir_resolution_precedence(tmp_path: Path) -> None:
    home = tmp_path / "home"
    cfg_dir = home / ".config" / "databeets"
    cfg_dir.mkdir(parents=True)
    cfg = cfg_dir / "config.toml"
    cfg.write_text("[server]\nport = 4180\n", encoding="utf-8")

    # Without a workflows/ sibling directory, workflows_dir stays None.
    assert load_settings({"HOME": str(home)}).workflows_dir is None

    # Creating <config_dir>/workflows/ activates auto-detection when config.toml loads.
    auto_dir = cfg_dir / "workflows"
    auto_dir.mkdir()
    assert load_settings({"HOME": str(home)}).workflows_dir == auto_dir

    # A regular file named workflows/ does NOT auto-activate.
    auto_dir.rmdir()
    auto_dir.write_text("not a dir", encoding="utf-8")
    assert load_settings({"HOME": str(home)}).workflows_dir is None
    auto_dir.unlink()
    auto_dir.mkdir()

    # KABAN_NO_CONFIG=1 keeps workflows_dir None even if workflows/ exists.
    assert (
        load_settings({"HOME": str(home), "KABAN_NO_CONFIG": "1"}).workflows_dir is None
    )

    # Without config.toml, <dir>/workflows/ alone does NOT auto-activate.
    cfg.unlink()
    assert load_settings({"HOME": str(home)}).workflows_dir is None
    cfg.write_text('[server]\nworkflows_dir = "~/custom-wf"\n', encoding="utf-8")

    # [server].workflows_dir overrides <config_dir>/workflows/ and expands ~.
    assert load_settings({"HOME": str(home)}).workflows_dir == home / "custom-wf"

    # Relative [server].workflows_dir resolves relative to config.toml parent.
    cfg.write_text('[server]\nworkflows_dir = "rel-wf"\n', encoding="utf-8")
    assert load_settings({"HOME": str(home)}).workflows_dir == cfg_dir / "rel-wf"

    # KABAN_WORKFLOWS_DIR overrides [server].workflows_dir and auto-detection.
    assert load_settings(
        {"HOME": str(home), "KABAN_WORKFLOWS_DIR": "/env/wf"}
    ).workflows_dir == Path("/env/wf")

    # Empty KABAN_WORKFLOWS_DIR raises ConfigError.
    with pytest.raises(ConfigError, match="KABAN_WORKFLOWS_DIR"):
        load_settings({"KABAN_WORKFLOWS_DIR": ""})

    # Empty server.workflows_dir in config.toml raises ConfigError.
    cfg.write_text('[server]\nworkflows_dir = ""\n', encoding="utf-8")
    with pytest.raises(ConfigError):
        load_settings({"KABAN_CONFIG": str(cfg)})
