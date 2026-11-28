"""The `kaban-server` command: read settings, build the app, run it on loopback."""

import os
import sys
from typing import NoReturn

import uvicorn

from kaban.api import create_app
from kaban.board_service import BoardService
from kaban.config import ConfigError, load_settings
from kaban.events import EventHub, EventIdGenerator
from kaban.models import StoreError
from kaban.store import make_store
from kaban.web import check_web_dir

HOST = "127.0.0.1"
CONFIG_ERROR_STATUS = 2


def _fail(message: str) -> NoReturn:
    """Print one line to stderr and exit with the configuration-error status."""
    print(f"kaban-server: {' '.join(message.split())}", file=sys.stderr)
    sys.exit(CONFIG_ERROR_STATUS)


def main() -> None:
    try:
        settings = load_settings(os.environ)
    except ConfigError as error:
        _fail(str(error))
    if settings.web_dir is not None:
        try:
            check_web_dir(settings.web_dir, settings.data_dir)
        except ConfigError as error:
            _fail(str(error))
    try:
        store = make_store(settings)
    except StoreError as error:
        _fail(str(error))
    except Exception as error:  # a backend that cannot start, whatever it raises
        _fail(f"cannot start the {settings.storage} storage: {error!r}")
    hub = EventHub()
    service = BoardService(store, hub, EventIdGenerator())
    app = create_app(service, hub, web_dir=settings.web_dir)
    uvicorn.run(
        app,
        host=HOST,
        port=settings.port,
        workers=1,
        timeout_graceful_shutdown=2,
    )


if __name__ == "__main__":
    main()
