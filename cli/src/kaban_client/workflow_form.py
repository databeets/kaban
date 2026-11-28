"""The rules every workflow file follows, shared by its reader and its writer.

The form is the one of the `board-workflows` spec ("Workflow file form" and
"Plain scalars in a workflow file"): mappings, lists and strings only, and a
string written without quotes only when every YAML reader would read it as the
same text.
"""

import unicodedata

# The largest file the server reads, so the largest the client reads.
MAX_FILE_BYTES = 262_144
# A workflow nests four levels deep; anything much deeper is not one.
MAX_DEPTH = 16

_PLAIN_OTHERS = frozenset(" -_.")
# Words that some readers take for a boolean or a null.
_NOT_PLAIN_WORDS = frozenset(
    {"y", "n", "yes", "no", "on", "off", "true", "false", "null"}
)


class WorkflowFileError(Exception):
    """A workflow cannot be read from, or written as, a workflow file.

    The message says what and, when it is known, where (`line 4`, `lanes[0].name`).
    """


def may_be_plain(value: str) -> bool:
    """True if the string may be written without quotes in a workflow file.

    A letter first (Unicode category L), then letters, digits (category Nd),
    spaces, `-`, `_` and `.`; no space at the end; and none of the words in
    `_NOT_PLAIN_WORDS` in any letter case.
    """
    return (
        value != ""
        and _is_letter(value[0])
        and all(
            _is_letter(char) or _is_digit(char) or char in _PLAIN_OTHERS
            for char in value
        )
        and not value.endswith(" ")
        and value.lower() not in _NOT_PLAIN_WORDS
    )


def _is_letter(char: str) -> bool:
    return unicodedata.category(char).startswith("L")


def _is_digit(char: str) -> bool:
    """Category Nd only: not a superscript two, not a vulgar fraction."""
    return unicodedata.category(char) == "Nd"


def child_path(path: str, key: str) -> str:
    """The place of a mapping's value: `lanes`, then `lanes[0]`, then
    `lanes[0].name`. The top has the empty path."""
    return f"{path}.{key}" if path else key


def item_path(path: str, index: int) -> str:
    return f"{path}[{index}]"
