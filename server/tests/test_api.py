import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from kaban.safety import UNSUPPORTED_BODY_STATUS
from tests.helpers import (
    OWNER,
    assert_error,
    build_app,
    make_board,
    make_card,
    move,
    snapshot,
)

JSON = {"Content-Type": "application/json"}
BASE = "http://localhost"


# boards


def test_empty_server_lists_no_boards(client: TestClient) -> None:
    response = client.get("/api/v1/boards")
    assert response.status_code == 200
    assert response.json() == {"boards": []}


def test_create_and_list_board(client: TestClient, tmp_path: Path) -> None:
    board = make_board(client)
    assert set(board) == {"key", "name", "created"}
    assert client.get("/api/v1/boards").json() == {"boards": [board]}
    assert client.get("/api/v1/boards/alpha/cards").json() == {"cards": []}
    assert (tmp_path / "data/kaban.db").is_file()


@pytest.mark.parametrize(
    "body",
    [
        {"key": "Alpha-1", "name": "A", "actor": "owner"},
        {"name": "A", "actor": "owner"},
        {"key": "alpha", "actor": "owner"},
        {"key": "alpha", "name": "two\nlines", "actor": "owner"},
        {"key": "alpha", "name": "A"},
        {"key": "alpha", "name": "A", "actor": "owner", "extra": 1},
    ],
)
def test_invalid_board_create_changes_nothing(
    client: TestClient, tmp_path: Path, body: dict[str, Any]
) -> None:
    before = snapshot(tmp_path)
    assert_error(client.post("/api/v1/boards", json=body), 400)
    assert client.get("/api/v1/boards").json() == {"boards": []}
    assert snapshot(tmp_path) == before


def test_duplicate_board_is_409(client: TestClient) -> None:
    board = make_board(client)
    response = client.post(
        "/api/v1/boards", json={"key": "alpha", "name": "Other", **OWNER}
    )
    assert_error(response, 409)
    assert client.get("/api/v1/boards").json() == {"boards": [board]}


def test_unknown_board_is_404(client: TestClient, tmp_path: Path) -> None:
    before = snapshot(tmp_path)
    assert_error(
        client.post("/api/v1/boards/nosuch/cards", json={"title": "A", **OWNER}), 404
    )
    assert_error(client.get("/api/v1/boards/nosuch/cards"), 404)
    assert_error(
        client.post("/api/v1/boards/nosuch/cards/task-0001/move", json={}), 404
    )
    assert snapshot(tmp_path) == before


# cards


def test_create_card_has_every_field(client: TestClient, tmp_path: Path) -> None:
    make_board(client)
    response = client.post("/api/v1/boards/alpha/cards", json={"title": "Fix", **OWNER})
    assert response.status_code == 201
    card = response.json()
    assert set(card) == {
        "id", "board", "title", "lane", "type", "goal", "impact", "urgency",
        "source", "repo", "change", "depends_on", "ai_budget_usd", "external_ref",
        "start_date", "due_date", "parent_id",
        "eta", "eta_status", "eta_note", "eta_updated",
        "revision", "lane_revision", "previous_lane", "created", "updated",
        "comment_count", "open_questions", "run", "body",
    }  # fmt: skip
    assert card["run"] is None
    assert card["id"] == "task-0001"
    assert (card["board"], card["lane"], card["revision"]) == ("alpha", "inbox", 1)
    assert card["depends_on"] == [] and card["body"] == ""
    assert card["created"] == card["updated"]
    assert (tmp_path / "data/kaban.db").is_file()


def test_create_card_with_fields(client: TestClient) -> None:
    make_board(client)
    card = make_card(
        client, body="text", impact=2, goal="sideways", ai_budget_usd=2.5, type="note"
    )
    assert (card["body"], card["impact"], card["goal"]) == ("text", 2, "sideways")
    assert card["ai_budget_usd"] == 2.5


