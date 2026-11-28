"""`kaban-server token add <actor> | list | remove <id>`.

They use the file named by `KABAN_TOKENS_FILE` and nothing else. Exit codes: 0
for success, 1 for `remove` of an unknown id, 2 for a usage error or an unusable
setting or file. A new token is written once, alone, on standard output; every
other line goes to standard error. Neither ever holds a hash.
"""

import os
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path

from kaban.config import TOKENS_FILE_SETTING, ConfigError, tokens_file_setting
from kaban.models import InvalidValue, check_actor, format_timestamp, utc_now
from kaban.tokens import (
    Entry,
    TokensFileError,
    new_id,
    new_token,
    read_tokens_file,
    token_hash,
    write_tokens_file,
)

PROGRAM = "kaban-server"
OK_STATUS = 0
NOT_FOUND_STATUS = 1
USAGE_STATUS = 2
USAGE = f"usage: {PROGRAM} | {PROGRAM} token add <actor> | list | remove <id>"


class CommandError(Exception):
    """A command that cannot run. It carries its exit code."""

    def __init__(self, message: str, status: int = USAGE_STATUS) -> None:
        super().__init__(message)
        self.status = status


def run(arguments: Sequence[str], env: Mapping[str, str] = os.environ) -> int:
    """Run one token command (the words after `token`); return the exit code."""
    try:
        match list(arguments):
            case ["add", actor]:
                _add(_tokens_path(env), actor)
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
    print(f"{PROGRAM}: {line}", file=sys.stderr)


def _tokens_path(env: Mapping[str, str]) -> Path:
    try:
        path = tokens_file_setting(env)
    except ConfigError as error:
        raise CommandError(str(error)) from None
    if path is None:
        raise CommandError(f"{TOKENS_FILE_SETTING} is not set")
    if not path.parent.is_dir():
        raise CommandError(
            f"{TOKENS_FILE_SETTING}: the folder of {path} does not exist; "
            "create it first (mode 700)"
        )
    return path


def _read(path: Path, missing_ok: bool) -> list[Entry]:
    """The file's entries; none when it does not exist and that is allowed."""
    if missing_ok and not os.path.lexists(path):
        return []
    try:
        return read_tokens_file(path)
    except TokensFileError as error:
        raise CommandError(str(error)) from None


def _write(path: Path, entries: list[Entry]) -> None:
    try:
        write_tokens_file(path, entries)
    except TokensFileError as error:
        raise CommandError(str(error)) from None


def _add(path: Path, actor: str) -> None:
    try:
        check_actor(actor)
    except InvalidValue as error:
        raise CommandError(str(error)) from None
    entries = _read(path, missing_ok=True)
    token = new_token()
    entry = Entry(
        id=new_id(e.id for e in entries),
        actor=actor,
        created=format_timestamp(utc_now()),
        sha256=token_hash(token),
    )
    _write(path, [*entries, entry])
    # The only place a token is ever written: once, alone, on standard output.
    sys.stdout.write(token + "\n")
    sys.stdout.flush()
    _say(f"added token {entry.id} for {actor}; it is shown only now")


def _list(path: Path) -> None:
    for entry in _read(path, missing_ok=True):
        print(f"{entry.id}\t{entry.actor}\t{entry.created}")


def _remove(path: Path, entry_id: str) -> None:
    entries = _read(path, missing_ok=True)
    kept = [entry for entry in entries if entry.id != entry_id]
    if len(kept) == len(entries):
        # The id is the caller's own text; `ascii` keeps the line one line.
        raise CommandError(f"no token with id {ascii(entry_id)}", NOT_FOUND_STATUS)
    removed = next(entry for entry in entries if entry.id == entry_id)
    _write(path, kept)
    _say(f"removed token {removed.id} of {removed.actor}")
