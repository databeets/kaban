"""The shipped example workflows the client carries."""

from pathlib import Path

import pytest
import yaml

from kaban_client.workflow_file import EXAMPLES, WorkflowFileError, example

SHIPPED = Path(__file__).parent.parent / "src" / "kaban_client" / "examples"
REPOSITORY = Path(__file__).parent.parent.parent / "examples" / "workflows"


def test_the_names_are_the_shipped_examples() -> None:
    assert EXAMPLES == (
        "factory",
        "document-review",
        "amy",
        "reviews",
        "writing",
        "incidents",
        "projects",
        "personal",
    )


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


def test_context_factory_examples_have_expected_lanes_and_outcomes() -> None:
    amy = example("amy")
    assert amy["start"] == "inbox"
    assert [lane["slug"] for lane in amy["lanes"]] == [
        "inbox",
        "triage",
        "decide",
        "create",
        "waiting",
        "needs-input",
        "done",
    ]
    create = next(lane for lane in amy["lanes"] if lane["slug"] == "create")
    assert create == {
        "slug": "create",
        "name": "Create",
        "kind": "agent",
        "skill": "amy-create",
        "runner": "amy-worker",
    }
    assert amy["outcomes"] == {
        "triage": {
            "done": "decide",
            "needs-input": "needs-input",
            "failed": "needs-input",
        },
        "create": {
            "done": "done",
            "needs-input": "needs-input",
            "failed": "needs-input",
        },
    }
    assert {"from": "inbox", "to": "triage", "by": ["owner", "agent"]} in amy[
        "transitions"
    ]
    assert {"from": "inbox", "to": "needs-input", "by": ["owner", "agent"]} in amy[
        "transitions"
    ]
    assert {"from": "decide", "to": "create", "by": ["owner"]} in amy["transitions"]
    assert {"from": "create", "to": "done", "by": ["dispatcher"]} in amy["transitions"]
    assert {"from": "create", "to": "needs-input", "by": ["dispatcher"]} in amy[
        "transitions"
    ]
    assert {"from": "create", "to": "decide", "by": ["owner"]} in amy["transitions"]
    assert {"from": "needs-input", "to": "create", "by": ["owner"]} in amy[
        "transitions"
    ]
    assert amy["actors"] == {"owner": ["owner"], "dispatcher": ["dispatcher"]}

    reviews = example("reviews")
    assert reviews["start"] == "inbox"
    assert [lane["slug"] for lane in reviews["lanes"]] == [
        "backlog",
        "inbox",
        "brief",
        "critique",
        "review",
        "waiting",
        "needs-input",
        "done",
    ]
    assert reviews["outcomes"] == {
        "brief": {
            "done": "critique",
            "needs-input": "needs-input",
            "failed": "needs-input",
        },
        "critique": {
            "done": "review",
            "needs-input": "needs-input",
            "failed": "needs-input",
        },
    }

    writing = example("writing")
    assert writing["start"] == "ideas"
    assert [lane["slug"] for lane in writing["lanes"]] == [
        "ideas",
        "scaffold",
        "red-team",
        "refine",
        "translate",
        "needs-input",
        "done",
    ]
    assert writing["outcomes"] == {
        "scaffold": {
            "done": "red-team",
            "needs-input": "needs-input",
            "failed": "needs-input",
        },
        "red-team": {
            "done": "refine",
            "needs-input": "needs-input",
            "failed": "needs-input",
        },
        "translate": {
            "done": "done",
            "needs-input": "needs-input",
            "failed": "needs-input",
        },
    }

    incidents = example("incidents")
    assert incidents["start"] == "active"
    assert [lane["slug"] for lane in incidents["lanes"]] == [
        "active",
        "synthesize",
        "observe",
        "audit",
        "follow-up",
        "needs-input",
        "done",
    ]
    assert incidents["outcomes"] == {
        "synthesize": {
            "done": "observe",
            "needs-input": "needs-input",
            "failed": "needs-input",
        },
        "audit": {
            "done": "follow-up",
            "needs-input": "needs-input",
            "failed": "needs-input",
        },
    }

    projects = example("projects")
    assert projects["start"] == "planned"
    assert [lane["slug"] for lane in projects["lanes"]] == [
        "backlog",
        "planned",
        "plan",
        "in-progress",
        "waiting",
        "check-in",
        "review",
        "needs-input",
        "done",
    ]
    assert projects["outcomes"] == {
        "plan": {
            "done": "review",
            "needs-input": "needs-input",
            "failed": "needs-input",
        },
        "check-in": {
            "done": "review",
            "needs-input": "needs-input",
            "failed": "needs-input",
        },
    }


def test_personal_example_has_expected_lanes_and_transitions() -> None:
    personal = example("personal")
    assert personal["start"] == "inbox"
    assert personal["lanes"] == [
        {"slug": "inbox", "name": "Inbox", "kind": "queue"},
        {"slug": "backlog", "name": "Backlog", "kind": "queue"},
        {"slug": "up-next", "name": "Up Next", "kind": "queue"},
        {"slug": "in-progress", "name": "In Progress", "kind": "queue"},
        {"slug": "waiting", "name": "Waiting", "kind": "waiting"},
        {"slug": "done", "name": "Done", "kind": "done", "display": "rail"},
    ]
    assert personal["transitions"] == [
        {"from": "*", "to": "inbox", "by": ["owner"]},
        {"from": "*", "to": "backlog", "by": ["owner"]},
        {"from": "*", "to": "up-next", "by": ["owner"]},
        {"from": "*", "to": "in-progress", "by": ["owner"]},
        {"from": "*", "to": "waiting", "by": ["owner"]},
        {"from": "*", "to": "done", "by": ["owner"]},
        {"from": "inbox", "to": "backlog", "by": ["agent"]},
        {"from": "inbox", "to": "up-next", "by": ["agent"]},
    ]
    assert personal["actors"] == {"owner": ["owner"]}
    assert "outcomes" not in personal


@pytest.mark.parametrize("name", ["Factory", "kanban", "", "factory.yaml", "../x"])
def test_any_other_name_is_refused_naming_all_examples(name: str) -> None:
    with pytest.raises(WorkflowFileError) as caught:
        example(name)
    for shipped in EXAMPLES:
        assert shipped in str(caught.value)


@pytest.mark.parametrize("name", EXAMPLES)
def test_each_copy_equals_the_repository_file_byte_for_byte(name: str) -> None:
    original = REPOSITORY / f"{name}.yaml"
    if not original.exists():
        pytest.skip(f"{original.name} is not here: the repository folder is absent")
    assert (SHIPPED / f"{name}.yaml").read_bytes() == original.read_bytes()
