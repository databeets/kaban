"""Secret reference helpers (`keychain:`, `file:`, `env:`) for CLI and MCP."""

import os
import re
import stat
import subprocess
import sys
from collections.abc import Mapping
from pathlib import Path

DEFAULT_KEYCHAIN_SERVICE = "databeets.kaban"
DEFAULT_KEYCHAIN_ACCOUNT = "owner"
KEYCHAIN_SERVICE_PATTERN = re.compile(r"^[A-Za-z0-9._:-]+$")
KEYCHAIN_ACCOUNT_PATTERN = re.compile(r"^[A-Za-z0-9._:@/-]+$")
ENV_VAR_PATTERN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
MACOS_ONLY_KEYCHAIN_ERROR = (
    "keychain: secret_ref is only supported on macOS; use file: or env: instead"
)
MAX_SECRET_FILE_BYTES = 4096
SECURITY_BIN = "/usr/bin/security"
SECURITY_TIMEOUT_SECONDS = 10.0


class SecretRefError(Exception):
    """A secret reference or keychain operation failed."""


def expand_user_path(raw_path: str, env: Mapping[str, str]) -> Path:
    """Expand leading `~` using `env['HOME']` when set, else stdlib expanduser."""
    if raw_path == "~" or raw_path.startswith("~/"):
        home = env.get("HOME")
        if home:
            return Path(home) if raw_path == "~" else Path(home) / raw_path[2:]
    return Path(raw_path).expanduser()


def validate_keychain_target(service: str, account: str) -> tuple[str, str]:
    """Validate keychain service and account names so `security -i` input is safe."""
    if KEYCHAIN_SERVICE_PATTERN.fullmatch(service) is None:
        raise SecretRefError(
            "invalid keychain service name (allowed: A-Z, a-z, 0-9, ., _, :, -)"
        )
    if KEYCHAIN_ACCOUNT_PATTERN.fullmatch(account) is None:
        raise SecretRefError(
            "invalid keychain account name (allowed: A-Z, a-z, 0-9, ., _, :, @, /, -)"
        )
    return service, account


def parse_keychain_ref(ref: str) -> tuple[str, str]:
    """Parse `keychain:<service>/<account>` into `(service, account)`."""
    if not ref.startswith("keychain:"):
        raise SecretRefError("expected keychain:<service>/<account>")
    body = ref[len("keychain:") :]
    service, sep, account = body.partition("/")
    if not sep:
        raise SecretRefError("keychain: reference must be keychain:<service>/<account>")
    return validate_keychain_target(service, account)


def _check_secret_for_stdin(secret: str) -> None:
    """Reject empty secrets, whitespace, control characters, quotes, and backslashes."""
    if not secret:
        raise SecretRefError("secret must not be empty")
    try:
        secret.encode("utf-8")
    except UnicodeEncodeError:
        raise SecretRefError("secret is not valid UTF-8 text") from None
    for char in secret:
        code = ord(char)
        if char.isspace() or code < 0x20 or 0x7F <= code <= 0x9F or char in "\"'\\":
            raise SecretRefError(
                "secret contains characters not safe for keychain stdin storage"
            )


def _run_security(
    args: list[str], *, stdin_text: str | None = None
) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(
            [SECURITY_BIN, *args],
            input=stdin_text,
            text=True,
            capture_output=True,
            timeout=SECURITY_TIMEOUT_SECONDS,
            check=False,
        )
    except OSError as error:
        raise SecretRefError(
            f"cannot run {SECURITY_BIN}: {error.strerror or error}"
        ) from None
    except subprocess.TimeoutExpired:
        raise SecretRefError(f"{SECURITY_BIN} timed out") from None


def store_keychain_secret(service: str, account: str, secret: str) -> str:
    """Store `secret` in macOS Keychain via `security -i` stdin; return ref."""
    validate_keychain_target(service, account)
    _check_secret_for_stdin(secret)
    if sys.platform != "darwin":
        raise SecretRefError(MACOS_ONLY_KEYCHAIN_ERROR)
    command = f"add-generic-password -U -a {account} -s {service} -w {secret}\n"
    result = _run_security(["-i"], stdin_text=command)
    if result.returncode != 0:
        detail = result.stderr.strip().splitlines()[:1]
        suffix = f" ({detail[0]})" if detail else ""
        raise SecretRefError(
            f"failed to store keychain entry for keychain:{service}/{account}{suffix}"
        )
    return f"keychain:{service}/{account}"


def read_keychain_secret(service: str, account: str) -> str:
    """Read a secret from macOS Keychain."""
    validate_keychain_target(service, account)
    if sys.platform != "darwin":
        raise SecretRefError(MACOS_ONLY_KEYCHAIN_ERROR)
    result = _run_security(
        ["find-generic-password", "-s", service, "-a", account, "-w"]
    )
    if result.returncode == 44:
        raise SecretRefError(f"keychain entry not found: keychain:{service}/{account}")
    if result.returncode != 0:
        raise SecretRefError(
            f"failed to read keychain entry keychain:{service}/{account} "
            f"(exit {result.returncode})"
        )
    secret = result.stdout.rstrip("\r\n")
    if not secret:
        raise SecretRefError(f"keychain entry keychain:{service}/{account} is empty")
    return secret


