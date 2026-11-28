"""The log filter that hides token-shaped text (task 2.7)."""

import logging
import sys

from kaban.logs import FILTERED_LOGGERS, HIDDEN, RedactTokens, logging_config, redact
from kaban.tokens import new_token


def record(msg: str, args: tuple[object, ...] = ()) -> logging.LogRecord:
    return logging.LogRecord("uvicorn.access", logging.INFO, "x", 1, msg, args, None)


def test_a_token_and_its_hex_are_hidden() -> None:
    token = new_token()
    hex_part = token.removeprefix("kaban_")
    assert redact(f"a {token} b") == f"a kaban_{HIDDEN} b"
    assert redact(hex_part) == HIDDEN
    assert redact(hex_part.upper()) == HIDDEN
    assert redact("nothing here") == "nothing here"


def test_a_percent_encoded_token_is_hidden() -> None:
    token = new_token()
    once = "".join(f"%{ord(c):02x}" for c in token)
    twice = once.replace("%", "%25")
    for text in (f"/x?t={once}", f"/x?t={twice}"):
        assert token.removeprefix("kaban_") not in redact(text)
        assert HIDDEN in redact(text)
    assert redact("/x?a=%20b") == "/x?a=%20b"  # unchanged when nothing hides


def test_the_access_line_keeps_its_argument_tuple() -> None:
    token = new_token()
    line = record(
        '%s - "%s %s HTTP/%s" %d', ("127.0.0.1:1", "POST", f"/a?t={token}", "1.1", 401)
    )
    assert RedactTokens().filter(line)
    assert isinstance(line.args, tuple) and line.args[-1] == 401
    assert token not in line.getMessage() and "401" in line.getMessage()


def test_message_arguments_and_traceback_are_hidden() -> None:
    token = new_token()
    try:
        raise ValueError(token)
    except ValueError:
        exc_info = sys.exc_info()
    line = logging.LogRecord(
        "kaban", logging.ERROR, "x", 1, f"m {token} %s", (token,), exc_info
    )
    RedactTokens().filter(line)
    text = logging.Formatter().format(line)
    assert token.removeprefix("kaban_") not in text
    assert "ValueError" in text


def test_every_handler_and_logger_is_filtered() -> None:
    config = logging_config()
    assert all(h["filters"] == ["redact_tokens"] for h in config["handlers"].values())
    for name in FILTERED_LOGGERS:
        assert config["loggers"][name]["filters"] == ["redact_tokens"]
