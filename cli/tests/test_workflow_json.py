"""A workflow file in JSON, and the choice between JSON and YAML."""

import json

import pytest

from kaban_client.workflow_file import WorkflowFileError, definition_from_bytes


def read(text: str) -> dict[str, object]:
    return definition_from_bytes(text.encode("utf-8"))


def test_json_values_pass_through_unchanged_and_in_order() -> None:
    text = (
        '{"zz": null, "n": [1, 2.5, -3e2, true, false, null], '
        '"s": {"b": "x", "a": "Y z"}, "e": {}, "l": []}'
    )
    definition = read(text)
    assert definition == json.loads(text)
    assert list(definition) == ["zz", "n", "s", "e", "l"]
    assert list(definition["s"]) == ["b", "a"]  # type: ignore[call-overload]
    assert definition["n"] == [1, 2.5, -300.0, True, False, None]


def test_json_with_leading_white_space_is_json() -> None:
    assert read(' \n\t{"a": null}\n') == {"a": None}


def test_a_json_key_given_twice_is_refused() -> None:
    with pytest.raises(WorkflowFileError, match="twice"):
        read('{"start": "a", "start": "b", "lanes": []}')
    with pytest.raises(WorkflowFileError, match="twice"):
        read('{"a": {"b": 1, "b": 2}}')


@pytest.mark.parametrize("constant", ["NaN", "Infinity", "-Infinity", "1e999"])
def test_json_constants_are_refused(constant: str) -> None:
    with pytest.raises(WorkflowFileError):
        read('{"start": "a", "lanes": [], "n": ' + constant + "}")


def test_a_json_array_at_the_top_is_refused() -> None:
    with pytest.raises(WorkflowFileError, match="mapping"):
        read('[{"a": 1}]')


def test_a_brace_first_file_that_is_yaml_but_not_json_is_refused() -> None:
    for text in (
        "{start: todo, lanes: [{slug: todo}]}",
        '{"start": "a", "lanes": [], "n": NaN}',
        "  \n{'a': 'b'}",
        '{"a": ',
        '{"a": 1} trailing',
    ):
        with pytest.raises(WorkflowFileError, match="not valid JSON|not a workflow"):
            read(text)


def test_the_json_refusal_gives_the_position() -> None:
    with pytest.raises(WorkflowFileError, match=r"line 2, column"):
        read('{"a": 1,\n  b: 2}')


def test_json_with_a_lone_surrogate_escape_is_refused() -> None:
    with pytest.raises(WorkflowFileError, match="surrogate"):
        read('{"a": "\\ud800"}')


def test_a_huge_integer_is_not_a_crash() -> None:
    with pytest.raises(WorkflowFileError):
        read('{"a": ' + "9" * 20_000 + "}")