def test_ids_are_shared_across_boards(client: TestClient) -> None:
    make_board(client, "alpha")
    make_board(client, "beta")
    ids = [make_card(client, b)["id"] for b in ("alpha", "beta", "alpha")]
    assert ids == ["task-0001", "task-0002", "task-0003"]


@pytest.mark.parametrize(
    "fields",
    [
        {"title": None},
        {"actor": None},
        {"lane": "implement"},
        {"impact": 5},
        {"impact": True},
        {"ai_budget_usd": -1},
        {"depends_on": ["task-999999"]},
        {"start_date": "2026-02-30"},
        {"due_date": "2026-12-01T10:00:00Z"},
        {"start_date": "2026-12-10", "due_date": "2026-12-05"},
        {"parent_id": "not-a-card"},
        {"parent_id": "task-999999"},
    ],
)
def test_refused_create_changes_nothing_and_uses_no_number(
    client: TestClient, tmp_path: Path, fields: dict[str, Any]
) -> None:
    make_board(client)
    before = snapshot(tmp_path)
    body = {"title": "A", **OWNER, **fields}
    body = {k: v for k, v in body.items() if v is not None}
    assert_error(client.post("/api/v1/boards/alpha/cards", json=body), 400)
    assert snapshot(tmp_path) == before
    assert make_card(client)["id"] == "task-0001"


def test_malformed_and_non_object_bodies_are_400(client: TestClient) -> None:
    make_board(client)
    for content in ("{bad", "[1]", "null", "", '"text"'):
        assert_error(
            client.post("/api/v1/boards/alpha/cards", content=content, headers=JSON),
            400,
        )
        assert_error(client.post("/api/v1/boards", content=content, headers=JSON), 400)


@pytest.mark.parametrize(
    "headers",
    [
        {"Content-Type": "text/plain"},
        {"Content-Type": "application/x-www-form-urlencoded"},
        {"Content-Type": "multipart/form-data; boundary=x"},
        {"Content-Type": "application/jsonx"},
        {},
    ],
)
def test_post_without_json_content_type_is_refused(
    client: TestClient, tmp_path: Path, headers: dict[str, str]
) -> None:
    make_board(client)
    before = snapshot(tmp_path)
    body = '{"title": "A", "actor": "owner"}'
    response = client.post("/api/v1/boards/alpha/cards", content=body, headers=headers)
    assert_error(response, UNSUPPORTED_BODY_STATUS)
    response = client.post(
        "/api/v1/boards", content='{"key":"b","name":"B","actor":"o"}', headers=headers
    )
    assert_error(response, UNSUPPORTED_BODY_STATUS)
    assert snapshot(tmp_path) == before


def test_json_content_type_with_parameters_is_accepted(client: TestClient) -> None:
    response = client.post(
        "/api/v1/boards",
        content='{"key": "alpha", "name": "A", "actor": "o"}',
        headers={"Content-Type": "Application/JSON; charset=utf-8"},
    )
    assert response.status_code == 201


def test_trailing_slash_is_404_not_a_redirect(client: TestClient) -> None:
    make_board(client)
    for path in (
        "/api/v1/boards/",
        "/api/v1/boards/nosuch/cards/",
        "/api/v1/boards/alpha/cards/",
    ):
        response = client.get(path, follow_redirects=False)
        assert_error(response, 404)


def test_405_keeps_the_allow_header(client: TestClient) -> None:
    response = client.post("/api/v1/events/stream", json={})
    assert_error(response, 405)
    assert "GET" in response.headers["allow"]


def test_dependencies(client: TestClient) -> None:
    make_board(client, "alpha")
    make_board(client, "beta")
    first = make_card(client)
    other = make_card(client, "beta")
    second = make_card(client, depends_on=[first["id"]])
    assert second["depends_on"] == [first["id"]]
    listed = client.get("/api/v1/boards/alpha/cards").json()["cards"]
    assert listed[1]["depends_on"] == [first["id"]]
    response = client.post(
        "/api/v1/boards/alpha/cards",
        json={"title": "X", "depends_on": [other["id"]], **OWNER},
    )
    assert_error(response, 400)
    assert move(client, second, "implement").json()["lane"] == "implement"


