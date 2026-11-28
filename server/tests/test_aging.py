"""Aging limits in a workflow: parsing, the two forms, the file and the API."""

from pathlib import Path
from typing import Any

import pytest
import yaml
from fastapi.testclient import TestClient

from kaban.frontmatter import FileFormatError
from kaban.markdown_store import MarkdownStore
from kaban.models import InvalidValue
from kaban.workflow import (
    DEFAULT_WORKFLOW,
    LaneAging,
    parse_duration,
    parse_workflow,
    workflow_data,
    workflow_json,
)
from kaban.workflow_file import workflow_from_bytes, workflow_to_text
from tests.helpers import OWNER, build_app, snapshot
from tests.process_helpers import base_env, start_fails
from tests.workflow_helpers import document_review, factory


def factory_with(aging: Any) -> dict[str, Any]:
    data = factory()
    data["aging"] = aging
    return data


def review_with(aging: Any) -> dict[str, Any]:
    data = document_review()
    data["aging"] = aging
    return data


def refusal(data: Any) -> str:
    with pytest.raises(InvalidValue) as caught:
        parse_workflow(data)
    return str(caught.value)


# 2.1 parsing and the two forms


def test_limits_are_returned_as_given_with_nulls_filled_in() -> None:
    workflow = parse_workflow(
        factory_with(
            {
                "approve": {"stuck_after": "2d"},
                "implement": {"stuck_after": "3d", "run_stuck_after": "4h"},
            }
        )
    )
    assert workflow_json(workflow)["aging"] == {
        "approve": {"stuck_after": "2d", "run_stuck_after": None},
        "implement": {"stuck_after": "3d", "run_stuck_after": "4h"},
    }
    assert workflow.aging_for("implement") == LaneAging("3d", "4h")
    assert workflow.aging_for("verify") is None


def test_a_lane_with_no_limit_set_is_left_out() -> None:
    for unset in ({}, {"stuck_after": None}, {"run_stuck_after": None}):
        workflow = parse_workflow(
            factory_with({"approve": {"stuck_after": "2d"}, "verify": unset})
        )
        assert workflow_json(workflow)["aging"] == {
            "approve": {"stuck_after": "2d", "run_stuck_after": None}
        }


def test_null_or_empty_aging_is_no_aging() -> None:
    empties: list[Any] = [None, {}]
    for empty in empties:
        workflow = parse_workflow(review_with(empty))
        assert workflow.aging == ()
        assert workflow_json(workflow)["aging"] == {}
    assert workflow_json(DEFAULT_WORKFLOW)["aging"] == {}


def test_limits_for_a_lane_that_does_not_exist() -> None:
    assert "aging.review" in refusal(factory_with({"review": {"stuck_after": "2d"}}))


def test_unknown_key_in_a_limit() -> None:
    message = refusal(factory_with({"approve": {"nudge_after": "2d"}}))
    assert "aging.approve.nudge_after" in message


def test_aging_that_is_not_an_object() -> None:
    assert "workflow.aging" in refusal(factory_with(["approve"]))
    assert "aging.approve" in refusal(factory_with({"approve": "2d"}))


def test_shortest_and_longest_durations() -> None:
    given = {
        "approve": {"stuck_after": "1m"},
        "verify": {"stuck_after": "525600m"},
        "needs-input": {"stuck_after": "365d"},
        "implement": {"run_stuck_after": "8760h"},
    }
    aging = workflow_json(parse_workflow(factory_with(given)))["aging"]
    assert {lane: aging[lane] for lane in given} == {
        lane: {"stuck_after": None, "run_stuck_after": None, **limits}
        for lane, limits in given.items()
    }
    assert LaneAging("1m").stuck_after_seconds == 60
    assert LaneAging("365d").stuck_after_seconds == 31_536_000
    assert LaneAging(run_stuck_after="8760h").run_stuck_after_seconds == 31_536_000
    assert LaneAging().stuck_after_seconds is None


REFUSED: list[Any] = [
    "0d", "02d", "366d", "8761h", "525601m", "2D", "2 d", "1.5d", "2w", "d", "",
    "P2D", 2, True, " 2d", "2d ", "-1d", "1" + "0" * 30 + "m",
]  # fmt: skip


@pytest.mark.parametrize("duration", REFUSED)
def test_durations_that_are_refused(duration: Any) -> None:
    message = refusal(factory_with({"approve": {"stuck_after": duration}}))
    assert "aging.approve.stuck_after" in message
    with pytest.raises(InvalidValue):
        parse_duration("x", duration)


