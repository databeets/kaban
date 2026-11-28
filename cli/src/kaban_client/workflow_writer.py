"""Write a definition as the text of a workflow file.

The output is a small fixed subset of YAML that the reader of this package, and
the server's, read back as the same definition (without its nulls):

- block style, two spaces per level; a list item that is a mapping starts on
  its `- ` line; an empty mapping is `{}` and an empty list `[]`;
- keys and items in the order given, an object key holding `null` left out;
- a string plain when `may_be_plain` allows it, else in double quotes, where
  every character that could rewrite a terminal or reorder a line, and every
  character YAML may not hold, is written as `\\u` and four hex digits, so no
  raw control or direction character is ever printed.

Numbers, `true`, `false` and a `null` in a list have no place in the form and
raise `WorkflowFileError` naming where they are.
"""

import json
from typing import Any

from kaban_client.workflow_form import (
    MAX_DEPTH,
    MAX_KEY_CHARS,
    WorkflowFileError,
    child_path,
    excerpt,
    item_path,
    may_be_plain,
)

_INDENT = "  "

# What the command line's text output escapes (`kaban_cli.output.safe`): the
# control characters, the direction embeddings, overrides and isolates, the
# direction marks and the line and paragraph separators. The client's tests
# check this list against `safe`, character by character.
_ESCAPED = set(range(0x20)) | set(range(0x7F, 0xA0))
_ESCAPED |= set(range(0x202A, 0x202F)) | set(range(0x2066, 0x206A))
_ESCAPED |= {0x200E, 0x200F, 0x061C, 0x2028, 0x2029}
# YAML may not hold these raw: the surrogates, U+FFFE and U+FFFF.
_ESCAPED |= set(range(0xD800, 0xE000)) | {0xFFFE, 0xFFFF}


def definition_to_text(definition: dict[str, Any]) -> str:
    """The workflow file's text for a definition as the API answers it."""
    cleaned = _clean(definition, "", 0)
    assert isinstance(cleaned, dict)
    if not cleaned:
        return "{}\n"
    return "\n".join(_block(cleaned, 0)) + "\n"


def _clean(value: Any, path: str, depth: int) -> dict[str, Any] | list[Any] | str:
    """The value without its null object keys, or the refusal of what the form
    cannot hold."""
    if isinstance(value, str):
        return value
    if depth >= MAX_DEPTH:
        raise WorkflowFileError(
            f"the workflow is nested more than {MAX_DEPTH} levels deep at "
            f"{excerpt(path) or 'the top'}"
        )
    if isinstance(value, dict):
        return {
            key: _clean(item, child_path(path, key), depth + 1)
            for key, item in value.items()
            if item is not None
        }
    if isinstance(value, list):
        return [
            _clean(item, item_path(path, index), depth + 1)
            for index, item in enumerate(value)
        ]
    shown = excerpt(json.dumps(value))
    raise WorkflowFileError(
        f"the workflow holds {excerpt(path)} = {shown}, which a workflow file "
        "cannot hold"
    )


def _block(value: dict[str, Any] | list[Any], indent: int) -> list[str]:
    """The lines of a non-empty mapping or list whose entries sit at `indent`."""
    pad = _INDENT * indent
    lines: list[str] = []
    if isinstance(value, dict):
        for key, item in value.items():
            head = f"{pad}{_key(key)}:"
            if isinstance(item, str):
                lines.append(f"{head} {_text(item)}")
            elif not item:
                lines.append(f"{head} {_empty(item)}")
            else:
                lines.append(head)
                lines.extend(_block(item, indent + 1))
        return lines
    for item in value:
        if isinstance(item, str):
            lines.append(f"{pad}- {_text(item)}")
        elif not item:
            lines.append(f"{pad}- {_empty(item)}")
        else:
            # The item's first line shares the line of its dash.
            inner = _block(item, indent + 1)
            lines.append(f"{pad}- " + inner[0][len(pad) + len(_INDENT) :])
            lines.extend(inner[1:])
    return lines


def _empty(value: dict[str, Any] | list[Any]) -> str:
    return "{}" if isinstance(value, dict) else "[]"


def _key(value: str) -> str:
    """A key as written. The YAML library does not read a simple key back once
    it is longer than about 1,024 characters, so a longer one is refused here
    rather than printed as text that `workflow replace` would then refuse."""
    written = _text(value)
    if len(written) > MAX_KEY_CHARS:
        raise WorkflowFileError(
            f"the workflow holds a key of {len(written)} characters (written), "
            f"more than the {MAX_KEY_CHARS} a workflow file can hold: "
            f"{excerpt(written)}"
        )
    return written


def _text(value: str) -> str:
    """A string as a YAML scalar: plain if allowed, else double-quoted."""
    if may_be_plain(value):
        return value
    return '"' + "".join(_quoted(char) for char in value) + '"'


def _quoted(char: str) -> str:
    if char == '"' or char == "\\":
        return "\\" + char
    code = ord(char)
    return f"\\u{code:04x}" if code in _ESCAPED else char
