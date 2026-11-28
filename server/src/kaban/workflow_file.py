"""A workflow as the text of `boards/<key>/workflow.yaml`, and back.

The file holds the definition in the request form, using only mappings, lists
and strings. With no numbers, booleans, dates or nulls in it, a YAML 1.1 reader
(PyYAML) and a YAML 1.2 reader (most other languages) read it the same way.

Reading does not build PyYAML's object tree. It reads YAML's event stream once,
from start to end, and builds plain mappings, lists and strings itself, so that
it can refuse what a workflow file never holds before it costs anything:

- anchors and aliases (`&a`, `*a`): an alias repeats a part of the file, and a
  short file of nested aliases expands to billions of values;
- tags (`!!str`, `!x`) and merge keys (`<<`);
- keys that are not text, repeated keys, and nesting deeper than any workflow;
- plain (unquoted) scalars outside a narrow, safe form (see below), which also
  rules out nulls, numbers, booleans and dates;
- a file larger than any workflow can be.

The time it takes is proportional to the file's size. What is left then goes
through `parse_workflow`, exactly as a request does.
"""

import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass, field

import yaml

from kaban.frontmatter import FileFormatError
from kaban.models import InvalidValue
from kaban.workflow import Workflow, parse_workflow, workflow_data

# The largest valid definition is about 119 KB (twenty lanes, 200 transitions
# and 100 actor names, all at their longest); twice that and more is refused
# before it is parsed.
MAX_WORKFLOW_FILE_BYTES = 262_144
# A workflow nests four levels deep (the definition, `lanes`, one lane, and so
# on down to a `by` list). Anything much deeper is not a workflow, and refusing
# it keeps every step below this bounded.
MAX_DEPTH = 16

# A plain (unquoted) scalar is allowed only in a form every YAML reader, 1.1 or
# 1.2, in any language, reads as the same string: a letter first, then letters,
# digits, spaces, hyphens, underscores and full stops, no space at the end, and
# none of the words some readers take for booleans or null. Anything else must
# be quoted, which rules out unquoted numbers, dates, nulls and `*`.
_PLAIN_OTHERS = frozenset(" -_.")
_NOT_PLAIN_WORDS = frozenset(
    {"y", "n", "yes", "no", "on", "off", "true", "false", "null"}
)
_STR_TAG = "tag:yaml.org,2002:str"
_QUOTE_HINT = 'a * or @previous must be in quotes, as in "*" and "@previous"'


def _is_letter(char: str) -> bool:
    """A character of Unicode general category L (Lu, Ll, Lt, Lm or Lo)."""
    return unicodedata.category(char).startswith("L")


def _is_digit(char: str) -> bool:
    """A character of Unicode general category Nd: not `2` superscript, not `1/2`.

    Python's `isalnum` would also accept those (category No), so it is not used.
    """
    return unicodedata.category(char) == "Nd"


def may_be_plain(value: str) -> bool:
    """True if the string may be written without quotes in a workflow file.

    The reader applies it to a plain scalar's folded value: YAML joins a plain
    scalar written over several lines with single spaces before it is judged.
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


class _Dumper(yaml.SafeDumper):
    """`SafeDumper` that quotes every string outside the plain form above."""


def _represent_str(dumper: yaml.SafeDumper, value: str) -> yaml.ScalarNode:
    if not may_be_plain(value):
        return dumper.represent_scalar(_STR_TAG, value, style='"')
    # PyYAML may still quote it, which is always allowed.
    return dumper.represent_str(value)


_Dumper.add_representer(str, _represent_str)


def workflow_to_text(workflow: Workflow) -> str:
    """The file's text: the request form, block style, keys in a fixed order."""
    text: str = yaml.dump(
        workflow_data(workflow),
        Dumper=_Dumper,
        sort_keys=False,
        allow_unicode=True,
        default_flow_style=False,
        width=10**9,
    )
    return text


def workflow_from_bytes(data: bytes) -> Workflow:
    """Read a file's bytes; anything the rules refuse raises `FileFormatError`."""
    if len(data) > MAX_WORKFLOW_FILE_BYTES:
        raise FileFormatError(
            f"the file is larger than {MAX_WORKFLOW_FILE_BYTES} bytes, which no "
            "workflow is"
        )
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        raise FileFormatError("the file is not valid UTF-8 text") from None
    return workflow_from_text(text)


def workflow_from_text(text: str) -> Workflow:
    """Read a file's text; anything the rules refuse raises `FileFormatError`."""
    if len(text.encode("utf-8", errors="surrogatepass")) > MAX_WORKFLOW_FILE_BYTES:
        raise FileFormatError(
            f"the file is larger than {MAX_WORKFLOW_FILE_BYTES} bytes, which no "
            "workflow is"
        )
    data = _read_plain_data(text)
    try:
        return parse_workflow(data)
    except InvalidValue as error:
        raise FileFormatError(str(error)) from None


# Reading the event stream


class _Refused(Exception):
    """Something a workflow file never holds; the message says what and where."""


