"""The client against the saved OpenAPI document of the server.

`problems` lists every way the document differs from what the client sends, so
the same function is also run on damaged copies to show it can fail. Response
bodies are described only as plain objects in today's document, except the
comment answers; the keys the client reads from cards (`comment_count` and
`open_questions` among them) are checked by the end-to-end test.
"""

import copy
import json
from pathlib import Path
from typing import Any

from kaban_cli.commands import CARD_FIELDS
from kaban_client.lanes import normalise_lane
from kaban_client.shapes import COMMENT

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
    ("put", "/api/v1/boards/{board}/cards/{card_id}/eta"),
    ("post", "/api/v1/boards/{board}/cards/{card_id}/move"),
    ("get", "/api/v1/events/stream"),
    ("get", "/api/v1/boards/{board}/workflow"),
    ("put", "/api/v1/boards/{board}/workflow"),
    # add-card-comments
    ("get", "/api/v1/boards/{board}/cards/{card_id}/comments"),
    ("post", "/api/v1/boards/{board}/cards/{card_id}/comments"),
    # Runs and whoami (`add-runs`).
    ("post", "/api/v1/boards/{board}/cards/{card_id}/runs"),
    ("get", "/api/v1/boards/{board}/cards/{card_id}/runs"),
    ("get", "/api/v1/boards/{board}/cards/{card_id}/runs/{run_id}"),
    ("post", "/api/v1/boards/{board}/cards/{card_id}/runs/{run_id}/report"),
    ("get", "/api/v1/boards/{board}/open-runs"),
    ("get", "/api/v1/whoami"),
    # add-overview
    ("get", "/api/v1/overview"),
    # Board deletes (`add-board-delete`).
    ("post", "/api/v1/boards/{board}/delete"),
    # Board renames.
    ("patch", "/api/v1/boards/{board}"),
]
DELETE_BOARD = ("post", "/api/v1/boards/{board}/delete")
RENAME_BOARD = ("patch", "/api/v1/boards/{board}")
OVERVIEW = ("get", "/api/v1/overview")
OVERVIEW_GROUPS = [
    "waiting-on-me", "agents-working", "waiting-outside", "stuck", "recently-done",
]  # fmt: skip
STUCK_REASONS = [
    "run-failed", "run-stalled", "run-aged", "outcome-not-moved", "lane-aged",
]  # fmt: skip
CREATE_CARD = ("post", "/api/v1/boards/{board}/cards")
EDIT_CARD = ("patch", "/api/v1/boards/{board}/cards/{card_id}")
SET_CARD_ETA = ("put", "/api/v1/boards/{board}/cards/{card_id}/eta")
MOVE_CARD = ("post", "/api/v1/boards/{board}/cards/{card_id}/move")
CREATE_BOARD = ("post", "/api/v1/boards")
REPLACE_WORKFLOW = ("put", "/api/v1/boards/{board}/workflow")
LIST_COMMENTS = ("get", "/api/v1/boards/{board}/cards/{card_id}/comments")
ADD_COMMENT = ("post", "/api/v1/boards/{board}/cards/{card_id}/comments")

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
    SET_CARD_ETA: set(),
    MOVE_CARD: {"lane"},
    REPLACE_WORKFLOW: {"workflow"},
    ADD_COMMENT: {"text"},
    CLAIM_RUN: {"lane_revision"},
    REPORT_RUN: {"state"},
    DELETE_BOARD: {"confirm"},
    RENAME_BOARD: {"name"},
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
    eta_wanted = {"actor", "eta", "eta_status", "eta_note"}
    eta_sent = set(request_properties(document, SET_CARD_ETA))
    if eta_sent != eta_wanted:
        found.append(f"card-eta properties differ: {sorted(eta_sent ^ eta_wanted)}")
    # The definition itself is not compared: the client does not know its keys.
    created = set(request_properties(document, CREATE_BOARD))
    if created != {"key", "name", "actor", "workflow"}:
        found.append(f"create-board properties are {sorted(created)}")
    replaced = set(request_properties(document, REPLACE_WORKFLOW))
    if replaced != {"actor", "workflow"}:
        found.append(f"replace-workflow properties are {sorted(replaced)}")
    move = request_properties(document, MOVE_CARD)
    if set(move) != {"lane", "actor", "revision", "lane_revision"}:
        found.append(f"move properties are {sorted(move)}")
    found += run_problems(document)
    found += delete_problems(document)
    found += rename_problems(document)
    for lane in move.get("lane", {}).get("enum", []):
        if normalise_lane(lane) != lane:
            found.append(f"normalising the lane {lane!r} changes it")
    found += overview_problems(document)
    return found + required_problems(document) + comment_problems(document)


