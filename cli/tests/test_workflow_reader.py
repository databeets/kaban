"""Reading a workflow file: the strict YAML form, and what is refused."""

from pathlib import Path

import pytest
import yaml

from kaban_client.workflow_file import (
    MAX_FILE_BYTES,
    WorkflowFileError,
    definition_from_bytes,
)

EXAMPLES = Path(__file__).parent.parent / "src" / "kaban_client" / "examples"
REVIEW = (EXAMPLES / "document-review.yaml").read_text(encoding="utf-8")
FACTORY = (EXAMPLES / "factory.yaml").read_text(encoding="utf-8")


def read(text: str) -> dict[str, object]:
    return definition_from_bytes(text.encode("utf-8"))


def with_line(number: int, *replacement: str, text: str = REVIEW) -> str:
    """The text with line `number` (counted from 1) replaced."""
    lines = text.split("\n")
    lines[number - 1 : number] = list(replacement)
    return "\n".join(lines)


def refusal(text: str) -> str:
    with pytest.raises(WorkflowFileError) as caught:
        read(text)
    return str(caught.value)


@pytest.mark.parametrize("text", [REVIEW, FACTORY])
def test_examples_read_as_a_plain_yaml_load_does(text: str) -> None:
    assert read(text) == yaml.safe_load(text)


def test_examples_have_the_line_4_the_scenarios_name() -> None:
    assert REVIEW.split("\n")[3] == "    name: Drafted"
    assert REVIEW.split("\n")[6] == "    name: Open for comment"


def test_flow_style_and_comments_are_accepted_and_order_is_kept() -> None:
    text = "# a comment\nzz: [x, 'Y z']  # more\nstart: {a: b}\nlanes: []\n"
    definition = read(text)
    assert definition == {"zz": ["x", "Y z"], "start": {"a": "b"}, "lanes": []}
    assert list(definition) == ["zz", "start", "lanes"]


def test_a_flow_mapping_not_at_the_start_of_the_file_is_yaml() -> None:
    assert read("a: {start: todo, lanes: [{slug: todo}]}") == {
        "a": {"start": "todo", "lanes": [{"slug": "todo"}]}
    }


def test_quoted_words_are_text() -> None:
    assert read('a: "off"\nb: \'12\'\nc: "*"\n') == {"a": "off", "b": "12", "c": "*"}


def test_yaml_escapes_in_double_quotes_are_read() -> None:
    assert read('a: "x\\u202ey\\x41\\n"\n') == {"a": "x\u202eyA\n"}


def test_a_byte_order_mark_is_accepted() -> None:
    assert read("\ufeffa: b\n") == {"a": "b"}


def test_non_ascii_letters_may_be_plain() -> None:
    assert read("naïve: Zażółć gęślą jaźń 12\n") == {"naïve": "Zażółć gęślą jaźń 12"}


@pytest.mark.parametrize(
    ("text", "line", "path"),
    [
        (with_line(4, "    name: off"), 4, "lanes[0].name"),
        (with_line(4, "    name: No"), 4, "lanes[0].name"),
        (with_line(4, "    name: y"), 4, "lanes[0].name"),
        (with_line(4, "    name: null"), 4, "lanes[0].name"),
        (with_line(4, "    name: 12"), 4, "lanes[0].name"),
        (with_line(4, "    name: Half \u00bd"), 4, "lanes[0].name"),
        (with_line(1, "start: null"), 1, "start"),
        (with_line(1, "12: x"), 1, "a key of the top"),
        (with_line(2, "lanes:", "  - slug:"), 3, "lanes[0].slug"),
        ("a: [x, 12]\n", 1, "a[1]"),
        ("a:\n  b: [x, true]\n", 2, "a.b[1]"),
    ],
)
def test_unquoted_words_are_refused_with_line_and_place(
    text: str, line: int | None, path: str | None
) -> None:
    message = refusal(text)
    if line is not None:
        assert f"line {line}" in message
    if path is not None:
        assert path in message