def test_a_done_lane_does_not_age() -> None:
    message = refusal(factory_with({"archive": {"stuck_after": "30d"}}))
    assert "aging.archive.stuck_after" in message
    # Unset limits on a done lane are no limits.
    assert parse_workflow(factory_with({"archive": {"stuck_after": None}})).aging == ()


def test_a_run_limit_only_for_an_agent_lane() -> None:
    message = refusal(factory_with({"approve": {"run_stuck_after": "4h"}}))
    assert "aging.approve.run_stuck_after" in message
    message = refusal(factory_with({"archive": {"run_stuck_after": "4h"}}))
    assert "aging.archive.run_stuck_after" in message
    message = refusal(factory_with({"inbox": {"run_stuck_after": "4h"}}))
    assert "aging.inbox.run_stuck_after" in message


def test_limits_on_every_other_kind() -> None:
    workflow = parse_workflow(
        review_with(
            {
                "drafted": {"stuck_after": "14d"},
                "open-for-comment": {"stuck_after": "5d"},
                "revising": {"stuck_after": "2d", "run_stuck_after": "6h"},
                "awaiting-decision": {"stuck_after": "2d"},
            }
        )
    )
    assert [lane for lane, _ in workflow.aging] == [
        "drafted",
        "open-for-comment",
        "revising",
        "awaiting-decision",
    ]


def test_request_form_round_trip_with_limits() -> None:
    given = {
        "implement": {"run_stuck_after": "4h"},
        "approve": {"stuck_after": "2d"},
        "inbox": {"stuck_after": "120m", "run_stuck_after": None},
    }
    workflow = parse_workflow(factory_with(given))
    assert workflow_data(workflow)["aging"] == {
        "implement": {"run_stuck_after": "4h"},
        "approve": {"stuck_after": "2d"},
        "inbox": {"stuck_after": "120m"},
    }
    assert parse_workflow(workflow_data(workflow)) == workflow
    assert parse_workflow(workflow_json(workflow)) == workflow


def test_a_workflow_with_different_limits_is_a_different_workflow() -> None:
    one = parse_workflow(factory_with({"approve": {"stuck_after": "2d"}}))
    two = parse_workflow(factory_with({"approve": {"stuck_after": "48h"}}))
    assert one != two != parse_workflow(factory())


# 2.2 the workflow file


def test_a_duration_is_written_quoted_and_round_trips() -> None:
    workflow = parse_workflow(factory_with({"approve": {"stuck_after": "2d"}}))
    text = workflow_to_text(workflow)
    assert "stuck_after: '2d'" in text or 'stuck_after: "2d"' in text
    assert yaml.safe_load(text)["aging"] == {"approve": {"stuck_after": "2d"}}
    assert workflow_from_bytes(text.encode()) == workflow


def test_a_workflow_without_limits_writes_no_aging_key() -> None:
    text = workflow_to_text(parse_workflow(document_review()))
    assert "aging" not in yaml.safe_load(text)
    assert "aging" not in text


def test_an_unquoted_duration_in_a_file_is_refused() -> None:
    text = workflow_to_text(parse_workflow(factory()))
    text += "aging:\n  approve:\n    stuck_after: 2d\n"
    with pytest.raises(FileFormatError) as caught:
        workflow_from_bytes(text.encode())
    assert "aging.approve.stuck_after" in str(caught.value)


def create(client: TestClient, key: str, workflow: Any) -> Any:
    return client.post(
        "/api/v1/boards",
        json={"key": key, "name": key.title(), **OWNER, "workflow": workflow},
    )