def test_list_oldest_first_and_filter(client: TestClient) -> None:
    make_board(client, "alpha")
    make_board(client, "beta")
    cards = [make_card(client) for _ in range(3)]
    make_card(client, "beta")
    moved = move(client, cards[1], "propose").json()
    listing = client.get("/api/v1/boards/alpha/cards").json()["cards"]
    assert [c["id"] for c in listing] == [c["id"] for c in cards]
    assert all("body" not in c for c in listing)
    assert listing[0] == {k: v for k, v in cards[0].items() if k != "body"}
    inbox = client.get("/api/v1/boards/alpha/cards?lane=inbox").json()["cards"]
    assert [c["id"] for c in inbox] == [cards[0]["id"], cards[2]["id"]]
    propose = client.get("/api/v1/boards/alpha/cards?lane=propose").json()["cards"]
    assert [c["id"] for c in propose] == [moved["id"]]
    assert_error(client.get("/api/v1/boards/alpha/cards?lane=done"), 400)


def test_card_can_visit_every_lane(client: TestClient) -> None:
    make_board(client)
    card = make_card(client)
    lanes = [
        "propose",
        "approve",
        "implement",
        "verify",
        "needs-input",
        "archive",
        "inbox",
    ]
    for number, lane in enumerate(lanes, start=2):
        response = move(client, card, lane)
        assert response.status_code == 200
        assert (response.json()["lane"], response.json()["revision"]) == (lane, number)


def test_move_keeps_other_fields_and_updates_store(client: TestClient) -> None:
    make_board(client)
    card = make_card(client, body="keep me", impact=3)
    moved = move(client, card, "implement").json()
    for key in ("id", "board", "title", "impact", "depends_on", "created"):
        assert moved[key] == card[key]
    assert moved["updated"] >= card["updated"]
    read = client.get(f"/api/v1/boards/alpha/cards/{card['id']}").json()
    assert read["lane"] == "implement" and read["revision"] == 2
    assert read["updated"] == moved["updated"] and read["body"] == "keep me"


def test_move_response_has_exactly_the_card_keys(client: TestClient) -> None:
    make_board(client)
    card = make_card(client, body="text")
    response = move(client, card, "propose")
    assert set(response.json()) == set(card) - {"body"}
    same_lane = move(client, card, "propose")
    assert set(same_lane.json()) == set(card) - {"body"}


def test_same_lane_move_changes_nothing(client: TestClient, tmp_path: Path) -> None:
    make_board(client)
    card = make_card(client)
    move(client, card, "propose")
    before = snapshot(tmp_path)
    response = move(client, card, "propose")
    assert response.status_code == 200 and response.json()["revision"] == 2
    assert snapshot(tmp_path) == before


@pytest.mark.parametrize(
    ("body", "status"),
    [
        ({"lane": "done", "actor": "owner"}, 400),
        ({"lane": "propose"}, 400),
        ({"lane": "propose", "actor": ""}, 400),
        ({"actor": "owner"}, 400),
        ({"lane": "propose", "actor": "owner", "extra": 1}, 400),
    ],
)
def test_invalid_move_changes_nothing(
    client: TestClient, tmp_path: Path, body: dict[str, Any], status: int
) -> None:
    make_board(client)
    card = make_card(client)
    before = snapshot(tmp_path)
    response = client.post(f"/api/v1/boards/alpha/cards/{card['id']}/move", json=body)
    assert_error(response, status)
    assert snapshot(tmp_path) == before


