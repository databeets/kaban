"""The character rules for strings that come from clients. No Pydantic here."""

import unicodedata

LINE_SEPARATORS = "\u2028\u2029"
BODY_CONTROLS = "\t\n\r"


def check_text(value: str, *, multiline: bool = False) -> str:
    """Return the text if it is clean, or raise ValueError.

    Refused: a lone surrogate, and any control character (category Cc: U+0000 to
    U+001F and U+007F to U+009F, which covers LF, CR and U+0085). Single-line text
    also refuses U+2028 and U+2029. Multi-line text (a card body) may hold tab, LF
    and CR. Format characters such as U+200D pass.
    """
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        raise ValueError("must be valid Unicode text") from None
    for char in value:
        if multiline and char in BODY_CONTROLS:
            continue
        if char in LINE_SEPARATORS and not multiline:
            raise ValueError("must be a single line")
        if unicodedata.category(char) == "Cc":
            if char in "\n\r":
                raise ValueError("must be a single line")
            raise ValueError("must not contain control characters")
    return value


def check_single_line(value: str) -> str:
    """A title or name: clean, single-line and not blank."""
    check_text(value)
    if not value.strip():
        raise ValueError("must not be blank")
    return value


def check_line(value: str) -> str:
    """Any single-line string: clean, but it may be empty."""
    return check_text(value)


def check_body(value: str) -> str:
    """A card body: clean, with tabs and line breaks allowed."""
    return check_text(value, multiline=True)
