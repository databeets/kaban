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


LF, ESC = chr(0x0A), chr(0x1B)


def test_decoding_to_find_a_token_never_writes_decoded_text() -> None:
    token = new_token()
    encoded = "".join(f"%{ord(c):02x}" for c in token)
    text = f"/x?a=%0A%1B&t={encoded}&b=%0d"
    shown = redact(text)
    prefix = "".join(f"%{ord(c):02x}" for c in "kaban_")  # not secret; left as sent
    assert shown == f"/x?a=%0A%1B&t={prefix}{HIDDEN}&b=%0d"
    assert LF not in shown and ESC not in shown and chr(0x0D) not in shown


def test_a_plain_query_with_encoded_controls_is_written_as_sent() -> None:
    assert redact("/api/v1/boards?x=%0A%1B%5B31m") == "/api/v1/boards?x=%0A%1B%5B31m"


def test_raw_controls_are_escaped() -> None:
    shown = redact(f"/api/v1/boards/a{LF}b{ESC}[31m/cards")
    assert shown == "/api/v1/boards/a\\u000ab\\u001b[31m/cards"


def test_the_401_line_escapes_a_decoded_path() -> None:
    line = logging.LogRecord(
        "kaban",
        logging.INFO,
        "x",
        1,
        "kaban: write refused: no valid access token (%s) %s %s",
        ("missing", "POST", f"/api/v1/boards/a{LF}kaban: forged{ESC}[2K/cards"),
        None,
    )
    RedactTokens().filter(line)
    message = line.getMessage()
    assert LF not in message and ESC not in message
    assert "\\u000akaban: forged\\u001b[2K" in message


def test_the_access_line_escapes_its_path_and_query() -> None:
    line = record(
        '%s - "%s %s HTTP/%s" %d',
        ("127.0.0.1:1", "GET", f"/a?q=x{LF}y{ESC}z", "1.1", 200),
    )
    RedactTokens().filter(line)
    message = line.getMessage()
    assert LF not in message and ESC not in message and "200" in message


def test_a_traceback_keeps_its_line_breaks_only() -> None:
    try:
        raise ValueError(f"bad{ESC}[2K")
    except ValueError:
        exc_info = sys.exc_info()
    line = logging.LogRecord("kaban", logging.ERROR, "x", 1, "m", (), exc_info)
    RedactTokens().filter(line)
    text = logging.Formatter().format(line)
    assert ESC not in text and LF in text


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
