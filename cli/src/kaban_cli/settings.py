"""Where the server is, which board to work on, who is acting, and the token.

Each setting follows strict precedence: CLI flag, then `KABAN_*` environment
variable, then `[client]` in Databeets `config.toml` (falling back to top-level
`url` for the server address), then the default address. Access tokens come from
`KABAN_TOKEN`, `KABAN_TOKEN_FILE`, `KABAN_TOKEN_REF`, or `[client].token_ref`
in `config.toml`, never from a CLI option, so a token never appears in the
process list.
"""

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from kaban_cli.config_file import ConfigFile, load_config_file
from kaban_cli.errors import UsageError
from kaban_cli.secret_ref import SecretRefError, resolve_secret_ref

DEFAULT_ADDRESS = "http://127.0.0.1:4180"
DEFAULT_ACTOR = "owner"
TOKEN_SETTING = "KABAN_TOKEN"
TOKEN_FILE_SETTING = "KABAN_TOKEN_FILE"
TOKEN_REF_SETTING = "KABAN_TOKEN_REF"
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
    """`--url`, else `KABAN_URL`, else `KABAN_PORT` on this machine, else
    `[client].url` / `[client].port` / top-level `url` in `config.toml`, else
    4180."""
    config = load_config_file(env)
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
    if config.client.url is not None:
        return _checked_address(config.client.url)
    if config.client.port is not None:
        return f"http://127.0.0.1:{config.client.port}"
    if config.url is not None:
        return _checked_address(config.url)
    return DEFAULT_ADDRESS


def optional_board(flag: str | None, env: Mapping[str, str]) -> str | None:
    """`--board`, else `KABAN_BOARD`, else `[client].board`, else none."""
    config = load_config_file(env)
    return flag or _setting(env, "KABAN_BOARD") or config.client.board


def board_key(flag: str | None, env: Mapping[str, str]) -> str:
    """Like `optional_board`, for the commands that cannot run without one."""
    board = optional_board(flag, env)
    if board is None:
        raise UsageError(
            "no board: give --board, set KABAN_BOARD, or configure [client].board"
        )
    return board


def actor_name(flag: str | None, env: Mapping[str, str]) -> str:
    """`--actor`, else `KABAN_ACTOR`, else `[client].actor`, else `"owner"`."""
    config = load_config_file(env)
    if flag is not None:
        if not flag.strip():
            raise UsageError("actor must not be empty")
        return flag
    actor = _setting(env, "KABAN_ACTOR") or config.client.actor
    if actor is not None and not actor.strip():
        raise UsageError("actor must not be empty")
    return actor or DEFAULT_ACTOR


def optional_actor(flag: str | None, env: Mapping[str, str]) -> str | None:
    """`--actor`, else `KABAN_ACTOR`, else `[client].actor`, else none: with a
    token, the server takes the token's actor when none is sent."""
    config = load_config_file(env)
    if flag is not None:
        if not flag.strip():
            raise UsageError("actor must not be empty")
        return flag
    actor = _setting(env, "KABAN_ACTOR") or config.client.actor
    if actor is not None and not actor.strip():
        raise UsageError("actor must not be empty")
    return actor


@dataclass(frozen=True)
class Token:
    """An access token and the name of the setting it came from.

    The value is left out of `repr`, so it cannot leak into a traceback.
    """

    value: str = field(repr=False)
    source: str


def _env_token_inputs(
    env: Mapping[str, str],
) -> tuple[str | None, str | None, str | None]:
    direct = _setting(env, TOKEN_SETTING)
    path = _setting(env, TOKEN_FILE_SETTING)
    ref = _setting(env, TOKEN_REF_SETTING)
    given = [
        name
        for name, value in (
            (TOKEN_SETTING, direct),
            (TOKEN_FILE_SETTING, path),
            (TOKEN_REF_SETTING, ref),
        )
        if value is not None
    ]
    if len(given) == 2:
        raise UsageError(f"set only one of {given[0]} and {given[1]}, not both")
    if len(given) > 2:
        raise UsageError(
            f"set only one of {TOKEN_SETTING}, {TOKEN_FILE_SETTING}, "
            f"and {TOKEN_REF_SETTING}"
        )
    return direct, path, ref


def describe_token_source(
    env: Mapping[str, str], config: ConfigFile | None = None
) -> tuple[str, str | None]:
    """Return `(token_source, token_ref)` without resolving or reading secrets."""
    cfg = load_config_file(env) if config is None else config
    direct, path, env_ref = _env_token_inputs(env)
    if direct is not None:
        return TOKEN_SETTING, None
    if path is not None:
        return TOKEN_FILE_SETTING, None
    if env_ref is not None:
        return TOKEN_REF_SETTING, env_ref
    if cfg.client.token_ref is not None:
        return "config.toml", cfg.client.token_ref
    return "none", None


def token_from(env: Mapping[str, str]) -> Token | None:
    """`KABAN_TOKEN`, else `KABAN_TOKEN_FILE`, else `KABAN_TOKEN_REF`, else
    `[client].token_ref` in `config.toml`, else none.

    Only write commands (and `whoami` / `mcp`) call this. An empty setting counts
    as unset. Setting more than one token env var, an unreadable file/ref, or a
    value without the token form are usage errors whose messages never hold the
    secret value.
    """
    config = load_config_file(env)
    direct, path, env_ref = _env_token_inputs(env)
    if direct is not None:
        return _checked_token(direct, TOKEN_SETTING)
    if path is not None:
        return _checked_token(_read_token_file(path), TOKEN_FILE_SETTING)
    if env_ref is not None:
        try:
            secret = resolve_secret_ref(
                env_ref, env=env, base_dir=None, source=TOKEN_REF_SETTING
            )
        except SecretRefError as error:
            raise UsageError(str(error)) from None
        return _checked_token(secret, TOKEN_REF_SETTING)
    if config.client.token_ref is not None:
        assert config.path is not None
        try:
            secret = resolve_secret_ref(
                config.client.token_ref,
                env=env,
                base_dir=config.path.parent,
                source="config.toml",
            )
        except SecretRefError as error:
            raise UsageError(str(error)) from None
        return _checked_token(secret, "config.toml")
    return None


def validate_token_value(value: str, source: str) -> str:
    """Check that `value` matches the access-token format, without echoing it."""
    if TOKEN_PATTERN.fullmatch(value) is None:
        raise UsageError(f"{source} does not hold an access token ({TOKEN_FORM})")
    return value


def _checked_token(value: str, source: str) -> Token:
    return Token(value=validate_token_value(value, source), source=source)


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
        acting = DEFAULT_ACTOR
    return Session(address, chosen, all_boards, card_id, run_id, acting, token)
