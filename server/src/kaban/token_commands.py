"""`kaban-server token add <actor> [--save-keychain ...] | list | remove <id>`.

They use the file named by `KABAN_TOKENS_FILE` (or `[server].tokens_file` in
`config.toml`) and nothing else. Exit codes: 0 for success, 1 for `remove` of
an unknown id, 2 for a usage error or an unusable setting or file. Without
`--save-keychain`, a new token is written once, alone, on standard output; with
`--save-keychain`, the token is written to macOS Keychain via `security -i`
stdin and only the `keychain:<service>/<account>` reference is printed to
standard output.
"""

import os
import sys
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from kaban.config import TOKENS_FILE_SETTING, ConfigError, tokens_file_setting
from kaban.models import InvalidValue, format_timestamp, utc_now
from kaban.secret_ref import (
    DEFAULT_KEYCHAIN_SERVICE,
    SecretRefError,
    store_keychain_secret,
    validate_keychain_target,
)
from kaban.text import escape_for_output
from kaban.tokens import (
    Entry,
    TokensFileError,
    check_token_actor,
    new_id,
    new_token,
    read_tokens_file,
    remove_stray_temporaries,
    token_hash,
    tokens_file_lock,
    write_tokens_file,
)

PROGRAM = "kaban-server"
OK_STATUS = 0
NOT_FOUND_STATUS = 1
USAGE_STATUS = 2
USAGE = (
    f"usage: {PROGRAM} | {PROGRAM} token add <actor> "
    "[--save-keychain [--keychain-service NAME] [--keychain-account NAME]] "
    "| list | remove <id>"
)


class CommandError(Exception):
    """A command that cannot run. It carries its exit code."""

    def __init__(self, message: str, status: int = USAGE_STATUS) -> None:
        super().__init__(message)
        self.status = status


@dataclass(frozen=True)
class _AddOptions:
    actor: str
    save_keychain: bool
    keychain_service: str
    keychain_account: str


def _parse_add_arguments(arguments: Sequence[str]) -> _AddOptions:
    save_keychain = False
    keychain_service: str | None = None
    keychain_account: str | None = None
    positional: list[str] = []
    index = 0
    end_of_options = False
    while index < len(arguments):
        arg = arguments[index]
        if end_of_options:
            positional.append(arg)
            index += 1
            continue
        if arg == "--":
            end_of_options = True
            index += 1
            continue
        if arg == "--save-keychain":
            save_keychain = True
            index += 1
            continue
        if arg == "--keychain-service":
            if index + 1 >= len(arguments) or not arguments[index + 1]:
                raise CommandError("--keychain-service requires a non-empty value")
            keychain_service = arguments[index + 1]
            index += 2
            continue
        if arg.startswith("--keychain-service="):
            value = arg.split("=", 1)[1]
            if not value:
                raise CommandError("--keychain-service requires a non-empty value")
            keychain_service = value
            index += 1
            continue
        if arg == "--keychain-account":
            if index + 1 >= len(arguments) or not arguments[index + 1]:
                raise CommandError("--keychain-account requires a non-empty value")
            keychain_account = arguments[index + 1]
            index += 2
            continue
        if arg.startswith("--keychain-account="):
            value = arg.split("=", 1)[1]
            if not value:
                raise CommandError("--keychain-account requires a non-empty value")
            keychain_account = value
            index += 1
            continue
        if arg.startswith("-"):
            raise CommandError(USAGE)
        positional.append(arg)
        index += 1

    if len(positional) != 1:
        raise CommandError(USAGE)
    if (keychain_service is not None or keychain_account is not None) and not (
        save_keychain
    ):
        raise CommandError(
            "--keychain-service and --keychain-account require --save-keychain"
        )
    actor = positional[0]
    return _AddOptions(
        actor=actor,
        save_keychain=save_keychain,
        keychain_service=keychain_service or DEFAULT_KEYCHAIN_SERVICE,
        keychain_account=keychain_account or actor,
    )


