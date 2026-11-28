"""The server's logging: Uvicorn's own set-up, with token-shaped text hidden.

Every run of 64 hexadecimal characters (and so every token, with or without its
`kaban_` prefix) is hidden as `<hidden>` in each record before it is written,
also when it shows only once percent-encoding is undone: the decision is made on
the decoded text, and the original text is written with that span hidden. Control
characters, line breaks, escape bytes and direction characters in a message or
its arguments are written escaped (`\\u001b`), so request text never reaches
the log raw. The filter is installed whether identity is on or off.
"""

import copy
import logging
import re
from collections.abc import Mapping
from typing import Any

from kaban.text import escape_for_output

HIDDEN = "<hidden>"
HEX_RUN = re.compile(r"[0-9a-fA-F]{64}")
# How many layers of percent-encoding are looked through for a hidden token.
MAX_DECODES = 4
KABAN_LOGGER = "kaban"
FILTERED_LOGGERS = ("uvicorn", "uvicorn.error", "uvicorn.access", KABAN_LOGGER)


def _decode_ascii_escapes(
    text: str, spans: list[tuple[int, int]]
) -> tuple[str, list[tuple[int, int]]]:
    """One layer of percent-decoding, for escapes of ASCII characters only.

    Returns the decoded text and, for each of its characters, the span of the
    original text it came from, so a match found in the decoded text can be
    hidden in the original one.
    """
    out: list[str] = []
    out_spans: list[tuple[int, int]] = []
    index = 0
    while index < len(text):
        escape = text[index + 1 : index + 3]
        if (
            text[index] == "%"
            and len(escape) == 2
            and all(c in "0123456789abcdefABCDEF" for c in escape)
            and int(escape, 16) < 0x80
        ):
            out.append(chr(int(escape, 16)))
            out_spans.append((spans[index][0], spans[index + 2][1]))
            index += 3
        else:
            out.append(text[index])
            out_spans.append(spans[index])
            index += 1
    return "".join(out), out_spans


def hide_tokens(text: str) -> str:
    """The original text with every span hidden that is a 64-hex run, or decodes
    to one through up to `MAX_DECODES` layers of percent-encoding. Nothing is
    decoded in what is returned."""
    hidden: list[tuple[int, int]] = []
    decoded, spans = text, [(i, i + 1) for i in range(len(text))]
    for _ in range(MAX_DECODES + 1):
        for match in HEX_RUN.finditer(decoded):
            hidden.append((spans[match.start()][0], spans[match.end() - 1][1]))
        step, step_spans = _decode_ascii_escapes(decoded, spans)
        if step == decoded:
            break
        decoded, spans = step, step_spans
    if not hidden:
        return text
    merged: list[list[int]] = []
    for start, end in sorted(hidden):
        if merged and start <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    parts: list[str] = []
    position = 0
    for start, end in merged:
        parts += [text[position:start], HIDDEN]
        position = end
    parts.append(text[position:])
    return "".join(parts)


def redact(text: str) -> str:
    """Text fit for the log: tokens hidden (see `hide_tokens`), and control
    characters, line breaks, escape bytes and direction characters escaped."""
    return escape_for_output(hide_tokens(text))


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
        # A traceback keeps its line breaks; nothing else in it is written raw.
        if record.exc_text:
            record.exc_text = escape_for_output(hide_tokens(record.exc_text), keep="\n")
        if record.stack_info:
            record.stack_info = escape_for_output(
                hide_tokens(record.stack_info), keep="\n"
            )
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
