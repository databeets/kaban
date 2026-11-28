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
# Saved from a server with identity on (KABAN_TOKENS_FILE set), where `actor`
# is optional.
IDENTITY_SNAPSHOT = Path(__file__).parent / "openapi.identity.snapshot.json"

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
    # Runs and whoami (`add-runs`).
    ("post", "/api/v1/boards/{board}/cards/{card_id}/runs"),
    ("get", "/api/v1/boards/{board}/cards/{card_id}/runs"),
    ("get", "/api/v1/boards/{board}/cards/{card_id}/runs/{run_id}"),
    ("post", "/api/v1/boards/{board}/cards/{card_id}/runs/{run_id}/report"),
    ("get", "/api/v1/boards/{board}/open-runs"),
    ("get", "/api/v1/whoami"),
]
CREATE_CARD = ("post", "/api/v1/boards/{board}/cards")
EDIT_CARD = ("patch", "/api/v1/boards/{board}/cards/{card_id}")
MOVE_CARD = ("post", "/api/v1/boards/{board}/cards/{card_id}/move")
CREATE_BOARD = ("post", "/api/v1/boards")
CLAIM_RUN = ("post", "/api/v1/boards/{board}/cards/{card_id}/runs")
REPORT_RUN = ("post", "/api/v1/boards/{board}/cards/{card_id}/runs/{run_id}/report")
# What the client may send in each run body, and the keys of a run it reads.
CLAIM_PROPERTIES = {"actor", "lane_revision", "reporter"}
REPORT_PROPERTIES = {"actor", "state", "note", "cost_usd", "question"}
RUN_KEYS = {
    "id", "board", "card", "lane", "lane_revision", "state", "skill", "runner",
    "claimed_by", "reporter", "claimed", "started", "ended", "end_reason",
    "ended_by", "cost_usd", "question", "note",
}  # fmt: skip
CARD_RUN_KEYS = {"id", "state", "runner", "claimed_by", "claimed", "started", "ended"}
# What each write always sends. `actor` is left out with an access token, so a
# document may require it (a server with identity off) or not (identity on).
ALWAYS_SENT = {
    CREATE_BOARD: {"key", "name"},
    CREATE_CARD: {"title"},
    EDIT_CARD: {"revision"},
    MOVE_CARD: {"lane"},
    CLAIM_RUN: {"lane_revision"},
    REPORT_RUN: {"state"},
}


def request_properties(
    document: dict[str, Any], call: tuple[str, str]
) -> dict[str, Any]:
    method, path = call
    content = document["paths"][path][method]["requestBody"]["content"]
    properties: dict[str, Any] = content["application/json"]["schema"]["properties"]
    return properties


def request_required(document: dict[str, Any], call: tuple[str, str]) -> set[str]:
    method, path = call
    content = document["paths"][path][method]["requestBody"]["content"]
    return set(content["application/json"]["schema"].get("required", []))


def required_problems(document: dict[str, Any]) -> list[str]:
    """A write that needs a key the client does not always send, `actor` apart."""
    found: list[str] = []
    for call, sent in ALWAYS_SENT.items():
        extra = request_required(document, call) - sent - {"actor"}
        if extra:
            found.append(f"{call[1]} requires {sorted(extra)}")
        if "actor" not in request_properties(document, call):
            found.append(f"{call[1]} does not accept actor")
    return found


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
    if set(move) != {"lane", "actor", "revision", "lane_revision"}:
        found.append(f"move properties are {sorted(move)}")
    found += run_problems(document)
    for lane in move.get("lane", {}).get("enum", []):
        if normalise_lane(lane) != lane:
            found.append(f"normalising the lane {lane!r} changes it")
    return found + required_problems(document)