@dataclass
class _Frame:
    """A mapping or list being built, and where it is in the file."""

    path: str
    value: dict[str, object] | list[object]
    key: str | None = None  # in a mapping: the key read, waiting for its value
    keys: set[str] = field(default_factory=set)

    def child_path(self) -> str:
        if isinstance(self.value, list):
            return f"{self.path}[{len(self.value)}]"
        return f"{self.path}.{self.key}"

    @property
    def wants_key(self) -> bool:
        return isinstance(self.value, dict) and self.key is None


def _read_plain_data(text: str) -> object:
    """The file's one document as mappings, lists, strings and nulls."""
    try:
        return _build(yaml.parse(text, Loader=yaml.SafeLoader))
    except _Refused as error:
        raise FileFormatError(str(error)) from None
    except yaml.MarkedYAMLError as error:
        raise FileFormatError(f"not valid YAML ({_syntax_message(error)})") from None
    except yaml.YAMLError as error:
        raise FileFormatError(f"not valid YAML ({_one_line(str(error))})") from None


def _build(events: Iterable[yaml.Event]) -> object:
    stack: list[_Frame] = []
    documents = 0
    root: object = None
    for event in events:
        where = _line(event)
        if isinstance(event, yaml.DocumentStartEvent):
            documents += 1
            if documents > 1:
                raise _Refused(f"{where}: the file must hold one YAML document")
            continue
        if not isinstance(event, yaml.NodeEvent):
            if isinstance(event, yaml.CollectionEndEvent):
                done = stack.pop()
                root = _place(stack, done.value, root, where)
            continue
        _refuse_node_features(event, where)
        if isinstance(event, yaml.ScalarEvent):
            path = stack[-1].child_path() if stack else "workflow"
            if stack and stack[-1].wants_key:
                path = f"{stack[-1].path} key"
            value = _scalar(event, path, where)
            root = _place(stack, value, root, where)
        elif isinstance(event, yaml.CollectionStartEvent):
            if stack and stack[-1].wants_key:
                raise _Refused(f"{where}: {stack[-1].path} has a key that is not text")
            if len(stack) >= MAX_DEPTH:
                raise _Refused(
                    f"{where}: nested more than {MAX_DEPTH} levels deep, which no "
                    "workflow is"
                )
            path = stack[-1].child_path() if stack else "workflow"
            empty: dict[str, object] | list[object] = (
                {} if isinstance(event, yaml.MappingStartEvent) else []
            )
            stack.append(_Frame(path=path, value=empty))
    return root


def _refuse_node_features(event: yaml.NodeEvent, where: str) -> None:
    if isinstance(event, yaml.AliasEvent):
        raise _Refused(
            f"{where}: a workflow file holds no aliases (*{event.anchor}); "
            f"{_QUOTE_HINT}"
        )
    if event.anchor is not None:
        raise _Refused(f"{where}: a workflow file holds no anchors (&{event.anchor})")
    tag = getattr(event, "tag", None)
    if tag is not None:
        raise _Refused(f"{where}: a workflow file holds no tags ({tag})")


def _scalar(event: yaml.ScalarEvent, path: str, where: str) -> str:
    """Every scalar is text: quoted, or plain in the safe form."""
    if event.style in ("'", '"'):
        return event.value
    if event.style is not None:  # `|` or `>`
        raise _Refused(f"{where}: {path} must be in quotes, not a block of text")
    if event.value == "<<":
        raise _Refused(f"{where}: a workflow file holds no merge keys (<<)")
    if not may_be_plain(event.value):
        shown = event.value or "an empty value"
        raise _Refused(
            f"{where}: {path} must be in quotes: {shown} is not plain text in a "
            "workflow file (a letter first, then letters, digits, spaces, - _ and "
            "., and not a word such as no, yes, on, off, true, false or null)"
        )
    return event.value


def _place(stack: list[_Frame], value: object, root: object, where: str) -> object:
    """Put a finished value into its parent; return the root (set at the top)."""
    if not stack:
        return value
    parent = stack[-1]
    if isinstance(parent.value, list):
        parent.value.append(value)
    elif parent.key is None:
        if not isinstance(value, str):
            raise _Refused(f"{where}: {parent.path} has a key that is not text")
        if value in parent.keys:
            raise _Refused(f"{where}: {parent.path} has the key {value} twice")
        parent.keys.add(value)
        parent.key = value
    else:
        parent.value[parent.key] = value
        parent.key = None
    return root


def _line(event: yaml.Event) -> str:
    mark = event.start_mark
    return "the file" if mark is None else f"line {mark.line + 1}"


def _syntax_message(error: yaml.MarkedYAMLError) -> str:
    """YAML's own message, plus the quoting hint only when `*` or `@` caused it."""
    message = _one_line(str(error))
    about_star = "alias" in message or "'*'" in message
    if about_star or "'@'" in message:
        return f"{message}; {_QUOTE_HINT}"
    return message


def _one_line(text: str) -> str:
    return " ".join(text.split())