def test_an_unquoted_duration_stops_the_load_naming_the_file(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    with TestClient(build_app(data_dir), base_url="http://localhost") as client:
        assert create(client, "build", factory()).status_code == 201
    path = data_dir / "boards/build/workflow.yaml"
    path.write_text(path.read_text() + "aging:\n  approve:\n    stuck_after: 2d\n")
    before = snapshot(data_dir)
    with pytest.raises(FileFormatError) as caught:
        MarkdownStore(data_dir)
    assert "workflow.yaml" in str(caught.value)
    assert "aging.approve.stuck_after" in str(caught.value)
    assert snapshot(data_dir) == before


def test_an_invalid_limit_in_a_file_stops_the_server(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    with TestClient(build_app(data_dir), base_url="http://localhost") as client:
        assert create(client, "build", factory()).status_code == 201
    path = data_dir / "boards/build/workflow.yaml"
    path.write_text(path.read_text() + 'aging: {archive: {stuck_after: "30d"}}\n')
    before = snapshot(data_dir)
    result = start_fails(base_env(KABAN_DATA_DIR=data_dir))
    assert result.status != 0
    assert "workflow.yaml" in result.stderr
    assert snapshot(data_dir) == before


# 2.3 through the API


def test_limits_survive_a_restart(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    workflow = factory_with({"approve": {"stuck_after": "2d"}})
    with TestClient(build_app(data_dir), base_url="http://localhost") as client:
        assert create(client, "build", workflow).status_code == 201
        before = client.get("/api/v1/boards/build/workflow").json()
    with TestClient(build_app(data_dir), base_url="http://localhost") as client:
        assert client.get("/api/v1/boards/build/workflow").json() == before
    assert before["aging"] == {
        "approve": {"stuck_after": "2d", "run_stuck_after": None}
    }
    text = (data_dir / "boards/build/workflow.yaml").read_text()
    assert "aging" in yaml.safe_load(text)
    assert "stuck_after: 2d" not in text


@pytest.mark.parametrize("duration", ["0d", "02d", "366d", "2D", "P2D", 2])
def test_a_bad_duration_in_a_board_create_is_a_400(
    client: TestClient, duration: Any
) -> None:
    response = create(
        client, "build", factory_with({"approve": {"stuck_after": duration}})
    )
    assert response.status_code == 400
    assert "aging.approve.stuck_after" in response.json()["error"]
    assert client.get("/api/v1/boards").json() == {"boards": []}


def test_null_aging_in_a_request_is_no_aging(client: TestClient) -> None:
    assert create(client, "docs", review_with(None)).status_code == 201
    assert client.get("/api/v1/boards/docs/workflow").json()["aging"] == {}


def test_a_replacement_with_limits_changes_no_card_or_run_file(
    client: TestClient, tmp_path: Path
) -> None:
    assert create(client, "build", factory()).status_code == 201
    cards = []
    for lane in ("approve", "propose"):
        card = client.post(
            "/api/v1/boards/build/cards", json={"title": "A", **OWNER}
        ).json()
        client.post(
            f"/api/v1/boards/build/cards/{card['id']}/move",
            json={"lane": "propose", **OWNER},
        )
        if lane == "approve":
            moved = client.post(
                f"/api/v1/boards/build/cards/{card['id']}/move",
                json={"lane": "approve", "actor": "dispatcher"},
            )
            assert moved.status_code == 200
        cards.append(card["id"])
    claim = client.post(
        f"/api/v1/boards/build/cards/{cards[1]}/runs",
        json={"actor": "dispatcher", "lane_revision": 2},
    )
    assert claim.status_code == 201
    data_dir = tmp_path / "data"
    cards_dir = data_dir / "boards/build/cards"
    before = snapshot(cards_dir)
    response = client.put(
        "/api/v1/boards/build/workflow",
        json={**OWNER, "workflow": factory_with({"approve": {"stuck_after": "2d"}})},
    )
    assert response.status_code == 200
    assert response.json()["aging"]["approve"]["stuck_after"] == "2d"
    assert snapshot(cards_dir) == before
    run = client.get(f"/api/v1/boards/build/cards/{cards[1]}/runs/r1").json()
    assert run == claim.json()


def test_the_api_description_has_aging(client: TestClient) -> None:
    schemas = client.get("/api/openapi.json").json()["components"]["schemas"]
    aging = schemas["WorkflowOut"]["properties"]["aging"]
    assert aging["additionalProperties"] == {
        "$ref": "#/components/schemas/LaneAgingOut"
    }
    assert "aging" in schemas["WorkflowOut"]["required"]
    assert set(schemas["LaneAgingOut"]["properties"]) == {
        "stuck_after",
        "run_stuck_after",
    }
    put = client.get("/api/openapi.json").json()["paths"][
        "/api/v1/boards/{board}/workflow"
    ]["put"]
    body = put["requestBody"]["content"]["application/json"]["schema"]
    assert set(body["$defs"]["LaneAgingIn"]["properties"]) == {
        "stuck_after",
        "run_stuck_after",
    }
    assert "aging" in body["properties"]["workflow"]["properties"]
