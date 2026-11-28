"""Settings read from the environment."""

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from kaban.store import BACKENDS

DEFAULT_DATA_DIR = "./data"
DEFAULT_STORAGE = "markdown"
DEFAULT_PORT = 4100


class ConfigError(Exception):
    """A setting has a value the server cannot use."""


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    storage: str
    port: int


def load_settings(env: Mapping[str, str]) -> Settings:
    """Read `KABAN_DATA_DIR`, `KABAN_STORAGE` and `KABAN_PORT`."""
    data_dir = env.get("KABAN_DATA_DIR", DEFAULT_DATA_DIR)
    if not data_dir:
        raise ConfigError("KABAN_DATA_DIR is set but empty")

    storage = env.get("KABAN_STORAGE", DEFAULT_STORAGE)
    if storage not in BACKENDS:
        raise ConfigError(f"KABAN_STORAGE must be one of {', '.join(BACKENDS)}")

    port_text = env.get("KABAN_PORT")
    port = DEFAULT_PORT if port_text is None else _parse_port(port_text)

    return Settings(data_dir=Path(data_dir), storage=storage, port=port)


def _parse_port(text: str) -> int:
    if text.isascii() and text.isdigit() and 1 <= int(text) <= 65535:
        return int(text)
    raise ConfigError("KABAN_PORT must be an integer from 1 to 65535")