def test_a_trailing_space_unquoted_cannot_be_written_but_is_not_kept() -> None:
    # YAML itself drops the trailing space of a plain scalar, so it is the
    # quoted form that holds one, and that is accepted.
    assert read('a: "x "\n') == {"a": "x "}


def test_anchors_and_aliases() -> None:
    anchored = with_line(4, "    name: &n Drafted")
    assert "line 4" in refusal(anchored)
    assert "anchor" in refusal(anchored)
    both = with_line(7, "    name: *n", text=anchored)
    assert "line 4" in refusal(both)
    alias_only = with_line(7, "    name: *n")
    assert "line 7" in refusal(alias_only) or "alias" in refusal(alias_only)


def test_tags_merge_keys_and_blocks() -> None:
    assert "line 4" in refusal(with_line(4, "    name: !!str Drafted"))
    assert "tag" in refusal(with_line(4, "    name: !!str Drafted"))
    assert "line 4" in refusal(with_line(4, "    <<: {name: Drafted}"))
    assert "merge" in refusal(with_line(4, "    <<: {name: Drafted}"))
    for block in ("|", ">"):
        message = refusal(with_line(4, f"    name: {block}", "      Drafted"))
        assert "line 4" in message and "lanes[0].name" in message


def test_a_key_given_twice() -> None:
    message = refusal(with_line(4, "    name: Drafted", "    name: Again"))
    assert "line 5" in message and "name" in message
    assert "lanes[0]" in message


def test_two_documents() -> None:
    message = refusal(REVIEW + "---\n" + FACTORY)
    assert "line" in message and "one document" in message


def test_a_key_that_is_not_text() -> None:
    assert "line 1" in refusal("? [a, b]\n: c\n")
    assert "line 1" in refusal("{[a]: b}\n")


def test_nesting_deeper_than_sixteen_levels() -> None:
    deep = (
        "a:\n" + "".join("  " * i + "b:\n" for i in range(1, 16)) + "  " * 16 + "c: d"
    )
    assert "nested" in refusal(deep)
    shallow = (
        "a:\n" + "".join("  " * i + "b:\n" for i in range(1, 14)) + "  " * 14 + "c: d"
    )
    assert read(shallow)


@pytest.mark.parametrize("text", ["", "   \n", "# nothing\n"])
def test_an_empty_document(text: str) -> None:
    assert "empty" in refusal(text)


@pytest.mark.parametrize("text", ["- a\n- b\n", "todo\n", "[a, b]\n", '"x"\n'])
def test_a_top_that_is_not_a_mapping(text: str) -> None:
    assert "mapping" in refusal(text)


def test_syntax_errors_name_the_line() -> None:
    message = refusal("a: b\nc: [d\ne: f\n")
    assert "not valid YAML" in message and "line" in message
    assert "\n" not in message


def test_a_stray_star_gets_the_quoting_hint_and_a_line() -> None:
    message = refusal("a: b\nc: *\nd: e\n")
    assert '"*"' in message and "line 2" in message


def test_not_utf8() -> None:
    with pytest.raises(WorkflowFileError, match="UTF-8"):
        definition_from_bytes(b"\xff\xfe")


def test_the_size_limit_is_in_bytes() -> None:
    base = "a: b\n"
    at = base + "#" * (MAX_FILE_BYTES - len(base) - 1) + "\n"
    assert len(at.encode()) == MAX_FILE_BYTES
    assert read(at) == {"a": "b"}
    assert "larger" in refusal(at + "#")


def test_a_lone_surrogate_escape_cannot_be_sent() -> None:
    assert "surrogate" in refusal('a: "\\ud800"\n')


def test_an_unquoted_at_sign_gets_the_quoting_hint() -> None:
    message = refusal("a: b\nto: @previous\n")
    assert "line 2" in message and '"@previous"' in message
