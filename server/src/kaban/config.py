"""Settings read from the environment and optional Databeets `config.toml`."""

import os
import stat
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from kaban.secret_ref import expand_user_path
from kaban.store import BACKENDS

DEFAULT_DATA_DIR = "./data"
DEFAULT_STORAGE = "sqlite"
DEFAULT_PORT = 4180
TOKENS_FILE_SETTING = "KABAN_TOKENS_FILE"
WORKFLOWS_DIR_SETTING = "KABAN_WORKFLOWS_DIR"
DEFAULT_WORKFLOWS_SUBDIR = "workflows"
NO_CONFIG_SETTING = "KABAN_NO_CONFIG"
CONFIG_SETTING = "KABAN_CONFIG"
DATABEETS_CONFIG_SETTING = "DATABEETS_CONFIG"
CONFIG_SUBPATH = Path("databeets") / "config.toml"
MAX_CONFIG_BYTES = 1_048_576
TRUTHY_FLAGS = frozenset({"1", "true", "yes"})
SERVER_KEYS = frozenset(
    {"port", "data_dir", "storage", "web_dir", "tokens_file", "workflows_dir"}
)
CLIENT_KEYS = frozenset({"url", "port", "board", "actor", "token_ref"})


class ConfigError(Exception):
    """A setting has a value the server cannot use."""


@dataclass(frozen=True)
class ServerConfigValues:
    port: int | None = None
    data_dir: Path | None = None
    storage: str | None = None
    web_dir: Path | None = None
    tokens_file: Path | None = None
    workflows_dir: Path | None = None


@dataclass(frozen=True)
class ClientConfigValues:
    url: str | None = None
    port: int | None = None
    board: str | None = None
    actor: str | None = None
    token_ref: str | None = None


@dataclass(frozen=True)
class ConfigFile:
    path: Path | None = None
    url: str | None = None
    server: ServerConfigValues = field(default_factory=ServerConfigValues)
    client: ClientConfigValues = field(default_factory=ClientConfigValues)


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    storage: str
    port: int
    web_dir: Path | None = None
    # Set: identity is on, with this tokens file, as the setting gave it (relative
    # to the working directory, or resolved from config.toml's parent). Unset: off.
    tokens_file: str | None = None
    workflows_dir: Path | None = None


def is_no_config(env: Mapping[str, str]) -> bool:
    """True when `KABAN_NO_CONFIG` disables loading any config file."""
    return env.get(NO_CONFIG_SETTING, "").strip().lower() in TRUTHY_FLAGS


def resolve_config_path(env: Mapping[str, str]) -> tuple[Path | None, bool]:
    """Return `(path, explicit)` from `KABAN_NO_CONFIG`, `KABAN_CONFIG`,
    `DATABEETS_CONFIG`, `XDG_CONFIG_HOME`, or `HOME` (never `Path.home()`).
    """
    if is_no_config(env):
        return None, False
    explicit_kaban = env.get(CONFIG_SETTING)
    if explicit_kaban:
        return expand_user_path(explicit_kaban, env), True
    explicit_databeets = env.get(DATABEETS_CONFIG_SETTING)
    if explicit_databeets:
        return expand_user_path(explicit_databeets, env), True
    xdg = env.get("XDG_CONFIG_HOME")
    if xdg:
        return Path(xdg) / CONFIG_SUBPATH, False
    home = env.get("HOME")
    if home:
        return Path(home) / ".config" / CONFIG_SUBPATH, False
    return None, False


def _read_toml_document(path: Path) -> dict[str, Any]:
    try:
        descriptor = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
    except FileNotFoundError:
        raise ConfigError(f"config file {path} does not exist") from None
    except IsADirectoryError:
        raise ConfigError(f"config file {path} is not a regular file") from None
    except UnicodeEncodeError:
        raise ConfigError("config file path is not valid UTF-8 text") from None
    except OSError as error:
        raise ConfigError(
            f"config file {path} cannot be opened ({error.strerror})"
        ) from None
    try:
        status = os.fstat(descriptor)
        if not stat.S_ISREG(status.st_mode):
            raise ConfigError(f"config file {path} is not a regular file")
        if status.st_size > MAX_CONFIG_BYTES:
            raise ConfigError(
                f"config file {path} is larger than {MAX_CONFIG_BYTES} bytes"
            )
        chunks: list[bytes] = []
        total = 0
        while chunk := os.read(descriptor, 65536):
            total += len(chunk)
            if total > MAX_CONFIG_BYTES:
                raise ConfigError(
                    f"config file {path} is larger than {MAX_CONFIG_BYTES} bytes"
                )
            chunks.append(chunk)
        raw = b"".join(chunks)
    except OSError as error:
        raise ConfigError(
            f"config file {path} cannot be read ({error.strerror})"
        ) from None
    finally:
        os.close(descriptor)
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise ConfigError(f"config file {path} is not valid UTF-8") from None
    try:
        parsed = tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        raise ConfigError(f"config file {path} is not valid TOML: {error}") from None
    return parsed


