"""One server per data directory: an exclusive lock on `<data dir>/.kaban.lock`.

The server takes the lock at start, before it reads any board, and holds it
until the process exits; the operating system releases it then, also when the
process is killed. The file is never deleted and holds nothing: it is not part
of any board, and the loader never looks at it (it reads `boards/` only).
"""

import fcntl
import os
from pathlib import Path

from kaban.models import StoreError

LOCK_FILE = ".kaban.lock"


class DataDirInUse(StoreError):
    """Another process holds the data directory's lock."""


def lock_data_dir(data_dir: Path) -> int:
    """Take the lock without waiting; return the open descriptor, to be kept
    open for the life of the process.

    Raises `DataDirInUse` when another process holds it, and `StoreError` when
    the lock file cannot be opened. A refused start changes no file: the lock
    file is created only when it is missing, and nothing else is written.
    """
    path = data_dir / LOCK_FILE
    try:
        data_dir.mkdir(parents=True, exist_ok=True)
        descriptor = os.open(path, os.O_RDWR | os.O_CREAT | os.O_CLOEXEC, 0o600)
    except OSError as error:
        raise StoreError(
            f"{path}: cannot create or open the lock file of the data "
            f"directory: {error.strerror or error}"
        ) from None
    try:
        fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        os.close(descriptor)
        raise DataDirInUse(
            f"another Kaban server is using the data directory {data_dir}; "
            "stop it first, or give this one another KABAN_DATA_DIR"
        ) from None
    except OSError as error:
        os.close(descriptor)
        raise StoreError(
            f"{path}: cannot lock the data directory: {error.strerror or error}"
        ) from None
    return descriptor
