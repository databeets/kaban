"""Access tokens and the tokens file. Nothing here imports the web layer.

A token is `kaban_` and 64 lowercase hexadecimal characters. The tokens file holds
only the SHA-256 of each token, never the token. No message raised here holds a
value read from the file or a token: only the file's path and the rule broken.
"""

import fcntl
import hashlib
import hmac
import json
import os
import re
import secrets
import stat
import time
from collections.abc import Iterable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from kaban.models import InvalidValue, check_actor, check_timestamp

# The tokens file as `KABAN_TOKENS_FILE` gave it. It is opened as given (a relative
# path from the working directory) and named in every message exactly as given.
type TokensPath = str | os.PathLike[str]

TOKEN_PREFIX = "kaban_"
TOKEN_PATTERN = re.compile(r"kaban_[0-9a-f]{64}")
ID_PATTERN = re.compile(r"[0-9a-f]{8}")
SHA256_PATTERN = re.compile(r"[0-9a-f]{64}")
FILE_VERSION = 1
MAX_FILE_BYTES = 1_048_576
TEMP_PREFIX = ".tokens-"
TEMP_SUFFIX = ".tmp"
LOCK_SUFFIX = ".lock"
LOCK_WAIT_SECONDS = 10.0
LOCK_RETRY_SECONDS = 0.02
# As for the actor names of a workflow's `actors` lists.
MAX_ACTOR_LENGTH = 100


class TokensFileError(Exception):
    """The tokens file cannot be used. The message names the file and the rule."""


@dataclass(frozen=True)
class Entry:
    """One token in the tokens file: who it belongs to and the hash of it."""

    id: str
    actor: str
    created: str
    sha256: str

    def to_json(self) -> dict[str, str]:
        return {
            "id": self.id,
            "actor": self.actor,
            "created": self.created,
            "sha256": self.sha256,
        }


def check_token_actor(actor: str) -> None:
    """The rules for `actor` in a request, and at most 100 code points."""
    check_actor(actor)
    if len(actor) > MAX_ACTOR_LENGTH:
        raise InvalidValue(f"actor must be at most {MAX_ACTOR_LENGTH} characters long")


def is_token(text: str) -> bool:
    """True when the text has the token form, and nothing else."""
    return TOKEN_PATTERN.fullmatch(text) is not None


def new_token() -> str:
    """A new token from the operating system's secure random source."""
    return TOKEN_PREFIX + secrets.token_hex(32)