def _require_non_empty_str(path: Path, place: str, value: object) -> str:
    if not isinstance(value, str) or not value:
        raise ConfigError(f"config file {path}: {place} must be a non-empty string")
    return value


def _require_port(path: Path, place: str, value: object) -> int:
    if type(value) is not int or not (1 <= value <= 65535):
        raise ConfigError(
            f"config file {path}: {place} must be an integer from 1 to 65535"
        )
    return value


def _resolve_config_relative(
    path: Path, raw_value: str, env: Mapping[str, str]
) -> Path:
    expanded = expand_user_path(raw_value, env)
    if expanded.is_absolute():
        return expanded
    return Path(os.path.normpath(path.parent / expanded))


def _reject_plaintext_token(path: Path, table: Mapping[str, Any], place: str) -> None:
    if "token" in table:
        raise ConfigError(
            f"config file {path}: plaintext 'token' in {place} is not allowed; "
            "use 'token_ref' instead"
        )


def _optional_server_path(
    path: Path, raw_section: Mapping[str, Any], key: str, env: Mapping[str, str]
) -> Path | None:
    if key not in raw_section:
        return None
    return _resolve_config_relative(
        path,
        _require_non_empty_str(path, f"server.{key}", raw_section[key]),
        env,
    )


def _parse_server_section(
    path: Path, raw_section: object, env: Mapping[str, str]
) -> ServerConfigValues:
    if not isinstance(raw_section, dict):
        raise ConfigError(f"config file {path}: [server] must be a table")
    _reject_plaintext_token(path, raw_section, "[server]")
    unknown = set(raw_section) - SERVER_KEYS
    if unknown:
        raise ConfigError(
            f"config file {path}: unknown key(s) in [server]: "
            f"{', '.join(sorted(unknown))}"
        )
    port = (
        _require_port(path, "server.port", raw_section["port"])
        if "port" in raw_section
        else None
    )
    storage: str | None = None
    if "storage" in raw_section:
        storage = _require_non_empty_str(path, "server.storage", raw_section["storage"])
        if storage not in BACKENDS:
            raise ConfigError(
                f"config file {path}: server.storage must be one of "
                f"{', '.join(BACKENDS)}"
            )
    return ServerConfigValues(
        port=port,
        data_dir=_optional_server_path(path, raw_section, "data_dir", env),
        storage=storage,
        web_dir=_optional_server_path(path, raw_section, "web_dir", env),
        tokens_file=_optional_server_path(path, raw_section, "tokens_file", env),
        workflows_dir=_optional_server_path(path, raw_section, "workflows_dir", env),
    )


def _parse_client_section(path: Path, raw_section: object) -> ClientConfigValues:
    if not isinstance(raw_section, dict):
        raise ConfigError(f"config file {path}: [client] must be a table")
    _reject_plaintext_token(path, raw_section, "[client]")
    unknown = set(raw_section) - CLIENT_KEYS
    if unknown:
        raise ConfigError(
            f"config file {path}: unknown key(s) in [client]: "
            f"{', '.join(sorted(unknown))}"
        )
    url = (
        _require_non_empty_str(path, "client.url", raw_section["url"])
        if "url" in raw_section
        else None
    )
    port = (
        _require_port(path, "client.port", raw_section["port"])
        if "port" in raw_section
        else None
    )
    board = (
        _require_non_empty_str(path, "client.board", raw_section["board"])
        if "board" in raw_section
        else None
    )
    actor = (
        _require_non_empty_str(path, "client.actor", raw_section["actor"])
        if "actor" in raw_section
        else None
    )
    token_ref = (
        _require_non_empty_str(path, "client.token_ref", raw_section["token_ref"])
        if "token_ref" in raw_section
        else None
    )
    return ClientConfigValues(
        url=url,
        port=port,
        board=board,
        actor=actor,
        token_ref=token_ref,
    )


