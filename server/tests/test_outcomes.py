"""Outcomes in a workflow: parsing, the two forms, storage, the API and examples."""

import copy
import json
import sqlite3
from pathlib import Path
from typing import Any

import pytest
import yaml
from fastapi.testclient import TestClient

from kaban.models import InvalidValue, StoreError
from kaban.sqlite_store import DB_FILE, SqliteStore
from kaban.workflow import (
    DEFAULT_WORKFLOW,
    MoveCheck,
    parse_workflow,
    workflow_data,
    workflow_json,
)
from tests.helpers import OWNER, build_app
from tests.process_helpers import base_env, start_fails
from tests.workflow_helpers import (
    DOCUMENT_REVIEW_FILE,
    FACTORY_FILE,
    document_review,
    factory,
)

FACTORY_OUTCOMES = {
    "propose": {
        "done": "approve",
        "needs-input": "needs-input",
        "failed": "needs-input",
    },
    "implement": {
        "done": "verify",
        "needs-input": "needs-input",
        "failed": "needs-input",
    },
    "land": {
        "done": "archive",
        "needs-input": "needs-input",
        "failed": "needs-input",
    },
}


def factory_with(outcomes: Any) -> dict[str, Any]:
    data = factory()
    data["outcomes"] = outcomes
    return data


def refusal(data: Any) -> str:
    with pytest.raises(InvalidValue) as caught:
        parse_workflow(data)
    return str(caught.value)


# 3.1 parsing and the two forms


def test_outcomes_are_returned_as_given_with_nulls_filled_in() -> None:
    given = {
        "propose": {"done": "approve", "needs-input": "needs-input"},
        "implement": {
            "done": "verify",
            "needs-input": "needs-input",
            "failed": "needs-input",
        },
    }
    full = workflow_json(parse_workflow(factory_with(given)))
    assert full["outcomes"] == {
        "propose": {"done": "approve", "needs-input": "needs-input", "failed": None},
        "implement": FACTORY_OUTCOMES["implement"],
    }
    assert list(full["outcomes"]) == ["propose", "implement"]


def test_outcomes_for_a_lane_that_is_not_an_agent_lane() -> None:
    assert "outcomes.approve" in refusal(
        factory_with({"approve": {"done": "implement"}})
    )
    assert "outcomes.nosuch" in refusal(factory_with({"nosuch": {"done": "approve"}}))


def test_outcomes_imply_dispatcher_moves_without_transitions() -> None:
    data = {
        "start": "inbox",
        "lanes": [
            {"slug": "inbox", "kind": "queue"},
            {"slug": "propose", "kind": "agent"},
            {"slug": "implement", "kind": "agent"},
            {"slug": "needs-input", "kind": "gate"},
            {"slug": "done", "kind": "done"},
        ],
        "outcomes": {
            "propose": {
                "done": "implement",
                "needs-input": "needs-input",
                "failed": "needs-input",
            }
        },
    }
    wf = parse_workflow(data)
    assert (
        wf.check_move("propose", "implement", None, "dispatcher") is MoveCheck.ALLOWED
    )
    assert wf.check_move("propose", "needs-input", None, "dispatcher") is (
        MoveCheck.ALLOWED
    )
    assert wf.check_move("propose", "implement", None, "agent") is MoveCheck.WRONG_KIND
    assert wf.check_move("propose", "implement", None, "owner") is MoveCheck.ALLOWED
    assert wf.check_move("propose", "done", None, "dispatcher") is (
        MoveCheck.NO_TRANSITION
    )


@pytest.mark.parametrize(
    ("outcomes", "path"),
    [
        ({"propose": {"finished": "approve"}}, "outcomes.propose.finished"),
        ({"propose": {"done": "propose"}}, "outcomes.propose.done"),
        ({"propose": {"failed": "published"}}, "outcomes.propose.failed"),
        ({"propose": {"done": 3}}, "outcomes.propose.done"),
        ({"propose": ["approve"]}, "outcomes.propose"),
        (["propose"], "outcomes"),
        ({"propose": {"needs_input": "needs-input"}}, "outcomes.propose.needs_input"),
    ],
)
def test_refused_outcomes_name_their_path(outcomes: Any, path: str) -> None:
    assert path in refusal(factory_with(outcomes))


