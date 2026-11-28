from pathlib import Path

import pytest

from kaban.config import ConfigError, load_settings


def test_defaults() -> None:
    settings = load_settings({})
    assert settings.data_dir == Path("./data")
    assert settings.storage == "markdown"
    assert settings.port == 4100


def test_set_values() -> None:
    env = {"KABAN_DATA_DIR": "/x/y", "KABAN_STORAGE": "markdown", "KABAN_PORT": "4999"}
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
        load_settings({"KABAN_STORAGE": "sqlite"})


def test_web_dir_unset_is_none() -> None:
    assert load_settings({}).web_dir is None


def test_web_dir_empty_is_an_error() -> None:
    with pytest.raises(ConfigError):
        load_settings({"KABAN_WEB_DIR": ""})


def test_web_dir_absolute_and_relative() -> None:
    assert load_settings({"KABAN_WEB_DIR": "/x/web"}).web_dir == Path("/x/web")
    assert load_settings({"KABAN_WEB_DIR": "web/dist"}).web_dir == Path("web/dist")
