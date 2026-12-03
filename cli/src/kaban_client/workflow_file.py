"""Workflow files: read a source's bytes into a definition, write a definition
as the text of a file, and the example workflows the client carries.

A definition is a JSON object, kept whole and in order: the client does not know
its keys, and the server judges it. A file is YAML in the strict form the
server's own file has (`workflow_reader`), or JSON of the same shape. The writer
(`workflow_writer`) prints YAML that this reader takes back unchanged.
"""

import json
from importlib import resources
from typing import Any

from kaban_client.workflow_form import (
    MAX_FILE_BYTES,
    MAX_JSON_DEPTH,
    WorkflowFileError,
    excerpt,
)
from kaban_client.workflow_reader import read_yaml
from kaban_client.workflow_writer import definition_to_text

__all__ = [
    "EXAMPLES",
    "MAX_FILE_BYTES",
    "WorkflowFileError",
    "definition_from_bytes",
    "definition_to_text",
    "example",
]

# The workflows the client ships, by name (files in the `examples` folder).
EXAMPLES = (
    "factory",
    "document-review",
    "amy",
    "reviews",
    "writing",
    "incidents",
    "projects",
    "personal",
)

_JSON_SPACE = " \t\r\n"
_BYTE_ORDER_MARK = "\ufeff"
# A JSON integer of more digits than this cannot be held exactly as written.
MAX_JSON_INTEGER_DIGITS = 400


class _RefusedJson(Exception):
    """JSON that is JSON but not a workflow: a repeated key, `NaN`, an infinity."""


def definition_from_bytes(raw: bytes) -> dict[str, Any]:
    """The definition in a source's bytes, or `WorkflowFileError`.

    A source whose first character other than white space is `{` is JSON and
    never YAML: every JSON value it holds is kept, and anything wrong with it as
    JSON is refused. Anything else is read as YAML in the strict form.
    """
    if len(raw) > MAX_FILE_BYTES:
        raise WorkflowFileError(
            f"the file is larger than {MAX_FILE_BYTES} bytes, which no workflow is"
        )
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise WorkflowFileError("the file is not valid UTF-8 text") from None
    # A byte order mark at the very start is not part of the text: JSON saved
    # with one is still JSON.
    unmarked = text.removeprefix(_BYTE_ORDER_MARK)
    if unmarked.lstrip(_JSON_SPACE)[:1] == "{":
        definition = _json_object(unmarked)
    else:
        definition = read_yaml(text)
    _check_sendable(definition)
    return definition


def _json_object(text: str) -> dict[str, Any]:
    """The JSON object in `text`, or `WorkflowFileError`."""
    try:
        value = json.loads(
            text,
            object_pairs_hook=_no_repeats,
            parse_int=_whole,
            parse_float=_finite,
            parse_constant=_no_constant,
        )
    except _RefusedJson as error:
        raise WorkflowFileError(f"not a workflow in JSON: {error}") from None
    except RecursionError:
        raise WorkflowFileError("the JSON is nested too deeply") from None
    except json.JSONDecodeError as error:
        raise WorkflowFileError(
            f"not valid JSON ({error.msg} at line {error.lineno}, "
            f"column {error.colno}); a file that starts with {{ is read as JSON"
        ) from None
    except ValueError:
        raise WorkflowFileError("not valid JSON") from None
    assert isinstance(value, dict)  # it starts with {
    _check_depth(value)
    return value


def _check_depth(root: dict[str, Any]) -> None:
    """Nested more than `MAX_JSON_DEPTH` levels is refused. Walked with a list
    rather than by recursion, so the walk itself cannot run out of stack."""
    pending: list[tuple[Any, int]] = [(root, 1)]
    while pending:
        value, depth = pending.pop()
        if not isinstance(value, dict | list):
            continue
        if depth > MAX_JSON_DEPTH:
            raise WorkflowFileError(
                f"the JSON is nested more than {MAX_JSON_DEPTH} levels deep, "
                "which no workflow is"
            )
        children = value.values() if isinstance(value, dict) else value
        pending.extend((child, depth + 1) for child in children)


def _no_repeats(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise _RefusedJson(f"the key {excerpt(key)} is given twice in one object")
        result[key] = value
    return result


def _whole(text: str) -> int:
    if len(text.lstrip("-")) > MAX_JSON_INTEGER_DIGITS:
        raise _RefusedJson(
            f"the integer {excerpt(text, 20)} has more than "
            f"{MAX_JSON_INTEGER_DIGITS} digits"
        )
    return int(text)


def _finite(text: str) -> float:
    value = float(text)
    if value in (float("inf"), float("-inf")):
        raise _RefusedJson(f"{excerpt(text, 20)} is outside the range of a number")
    return value


def _no_constant(name: str) -> Any:
    raise _RefusedJson(f"{name} is not JSON")


def _check_sendable(definition: dict[str, Any]) -> None:
    """Text with a lone surrogate (from an escape such as `\\ud800`) is no text
    that can be sent, and would stop the request on its way out."""
    try:
        json.dumps(definition, ensure_ascii=False).encode("utf-8")
    except UnicodeEncodeError:
        raise WorkflowFileError(
            "the file holds an escape that is not a character (a lone surrogate)"
        ) from None


def example(name: str) -> dict[str, Any]:
    """The definition of a shipped example."""
    if name not in EXAMPLES:
        names = ", ".join(EXAMPLES[:-1]) + f" and {EXAMPLES[-1]}"
        raise WorkflowFileError(
            f"unknown example {excerpt(name)!r}; the examples are {names}"
        )
    raw = resources.files("kaban_client").joinpath("examples", f"{name}.yaml")
    return definition_from_bytes(raw.read_bytes())
