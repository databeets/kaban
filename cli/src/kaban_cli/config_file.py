"""Optional shared Databeets `config.toml` loading and safe updates."""

import os
import re
import secrets
import stat
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from kaban_cli.errors import UsageError
from kaban_cli.secret_ref import expand_user_path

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

_CLIENT_HEADER_RE = re.compile(r"^\s*\[\s*client\s*\]\s*(?:#.*)?$")
_ANY_HEADER_RE = re.compile(r"^\s*\[.*\]\s*(?:#.*)?$")
_TOKEN_REF_LINE_RE = re.compile(r"""^\s*(?:token_ref|"token_ref"|'token_ref')\s*=""")
_DOTTED_CLIENT_LINE_RE = re.compile(r"""^\s*client\.""")
_DOTTED_TOKEN_REF_RE = re.compile(
    r"""^\s*client\.(?:token_ref|"token_ref"|'token_ref')\s*="""
)
_INLINE_CLIENT_RE = re.compile(r"""^\s*(?:client|"client"|'client')\s*=\s*\{""")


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
    exists: bool = False
    url: str | None = None
    server: ServerConfigValues = field(default_factory=ServerConfigValues)
    client: ClientConfigValues = field(default_factory=ClientConfigValues)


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


def _read_config_text(path: Path) -> str:
    try:
        descriptor = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
    except FileNotFoundError:
        raise UsageError(f"config file {path} does not exist") from None
    except IsADirectoryError:
        raise UsageError(f"config file {path} is not a regular file") from None
    except UnicodeEncodeError:
        raise UsageError("config file path is not valid UTF-8 text") from None
    except OSError as error:
        raise UsageError(
            f"config file {path} cannot be opened ({error.strerror})"
        ) from None
    try:
        status = os.fstat(descriptor)
        if not stat.S_ISREG(status.st_mode):
            raise UsageError(f"config file {path} is not a regular file")
        if status.st_size > MAX_CONFIG_BYTES:
            raise UsageError(
                f"config file {path} is larger than {MAX_CONFIG_BYTES} bytes"
            )
        chunks: list[bytes] = []
        total = 0
        while chunk := os.read(descriptor, 65536):
            total += len(chunk)
            if total > MAX_CONFIG_BYTES:
                raise UsageError(
                    f"config file {path} is larger than {MAX_CONFIG_BYTES} bytes"
                )
            chunks.append(chunk)
        raw = b"".join(chunks)
    except OSError as error:
        raise UsageError(
            f"config file {path} cannot be read ({error.strerror})"
        ) from None
    finally:
        os.close(descriptor)
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        raise UsageError(f"config file {path} is not valid UTF-8") from None


def _parse_toml(path: Path, text: str) -> dict[str, Any]:
    try:
        return tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        raise UsageError(f"config file {path} is not valid TOML: {error}") from None


def _require_non_empty_str(path: Path, place: str, value: object) -> str:
    if not isinstance(value, str) or not value:
        raise UsageError(f"config file {path}: {place} must be a non-empty string")
    return value