def test_move_of_missing_card_or_card_on_other_board_is_404(
    client: TestClient, tmp_path: Path
) -> None:
    make_board(client, "alpha")
    make_board(client, "beta")
    card = make_card(client, "beta")
    before = snapshot(tmp_path)
    body = {"lane": "propose", **OWNER}
    assert_error(
        client.post("/api/v1/boards/alpha/cards/task-999999/move", json=body), 404
    )
    assert_error(
        client.post(f"/api/v1/boards/alpha/cards/{card['id']}/move", json=body), 404
    )
    assert snapshot(tmp_path) == before


def test_other_errors_use_the_error_shape(client: TestClient) -> None:
    assert_error(client.get("/nowhere"), 404)
    for reserved in ("/", "/boards", "/docs", "/openapi.json", "/events/stream"):
        assert_error(client.get(reserved), 404)
    assert_error(client.get("/api/nowhere"), 404)
    assert_error(client.delete("/api/v1/boards"), 405)
    assert_error(client.get("/api/v1/events/stream?board=nosuch"), 404)


def test_paths_outside_api_are_reserved_and_change_nothing(
    client: TestClient, tmp_path: Path
) -> None:
    make_board(client, "factory")
    before = snapshot(tmp_path)
    assert_error(client.get("/boards/factory"), 404)
    other = {"key": "other", "name": "Other", "actor": "owner"}
    assert_error(client.post("/boards", json=other), 404)
    assert [b["key"] for b in client.get("/api/v1/boards").json()["boards"]] == [
        "factory"
    ]
    assert snapshot(tmp_path) == before


def test_restart_keeps_boards_and_cards(tmp_path: Path) -> None:
    with TestClient(build_app(tmp_path / "data"), base_url=BASE) as first:
        board = make_board(first)
        card = make_card(first)
        first_dep = make_card(first, depends_on=[card["id"]])
        moved = move(first, first_dep, "verify").json()
    with TestClient(build_app(tmp_path / "data"), base_url=BASE) as second:
        assert second.get("/api/v1/boards").json() == {"boards": [board]}
        cards = second.get("/api/v1/boards/alpha/cards").json()["cards"]
        assert cards[1] == {k: v for k, v in moved.items() if k != "body"}
        assert make_card(second)["id"] == "task-0003"


# OpenAPI


def test_openapi_lists_routes_without_422(client: TestClient) -> None:
    response = client.get("/api/openapi.json")
    assert response.status_code == 200
    schema = response.json()
    assert schema["info"]["version"] == "0.6.0"
    assert set(schema["paths"]) == {
        "/api/v1/boards",
        "/api/v1/boards/{board}",
        "/api/v1/boards/{board}/delete",
        "/api/v1/boards/{board}/cards",
        "/api/v1/boards/{board}/cards/{card_id}",
        "/api/v1/boards/{board}/cards/{card_id}/eta",
        "/api/v1/boards/{board}/cards/{card_id}/move",
        "/api/v1/boards/{board}/workflow",
        "/api/v1/boards/{board}/cards/{card_id}/comments",
        "/api/v1/events/stream",
        # Runs and whoami (`add-runs`).
        "/api/v1/boards/{board}/cards/{card_id}/runs",
        "/api/v1/boards/{board}/cards/{card_id}/runs/{run_id}",
        "/api/v1/boards/{board}/cards/{card_id}/runs/{run_id}/report",
        "/api/v1/boards/{board}/open-runs",
        "/api/v1/whoami",
        # The overview (`add-overview`).
        "/api/v1/overview",
    }
    methods = {
        (path, method) for path, item in schema["paths"].items() for method in item
    }
    assert len(methods) == 22
    for item in schema["paths"].values():
        for operation in item.values():
            assert {"400", "404", "409"} <= set(operation["responses"])
            assert "422" not in operation["responses"]
    assert "422" not in response.text
    assert "detail" not in schema.get("components", {}).get("schemas", {})


def test_docs_page_is_served(client: TestClient) -> None:
    assert client.get("/api/docs").status_code == 200