def run_problems(document: dict[str, Any]) -> list[str]:
    """The run bodies the client sends, and the run objects it reads."""
    found: list[str] = []
    for name, call, wanted in (
        ("claim", CLAIM_RUN, CLAIM_PROPERTIES),
        ("report", REPORT_RUN, REPORT_PROPERTIES),
    ):
        sent = set(request_properties(document, call))
        if sent != wanted:
            found.append(f"{name} properties differ: {sorted(sent ^ wanted)}")
    schemas = document.get("components", {}).get("schemas", {})
    run = set(schemas.get("RunOut", {}).get("required", []))
    if run != RUN_KEYS:
        found.append(f"run keys differ: {sorted(run ^ RUN_KEYS)}")
    card_run = set(schemas.get("RunSummaryOut", {}).get("required", []))
    if card_run != CARD_RUN_KEYS:
        found.append(f"card run keys differ: {sorted(card_run ^ CARD_RUN_KEYS)}")
    return found


def snapshot() -> dict[str, Any]:
    document: dict[str, Any] = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
    return document


def test_the_client_matches_the_saved_document() -> None:
    assert problems(snapshot()) == []


def test_the_lane_is_any_string_since_lanes_are_per_board() -> None:
    # Since board workflows, each board names its own lanes, so the document
    # has no lane enum; the server judges the lane (400 for one it lacks).
    lane = request_properties(snapshot(), MOVE_CARD)["lane"]
    assert lane == {"title": "Lane", "type": "string"}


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
    lane = request_properties(document, MOVE_CARD)["lane"]
    lane.setdefault("enum", ["needs-input"]).append("Needs_Input")
    assert any("normalising" in problem for problem in problems(document))


def identity_snapshot() -> dict[str, Any]:
    document: dict[str, Any] = json.loads(IDENTITY_SNAPSHOT.read_text(encoding="utf-8"))
    return document


def test_the_client_matches_a_server_with_identity_on() -> None:
    document = identity_snapshot()
    assert problems(document) == []
    for method, path in ALWAYS_SENT:
        assert "actor" not in request_required(document, (method, path)), path
        assert "actor" in request_required(snapshot(), (method, path)), path
        operation = document["paths"][path][method]
        assert operation["security"] == [{"bearer": []}], path
        assert {"401", "403", "503"} <= set(operation["responses"]), path


def test_a_write_that_needs_more_than_the_client_sends_is_caught() -> None:
    document = copy.deepcopy(identity_snapshot())
    method, path = CREATE_CARD
    schema = document["paths"][path][method]["requestBody"]["content"][
        "application/json"
    ]["schema"]
    schema["required"].append("goal")
    assert problems(document) == [f"{path} requires ['goal']"]


def test_a_missing_report_path_is_caught() -> None:
    document = copy.deepcopy(snapshot())
    del document["paths"][REPORT_RUN[1]]
    assert problems(document) == [f"missing: POST {REPORT_RUN[1]}"]


def test_an_extra_claim_property_is_caught() -> None:
    document = copy.deepcopy(snapshot())
    request_properties(document, CLAIM_RUN)["skill"] = {"type": "string"}
    assert problems(document) == ["claim properties differ: ['skill']"]


def test_a_changed_run_object_is_caught() -> None:
    document = copy.deepcopy(snapshot())
    document["components"]["schemas"]["RunOut"]["required"].remove("note")
    assert problems(document) == ["run keys differ: ['note']"]


def test_the_run_answers_and_whoami_are_described() -> None:
    paths = snapshot()["paths"]
    claim = paths[CLAIM_RUN[1]]["post"]["responses"]
    assert {"201", "400", "403", "404", "409"} <= set(claim)
    report = paths[REPORT_RUN[1]]["post"]["responses"]
    assert {"200", "400", "403", "404", "409"} <= set(report)
    conflict = snapshot()["components"]["schemas"]["RunConflictBody"]
    assert set(conflict["properties"]) == {"error", "reason", "run"}
    assert "security" not in paths["/api/v1/whoami"]["get"]
    identity = identity_snapshot()["paths"]["/api/v1/whoami"]["get"]
    assert identity["security"] == [{"bearer": []}]
    assert {"401", "503"} <= set(identity["responses"])