def test_target_without_previous_is_allowed_and_implies_dispatcher_move() -> None:
    data = factory()
    next(lane for lane in data["lanes"] if lane["slug"] == "needs-input")["kind"] = (
        "agent"
    )
    data["transitions"] = [
        row
        for row in data["transitions"]
        if (row["from"], row["to"]) != ("needs-input", "propose")
    ]
    data["outcomes"] = {"needs-input": {"done": "propose"}}
    wf = parse_workflow(data)
    assert wf.check_move("needs-input", "propose", None, "dispatcher") is (
        MoveCheck.ALLOWED
    )
    assert wf.check_move("needs-input", "propose", None, "agent") is (
        MoveCheck.WRONG_KIND
    )


def test_document_review_outcomes() -> None:
    data = document_review()
    data["outcomes"] = {"revising": {"done": "awaiting-decision", "failed": None}}
    assert workflow_json(parse_workflow(data))["outcomes"] == {
        "revising": {"done": "awaiting-decision", "needs-input": None, "failed": None}
    }
    data["outcomes"] = {"revising": {"done": "decided"}}
    wf = parse_workflow(data)
    assert wf.check_move("revising", "decided", None, "dispatcher") is MoveCheck.ALLOWED
    assert wf.check_move("revising", "decided", None, "agent") is MoveCheck.WRONG_KIND


def test_no_outcomes_is_an_empty_mapping() -> None:
    assert workflow_json(DEFAULT_WORKFLOW)["outcomes"] == {}
    review = parse_workflow(document_review())
    assert workflow_json(review)["outcomes"] == {}
    empties: list[Any] = [None, {}, {"propose": {}}, {"propose": {"done": None}}]
    for empty in empties:
        workflow = parse_workflow(factory_with(empty))
        assert workflow.outcomes == () and workflow_json(workflow)["outcomes"] == {}


def test_request_form_round_trip_with_outcomes() -> None:
    given = {"implement": {"failed": "needs-input"}, "propose": {"done": "approve"}}
    workflow = parse_workflow(factory_with(given))
    assert workflow_data(workflow)["outcomes"] == given
    assert parse_workflow(workflow_data(workflow)) == workflow


def test_request_form_without_outcomes_is_as_before() -> None:
    review = parse_workflow(document_review())
    assert list(workflow_data(review)) == ["start", "lanes", "transitions"]
    assert list(workflow_data(DEFAULT_WORKFLOW)) == [
        "start",
        "lanes",
        "transitions",
    ]
    custom_actors = document_review()
    custom_actors["actors"] = {"owner": ["desk"], "dispatcher": ["dispatcher"]}
    assert list(workflow_data(parse_workflow(custom_actors))) == [
        "start",
        "lanes",
        "transitions",
        "actors",
    ]


# 3.3 the shipped examples


def test_example_files_carry_their_outcomes() -> None:
    raw = yaml.safe_load(FACTORY_FILE.read_text(encoding="utf-8"))
    assert raw["outcomes"] == FACTORY_OUTCOMES
    built = parse_workflow(raw)
    assert workflow_json(built)["outcomes"] == FACTORY_OUTCOMES
    without = {key: value for key, value in raw.items() if key != "outcomes"}
    assert (
        workflow_json(parse_workflow(without))["lanes"] == workflow_json(built)["lanes"]
    )
    assert "outcomes" not in yaml.safe_load(DOCUMENT_REVIEW_FILE.read_text())


# 3.2 through the API, and the file


REVIEW_TO_NO_LANE = {"revising": {"done": "published"}}


def create(client: TestClient, key: str, workflow: Any) -> Any:
    return client.post(
        "/api/v1/boards",
        json={"key": key, "name": key.title(), **OWNER, "workflow": workflow},
    )


def no_board(client: TestClient, key: str) -> bool:
    boards = client.get("/api/v1/boards").json()["boards"]
    return all(board["key"] != key for board in boards)


def test_api_outcomes_returned_as_given(client: TestClient) -> None:
    given = {
        "propose": {"done": "approve", "needs-input": "needs-input"},
        "implement": FACTORY_OUTCOMES["implement"],
    }
    assert create(client, "build", factory_with(given)).status_code == 201
    assert client.get("/api/v1/boards/build/workflow").json()["outcomes"] == {
        "propose": {"done": "approve", "needs-input": "needs-input", "failed": None},
        "implement": FACTORY_OUTCOMES["implement"],
    }