def response_schema(
    document: dict[str, Any], call: tuple[str, str], status: str
) -> dict[str, Any]:
    """The schema of an answer, following one `$ref` into the components."""
    method, path = call
    responses = document["paths"][path][method]["responses"]
    schema: dict[str, Any] = responses[status]["content"]["application/json"]["schema"]
    if "$ref" in schema:
        name = schema["$ref"].removeprefix("#/components/schemas/")
        schema = document["components"]["schemas"][name]
    return schema


def comment_problems(document: dict[str, Any]) -> list[str]:
    """The comment calls: what `card comment` may send, and that the answers
    are described with the keys the client reads (the comment routes, unlike
    the others, describe their answers)."""
    found: list[str] = []
    sent = set(request_properties(document, ADD_COMMENT))
    if sent != {"actor", "text", "kind", "answers"}:
        found.append(f"add-comment properties are {sorted(sent)}")
    read = {*COMMENT, "answers"}
    added = set(response_schema(document, ADD_COMMENT, "201").get("properties", {}))
    if not read <= added:
        found.append(f"a comment lacks {sorted(read - added)}")
    listed = response_schema(document, LIST_COMMENTS, "200").get("properties", {})
    if "comments" not in listed:
        found.append("the comment list lacks comments")
    return found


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


def overview_problems(document: dict[str, Any]) -> list[str]:
    """The overview: the two parameters the client sends, the groups it names,
    and the keys of the answer, a group and an entry that it reads."""
    found: list[str] = []
    method, path = OVERVIEW
    parameters = {
        item["name"]: item for item in document["paths"][path][method]["parameters"]
    }
    if set(parameters) != {"group", "limit"}:
        found.append(f"overview parameters are {sorted(parameters)}")
        return found
    if parameters["group"]["schema"].get("enum") != OVERVIEW_GROUPS:
        found.append("overview groups differ")
    limit = parameters["limit"]["schema"]
    if limit.get("type") != "integer" or limit.get("minimum") != 0:
        found.append("overview limit is not an integer from 0")
    schemas = document.get("components", {}).get("schemas", {})
    for name, keys in (
        ("OverviewOut", {"at", "last_event", "groups"}),
        ("GroupOut", {"group", "count", "entries"}),
        ("EntryOut", {"card", "board_name", "lane_name", "lane_entered", "reasons"}),
    ):
        required = set(schemas.get(name, {}).get("required", []))
        if required != keys:
            found.append(f"{name} keys differ: {sorted(required ^ keys)}")
    reasons = schemas.get("EntryOut", {}).get("properties", {}).get("reasons", {})
    if reasons.get("items", {}).get("enum") != STUCK_REASONS:
        found.append("overview stuck reasons differ")
    if response_schema(document, OVERVIEW, "200").get("title") != "OverviewOut":
        found.append("the overview answer is not described")
    return found


def test_an_overview_without_a_parameter_is_caught() -> None:
    document = copy.deepcopy(snapshot())
    operation = document["paths"][OVERVIEW[1]]["get"]
    operation["parameters"] = [
        item for item in operation["parameters"] if item["name"] != "limit"
    ]
    assert problems(document) == ["overview parameters are ['group']"]


def test_a_changed_overview_entry_is_caught() -> None:
    document = copy.deepcopy(snapshot())
    document["components"]["schemas"]["EntryOut"]["required"].remove("reasons")
    assert problems(document) == ["EntryOut keys differ: ['reasons']"]


def delete_problems(document: dict[str, Any]) -> list[str]:
    """`board delete`: exactly `actor` and `confirm` sent, and the keys of the
    answer the client reads."""
    found: list[str] = []
    sent = set(request_properties(document, DELETE_BOARD))
    if sent != {"actor", "confirm"}:
        found.append(f"delete-board properties are {sorted(sent)}")
    answer = response_schema(document, DELETE_BOARD, "200")
    if set(answer.get("required", [])) != {"board", "cards", "deleted_at"}:
        found.append(f"a board delete answers {sorted(answer.get('required', []))}")
    return found


def rename_problems(document: dict[str, Any]) -> list[str]:
    """`board rename`: exactly `actor` and `name` sent, and the keys of the
    `BoardOut` answer the client reads."""
    found: list[str] = []
    sent = set(request_properties(document, RENAME_BOARD))
    if sent != {"actor", "name"}:
        found.append(f"rename-board properties are {sorted(sent)}")
    answer = response_schema(document, RENAME_BOARD, "200")
    if set(answer.get("required", [])) != {"key", "name", "created"}:
        found.append(f"a board rename answers {sorted(answer.get('required', []))}")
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
    assert [p["name"] for p in stream if p["in"] == "query"] == [
        "board",
        "last_event_id",
    ]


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


