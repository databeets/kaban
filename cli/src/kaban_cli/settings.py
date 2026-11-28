"""Where the server is, which board to work on, who is acting, and the token.

Each answer comes from a flag, else from the environment, else (for the
address only) from a default. There is no config file: environment variables
are what every agent harness can set. The access token comes from the
environment only, never from an option, so it never shows in the process list.
"""

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from kaban_cli.errors import UsageError

DEFAULT_ADDRESS = "http://127.0.0.1:4100"
TOKEN_SETTING = "KABAN_TOKEN"
TOKEN_FILE_SETTING = "KABAN_TOKEN_FILE"
TOKEN_PATTERN = re.compile(r"kaban_[0-9a-f]{64}")
TOKEN_FORM = "kaban_ and 64 lowercase hexadecimal characters"
# A token file holds 70 characters and a line break; anything much longer is not
# one, and is not read whole.
MAX_TOKEN_FILE_BYTES = 4096
# `[::1]` is not one: the server listens on 127.0.0.1 only, so the same port on
# `::1` is free for any local program to listen on and catch a token.
LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost"})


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


def optional_actor(flag: str | None, env: Mapping[str, str]) -> str | None:
    """`--actor`, else `KABAN_ACTOR`, else none: with a token, the server takes
    the token's actor when none is sent."""
    actor = flag if flag is not None else env.get("KABAN_ACTOR")
    return actor or None


@dataclass(frozen=True)
class Token:
    """An access token and the name of the setting it came from.

    The value is left out of `repr`, so it cannot leak into a traceback.
    """

    value: str = field(repr=False)
    source: str


def token_from(env: Mapping[str, str]) -> Token | None:
    """`KABAN_TOKEN`, else the file named by `KABAN_TOKEN_FILE`, else none.

    Only write commands call this. An empty setting counts as unset. Both set,
    an unreadable file and a value without the token form are usage errors,
    whose messages name the setting or the file but never hold the value.
    """
    direct = _setting(env, TOKEN_SETTING)
    path = _setting(env, TOKEN_FILE_SETTING)
    if direct is not None and path is not None:
        raise UsageError(
            f"set only one of {TOKEN_SETTING} and {TOKEN_FILE_SETTING}, not both"
        )
    if direct is not None:
        return _checked_token(direct, TOKEN_SETTING)
    if path is not None:
        return _checked_token(_read_token_file(path), TOKEN_FILE_SETTING)
    return None


def _checked_token(value: str, source: str) -> Token:
    if TOKEN_PATTERN.fullmatch(value) is None:
        raise UsageError(f"{source} does not hold an access token ({TOKEN_FORM})")
    return Token(value=value, source=source)


def _read_token_file(path: str) -> str:
    """The file's text, without one line break at its end."""
    try:
        path.encode("utf-8")
    except UnicodeEncodeError:
        raise UsageError(f"{TOKEN_FILE_SETTING} is not valid UTF-8 text") from None
    try:
        with open(path, "rb") as file:
            raw = file.read(MAX_TOKEN_FILE_BYTES + 1)
    except OSError as error:
        raise UsageError(
            f"{TOKEN_FILE_SETTING}: cannot read {path}: {error.strerror}"
        ) from None
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        text = ""  # refused by the form check, without echoing anything
    if text.endswith("\r\n"):
        return text[:-2]
    return text.removesuffix("\n")


def check_token_transport(address: str, token: Token | None) -> None:
    """Refuse to send a token in clear text to another machine.

    Plain `http://` is allowed only to `127.0.0.1` and `localhost`; for
    `localhost` the client connects to 127.0.0.1 alone (see `Client`).
    """
    if token is None:
        return
    parts = urlsplit(address)
    if parts.scheme == "http" and parts.hostname not in LOOPBACK_HOSTS:
        raise UsageError(
            f"will not send the access token from {token.source} over plain http "
            "to a host other than 127.0.0.1 or localhost; use https"
        )


# The MCP program (add-mcp-server)


def optional_card(flag: str | None, env: Mapping[str, str]) -> str | None:
    """`--card`, else `KABAN_CARD`, else none; empty counts as unset."""
    return flag or _setting(env, "KABAN_CARD")


def optional_run(flag: str | None, env: Mapping[str, str]) -> str | None:
    """`--run`, else `KABAN_RUN`, else none; empty counts as unset."""
    return flag or _setting(env, "KABAN_RUN")


@dataclass(frozen=True)
class Session:
    """What a `kaban mcp` process was started with, fixed for its life.

    `board` is `None` exactly when `all_boards`; `actor` is `None` only when a
    token is set, whose actor the server then takes. The token is left out of
    `repr`, so it cannot leak into a message or a traceback.
    """

    address: str
    board: str | None
    all_boards: bool
    card: str | None
    run: str | None
    actor: str | None
    token: Token | None = field(default=None, repr=False)


def mcp_session(
    *,
    url: str | None,
    board: str | None,
    all_boards: bool,
    card: str | None,
    run: str | None,
    actor: str | None,
    env: Mapping[str, str],
) -> Session:
    """The session of `kaban mcp`, or a `UsageError` for every start-up refusal.

    The token settings are read and checked here, at start, because every
    session may write. No message holds the token.
    """
    address = server_address(url, env)
    if all_boards and board:
        raise UsageError("give --board or --all-boards, not both")
    chosen = None if all_boards else optional_board(board, env)
    if not all_boards and chosen is None:
        raise UsageError("no board: give --board, set KABAN_BOARD, or --all-boards")
    card_id = optional_card(card, env)
    run_id = optional_run(run, env)
    if all_boards and (card_id is not None or run_id is not None):
        raise UsageError(
            "a card or run (--card, KABAN_CARD, --run, KABAN_RUN) needs one "
            "board, not --all-boards"
        )
    if run_id is not None and card_id is None:
        raise UsageError(
            "a run (--run or KABAN_RUN) needs a card (--card or KABAN_CARD)"
        )
    token = token_from(env)
    check_token_transport(address, token)
    acting = optional_actor(actor, env)
    if acting is None and token is None:
        raise UsageError(
            f"no actor: give --actor, set KABAN_ACTOR, or set {TOKEN_SETTING} "
            f"or {TOKEN_FILE_SETTING}"
        )
    return Session(address, chosen, all_boards, card_id, run_id, acting, token)