def _require_port(path: Path, place: str, value: object) -> int:
    if type(value) is not int or not (1 <= value <= 65535):
        raise UsageError(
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
        raise UsageError(
            f"config file {path}: plaintext 'token' in {place} is not allowed; "
            "use 'token_ref' instead"
        )


def _validate_and_extract(
    path: Path, data: Mapping[str, Any], env: Mapping[str, str]
) -> ConfigFile:
    _reject_plaintext_token(path, data, "top level")
    top_url = (
        _require_non_empty_str(path, "url", data["url"]) if "url" in data else None
    )

    server = ServerConfigValues()
    if "server" in data:
        raw_server = data["server"]
        if not isinstance(raw_server, dict):
            raise UsageError(f"config file {path}: [server] must be a table")
        _reject_plaintext_token(path, raw_server, "[server]")
        unknown_server = set(raw_server) - SERVER_KEYS
        if unknown_server:
            raise UsageError(
                f"config file {path}: unknown key(s) in [server]: "
                f"{', '.join(sorted(unknown_server))}"
            )
        server = ServerConfigValues(
            port=(
                _require_port(path, "server.port", raw_server["port"])
                if "port" in raw_server
                else None
            ),
            data_dir=(
                _resolve_config_relative(
                    path,
                    _require_non_empty_str(
                        path, "server.data_dir", raw_server["data_dir"]
                    ),
                    env,
                )
                if "data_dir" in raw_server
                else None
            ),
            storage=(
                _require_non_empty_str(path, "server.storage", raw_server["storage"])
                if "storage" in raw_server
                else None
            ),
            web_dir=(
                _resolve_config_relative(
                    path,
                    _require_non_empty_str(
                        path, "server.web_dir", raw_server["web_dir"]
                    ),
                    env,
                )
                if "web_dir" in raw_server
                else None
            ),
            tokens_file=(
                _resolve_config_relative(
                    path,
                    _require_non_empty_str(
                        path, "server.tokens_file", raw_server["tokens_file"]
                    ),
                    env,
                )
                if "tokens_file" in raw_server
                else None
            ),
            workflows_dir=(
                _resolve_config_relative(
                    path,
                    _require_non_empty_str(
                        path, "server.workflows_dir", raw_server["workflows_dir"]
                    ),
                    env,
                )
                if "workflows_dir" in raw_server
                else None
            ),
        )

    client = ClientConfigValues()
    if "client" in data:
        raw_client = data["client"]
        if not isinstance(raw_client, dict):
            raise UsageError(f"config file {path}: [client] must be a table")
        _reject_plaintext_token(path, raw_client, "[client]")
        unknown_client = set(raw_client) - CLIENT_KEYS
        if unknown_client:
            raise UsageError(
                f"config file {path}: unknown key(s) in [client]: "
                f"{', '.join(sorted(unknown_client))}"
            )
        client = ClientConfigValues(
            url=(
                _require_non_empty_str(path, "client.url", raw_client["url"])
                if "url" in raw_client
                else None
            ),
            port=(
                _require_port(path, "client.port", raw_client["port"])
                if "port" in raw_client
                else None
            ),
            board=(
                _require_non_empty_str(path, "client.board", raw_client["board"])
                if "board" in raw_client
                else None
            ),
            actor=(
                _require_non_empty_str(path, "client.actor", raw_client["actor"])
                if "actor" in raw_client
                else None
            ),
            token_ref=(
                _require_non_empty_str(
                    path, "client.token_ref", raw_client["token_ref"]
                )
                if "token_ref" in raw_client
                else None
            ),
        )

    return ConfigFile(path=path, exists=True, url=top_url, server=server, client=client)


def load_config_file(env: Mapping[str, str]) -> ConfigFile:
    """Load and validate optional Databeets `config.toml` from `env`."""
    path, explicit = resolve_config_path(env)
    if path is None:
        return ConfigFile()
    if not explicit:
        try:
            exists = os.path.lexists(path)
        except (OSError, ValueError) as error:
            raise UsageError(
                f"config file {path} cannot be accessed: {error}"
            ) from None
        if not exists:
            return ConfigFile(path=path, exists=False)
    text = _read_config_text(path)
    data = _parse_toml(path, text)
    return _validate_and_extract(path, data, env)


def _toml_basic_string(value: str) -> str:
    out = ['"']
    for char in value:
        if char == "\\":
            out.append("\\\\")
        elif char == '"':
            out.append('\\"')
        elif char == "\b":
            out.append("\\b")
        elif char == "\t":
            out.append("\\t")
        elif char == "\n":
            out.append("\\n")
        elif char == "\f":
            out.append("\\f")
        elif char == "\r":
            out.append("\\r")
        elif ord(char) < 0x20 or ord(char) == 0x7F:
            out.append(f"\\u{ord(char):04x}")
        else:
            out.append(char)
    out.append('"')
    return "".join(out)


def _toml_scalar(value: Any) -> str:
    if isinstance(value, str):
        return _toml_basic_string(value)
    if type(value) is int:
        return str(value)
    raise UsageError(f"unsupported TOML value in [client]: {type(value).__name__}")


def _scan_toml_state(
    line: str, active: str | None, bracket_depth: int = 0
) -> tuple[str | None, int]:
    """Track triple-quoted string and array bracket state across TOML lines."""
    index = 0
    length = len(line)
    in_single: str | None = None
    while index < length:
        if active is not None:
            if line.startswith(active, index):
                # Inside """...""", backslash can escape quotes.
                if active == '"""':
                    backslashes = 0
                    pos = index - 1
                    while pos >= 0 and line[pos] == "\\":
                        backslashes += 1
                        pos -= 1
                    if backslashes % 2 == 1:
                        index += 1
                        continue
                active = None
                index += 3
                continue
            index += 1
            continue
        if in_single is not None:
            char = line[index]
            if in_single == '"' and char == "\\":
                index += 2
                continue
            if char == in_single:
                in_single = None
            index += 1
            continue
        char = line[index]
        if char == "#":
            break
        if line.startswith('"""', index):
            active = '"""'
            index += 3
            continue
        if line.startswith("'''", index):
            active = "'''"
            index += 3
            continue
        if char in ('"', "'"):
            in_single = char
            index += 1
            continue
        if char == "[":
            bracket_depth += 1
        elif char == "]" and bracket_depth > 0:
            bracket_depth -= 1
        index += 1
    return active, bracket_depth


def _assignment_end_line(lines: list[str], start: int) -> int:
    """Return the exclusive end index of a TOML assignment starting at `start`."""
    active, depth = _scan_toml_state(lines[start], None, 0)
    idx = start + 1
    while (active is not None or depth > 0) and idx < len(lines):
        active, depth = _scan_toml_state(lines[idx], active, depth)
        idx += 1
    return idx


def _render_updated_config_text(
    original_text: str, parsed: dict[str, Any], token_ref: str
) -> str:
    """Update `[client].token_ref` in `original_text` while preserving all other
    sections, keys, and comments."""
    new_line = f"token_ref = {_toml_basic_string(token_ref)}\n"
    if not original_text:
        return f"[client]\n{new_line}"

    lines = original_text.splitlines(keepends=True)
    active_multiline: str | None = None
    bracket_depth = 0
    client_start: int | None = None
    client_end: int = len(lines)
    in_any_table = False
    dotted_client_lines: list[int] = []
    dotted_token_ref_line: int | None = None
    inline_client_line: int | None = None

    for idx, line in enumerate(lines):
        was_continuation = active_multiline is not None or bracket_depth > 0
        active_multiline, bracket_depth = _scan_toml_state(
            line, active_multiline, bracket_depth
        )
        if was_continuation:
            continue
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if _CLIENT_HEADER_RE.match(line):
            client_start = idx
            in_any_table = True
            continue
        if _ANY_HEADER_RE.match(line):
            if client_start is not None and client_end == len(lines):
                client_end = idx
            in_any_table = True
            continue
        if not in_any_table:
            if _INLINE_CLIENT_RE.match(line):
                inline_client_line = idx
            elif _DOTTED_CLIENT_LINE_RE.match(line):
                dotted_client_lines.append(idx)
                if _DOTTED_TOKEN_REF_RE.match(line):
                    dotted_token_ref_line = idx

    if client_start is not None:
        # Look for an existing `token_ref = ...` inside `[client]`.
        scan_ml: str | None = None
        scan_depth = 0
        last_kv_end = client_start + 1
        idx = client_start + 1
        while idx < client_end:
            line = lines[idx]
            if scan_ml is not None or scan_depth > 0:
                scan_ml, scan_depth = _scan_toml_state(line, scan_ml, scan_depth)
                idx += 1
                last_kv_end = idx
                continue
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                idx += 1
                continue
            if _TOKEN_REF_LINE_RE.match(line):
                end_idx = _assignment_end_line(lines[:client_end], idx)
                ending = "\r\n" if lines[end_idx - 1].endswith("\r\n") else "\n"
                replacement = f"token_ref = {_toml_basic_string(token_ref)}{ending}"
                updated = [*lines[:idx], replacement, *lines[end_idx:]]
                return "".join(updated)
            scan_ml, scan_depth = _scan_toml_state(line, None, 0)
            idx += 1
            last_kv_end = idx
        # Insert after the last key/value in `[client]` (ensure newline before it).
        prefix = list(lines[:last_kv_end])
        if prefix and not prefix[-1].endswith("\n"):
            prefix[-1] += "\n"
        updated = [*prefix, new_line, *lines[last_kv_end:]]
        return "".join(updated)

    if inline_client_line is not None:
        client_dict = dict(parsed.get("client", {}))
        client_dict["token_ref"] = token_ref
        pairs = ", ".join(f"{k} = {_toml_scalar(v)}" for k, v in client_dict.items())
        ending = "\r\n" if lines[inline_client_line].endswith("\r\n") else "\n"
        replacement = f"client = {{ {pairs} }}{ending}"
        return "".join(
            [
                *lines[:inline_client_line],
                replacement,
                *lines[inline_client_line + 1 :],
            ]
        )

    if dotted_client_lines:
        if dotted_token_ref_line is not None:
            end_idx = _assignment_end_line(lines, dotted_token_ref_line)
            ending = "\r\n" if lines[end_idx - 1].endswith("\r\n") else "\n"
            replacement = f"client.token_ref = {_toml_basic_string(token_ref)}{ending}"
            return "".join(
                [*lines[:dotted_token_ref_line], replacement, *lines[end_idx:]]
            )
        insert_at = _assignment_end_line(lines, dotted_client_lines[-1])
        prefix = list(lines[:insert_at])
        if prefix and not prefix[-1].endswith("\n"):
            prefix[-1] += "\n"
        return "".join(
            [
                *prefix,
                f"client.token_ref = {_toml_basic_string(token_ref)}\n",
                *lines[insert_at:],
            ]
        )

    # No `[client]` section or `client` key existed yet: append `[client]`.
    suffix_lines = list(lines)
    if suffix_lines and not suffix_lines[-1].endswith("\n"):
        suffix_lines[-1] += "\n"
    if suffix_lines and suffix_lines[-1].strip():
        suffix_lines.append("\n")
    suffix_lines.append("[client]\n")
    suffix_lines.append(new_line)
    return "".join(suffix_lines)


def _write_private_config_file(path: Path, text: str) -> None:
    folder = path.parent
    try:
        folder.mkdir(parents=True, mode=0o700, exist_ok=True)
    except OSError as error:
        raise UsageError(
            f"cannot create config folder {folder}: {error.strerror}"
        ) from None
    temporary = folder / f".config-{secrets.token_hex(8)}.tmp"
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
    try:
        descriptor = os.open(temporary, flags, 0o600)
    except OSError as error:
        raise UsageError(f"cannot write config file {path}: {error.strerror}") from None
    try:
        try:
            os.fchmod(descriptor, 0o600)
            data = text.encode("utf-8")
            view = memoryview(data)
            while view:
                written = os.write(descriptor, view)
                view = view[written:]
            os.fsync(descriptor)
        finally:
            os.close(descriptor)
        os.replace(temporary, path)
    except OSError as error:
        temporary.unlink(missing_ok=True)
        raise UsageError(f"cannot write config file {path}: {error.strerror}") from None


def write_client_token_ref(env: Mapping[str, str], token_ref: str) -> Path:
    """Create or update `[client].token_ref` in `config.toml` (mode `0600`),
    preserving all other sections, keys, and comments."""
    if is_no_config(env):
        raise UsageError("cannot write config when KABAN_NO_CONFIG is set")
    path, _ = resolve_config_path(env)
    if path is None:
        raise UsageError(
            "cannot determine config file path: set HOME, XDG_CONFIG_HOME, "
            "KABAN_CONFIG, or DATABEETS_CONFIG"
        )
    original_text = ""
    original_parsed: dict[str, Any] = {}
    if os.path.lexists(path):
        original_text = _read_config_text(path)
        original_parsed = _parse_toml(path, original_text)
        _validate_and_extract(path, original_parsed, env)

    new_text = _render_updated_config_text(original_text, original_parsed, token_ref)
    new_parsed = _parse_toml(path, new_text)
    if new_parsed.get("client", {}).get("token_ref") != token_ref:
        raise UsageError(f"failed to update [client].token_ref in {path}")
    for key, value in original_parsed.items():
        if key != "client" and new_parsed.get(key) != value:
            raise UsageError(
                f"refused config update that would modify unrelated key {key!r}"
            )
    _write_private_config_file(path, new_text)
    return path