def has_keychain_secret(service: str, account: str) -> bool:
    """True if keychain item exists on macOS, False if absent or non-macOS."""
    validate_keychain_target(service, account)
    if sys.platform != "darwin":
        return False
    result = _run_security(["find-generic-password", "-s", service, "-a", account])
    if result.returncode == 0:
        return True
    if result.returncode == 44:
        return False
    raise SecretRefError(
        f"failed to check keychain entry keychain:{service}/{account} "
        f"(exit {result.returncode})"
    )


def delete_keychain_secret(service: str, account: str) -> None:
    """Delete a secret from macOS Keychain."""
    validate_keychain_target(service, account)
    if sys.platform != "darwin":
        raise SecretRefError(MACOS_ONLY_KEYCHAIN_ERROR)
    result = _run_security(["delete-generic-password", "-s", service, "-a", account])
    if result.returncode == 44:
        raise SecretRefError(f"keychain entry not found: keychain:{service}/{account}")
    if result.returncode != 0:
        raise SecretRefError(
            f"failed to delete keychain entry keychain:{service}/{account} "
            f"(exit {result.returncode})"
        )


def _read_secret_file(path: Path, source: str) -> str:
    try:
        descriptor = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
    except FileNotFoundError:
        raise SecretRefError(f"{source}: secret file {path} does not exist") from None
    except IsADirectoryError:
        raise SecretRefError(
            f"{source}: secret file {path} is not a regular file"
        ) from None
    except UnicodeEncodeError:
        raise SecretRefError(f"{source}: secret file path is not valid UTF-8") from None
    except OSError as error:
        raise SecretRefError(
            f"{source}: cannot open secret file {path} ({error.strerror})"
        ) from None
    try:
        status = os.fstat(descriptor)
        if not stat.S_ISREG(status.st_mode):
            raise SecretRefError(f"{source}: secret file {path} is not a regular file")
        if status.st_mode & 0o066:
            raise SecretRefError(
                f"{source}: secret file {path} must have mode 0600 "
                "(no group or other permissions)"
            )
        if status.st_size > MAX_SECRET_FILE_BYTES:
            raise SecretRefError(
                f"{source}: secret file {path} is larger than "
                f"{MAX_SECRET_FILE_BYTES} bytes"
            )
        chunks: list[bytes] = []
        total = 0
        while chunk := os.read(descriptor, MAX_SECRET_FILE_BYTES + 1):
            total += len(chunk)
            if total > MAX_SECRET_FILE_BYTES:
                raise SecretRefError(
                    f"{source}: secret file {path} is larger than "
                    f"{MAX_SECRET_FILE_BYTES} bytes"
                )
            chunks.append(chunk)
        raw = b"".join(chunks)
    except OSError as error:
        raise SecretRefError(
            f"{source}: cannot read secret file {path} ({error.strerror})"
        ) from None
    finally:
        os.close(descriptor)
    try:
        text = raw.decode("utf-8").strip()
    except UnicodeDecodeError:
        raise SecretRefError(
            f"{source}: secret file {path} is not valid UTF-8 text"
        ) from None
    if not text:
        raise SecretRefError(f"{source}: secret file {path} is empty")
    return text


def resolve_secret_ref(
    ref: str,
    *,
    env: Mapping[str, str],
    base_dir: Path | None = None,
    source: str = "secret_ref",
) -> str:
    """Resolve `keychain:<service>/<account>`, `file:<path>`, or `env:<VAR>`."""
    try:
        ref.encode("utf-8")
    except UnicodeEncodeError:
        raise SecretRefError(f"{source} is not valid UTF-8 text") from None

    if ref.startswith("keychain:"):
        service, account = parse_keychain_ref(ref)
        return read_keychain_secret(service, account)

    if ref.startswith("file:"):
        raw_path = ref[len("file:") :]
        if not raw_path or not raw_path.strip():
            raise SecretRefError(f"{source}: file: path must not be empty")
        expanded = expand_user_path(raw_path, env)
        resolved = (
            expanded
            if expanded.is_absolute() or base_dir is None
            else Path(os.path.normpath(base_dir / expanded))
        )
        return _read_secret_file(resolved, source)

    if ref.startswith("env:"):
        var_name = ref[len("env:") :]
        if ENV_VAR_PATTERN.fullmatch(var_name) is None:
            raise SecretRefError(
                f"{source}: invalid environment variable name in env: reference"
            )
        value = env.get(var_name)
        if not value:
            raise SecretRefError(
                f"{source}: environment variable {var_name} is not set or empty"
            )
        return value

    raise SecretRefError(
        f"{source}: unsupported secret_ref scheme; expected keychain:, file:, or env:"
    )
