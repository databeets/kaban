"""The client against the saved OpenAPI document of the server.

`problems` lists every way the document differs from what the client sends, so
the same function is also run on damaged copies to show it can fail. Response
bodies are described only as plain objects in today's document; the keys the
client reads from them are checked by the end-to-end test.
"""

import copy
import json
from pathlib import Path
from typing import Any

from kaban_cli.commands import CARD_FIELDS
from kaban_client.lanes import normalise_lane

SNAPSHOT = Path(__file__).parent / "openapi.snapshot.json"

# (method, path as the document spells it) for every call the client makes.
CALLS = [
    ("get", "/api/v1/boards"),
    ("post", "/api/v1/boards"),
    ("get", "/api/v1/boards/{board}/cards"),
    ("post", "/api/v1/boards/{board}/cards"),
    ("get", "/api/v1/boards/{board}/cards/{card_id}"),
    ("patch", "/api/v1/boards/{board}/cards/{card_id}"),
    ("post", "/api/v1/boards/{board}/cards/{card_id}/move"),
    ("get", "/api/v1/events/stream"),
]
CREATE_CARD = ("post", "/api/v1/boards/{board}/cards")
EDIT_CARD = ("patch", "/api/v1/boards/{board}/cards/{card_id}")
MOVE_CARD = ("post", "/api/v1/boards/{board}/cards/{card_id}/move")


def request_properties(
    document: dict[str, Any], call: tuple[str, str]
) -> dict[str, Any]:
    method, path = call
    content = document["paths"][path][method]["requestBody"]["content"]
    properties: dict[str, Any] = content["application/json"]["schema"]["properties"]
    return properties


def problems(document: dict[str, Any]) -> list[str]:
    found: list[str] = []
    for method, path in CALLS:
        if method not in document.get("paths", {}).get(path, {}):
            found.append(f"missing: {method.upper()} {path}")
    if found:
        return found
    wanted = {"title", "actor", "body", *CARD_FIELDS}
    sent = set(request_properties(document, CREATE_CARD))
    if sent != wanted:
        found.append(f"create-card properties differ: {sorted(sent ^ wanted)}")
    edit_wanted = {"revision", "actor", "title", "body", *CARD_FIELDS}
    edit_sent = set(request_properties(document, EDIT_CARD))
    if edit_sent != edit_wanted:
        found.append(f"edit-card properties differ: {sorted(edit_sent ^ edit_wanted)}")
    move = request_properties(document, MOVE_CARD)
    if set(move) != {"lane", "actor", "revision"}:
        found.append(f"move properties are {sorted(move)}")
    for lane in move.get("lane", {}).get("enum", []):
        if normalise_lane(lane) != lane:
            found.append(f"normalising the lane {lane!r} changes it")
    return found


def snapshot() -> dict[str, Any]:
    document: dict[str, Any] = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
    return document


def test_the_client_matches_the_saved_document() -> None:
    assert problems(snapshot()) == []


def test_the_lane_enum_is_there_to_be_checked() -> None:
    lanes = request_properties(snapshot(), MOVE_CARD)["lane"]["enum"]
    assert "needs-input" in lanes and len(lanes) >= 7


def test_the_list_and_stream_parameters_are_the_ones_the_client_sends() -> None:
    paths = snapshot()["paths"]
    cards = paths["/api/v1/boards/{board}/cards"]["get"]["parameters"]
    stream = paths["/api/v1/events/stream"]["get"]["parameters"]
    assert "lane" in [p["name"] for p in cards if p["in"] == "query"]
    assert [p["name"] for p in stream if p["in"] == "query"] == ["board"]


def test_an_extra_create_card_property_is_caught() -> None:
    document = copy.deepcopy(snapshot())
    request_properties(document, CREATE_CARD)["colour"] = {"type": "string"}
    assert any("create-card" in problem for problem in problems(document))


def test_a_renamed_path_is_caught() -> None:
    document = copy.deepcopy(snapshot())
    paths = document["paths"]
    paths["/api/v2/boards"] = paths.pop("/api/v1/boards")
    assert problems(document) == [
        "missing: GET /api/v1/boards",
        "missing: POST /api/v1/boards",
    ]


def test_an_extra_edit_property_is_caught() -> None:
    document = copy.deepcopy(snapshot())
    request_properties(document, EDIT_CARD)["colour"] = {"type": "string"}
    assert any("edit-card" in problem for problem in problems(document))


def test_a_missing_edit_method_is_caught() -> None:
    document = copy.deepcopy(snapshot())
    del document["paths"]["/api/v1/boards/{board}/cards/{card_id}"]["patch"]
    assert problems(document) == [
        "missing: PATCH /api/v1/boards/{board}/cards/{card_id}"
    ]


def test_a_missing_move_revision_is_caught() -> None:
    document = copy.deepcopy(snapshot())
    del request_properties(document, MOVE_CARD)["revision"]
    assert any("move properties" in problem for problem in problems(document))


def test_an_extra_move_property_is_caught() -> None:
    document = copy.deepcopy(snapshot())
    request_properties(document, MOVE_CARD)["colour"] = {"type": "string"}
    assert any("move properties" in problem for problem in problems(document))


def test_a_lane_that_normalising_would_change_is_caught() -> None:
    document = copy.deepcopy(snapshot())
    request_properties(document, MOVE_CARD)["lane"]["enum"].append("Needs_Input")
    assert any("normalising" in problem for problem in problems(document))
