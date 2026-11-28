import pytest

from kaban_cli.errors import UsageError
from kaban_cli.settings import actor_name, board_key, server_address


def test_default_address() -> None:
    assert server_address(None, {}) == "http://127.0.0.1:4100"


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
        ("http://127.0.0.1:4100", "http://127.0.0.1:4100"),
        ("http://127.0.0.1:4100/", "http://127.0.0.1:4100"),
        ("http://localhost", "http://localhost"),
        ("https://kaban.example:8443/", "https://kaban.example:8443"),
        ("http://[::1]:4100", "http://[::1]:4100"),
    ],
)
def test_accepted_addresses(given: str, expected: str) -> None:
    assert server_address(given, {}) == expected


@pytest.mark.parametrize(
    "given",
    [
        "ftp://127.0.0.1:4100",
        "127.0.0.1:4100",
        "localhost:4100",
        "http://127.0.0.1:4100/api/v1",
        "http://127.0.0.1:4100/x",
        "http://127.0.0.1:4100?a=b",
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
    assert actor_name("agent:a", {"KABAN_ACTOR": "owner"}) == "agent:a"
    assert actor_name(None, {"KABAN_ACTOR": "owner"}) == "owner"


@pytest.mark.parametrize(
    ("flag", "env"),
    [(None, {}), (None, {"KABAN_ACTOR": ""}), ("", {"KABAN_ACTOR": "owner"})],
)
def test_no_actor_or_an_empty_one_is_refused(
    flag: str | None, env: dict[str, str]
) -> None:
    with pytest.raises(UsageError):
        actor_name(flag, env)
