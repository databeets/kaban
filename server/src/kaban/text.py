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


# Characters that could rewrite a terminal or a log line, or the order of the text:
# control characters (line breaks and ESC included), the direction embeddings,
# overrides, isolates and marks, and the line and paragraph separators.
_UNSAFE_OUTPUT = frozenset(range(0x20)) | frozenset(range(0x7F, 0xA0))
_UNSAFE_OUTPUT |= frozenset(range(0x202A, 0x202F)) | frozenset(range(0x2066, 0x206A))
_UNSAFE_OUTPUT |= frozenset({0x200E, 0x200F, 0x061C, 0x2028, 0x2029})


def escape_for_output(text: str, keep: str = "") -> str:
    """The text with each unsafe character, and each lone surrogate, written as a
    backslash, `u` and four hexadecimal digits (an ESC becomes `\\u001b`), except
    the characters in `keep`."""
    return "".join(
        f"\\u{ord(char):04x}"
        if char not in keep
        and (ord(char) in _UNSAFE_OUTPUT or 0xD800 <= ord(char) <= 0xDFFF)
        else char
        for char in text
    )
