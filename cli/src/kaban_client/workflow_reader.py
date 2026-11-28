"""Read a workflow file's YAML text into mappings, lists and strings.

The reader walks YAML's event stream and never builds PyYAML's object tree, so
it can refuse what a workflow file never holds before anything is expanded or
resolved: anchors and aliases (they can repeat a part of the file without
limit), tags, merge keys, blocks of text, more than one document, keys that are
not text or are given twice, scalars that are neither quoted nor in the plain
form, and nesting deeper than any workflow. It follows the server's own reader
rule for rule, so a file this accepts is never refused for its form.

Every refusal names the line, as `line <n>`, and for a scalar its place, as
`lanes[0].name`.
"""

from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any

import yaml

from kaban_client.workflow_form import (
    MAX_DEPTH,
    WorkflowFileError,
    child_path,
    excerpt,
    item_path,
    may_be_plain,
)

type Node = dict[str, Any] | list[Any] | str

_QUOTE_HINT = 'a * or @previous must be in quotes, as in "*" and "@previous"'


def read_yaml(text: str) -> dict[str, Any]:
    """The one mapping a workflow file holds, or `WorkflowFileError`."""
    try:
        root = _build(yaml.parse(text, Loader=yaml.SafeLoader))
    except yaml.MarkedYAMLError as error:
        raise WorkflowFileError(f"not valid YAML ({_syntax_message(error)})") from None
    except yaml.YAMLError as error:
        raise WorkflowFileError(f"not valid YAML ({_one_line(str(error))})") from None
    if root is None:
        raise WorkflowFileError("the file holds no workflow, it is empty")
    assert isinstance(root, dict)  # a top that is not a mapping was refused
    return root


@dataclass
class _Frame:
    """A mapping or list being built, and where it is in the file."""

    path: str
    value: dict[str, Any] | list[Any]
    key: str | None = None  # in a mapping: the key read, waiting for its value
    keys: set[str] = field(default_factory=set)

    @property
    def wants_key(self) -> bool:
        return isinstance(self.value, dict) and self.key is None

    def next_path(self) -> str:
        """The place of the value that comes next."""
        if isinstance(self.value, list):
            return item_path(self.path, len(self.value))
        assert self.key is not None
        return child_path(self.path, self.key)

    def place(self, value: Node, where: str) -> None:
        """Put a finished value in: a list item, a key or a key's value."""
        if isinstance(self.value, list):
            self.value.append(value)
        elif self.key is None:
            assert isinstance(value, str)  # a key is checked when it is read
            if value in self.keys:
                raise WorkflowFileError(
                    f"{where}: {_named(self.path)} has the key {excerpt(value)} twice"
                )
            self.keys.add(value)
            self.key = value
        else:
            self.value[self.key] = value
            self.key = None


def _build(events: Iterator[yaml.Event]) -> dict[str, Any] | None:
    stack: list[_Frame] = []
    documents = 0
    root: Node | None = None
    for event in events:
        where = _line(event)
        if isinstance(event, yaml.DocumentStartEvent):
            documents += 1
            if documents > 1:
                raise WorkflowFileError(f"{where}: the file must hold one document")
        elif isinstance(event, yaml.CollectionEndEvent):
            done = stack.pop()
            if stack:
                stack[-1].place(done.value, where)
            else:
                root = done.value
        elif isinstance(event, yaml.NodeEvent):
            _refuse_features(event, where)
            if isinstance(event, yaml.ScalarEvent):
                if not stack:
                    raise WorkflowFileError(f"{where}: the workflow must be a mapping")
                top = stack[-1]
                place = (
                    f"a key of {_named(top.path)}" if top.wants_key else top.next_path()
                )
                top.place(_scalar(event, place, where), where)
            else:
                _open_collection(event, stack, where)
    assert isinstance(root, dict | None)
    return root


def _open_collection(event: yaml.NodeEvent, stack: list[_Frame], where: str) -> None:
    is_mapping = isinstance(event, yaml.MappingStartEvent)
    if not stack:
        if not is_mapping:
            raise WorkflowFileError(f"{where}: the workflow must be a mapping")
        path = ""
    else:
        if stack[-1].wants_key:
            raise WorkflowFileError(
                f"{where}: {_named(stack[-1].path)} has a key that is not text"
            )
        path = stack[-1].next_path()
    if len(stack) >= MAX_DEPTH:
        raise WorkflowFileError(
            f"{where}: nested more than {MAX_DEPTH} levels deep, which no workflow is"
        )
    stack.append(_Frame(path=path, value={} if is_mapping else []))


def _refuse_features(event: yaml.NodeEvent, where: str) -> None:
    if isinstance(event, yaml.AliasEvent):
        raise WorkflowFileError(
            f"{where}: a workflow file holds no aliases "
            f"(*{excerpt(str(event.anchor))}); {_QUOTE_HINT}"
        )
    if event.anchor is not None:
        raise WorkflowFileError(
            f"{where}: a workflow file holds no anchors (&{excerpt(event.anchor)})"
        )
    tag = getattr(event, "tag", None)
    if tag is not None:
        raise WorkflowFileError(
            f"{where}: a workflow file holds no tags ({excerpt(tag)})"
        )


def _scalar(event: yaml.ScalarEvent, place: str, where: str) -> str:
    """Every scalar is text: quoted, or plain in the safe form. `place` says
    where it is, for the message."""
    place = excerpt(place, 160)
    if event.style in ("'", '"'):
        return str(event.value)
    if event.style is not None:  # `|` or `>`
        raise WorkflowFileError(f"{where}: {place} must be in quotes, not a block")
    if event.value == "<<":
        raise WorkflowFileError(f"{where}: a workflow file holds no merge keys (<<)")
    if not may_be_plain(event.value):
        shown = excerpt(event.value) or "an empty value"
        raise WorkflowFileError(
            f"{where}: {place} must be in quotes: {shown} is not plain text in a "
            "workflow file (a letter first, then letters, digits, spaces, - _ and "
            "., and not a word such as no, yes, on, off, true, false or null)"
        )
    return str(event.value)


def _named(path: str) -> str:
    return excerpt(path, 160) or "the top"


def _line(event: yaml.Event) -> str:
    mark = event.start_mark
    return "the file" if mark is None else f"line {mark.line + 1}"


def _syntax_message(error: yaml.MarkedYAMLError) -> str:
    """YAML's own message, plus the quoting hint only when `*` or `@` caused it."""
    message = _one_line(str(error))
    if "alias" in message or "'*'" in message or "'@'" in message:
        return f"{message}; {_QUOTE_HINT}"
    return message


def _one_line(text: str) -> str:
    return excerpt(" ".join(text.split()), 400)