# characters, nulls and messages


@pytest.mark.parametrize(
    "fields",
    [
        {"title": "bad \ud800 title"},
        {"body": "bad \udfff body"},
        {"goal": "bad \ud800"},
        {"actor": "bad \ud800"},
        {"depends_on": ["\ud800"]},
        {"title": "a\u0085b"},
        {"title": "a\u2028b"},
        {"title": "a\u2029b"},
        {"title": "a\tb"},
        {"title": "a\x00b"},
        {"goal": "line\nbreak"},
        {"body": "nul\x00"},
        {"body": "bell\x07"},
        {"body": "next\u0085line"},
        {"type": "duty:a\tb"},
    ],
)
def test_bad_characters_are_400_before_anything_is_written(
    client: TestClient, tmp_path: Path, fields: dict[str, Any]
) -> None:
    make_board(client)
    before = snapshot(tmp_path)
    body = {"title": "A", **OWNER, **fields}
    response = client.post(
        "/api/v1/boards/alpha/cards", content=json.dumps(body), headers=JSON
    )
    error_of_400 = response.json()["error"]
    assert response.status_code == 400 and error_of_400
    assert snapshot(tmp_path) == before
    assert client.get("/api/v1/boards/alpha/cards").json() == {"cards": []}
    assert make_card(client)["id"] == "task-0001"


def test_raw_lone_surrogate_escape_in_json_text_is_400(
    client: TestClient, tmp_path: Path
) -> None:
    make_board(client)
    before = snapshot(tmp_path)
    raw = b'{"title": "A", "actor": "o", "body": "\\ud800"}'
    response = client.post("/api/v1/boards/alpha/cards", content=raw, headers=JSON)
    assert response.status_code == 400
    assert snapshot(tmp_path) == before
    assert client.get("/api/v1/boards/alpha/cards").status_code == 200


def test_board_with_bad_characters_is_400(client: TestClient) -> None:
    for name in ("a\u2028b", "a\x00b", "\ud800"):
        body = {"key": "alpha", "name": name, "actor": "o"}
        response = client.post("/api/v1/boards", content=json.dumps(body), headers=JSON)
        assert response.status_code == 400


def test_body_may_hold_line_breaks_and_tabs_and_keeps_them(tmp_path: Path) -> None:
    text = "one\r\ntwo\n\tthree\r four\u2028five"
    with TestClient(build_app(tmp_path / "data"), base_url=BASE) as first:
        make_board(first)
        card = make_card(first, body=text)
        assert card["body"] == text
    with TestClient(build_app(tmp_path / "data"), base_url=BASE) as second:
        moved = move(second, card, "propose")
        assert moved.status_code == 200
        reloaded = second.get(f"/api/v1/boards/alpha/cards/{card['id']}").json()
        assert reloaded["body"] == text


def test_null_for_an_optional_field_means_unset(client: TestClient) -> None:
    make_board(client)
    card = make_card(
        client,
        depends_on=None,
        impact=None,
        urgency=None,
        goal=None,
        type=None,
        ai_budget_usd=None,
        body=None,
        external_ref=None,
        start_date=None,
        due_date=None,
        parent_id=None,
    )
    assert (
        card["depends_on"] == [] and card["impact"] is None and card["body"] == ""
    )
    assert (
        card["start_date"],
        card["due_date"],
        card["parent_id"],
    ) == (None, None, None)


