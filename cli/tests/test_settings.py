import pytest

from kaban_cli.errors import UsageError
from kaban_cli.settings import actor_name, board_key, server_address


def test_default_address() -> None:
    assert server_address(None, {}) == "http://127.0.0.1:4180"


def test_order_flag_then_url_then_port_then_default() -> None:
    env = {"KABAN_URL": "http://10.0.0.1:1", "KABAN_PORT": "2"}
    assert server_address("http://10.0.0.9:9", env) == "http://10.0.0.9:9"
    assert server_address(None, env) == "http://10.0.0.1:1"
    assert server_address(None, {"KABAN_PORT": "4190"}) == "http://127.0.0.1:4190"


def test_an_empty_variable_counts_as_unset() -> None:
    env = {"KABAN_URL": "", "KABAN_PORT": "4191"}
    assert server_address(None, env) == "http://127.0.0.1:4191"


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        ("http://127.0.0.1:4180", "http://127.0.0.1:4180"),
        ("http://127.0.0.1:4180/", "http://127.0.0.1:4180"),
        ("http://localhost", "http://localhost"),
        ("https://kaban.example:8443/", "https://kaban.example:8443"),
        ("http://[::1]:4180", "http://[::1]:4180"),
    ],
)
def test_accepted_addresses(given: str, expected: str) -> None:
    assert server_address(given, {}) == expected


@pytest.mark.parametrize(
    "given",
    [
        "ftp://127.0.0.1:4180",
        "127.0.0.1:4180",
        "localhost:4180",
        "http://127.0.0.1:4180/api/v1",
        "http://127.0.0.1:4180/x",
        "http://127.0.0.1:4180?a=b",
        "http://127.0.0.1:abc",
        "http://127.0.0.1:0",
        "http://user@127.0.0.1",
        "http://",
        "",
    ],
)
def test_refused_addresses(given: str) -> None:
    with pytest.raises(UsageError):
        server_address(given, {})
    with pytest.raises(UsageError):
        server_address(None, {"KABAN_URL": given or "x"})


@pytest.mark.parametrize("port", ["abc", "0", "65536", "-1", "4 100", "1.5"])
def test_refused_port_setting(port: str) -> None:
    with pytest.raises(UsageError):
        server_address(None, {"KABAN_PORT": port})


def test_board_from_flag_then_environment() -> None:
    assert board_key("beta", {"KABAN_BOARD": "alpha"}) == "beta"
    assert board_key(None, {"KABAN_BOARD": "alpha"}) == "alpha"
    with pytest.raises(UsageError):
        board_key(None, {})


def test_actor_from_flag_then_environment() -> None:
    assert actor_name("agent:a", {"KABAN_ACTOR": "dispatcher"}) == "agent:a"
    assert actor_name(None, {"KABAN_ACTOR": "dispatcher"}) == "dispatcher"
    assert actor_name(None, {}) == "owner"
    assert actor_name(None, {"KABAN_ACTOR": ""}) == "owner"


@pytest.mark.parametrize(
    ("flag", "env"),
    [("", {"KABAN_ACTOR": "owner"}), ("   ", {}), (None, {"KABAN_ACTOR": "   "})],
)
def test_explicit_empty_or_blank_actor_is_refused(
    flag: str | None, env: dict[str, str]
) -> None:
    with pytest.raises(UsageError):
        actor_name(flag, env)