def token_hash(token: str) -> str:
    """The SHA-256 of the token's UTF-8 text, in lowercase hexadecimal."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def new_id(existing: Iterable[str]) -> str:
    """A random 8-character id that is not among `existing`."""
    taken = set(existing)
    while True:
        candidate = secrets.token_hex(4)
        if candidate not in taken:
            return candidate


def find_actor(entries: Sequence[Entry], token: str) -> str | None:
    """The actor whose entry holds the token's hash, or None.

    The hash is compared with every entry in constant time, without stopping at
    the first match, so the time taken does not depend on where a match is.
    """
    digest = token_hash(token).encode("ascii")
    found: str | None = None
    for entry in entries:
        if hmac.compare_digest(digest, entry.sha256.encode("ascii")):
            found = entry.actor
    return found


# Reading


def read_tokens_file(path: TokensPath) -> list[Entry]:
    """Read and check the whole tokens file, or raise `TokensFileError`."""
    data = _parse(path, _read_private_file(path))
    return _entries(path, data)


def _fault(path: TokensPath, reason: str) -> TokensFileError:
    return TokensFileError(f"tokens file {os.fspath(path)}: {reason}")


def _read_private_file(path: TokensPath) -> bytes:
    """The file's bytes, if it is a regular file only its owner may use.

    `O_NONBLOCK` keeps the open from waiting: a FIFO at the path would otherwise
    block it (and the server's event loop) until something writes to it. It is
    then refused as not a regular file. On a regular file the flag changes
    nothing.
    """
    try:
        descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        raise _fault(path, "does not exist") from None
    except OSError as error:
        raise _fault(path, _open_failure(error)) from None
    try:
        status = os.fstat(descriptor)
        if not stat.S_ISREG(status.st_mode):
            raise _fault(path, "is not a regular file")
        if status.st_mode & 0o077:
            raise _fault(
                path, "must not allow any access by group or others (use mode 600)"
            )
        if status.st_nlink != 1:
            # Another name for the same file could lie anywhere, a served folder
            # included.
            raise _fault(path, "has more than one hard link, which is not accepted")
        if status.st_size > MAX_FILE_BYTES:
            raise _fault(path, f"is larger than {MAX_FILE_BYTES} bytes")
        chunks: list[bytes] = []
        total = 0
        while chunk := os.read(descriptor, 65536):
            total += len(chunk)
            if total > MAX_FILE_BYTES:
                raise _fault(path, f"is larger than {MAX_FILE_BYTES} bytes")
            chunks.append(chunk)
        return b"".join(chunks)
    except OSError as error:
        raise _fault(path, f"cannot be read ({error.strerror})") from None
    finally:
        os.close(descriptor)


def _open_failure(error: OSError) -> str:
    # `O_NOFOLLOW` on a symbolic link fails with ELOOP (EMLINK on some systems).
    if os.path.islink(error.filename or ""):
        return "is a symbolic link, which is not accepted"
    if isinstance(error, IsADirectoryError):
        return "is not a regular file"
    return f"cannot be opened ({error.strerror})"


class _RepeatedKey(ValueError):
    pass


def _no_repeats(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    if len({key for key, _ in pairs}) != len(pairs):
        raise _RepeatedKey
    return dict(pairs)


def _parse(path: TokensPath, raw: bytes) -> object:
    try:
        return json.loads(raw.decode("utf-8"), object_pairs_hook=_no_repeats)
    except UnicodeDecodeError:
        raise _fault(path, "is not valid UTF-8") from None
    except _RepeatedKey:
        raise _fault(path, "has a key given twice in one object") from None
    except ValueError, RecursionError:
        raise _fault(path, "is not valid JSON") from None


def _entries(path: TokensPath, data: object) -> list[Entry]:
    if not isinstance(data, dict) or set(data) != {"version", "tokens"}:
        raise _fault(path, "must be an object with exactly version and tokens")
    version = data["version"]
    if type(version) is not int or version != FILE_VERSION:
        raise _fault(path, f"version must be the number {FILE_VERSION}")
    items = data["tokens"]
    if not isinstance(items, list):
        raise _fault(path, "tokens must be a list")
    entries = [_entry(path, index, item) for index, item in enumerate(items)]
    for index, entry in enumerate(entries):
        earlier = entries[:index]
        if any(other.id == entry.id for other in earlier):
            raise _fault(path, f"tokens[{index}].id is used by an earlier entry")
        if any(other.sha256 == entry.sha256 for other in earlier):
            raise _fault(path, f"tokens[{index}].sha256 is used by an earlier entry")
    return entries


def _entry(path: TokensPath, index: int, item: object) -> Entry:
    place = f"tokens[{index}]"
    if not isinstance(item, dict) or set(item) != {"id", "actor", "created", "sha256"}:
        raise _fault(
            path, f"{place} must be an object with exactly id, actor, created, sha256"
        )
    if not all(isinstance(value, str) for value in item.values()):
        raise _fault(path, f"{place}: every value must be a string")
    if ID_PATTERN.fullmatch(item["id"]) is None:
        raise _fault(path, f"{place}.id must be 8 lowercase hexadecimal characters")
    try:
        check_token_actor(item["actor"])
    except InvalidValue:
        raise _fault(
            path,
            f"{place}.actor must be a non-blank single line without controls, "
            f"at most {MAX_ACTOR_LENGTH} characters",
        ) from None
    try:
        check_timestamp("created", item["created"])
    except InvalidValue:
        raise _fault(path, f"{place}.created must be YYYY-MM-DDTHH:MM:SSZ") from None
    if SHA256_PATTERN.fullmatch(item["sha256"]) is None:
        raise _fault(
            path, f"{place}.sha256 must be 64 lowercase hexadecimal characters"
        )
    return Entry(
        id=item["id"],
        actor=item["actor"],
        created=item["created"],
        sha256=item["sha256"],
    )


def lies_inside(path: TokensPath, folder: str | os.PathLike[str]) -> bool:
    """True when the tokens file's folder, or any folder above it, is `folder`.

    Judged by file identity (device and inode), not by spelling, so a different
    letter case, `..` or a symbolic link in the path does not get past it. A
    folder that does not exist holds nothing.
    """
    try:
        target = os.stat(folder)
    except OSError:
        return False
    for ancestor in (here := Path(path).parent.resolve(), *here.parents):
        try:
            status = os.stat(ancestor)
        except OSError:
            continue
        if (status.st_dev, status.st_ino) == (target.st_dev, target.st_ino):
            return True
    return False


# Writing


@contextmanager
def tokens_file_lock(
    path: TokensPath, wait_seconds: float = LOCK_WAIT_SECONDS
) -> Iterator[None]:
    """Hold the lock that serialises changes to the tokens file.

    It is `<file>.lock` beside the file (mode 600, holding no data), held with
    `flock`, so two token commands run at the same moment change the file one
    after the other. The lock is tried without blocking, again and again, for at
    most `wait_seconds`; a holder that never lets go makes this give up rather
    than wait for ever. Any failure, also a lock file that cannot be locked at
    all (a named pipe, a file system without `flock`), is a `TokensFileError`
    naming the lock file by the path the setting gave. The server never takes
    the lock: it only reads, and the file is replaced whole.
    """
    lock = f"{os.fspath(path)}{LOCK_SUFFIX}"
    try:
        descriptor = os.open(
            lock,
            os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK,
            0o600,
        )
    except OSError as error:
        raise TokensFileError(
            f"lock file {lock}: cannot be opened ({error.strerror})"
        ) from None
    try:
        _acquire(descriptor, lock, wait_seconds)
    except BaseException:
        os.close(descriptor)
        raise
    try:
        yield
    finally:
        os.close(descriptor)  # closing releases the lock


def _acquire(descriptor: int, lock: str, wait_seconds: float) -> None:
    deadline = time.monotonic() + wait_seconds
    while True:
        try:
            fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return
        except BlockingIOError:
            if time.monotonic() >= deadline:
                raise TokensFileError(
                    f"lock file {lock}: another token command has held it for "
                    f"{wait_seconds:g} seconds; nothing was changed"
                ) from None
            time.sleep(LOCK_RETRY_SECONDS)
        except OSError as error:
            raise TokensFileError(
                f"lock file {lock}: cannot be locked ({error.strerror})"
            ) from None


def write_tokens_file(path: TokensPath, entries: Sequence[Entry]) -> None:
    """Replace the tokens file as a whole with these entries, with mode 600.

    The folder must exist; it is not created. A crash leaves the old file or the
    new one, and at worst a stray `.tokens-*.tmp` file, which
    `remove_stray_temporaries` removes under the lock. A caller that reads, then
    writes, holds `tokens_file_lock` around both.
    """
    folder = Path(path).parent
    if not folder.is_dir():
        raise _fault(path, "its folder does not exist")
    document = {"version": FILE_VERSION, "tokens": [e.to_json() for e in entries]}
    text = json.dumps(document, indent=2, ensure_ascii=False) + "\n"
    temporary = folder / f"{TEMP_PREFIX}{secrets.token_hex(8)}{TEMP_SUFFIX}"
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
    try:
        descriptor = os.open(temporary, flags, 0o600)
    except OSError as error:
        raise _fault(path, f"cannot be written ({error.strerror})") from None
    try:
        try:
            # The mode given to `open` is reduced by the umask; make it exact.
            os.fchmod(descriptor, 0o600)
            _write_all(descriptor, text.encode("utf-8"))
            os.fsync(descriptor)
        finally:
            os.close(descriptor)
        os.replace(temporary, path)
    except OSError as error:
        temporary.unlink(missing_ok=True)
        raise _fault(path, f"cannot be written ({error.strerror})") from None
    _sync_folder(folder)


def _write_all(descriptor: int, data: bytes) -> None:
    view = memoryview(data)
    while view:
        written = os.write(descriptor, view)
        view = view[written:]


def _sync_folder(folder: Path) -> None:
    descriptor = os.open(folder, os.O_RDONLY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def remove_stray_temporaries(path: TokensPath) -> None:
    """Remove temporary files an interrupted write left beside the tokens file.

    Call it only while holding `tokens_file_lock`: a temporary file of a write
    in progress is then not there to be removed.
    """
    for stray in Path(path).parent.glob(f"{TEMP_PREFIX}*{TEMP_SUFFIX}"):
        if stray.is_file() and not stray.is_symlink():
            stray.unlink(missing_ok=True)
