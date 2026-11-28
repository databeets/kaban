"""Settings read from the environment."""

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from kaban.store import BACKENDS

DEFAULT_DATA_DIR = "./data"
DEFAULT_STORAGE = "markdown"
DEFAULT_PORT = 4100
TOKENS_FILE_SETTING = "KABAN_TOKENS_FILE"


class ConfigError(Exception):
    """A setting has a value the server cannot use."""


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    storage: str
    port: int
    web_dir: Path | None = None
    # Set: identity is on, with this tokens file, as the setting gave it (a relative
    # path is from the working directory). Unset: identity is off.
    tokens_file: str | None = None


def load_settings(env: Mapping[str, str]) -> Settings:
    """Read `KABAN_DATA_DIR`, `KABAN_STORAGE`, `KABAN_PORT`, `KABAN_WEB_DIR` and
    `KABAN_TOKENS_FILE`."""
    data_dir = env.get("KABAN_DATA_DIR", DEFAULT_DATA_DIR)
    if not data_dir:
        raise ConfigError("KABAN_DATA_DIR is set but empty")

    storage = env.get("KABAN_STORAGE", DEFAULT_STORAGE)
    if storage not in BACKENDS:
        raise ConfigError(f"KABAN_STORAGE must be one of {', '.join(BACKENDS)}")

    port_text = env.get("KABAN_PORT")
    port = DEFAULT_PORT if port_text is None else _parse_port(port_text)

    web_dir_text = env.get("KABAN_WEB_DIR")
    if web_dir_text is not None and not web_dir_text:
        raise ConfigError("KABAN_WEB_DIR is set but empty")
    web_dir = None if web_dir_text is None else Path(web_dir_text)

    return Settings(
        data_dir=Path(data_dir),
        storage=storage,
        port=port,
        web_dir=web_dir,
        tokens_file=tokens_file_setting(env),
    )


def tokens_file_setting(env: Mapping[str, str]) -> str | None:
    """`KABAN_TOKENS_FILE` exactly as given; a relative path is taken from the
    working directory when the file is opened. Messages name it as given.

    None when it is not set. Set but empty is a configuration error.
    """
    text = env.get(TOKENS_FILE_SETTING)
    if text is None:
        return None
    if not text:
        raise ConfigError(f"{TOKENS_FILE_SETTING} is set but empty")
    return text


def _parse_port(text: str) -> int:
    if text.isascii() and text.isdigit() and 1 <= int(text) <= 65535:
        return int(text)
    raise ConfigError("KABAN_PORT must be an integer from 1 to 65535")
