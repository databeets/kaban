"""Where the server is, which board to work on and who is acting.

Each answer comes from a flag, else from the environment, else (for the
address only) from a default. There is no config file: environment variables
are what every agent harness can set.
"""

from collections.abc import Mapping
from urllib.parse import urlsplit

from kaban_cli.errors import UsageError

DEFAULT_ADDRESS = "http://127.0.0.1:4100"


def _setting(env: Mapping[str, str], name: str) -> str | None:
    """An environment variable, where unset and empty both mean "not given"."""
    return env.get(name) or None


def _checked_address(address: str) -> str:
    """The address without a trailing slash, or a `UsageError`.

    Only `http://` or `https://`, a host, an optional port and an optional
    `/` are accepted. The client adds `/api/v1/...` itself, so an address that
    already ends in it is refused instead of being sent to a wrong path.
    """
    bad = UsageError(
        f"{address!r} is not a server address; use http://host[:port], without a path"
    )
    try:
        parts = urlsplit(address)
        port = parts.port
    except ValueError:  # a port that is not a number, or a broken [IPv6] host
        raise bad from None
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise bad
    if parts.path not in ("", "/") or parts.query or parts.fragment:
        raise bad
    if "@" in parts.netloc:
        raise bad
    if port == 0:
        raise bad
    return f"{parts.scheme}://{parts.netloc}"


def server_address(flag: str | None, env: Mapping[str, str]) -> str:
    """`--url`, else `KABAN_URL`, else `KABAN_PORT` on this machine, else 4100."""
    if flag is not None:
        return _checked_address(flag)
    url = _setting(env, "KABAN_URL")
    if url is not None:
        return _checked_address(url)
    port = _setting(env, "KABAN_PORT")
    if port is not None:
        if not (port.isascii() and port.isdigit() and 1 <= int(port) <= 65535):
            raise UsageError(f"KABAN_PORT must be a port number, not {port!r}")
        return f"http://127.0.0.1:{int(port)}"
    return DEFAULT_ADDRESS


def optional_board(flag: str | None, env: Mapping[str, str]) -> str | None:
    """`--board`, else `KABAN_BOARD`, else none."""
    return flag or _setting(env, "KABAN_BOARD")


def board_key(flag: str | None, env: Mapping[str, str]) -> str:
    """Like `optional_board`, for the commands that cannot run without one."""
    board = optional_board(flag, env)
    if board is None:
        raise UsageError("no board: give --board or set KABAN_BOARD")
    return board


def actor_name(flag: str | None, env: Mapping[str, str]) -> str:
    """`--actor`, else `KABAN_ACTOR`. Every write needs one and there is no
    default, so no change is ever recorded under a name nobody chose."""
    actor = flag if flag is not None else env.get("KABAN_ACTOR")
    if not actor:
        raise UsageError("no actor: give --actor or set KABAN_ACTOR")
    return actor