def test_an_extra_replace_workflow_property_is_caught() -> None:
    document = copy.deepcopy(snapshot())
    request_properties(document, REPLACE_WORKFLOW)["colour"] = {"type": "string"}
    assert any("replace-workflow" in problem for problem in problems(document))


def test_a_missing_replace_workflow_method_is_caught() -> None:
    document = copy.deepcopy(snapshot())
    del document["paths"]["/api/v1/boards/{board}/workflow"]["put"]
    assert problems(document) == ["missing: PUT /api/v1/boards/{board}/workflow"]


def test_a_missing_board_workflow_property_is_caught() -> None:
    document = copy.deepcopy(snapshot())
    del request_properties(document, CREATE_BOARD)["workflow"]
    assert any("create-board" in problem for problem in problems(document))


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


# add-card-comments


def test_the_comment_calls_match_and_describe_their_answers() -> None:
    for document in (snapshot(), identity_snapshot()):
        assert comment_problems(document) == []
    assert "actor" in request_required(snapshot(), ADD_COMMENT)
    assert "actor" not in request_required(identity_snapshot(), ADD_COMMENT)
    operation = identity_snapshot()["paths"][ADD_COMMENT[1]]["post"]
    assert operation["security"] == [{"bearer": []}]
    assert "security" not in identity_snapshot()["paths"][LIST_COMMENTS[1]]["get"]


def test_a_removed_comment_route_is_caught() -> None:
    document = copy.deepcopy(snapshot())
    del document["paths"]["/api/v1/boards/{board}/cards/{card_id}/comments"]["post"]
    assert problems(document) == [
        "missing: POST /api/v1/boards/{board}/cards/{card_id}/comments"
    ]


def test_an_extra_comment_property_is_caught() -> None:
    document = copy.deepcopy(snapshot())
    request_properties(document, ADD_COMMENT)["colour"] = {"type": "string"}
    assert any("add-comment" in problem for problem in problems(document))


def test_a_comment_answer_without_a_key_the_client_reads_is_caught() -> None:
    document = copy.deepcopy(snapshot())
    del document["components"]["schemas"]["CommentOut"]["properties"]["author"]
    assert problems(document) == ["a comment lacks ['author']"]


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


def test_a_missing_eta_route_is_caught() -> None:
    document = copy.deepcopy(snapshot())
    del document["paths"][SET_CARD_ETA[1]]
    assert problems(document) == [f"missing: PUT {SET_CARD_ETA[1]}"]


def test_an_extra_eta_property_is_caught() -> None:
    document = copy.deepcopy(snapshot())
    request_properties(document, SET_CARD_ETA)["colour"] = {"type": "string"}
    assert any("card-eta" in problem for problem in problems(document))


def test_a_missing_delete_path_is_caught() -> None:
    document = snapshot()
    del document["paths"]["/api/v1/boards/{board}/delete"]
    assert problems(document) == ["missing: POST /api/v1/boards/{board}/delete"]


def test_an_extra_delete_property_is_caught() -> None:
    document = copy.deepcopy(snapshot())
    request_properties(document, DELETE_BOARD)["force"] = {"type": "boolean"}
    assert any("delete-board properties" in p for p in problems(document))


def test_a_delete_answer_without_deleted_at_is_caught() -> None:
    document = copy.deepcopy(snapshot())
    schema = response_schema(document, DELETE_BOARD, "200")
    schema["required"].remove("deleted_at")
    assert any("a board delete answers" in p for p in problems(document))


def test_a_missing_rename_path_is_caught() -> None:
    document = copy.deepcopy(snapshot())
    del document["paths"]["/api/v1/boards/{board}"]["patch"]
    assert problems(document) == ["missing: PATCH /api/v1/boards/{board}"]


def test_an_extra_rename_property_is_caught() -> None:
    document = copy.deepcopy(snapshot())
    request_properties(document, RENAME_BOARD)["key"] = {"type": "string"}
    assert any("rename-board properties" in p for p in problems(document))


def test_a_rename_answer_without_name_is_caught() -> None:
    document = copy.deepcopy(snapshot())
    schema = response_schema(document, RENAME_BOARD, "200")
    schema["required"].remove("name")
    assert any("a board rename answers" in p for p in problems(document))