def load_config_file(env: Mapping[str, str]) -> ConfigFile:
    """Load and validate optional Databeets `config.toml` from `env`."""
    path, explicit = resolve_config_path(env)
    if path is None:
        return ConfigFile()
    if not explicit:
        try:
            exists = os.path.lexists(path)
        except (OSError, ValueError) as error:
            raise ConfigError(
                f"config file {path} cannot be accessed: {error}"
            ) from None
        if not exists:
            return ConfigFile()
    data = _read_toml_document(path)
    _reject_plaintext_token(path, data, "top level")
    top_url = (
        _require_non_empty_str(path, "url", data["url"]) if "url" in data else None
    )
    server = (
        _parse_server_section(path, data["server"], env)
        if "server" in data
        else ServerConfigValues()
    )
    client = (
        _parse_client_section(path, data["client"])
        if "client" in data
        else ClientConfigValues()
    )
    return ConfigFile(path=path, url=top_url, server=server, client=client)


def load_settings(env: Mapping[str, str]) -> Settings:
    """Read `KABAN_*` environment variables, falling back to `[server]` in
    Databeets `config.toml` and defaults."""
    config = load_config_file(env)

    if "KABAN_DATA_DIR" in env:
        data_dir_text = env["KABAN_DATA_DIR"]
        if not data_dir_text:
            raise ConfigError("KABAN_DATA_DIR is set but empty")
        data_dir = Path(data_dir_text)
    elif config.server.data_dir is not None:
        data_dir = config.server.data_dir
    else:
        data_dir = Path(DEFAULT_DATA_DIR)

    if "KABAN_STORAGE" in env:
        storage = env["KABAN_STORAGE"]
        if storage not in BACKENDS:
            raise ConfigError(f"KABAN_STORAGE must be one of {', '.join(BACKENDS)}")
    elif config.server.storage is not None:
        storage = config.server.storage
    else:
        storage = DEFAULT_STORAGE

    if "KABAN_PORT" in env:
        port = _parse_port(env["KABAN_PORT"])
    elif config.server.port is not None:
        port = config.server.port
    elif (
        config.url is not None and (url_port := _port_from_url(config.url)) is not None
    ):
        port = url_port
    else:
        port = DEFAULT_PORT

    if "KABAN_WEB_DIR" in env:
        web_dir_text = env["KABAN_WEB_DIR"]
        if not web_dir_text:
            raise ConfigError("KABAN_WEB_DIR is set but empty")
        web_dir: Path | None = Path(web_dir_text)
    else:
        web_dir = config.server.web_dir

    return Settings(
        data_dir=data_dir,
        storage=storage,
        port=port,
        web_dir=web_dir,
        tokens_file=_tokens_file_from(env, config),
        workflows_dir=_workflows_dir_from(env, config),
    )


def _workflows_dir_from(env: Mapping[str, str], config: ConfigFile) -> Path | None:
    if WORKFLOWS_DIR_SETTING in env:
        text = env[WORKFLOWS_DIR_SETTING]
        if not text:
            raise ConfigError(f"{WORKFLOWS_DIR_SETTING} is set but empty")
        return Path(text)
    if config.server.workflows_dir is not None:
        return config.server.workflows_dir
    if config.path is not None:
        auto_dir = config.path.parent / DEFAULT_WORKFLOWS_SUBDIR
        if auto_dir.is_dir():
            return auto_dir
    return None


def _tokens_file_from(env: Mapping[str, str], config: ConfigFile) -> str | None:
    text = env.get(TOKENS_FILE_SETTING)
    if text is not None:
        if not text:
            raise ConfigError(f"{TOKENS_FILE_SETTING} is set but empty")
        return text
    if config.server.tokens_file is not None:
        return str(config.server.tokens_file)
    return None


def tokens_file_setting(env: Mapping[str, str]) -> str | None:
    """`KABAN_TOKENS_FILE` as given, else `[server].tokens_file` from `config.toml`.

    A relative `KABAN_TOKENS_FILE` is taken from the working directory when the
    file is opened; messages name it as given. None when neither is set.
    """
    if TOKENS_FILE_SETTING in env:
        text = env[TOKENS_FILE_SETTING]
        if not text:
            raise ConfigError(f"{TOKENS_FILE_SETTING} is set but empty")
        return text
    config = load_config_file(env)
    return None if config.server.tokens_file is None else str(config.server.tokens_file)


def _parse_port(text: str) -> int:
    if text.isascii() and text.isdigit() and 1 <= int(text) <= 65535:
        return int(text)
    raise ConfigError("KABAN_PORT must be an integer from 1 to 65535")


def _port_from_url(url: str) -> int | None:
    """Return the explicit port from a loopback `url`, or None otherwise."""
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        return None
    if parts.hostname not in {"127.0.0.1", "localhost"}:
        return None
    if port is None or not (1 <= port <= 65535):
        return None
    return port
