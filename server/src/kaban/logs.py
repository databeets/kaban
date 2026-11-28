"""The server's logging: Uvicorn's own set-up, with token-shaped text hidden.

Every run of 64 hexadecimal characters (and so every token, with or without its
`kaban_` prefix) is replaced by `<hidden>` in each record before it is written,
also when it was percent-encoded in a request's address. The filter is installed
whether identity is on or off.
"""

import copy
import logging
import re
from collections.abc import Mapping
from typing import Any
from urllib.parse import unquote

HIDDEN = "<hidden>"
HEX_RUN = re.compile(r"[0-9a-fA-F]{64}")
# How many layers of percent-encoding are looked through for a hidden token.
MAX_DECODES = 4
KABAN_LOGGER = "kaban"
FILTERED_LOGGERS = ("uvicorn", "uvicorn.error", "uvicorn.access", KABAN_LOGGER)


def redact(text: str) -> str:
    """The text with every token-shaped run replaced by `<hidden>`.

    If the text only shows such a run once percent-encoding is undone, the
    decoded text is returned, redacted.
    """
    hidden = HEX_RUN.sub(HIDDEN, text)
    decoded = hidden
    for _ in range(MAX_DECODES):
        step = unquote(decoded)
        if step == decoded:
            return hidden
        decoded = step
        if HEX_RUN.search(decoded):
            return HEX_RUN.sub(HIDDEN, decoded)
    return HEX_RUN.sub(HIDDEN, decoded)


def _redact_argument(value: object) -> object:
    # Numbers stay numbers, so `%d` in a format still works.
    if value is None or isinstance(value, int | float):
        return value
    return redact(value if isinstance(value, str) else str(value))


class RedactTokens(logging.Filter):
    """Hides token-shaped text in the message, its arguments and its traceback.

    The arguments are redacted one by one rather than merged into the message,
    because Uvicorn's access formatter reads them as a tuple.
    """

    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = redact(
            record.msg if isinstance(record.msg, str) else str(record.msg)
        )
        if isinstance(record.args, tuple):
            record.args = tuple(_redact_argument(value) for value in record.args)
        elif isinstance(record.args, Mapping):
            record.args = {
                key: _redact_argument(value) for key, value in record.args.items()
            }
        if record.exc_info and not record.exc_text:
            record.exc_text = logging.Formatter().formatException(record.exc_info)
        if record.exc_text:
            record.exc_text = redact(record.exc_text)
        if record.stack_info:
            record.stack_info = redact(record.stack_info)
        return True


def logging_config() -> dict[str, Any]:
    """Uvicorn's default logging, plus the `kaban` logger, all filtered."""
    from uvicorn.config import LOGGING_CONFIG  # only the server needs Uvicorn

    config: dict[str, Any] = copy.deepcopy(LOGGING_CONFIG)
    config["filters"] = {"redact_tokens": {"()": RedactTokens}}
    config["formatters"]["kaban"] = {"format": "%(message)s"}
    config["handlers"]["kaban"] = {
        "class": "logging.StreamHandler",
        "formatter": "kaban",
        "stream": "ext://sys.stderr",
    }
    for handler in config["handlers"].values():
        handler["filters"] = ["redact_tokens"]
    config["loggers"][KABAN_LOGGER] = {
        "handlers": ["kaban"],
        "level": "INFO",
        "propagate": False,
    }
    for name in FILTERED_LOGGERS:
        config["loggers"].setdefault(name, {})["filters"] = ["redact_tokens"]
    return config
