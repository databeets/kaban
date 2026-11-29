"""The two example workflows the client carries."""

from pathlib import Path

import pytest
import yaml

from kaban_client.workflow_file import EXAMPLES, WorkflowFileError, example

SHIPPED = Path(__file__).parent.parent / "src" / "kaban_client" / "examples"
REPOSITORY = Path(__file__).parent.parent.parent / "examples" / "workflows"


def test_the_names_are_the_two_examples() -> None:
    assert EXAMPLES == ("factory", "document-review")


@pytest.mark.parametrize("name", EXAMPLES)
def test_each_example_reads_as_a_plain_yaml_load_does(name: str) -> None:
    text = (SHIPPED / f"{name}.yaml").read_text(encoding="utf-8")
    assert example(name) == yaml.safe_load(text)


def test_the_examples_are_the_ones_the_scenarios_name() -> None:
    factory = example("factory")
    assert factory["start"] == "inbox"
    assert [lane["slug"] for lane in factory["lanes"]] == [
        "backlog",
        "inbox",
        "propose",
        "approve",
        "implement",
        "verify",
        "land",
        "needs-input",
        "archive",
    ]
    land = next(lane for lane in factory["lanes"] if lane["slug"] == "land")
    assert land == {
        "slug": "land",
        "name": "Land",
        "kind": "agent",
        "skill": "kaban-land",
        "runner": "lander",
    }
    assert factory["outcomes"]["land"] == {
        "done": "archive",
        "needs-input": "needs-input",
        "failed": "needs-input",
    }
    assert example("document-review")["start"] == "drafted"


@pytest.mark.parametrize("name", ["Factory", "kanban", "", "factory.yaml", "../x"])
def test_any_other_name_is_refused_naming_both(name: str) -> None:
    with pytest.raises(WorkflowFileError) as caught:
        example(name)
    assert "factory" in str(caught.value)
    assert "document-review" in str(caught.value)


@pytest.mark.parametrize("name", EXAMPLES)
def test_each_copy_equals_the_repository_file_byte_for_byte(name: str) -> None:
    original = REPOSITORY / f"{name}.yaml"
    if not original.exists():
        pytest.skip(f"{original.name} is not here: the repository folder is absent")
    assert (SHIPPED / f"{name}.yaml").read_bytes() == original.read_bytes()
