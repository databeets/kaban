"""The `kaban-server` command: read settings, build the app, run it on loopback.

With no arguments it serves. `kaban-server token add|list|remove` manages access
tokens and serves nothing. Any other argument is a usage error (exit 2).
"""

import logging
import logging.config
import os
import sys
from typing import NoReturn

from kaban.config import TOKENS_FILE_SETTING, ConfigError, Settings, load_settings
from kaban.logs import KABAN_LOGGER, logging_config, redact

HOST = "127.0.0.1"
CONFIG_ERROR_STATUS = 2


def _fail(message: str) -> NoReturn:
    """Print one line to stderr and exit with the configuration-error status.

    Line breaks become spaces; every other character stays, so a path is shown as
    its setting gave it.
    """
    print(f"kaban-server: {redact(' '.join(message.splitlines()))}", file=sys.stderr)
    sys.exit(CONFIG_ERROR_STATUS)


def command() -> None:
    """The `kaban-server` command line: serve, or run a token command."""
    arguments = sys.argv[1:]
    if arguments[:1] == ["token"]:
        # Imported here: the token commands never load the web server.
        from kaban import token_commands

        sys.exit(token_commands.run(arguments[1:]))
    if arguments:
        from kaban.token_commands import USAGE

        _fail(USAGE)
    main()


def main() -> None:
    """Serve: read the settings, check them, and run the app on loopback."""
    import uvicorn

    from kaban.api import create_app
    from kaban.board_service import BoardService
    from kaban.data_lock import lock_data_dir
    from kaban.events import EventHub, EventIdGenerator
    from kaban.models import StoreError
    from kaban.store import make_store
    from kaban.web import check_web_dir
    from kaban.workflows_sync import WorkflowSync, check_workflows_dir

    try:
        settings = load_settings(os.environ)
    except ConfigError as error:
        _fail(str(error))
    if settings.web_dir is not None:
        try:
            check_web_dir(settings.web_dir, settings.data_dir)
        except ConfigError as error:
            _fail(str(error))
    token_count = _check_tokens_file(settings)
    if settings.workflows_dir is not None:
        try:
            check_workflows_dir(
                settings.workflows_dir, settings.data_dir, settings.web_dir
            )
        except ConfigError as error:
            _fail(str(error))
    # One server per data directory: held until the process exits.
    try:
        lock_data_dir(settings.data_dir)
    except StoreError as error:
        _fail(str(error))
    try:
        store = make_store(settings)
    except StoreError as error:
        _fail(str(error))
    except Exception as error:  # a backend that cannot start, whatever it raises
        _fail(f"cannot start the {settings.storage} storage: {error!r}")
    logging.config.dictConfig(logging_config())
    if token_count is not None:
        _log_identity_on(*token_count)
    hub = EventHub()
    workflow_sync = (
        WorkflowSync(settings.workflows_dir)
        if settings.workflows_dir is not None
        else None
    )
    service = BoardService(store, hub, EventIdGenerator(), workflow_sync=workflow_sync)
    app = create_app(
        service,
        hub,
        web_dir=settings.web_dir,
        tokens_file=settings.tokens_file,
        workflow_sync=workflow_sync,
    )
    try:
        uvicorn.run(
            app,
            host=HOST,
            port=settings.port,
            workers=1,
            timeout_graceful_shutdown=2,
            log_config=None,  # configured above, the same way, with tokens hidden
        )
    finally:
        store.close()


def _check_tokens_file(settings: Settings) -> tuple[int, list[str]] | None:
    """With identity on: the file's place and contents, read once at start.

    Returns the number of tokens and their distinct actors, or None when
    identity is off. Any fault stops the start. Nothing is written.
    """
    from kaban.tokens import TokensFileError, lies_inside, read_tokens_file

    path = settings.tokens_file
    if path is None:
        return None
    for folder, setting in (
        (settings.data_dir, "KABAN_DATA_DIR"),
        (settings.web_dir, "KABAN_WEB_DIR"),
    ):
        if folder is not None and lies_inside(path, folder):
            _fail(f"{TOKENS_FILE_SETTING} {path} lies inside {setting} {folder}")
    try:
        entries = read_tokens_file(path)
    except TokensFileError as error:
        _fail(str(error))
    return len(entries), sorted({entry.actor for entry in entries})


def _log_identity_on(count: int, actors: list[str]) -> None:
    logger = logging.getLogger(KABAN_LOGGER)
    noun = "token" if count == 1 else "tokens"
    if count == 0:
        logger.info(
            "kaban: actor identity is on: 0 tokens; every write will be refused "
            "until a token is added"
        )
        return
    logger.info(
        "kaban: actor identity is on: %d %s (%s)", count, noun, ", ".join(actors)
    )


if __name__ == "__main__":
    command()
