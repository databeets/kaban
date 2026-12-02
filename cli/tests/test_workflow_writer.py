"""Writing a definition as a workflow file, and reading it back."""

import json
import unicodedata
from pathlib import Path
from typing import Any

import pytest
import yaml

from kaban_cli.output import safe
from kaban_client.workflow_file import (
    EXAMPLES as EXAMPLE_NAMES,
)
from kaban_client.workflow_file import (
    WorkflowFileError,
    definition_from_bytes,
    definition_to_text,
    example,
)

EXAMPLES = Path(__file__).parent.parent / "src" / "kaban_client" / "examples"

DEFAULT = {
    "start": "inbox",
    "lanes": [
        {"slug": "inbox", "name": "Inbox", "kind": "queue", "display": None},
        {
            "slug": "propose",
            "name": "Propose",
            "kind": "agent",
            "display": None,
            "skill": "openspec-propose",
            "runner": "planner",
        },
        {"slug": "archive", "name": "Archive", "kind": "done", "display": "rail"},
    ],
    "transitions": [
        {"from": "inbox", "to": "propose", "by": ["owner"]},
        {"from": "*", "to": "archive", "by": ["owner", "dispatcher"]},
        {"from": "propose", "to": "@previous", "by": []},
    ],
    "actors": None,
}


def without_nulls(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: without_nulls(v) for k, v in value.items() if v is not None}
    if isinstance(value, list):
        return [without_nulls(item) for item in value]
    return value


def read_back(text: str) -> dict[str, Any]:
    return definition_from_bytes(text.encode("utf-8"))


def round_trip(definition: dict[str, Any]) -> str:
    text = definition_to_text(definition)
    assert read_back(text) == without_nulls(definition)
    # Order is kept too, which `==` on dicts does not say.
    assert json.dumps(read_back(text)) == json.dumps(without_nulls(definition))
    return text


def test_the_exact_text_of_a_small_definition() -> None:
    definition = {
        "start": "todo",
        "lanes": [
            {"slug": "todo", "name": "To do", "kind": "queue", "skill": None},
            {"slug": "done", "name": "No", "kind": "done"},
        ],
        "transitions": [{"from": "*", "to": "done", "by": ["owner", "agent"]}],
        "actors": {},
        "extra": {"list": [], "map": {"k": "v"}, "nested": [["a", "b"], []]},
    }
    assert definition_to_text(definition) == (
        "start: todo\n"
        "lanes:\n"
        "  - slug: todo\n"
        "    name: To do\n"
        "    kind: queue\n"
        "  - slug: done\n"
        '    name: "No"\n'
        "    kind: done\n"
        "transitions:\n"
        '  - from: "*"\n'
        "    to: done\n"
        "    by:\n"
        "      - owner\n"
        "      - agent\n"
        "actors: {}\n"
        "extra:\n"
        "  list: []\n"
        "  map:\n"
        "    k: v\n"
        "  nested:\n"
        "    - - a\n"
        "      - b\n"
        "    - []\n"
    )
    round_trip(definition)


@pytest.mark.parametrize("name", EXAMPLE_NAMES)
def test_examples_round_trip(name: str) -> None:
    definition = example(name)
    assert round_trip(definition)
    # The text means what the file means, to a plain YAML reader too.
    text = definition_to_text(definition)
    assert yaml.safe_load(text) == yaml.safe_load(
        (EXAMPLES / f"{name}.yaml").read_text(encoding="utf-8")
    )


def test_the_default_workflow_round_trips_and_leaves_nulls_out() -> None:
    text = round_trip(DEFAULT)
    assert "null" not in text and "display: rail" in text
    assert 'to: "@previous"' in text and "by: []" in text


def test_a_mapping_of_only_nulls_is_written_empty() -> None:
    text = round_trip({"a": {"b": None}, "c": [{"d": None}]})
    assert text == "a: {}\nc:\n  - {}\n"


def test_an_empty_definition() -> None:
    assert definition_to_text({}) == "{}\n"
    assert read_back("{}\n") == {}


# Every character the text output escapes, by asking `safe`.
ESCAPED = [chr(c) for c in range(0x110000) if safe(chr(c)) != chr(c)]