@pytest.mark.parametrize(
    ("key", "workflow", "path"),
    [
        ("build", factory_with({"approve": {"done": "implement"}}), "outcomes.approve"),
        ("build", factory_with({"propose": {"finished": "approve"}}), "finished"),
        ("build", factory_with({"propose": {"done": "propose"}}), "propose.done"),
        ("docs", {**document_review(), "outcomes": REVIEW_TO_NO_LANE}, "revising.done"),
    ],
)  # fmt: skip
def test_api_refuses_bad_outcomes(
    client: TestClient, key: str, workflow: Any, path: str
) -> None:
    response = create(client, key, workflow)
    assert response.status_code == 400
    assert path in response.json()["error"]
    assert no_board(client, key)


def test_same_path_through_the_request_layer_and_the_parser(client: TestClient) -> None:
    for outcomes in (
        {"approve": {"done": "implement"}},
        {"propose": {"needs_input": "needs-input"}},
        {"propose": {"done": 1}},
    ):
        data = factory_with(outcomes)
        response = create(client, "build", data)
        assert response.status_code == 400
        assert response.json()["error"] == refusal(copy.deepcopy(data))
        replaced = client.put(
            "/api/v1/boards/alpha/workflow", json={**OWNER, "workflow": data}
        )
        assert replaced.status_code in (400, 404)


def test_document_review_with_outcomes_is_accepted(client: TestClient) -> None:
    data = {
        **document_review(),
        "outcomes": {"revising": {"done": "awaiting-decision"}},
    }
    assert create(client, "docs", data).status_code == 201


def test_api_examples(client: TestClient) -> None:
    assert create(client, "build", factory()).status_code == 201
    assert create(client, "docs", document_review()).status_code == 201
    build = client.get("/api/v1/boards/build/workflow").json()
    assert build["outcomes"] == FACTORY_OUTCOMES
    assert client.get("/api/v1/boards/docs/workflow").json()["outcomes"] == {}


def test_outcomes_survive_a_restart(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    with TestClient(build_app(data_dir), base_url="http://localhost") as client:
        assert create(client, "build", factory()).status_code == 201
        before = client.get("/api/v1/boards/build/workflow").json()
    with TestClient(build_app(data_dir), base_url="http://localhost") as client:
        assert client.get("/api/v1/boards/build/workflow").json() == before


def test_invalid_outcomes_in_the_db_stop_the_load(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    with TestClient(build_app(data_dir), base_url="http://localhost") as client:
        assert create(client, "build", factory()).status_code == 201
    bad = factory_with({"approve": {"done": "implement"}})
    with sqlite3.connect(data_dir / DB_FILE) as conn:
        conn.execute(
            "UPDATE boards SET workflow_json = ? WHERE key = 'build'",
            (json.dumps(bad),),
        )
    with pytest.raises(StoreError) as caught:
        SqliteStore(data_dir)
    assert DB_FILE in str(caught.value)
    assert "outcomes.approve" in str(caught.value)


def test_invalid_outcomes_in_the_db_stop_the_server(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    with TestClient(build_app(data_dir), base_url="http://localhost") as client:
        assert create(client, "build", factory()).status_code == 201
    bad = factory_with({"approve": {"done": "implement"}})
    with sqlite3.connect(data_dir / DB_FILE) as conn:
        conn.execute(
            "UPDATE boards SET workflow_json = ? WHERE key = 'build'",
            (json.dumps(bad),),
        )
    result = start_fails(base_env(KABAN_DATA_DIR=data_dir))
    assert result.status != 0
    assert DB_FILE in result.stderr


def test_in_place_null_outcomes_without_dispatcher_needs_input_transition(
    client: TestClient,
) -> None:
    data = {
        "start": "inbox",
        "lanes": [
            {"slug": "inbox", "name": "Inbox", "kind": "queue"},
            {"slug": "process", "name": "Process", "kind": "agent"},
            {"slug": "done", "name": "Done", "kind": "done"},
        ],
        "transitions": [
            {"from": "inbox", "to": "process", "by": ["owner"]},
            {"from": "process", "to": "done", "by": ["dispatcher"]},
        ],
        "actors": {"owner": ["owner"], "dispatcher": ["dispatcher"]},
        "outcomes": {
            "process": {
                "done": "done",
                "needs-input": None,
                "failed": None,
            }
        },
    }
    wf = parse_workflow(data)
    assert wf.target("process", "done") == "done"
    assert wf.target("process", "needs-input") is None
    assert wf.target("process", "failed") is None
    assert create(client, "inplace", data).status_code == 201
    assert client.get("/api/v1/boards/inplace/workflow").json()["outcomes"] == {
        "process": {"done": "done", "needs-input": None, "failed": None}
    }