def run(arguments: Sequence[str], env: Mapping[str, str] = os.environ) -> int:
    """Run one token command (the words after `token`); return the exit code."""
    try:
        args = list(arguments)
        match args:
            case ["add", *rest]:
                options = _parse_add_arguments(rest)
                _add(_tokens_path(env), options)
            case ["list"]:
                _list(_tokens_path(env))
            case ["remove", entry_id]:
                _remove(_tokens_path(env), entry_id)
            case _:
                raise CommandError(USAGE)
    except CommandError as error:
        _say(str(error))
        return error.status
    return OK_STATUS


def _say(line: str) -> None:
    """One line on standard error; any control or direction character in it (from
    an actor name or a path) is written escaped, as the client does."""
    print(f"{PROGRAM}: {escape_for_output(line)}", file=sys.stderr)


def _tokens_path(env: Mapping[str, str]) -> str:
    try:
        path = tokens_file_setting(env)
    except ConfigError as error:
        raise CommandError(str(error)) from None
    if path is None:
        raise CommandError(f"{TOKENS_FILE_SETTING} is not set")
    if not Path(path).parent.is_dir():
        raise CommandError(
            f"{TOKENS_FILE_SETTING}: the folder of {path} does not exist; "
            "create it first (mode 700)"
        )
    return path


def _read(path: str, missing_ok: bool) -> list[Entry]:
    """The file's entries; none when it does not exist and that is allowed."""
    if missing_ok and not os.path.lexists(path):
        return []
    try:
        return read_tokens_file(path)
    except TokensFileError as error:
        raise CommandError(str(error)) from None


def _write(path: str, entries: list[Entry]) -> None:
    """Replace the file; called with the lock held, so the clean-up is safe."""
    try:
        remove_stray_temporaries(path)
        write_tokens_file(path, entries)
    except TokensFileError as error:
        raise CommandError(str(error)) from None


@contextmanager
def _locked(path: str) -> Iterator[None]:
    """Serialise this command's read and write with every other token command."""
    try:
        with tokens_file_lock(path):
            yield
    except TokensFileError as error:  # the lock file itself could not be opened
        raise CommandError(str(error)) from None


def _add(path: str, options: _AddOptions) -> None:
    try:
        check_token_actor(options.actor)
    except InvalidValue as error:
        raise CommandError(str(error)) from None
    if options.save_keychain:
        try:
            validate_keychain_target(options.keychain_service, options.keychain_account)
        except SecretRefError as error:
            raise CommandError(str(error)) from None
    token = new_token()
    secret_ref: str | None = None
    with _locked(path):
        entries = _read(path, missing_ok=True)
        entry = Entry(
            id=new_id(e.id for e in entries),
            actor=options.actor,
            created=format_timestamp(utc_now()),
            sha256=token_hash(token),
        )
        if options.save_keychain:
            try:
                secret_ref = store_keychain_secret(
                    options.keychain_service, options.keychain_account, token
                )
            except SecretRefError as error:
                raise CommandError(str(error)) from None
        _write(path, [*entries, entry])
    if secret_ref is not None:
        sys.stdout.write(secret_ref + "\n")
        sys.stdout.flush()
        _say(f"added token {entry.id} for {options.actor}; saved to {secret_ref}")
        return
    # Printed only once it is stored.
    # The only place a token is ever written: once, alone, on standard output.
    sys.stdout.write(token + "\n")
    sys.stdout.flush()
    _say(f"added token {entry.id} for {options.actor}; it is shown only now")


def _list(path: str) -> None:
    for entry in _read(path, missing_ok=True):
        print(f"{entry.id}\t{escape_for_output(entry.actor)}\t{entry.created}")


def _remove(path: str, entry_id: str) -> None:
    with _locked(path):
        entries = _read(path, missing_ok=True)
        kept = [entry for entry in entries if entry.id != entry_id]
        if len(kept) == len(entries):
            # The id is the caller's own text; `ascii` keeps the line one line.
            raise CommandError(f"no token with id {ascii(entry_id)}", NOT_FOUND_STATUS)
        removed = next(entry for entry in entries if entry.id == entry_id)
        _write(path, kept)
    _say(f"removed token {removed.id} of {removed.actor}")