def test_every_character_the_text_output_escapes_is_written_escaped() -> None:
    assert len(ESCAPED) > 100
    for char in ESCAPED:
        text = definition_to_text({"k": f"a{char}b", f"k{char}": "v"})
        assert char not in text.replace("\n", ""), hex(ord(char))
        if 0xD800 <= ord(char) < 0xE000:
            continue  # a lone surrogate cannot be read back from a file
        assert read_back(text) == {"k": f"a{char}b", f"k{char}": "v"}, hex(ord(char))


def test_escapes_are_four_lowercase_hex_digits() -> None:
    text = definition_to_text({"k": "\x1b\u202e\ud800\ufffe\n\t\r\x85"})
    assert text == 'k: "\\u001b\\u202e\\ud800\\ufffe\\u000a\\u0009\\u000d\\u0085"\n'


def test_a_lone_surrogate_is_written_escaped() -> None:
    text = definition_to_text({"k": "\ud800"})
    assert text.isascii() and "\\ud800" in text
    assert yaml.safe_load(text) == {"k": "\ud800"}


def test_no_raw_control_or_direction_character_in_any_written_text() -> None:
    awkward = {
        "k": "In\x1b]0;x\x07\u202ebox",
        "a\u2066b": ["x\ny", "\u200f", "\u2028"],
    }
    text = definition_to_text(awkward)
    for char in text:
        assert char == "\n" or safe(char) == char
    assert read_back(text) == awkward


AWKWARD = [
    "No",
    "no",
    "NO",
    "nO",
    "Yes",
    "y",
    "Y",
    "N",
    "On",
    "OFF",
    "True",
    "FALSE",
    "Null",
    "NULL",
    "~",
    "*",
    "@previous",
    "12",
    "1.5",
    "2026-01-02",
    "0x1f",
    "a ",
    " a",
    "",
    " ",
    "a: b",
    "a #b",
    "a, b",
    "[a]",
    "{a}",
    "- a",
    "? a",
    "'a'",
    '"a"',
    "a\\b",
    "a\\nb",
    'say "hi"',
    "a'b",
    "&a",
    "!a",
    "%a",
    "|",
    ">",
    "---",
    "...",
    "<<",
    "naïve",
    "Zażółć gęślą jaźń",
    "日本語",
    "Здравствуй мир",
    "🙂 emoji",
    "a🙂b",
    "é",
    "½",
    "x²",
    "a\ufeffb",
    "\ufeffa",
    "a b",
    "aé",
]


@pytest.mark.parametrize("text", AWKWARD, ids=[ascii(t) for t in AWKWARD])
def test_awkward_strings_survive_as_values_and_as_keys(text: str) -> None:
    definition = {"k": text, text: "v", "list": [text], "map": {text: [text]}}
    round_trip(definition)


def test_words_that_are_not_plain_are_quoted_and_others_are_not() -> None:
    text = definition_to_text({"a": "No", "b": "12", "c": "*", "d": "Plain words"})
    assert text == 'a: "No"\nb: "12"\nc: "*"\nd: Plain words\n'


def test_accents_and_emoji_are_kept_raw() -> None:
    text = definition_to_text({"k": "naïve 🙂 日本語 ½"})
    assert "naïve 🙂 日本語 ½" in text


def test_a_plain_string_follows_the_same_rule_as_the_reader() -> None:
    for char in map(chr, range(0x3000)):
        if unicodedata.category(char) == "Cs":
            continue
        value = f"a{char}b"
        if safe(char) != char:
            continue
        round_trip({"k": value})


@pytest.mark.parametrize(
    ("definition", "path", "shown"),
    [
        ({"a": 2}, "a", "2"),
        ({"a": True}, "a", "true"),
        ({"a": False}, "a", "false"),
        ({"a": 1.5}, "a", "1.5"),
        ({"zz": ["a", None]}, "zz[1]", "null"),
        ({"aging": {"approve": {"stuck_after": 2}}}, "aging.approve.stuck_after", "2"),
        ({"lanes": [{"slug": "x", "n": [[1]]}]}, "lanes[0].n[0][0]", "1"),
    ],
)
def test_what_the_form_cannot_hold_names_its_place(
    definition: dict[str, Any], path: str, shown: str
) -> None:
    with pytest.raises(WorkflowFileError) as caught:
        definition_to_text(definition)
    assert f"{path} = {shown}" in str(caught.value)


def test_nesting_deeper_than_the_reader_allows_is_refused() -> None:
    value: Any = "x"
    for _ in range(40):
        value = [value]
    with pytest.raises(WorkflowFileError, match="nested"):
        definition_to_text({"a": value})