def test_create_card_with_schedule_and_parent(client: TestClient) -> None:
    make_board(client, "alpha")
    make_board(client, "beta")
    parent = make_card(
        client, start_date="2026-12-01", due_date="2026-12-20"
    )
    child = make_card(
        client,
        start_date="2026-12-02",
        due_date="2026-12-10",
        parent_id=parent["id"],
    )
    assert (child["start_date"], child["due_date"], child["parent_id"]) == (
        "2026-12-02",
        "2026-12-10",
        parent["id"],
    )
    unset = make_card(client, start_date="", due_date="", parent_id="")
    assert (unset["start_date"], unset["due_date"], unset["parent_id"]) == (
        None,
        None,
        None,
    )
    foreign = make_card(client, "beta")
    resp = client.post(
        "/api/v1/boards/alpha/cards",
        json={"title": "Cross", "parent_id": foreign["id"], **OWNER},
    )
    assert_error(resp, 400)


@pytest.mark.parametrize("field", ["title", "actor"])
def test_null_for_a_required_field_is_400(client: TestClient, field: str) -> None:
    make_board(client)
    body: dict[str, Any] = {"title": "A", **OWNER, field: None}
    assert client.post("/api/v1/boards/alpha/cards", json=body).status_code == 400
    board = {
        "key": "beta",
        "name": "B",
        "actor": "o",
        field if field == "actor" else "name": None,
    }
    assert client.post("/api/v1/boards", json=board).status_code == 400


LIBRARY_WORDS = (
    "Extra inputs",
    "Value error",
    "Input should",
    "Field required",
    "body:",
)


@pytest.mark.parametrize(
    ("path", "body", "field"),
    [
        ("/api/v1/boards/alpha/cards", {"actor": "o"}, "title"),
        ("/api/v1/boards/alpha/cards", {"title": "A", "actor": "o", "id": "x"}, "id"),
        (
            "/api/v1/boards/alpha/cards",
            {"title": "A", "actor": "o", "impact": 9},
            "impact",
        ),
        (
            "/api/v1/boards/alpha/cards",
            {"title": "A", "actor": "o", "impact": "2"},
            "impact",
        ),
        ("/api/v1/boards/alpha/cards", {"title": " ", "actor": "o"}, "title"),
        (
            "/api/v1/boards/alpha/cards",
            {"title": "A", "actor": "o", "type": "Bad Type"},
            "type",
        ),
        (
            "/api/v1/boards/alpha/cards",
            {"title": "A", "actor": "o", "depends_on": [1]},
            "depends_on",
        ),
        (
            "/api/v1/boards/alpha/cards",
            {"title": "A", "actor": "o", "depends_on": ["task-9999"]},
            "depends_on",
        ),
        (
            "/api/v1/boards/alpha/cards",
            {"title": "A", "actor": "o", "start_date": "2026-02-30"},
            "start_date",
        ),
        (
            "/api/v1/boards/alpha/cards",
            {"title": "A", "actor": "o", "due_date": "bad"},
            "due_date",
        ),
        (
            "/api/v1/boards/alpha/cards",
            {"title": "A", "actor": "o", "parent_id": "task-9999"},
            "parent_id",
        ),
        ("/api/v1/boards", {"key": "A", "name": "n", "actor": "o"}, "key"),
        (
            "/api/v1/boards/alpha/cards/task-0001/move",
            {"lane": "done", "actor": "o"},
            "lane",
        ),
        ("/api/v1/boards/alpha/cards/task-0001/move", {"actor": "o"}, "lane"),
    ],
)
def test_error_messages_name_the_field_and_not_the_library(
    client: TestClient, path: str, body: dict[str, Any], field: str
) -> None:
    make_board(client)
    make_card(client)
    message = client.post(path, json=body).json()["error"]
    assert field in message
    assert not any(word in message for word in LIBRARY_WORDS)


def test_non_object_and_invalid_json_messages(client: TestClient) -> None:
    make_board(client)
    for content in ("[1]", "{bad", ""):
        message = client.post("/api/v1/boards", content=content, headers=JSON).json()[
            "error"
        ]
        assert "body" in message
        assert not any(word in message for word in LIBRARY_WORDS[:4])
    assert (
        client.get("/api/v1/boards/alpha/cards?lane=done")
        .json()["error"]
        .startswith("lane")
    )
