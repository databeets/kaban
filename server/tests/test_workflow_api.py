"""Workflows over HTTP: create, read, replace, moves, safety and order of checks."""

import copy
import json
import sqlite3
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from kaban.events import EventHub, Subscription
from kaban.requests import BoardCreate, WorkflowReplace
from kaban.sqlite_store import DB_FILE
from kaban.workflow import DEFAULT_WORKFLOW, workflow_json
from tests.helpers import OWNER, assert_error, build_app_and_hub, make_board, snapshot
from tests.workflow_helpers import document_review, factory

DEFAULT_IN_FULL = workflow_json(DEFAULT_WORKFLOW)
JSON = {"Content-Type": "application/json"}
LANE_KEYS = {
    "slug",
    "name",
    "kind",
    "display",
    "skill",
    "runner",
    "skills_by_type",
}


class Api:
    """A test client with the hub behind it, to see which events were emitted."""

    def __init__(self, client: TestClient, hub: EventHub, data_dir: Path) -> None:
        self.client = client
        self.hub = hub
        self.data_dir = data_dir
        self.listener: Subscription = hub.subscribe()

    def events(self) -> list[dict[str, Any]]:
        found: list[dict[str, Any]] = []
        while not self.listener.queue.empty():
            found.append(self.listener.queue.get_nowait().to_json())
        return found

    def board(self, key: str, workflow: dict[str, Any] | None = None) -> Any:
        body: dict[str, Any] = {"key": key, "name": key.title(), **OWNER}
        if workflow is not None:
            body["workflow"] = workflow
        return self.client.post("/api/v1/boards", json=body)

    def card(self, board: str, actor: str = "owner") -> dict[str, Any]:
        response = self.client.post(
            f"/api/v1/boards/{board}/cards", json={"title": "Review", "actor": actor}
        )
        assert response.status_code == 201, response.text
        card: dict[str, Any] = response.json()
        return card

    def move(self, card: dict[str, Any], lane: str, actor: str = "owner") -> Any:
        return self.client.post(
            f"/api/v1/boards/{card['board']}/cards/{card['id']}/move",
            json={"lane": lane, "actor": actor},
        )

    def walk(self, card: dict[str, Any], *steps: tuple[str, str]) -> dict[str, Any]:
        for lane, actor in steps:
            response = self.move(card, lane, actor)
            assert response.status_code == 200, response.text
            card = response.json()
        return card

    def read(self, card: dict[str, Any]) -> dict[str, Any]:
        found: dict[str, Any] = self.client.get(
            f"/api/v1/boards/{card['board']}/cards/{card['id']}"
        ).json()
        return found

    def workflow(self, board: str) -> Any:
        return self.client.get(f"/api/v1/boards/{board}/workflow")

    def replace(self, board: str, workflow: Any, actor: str = "owner") -> Any:
        return self.client.put(
            f"/api/v1/boards/{board}/workflow",
            json={"actor": actor, "workflow": workflow},
        )

    def stored_workflow(self, board: str) -> str | None:
        with sqlite3.connect(self.data_dir / DB_FILE) as conn:
            row = conn.execute(
                "SELECT workflow_json FROM boards WHERE key = ?", (board,)
            ).fetchone()
            assert row is not None
            value: str | None = row[0]
            return value

    def boards(self) -> list[str]:
        listed = self.client.get("/api/v1/boards").json()["boards"]
        return [board["key"] for board in listed]


@pytest.fixture
def api(tmp_path: Path) -> Iterator[Api]:
    data_dir = tmp_path / "data"
    app, hub = build_app_and_hub(data_dir)
    with TestClient(app, base_url="http://localhost") as client:
        yield Api(client, hub, data_dir)


def docs_example(**changes: Any) -> dict[str, Any]:
    data = document_review()
    data.update(changes)
    return data


def lane_of(data: dict[str, Any], slug: str) -> dict[str, Any]:
    found: dict[str, Any] = next(lane for lane in data["lanes"] if lane["slug"] == slug)
    return found


def without_revising() -> dict[str, Any]:
    data = document_review()
    data["lanes"] = [lane for lane in data["lanes"] if lane["slug"] != "revising"]
    data["transitions"] = [
        row for row in data["transitions"] if "revising" not in (row["from"], row["to"])
    ]
    return data


# 5.1 request models: they describe a definition and pass it on as sent


def test_models_pass_the_definition_on_as_sent() -> None:
    data = document_review()
    lane_of(data, "drafted").update(display=None, color="red")  # not judged here
    body = BoardCreate.model_validate(
        {"key": "docs", "name": "Docs", **OWNER, "workflow": data}, strict=True
    )
    assert body.has_workflow and body.workflow == data
    values: list[object] = [None, "x", 3, []]
    for value in values:
        replaced = WorkflowReplace.model_validate(
            {**OWNER, "workflow": value}, strict=True
        )
        assert replaced.workflow == value
    plain = BoardCreate.model_validate(
        {"key": "docs", "name": "Docs", **OWNER}, strict=True
    )
    assert not plain.has_workflow


def test_models_still_refuse_unknown_body_keys_and_a_missing_workflow() -> None:
    with pytest.raises(ValidationError):
        WorkflowReplace.model_validate({**OWNER, "workflow": {}, "force": True})
    with pytest.raises(ValidationError):
        WorkflowReplace.model_validate(OWNER)
    with pytest.raises(ValidationError):
        BoardCreate.model_validate({"key": "docs", "name": "D", **OWNER, "lanes": []})


# 1.7 every refusal of a definition names the exact place, in one style


def path_of(change: Any) -> dict[str, Any]:
    data = document_review()
    change(data)
    return data


PLACES: list[tuple[str, Any, str]] = [
    (
        "kind of the third lane",
        lambda d: d["lanes"][2].update(kind="robot"),
        "lanes[2].kind",
    ),
    (
        "by of the first transition",
        lambda d: d["transitions"][0].update(by=["reviewer"]),
        "transitions[0].by",
    ),
    ("slug a number", lambda d: d["lanes"][1].update(slug=1), "lanes[1].slug"),
    ("unknown lane key", lambda d: d["lanes"][3].update(color=None), "lanes[3].color"),
    (
        "display null is fine, hidden is not",
        lambda d: d["lanes"][4].update(display="hidden"),
        "lanes[4].display",
    ),
    (
        "by not a list",
        lambda d: d["transitions"][5].update(by="owner"),
        "transitions[5].by",
    ),
    (
        "from_ instead of from",
        lambda d: d["transitions"][1].update({"from_": "x"}),
        "transitions[1].from_",
    ),
    ("start null", lambda d: d.update(start=None), "start"),
    ("lanes not a list", lambda d: d.update(lanes="drafted"), "lanes"),
    ("unknown top key", lambda d: d.update(nudges={}), "nudges"),
    (
        "actor list item",
        lambda d: d["actors"].update(owner=["owner", 3]),
        "actors.owner[1]",
    ),
    (
        "repeated slug",
        lambda d: d["lanes"].append(
            {"slug": "drafted", "name": "Drafted again", "kind": "queue"}
        ),
        "lanes[5].slug",
    ),
]


@pytest.mark.parametrize(
    ("change", "place"),
    [(change, place) for _, change, place in PLACES],
    ids=[name for name, _, _ in PLACES],
)
def test_refusals_name_the_place_on_create_and_on_replace(
    api: Api, change: Any, place: str
) -> None:
    created = api.board("docs", path_of(change))
    assert_error(created, 400)
    assert f"workflow.{place}" in created.json()["error"], created.json()
    api.board("alpha")
    replaced = api.replace("alpha", path_of(change))
    assert_error(replaced, 400)
    assert replaced.json()["error"] == created.json()["error"]


@pytest.mark.parametrize("value", [None, "x", 3, [], True])
def test_a_workflow_that_is_not_an_object(api: Api, value: Any) -> None:
    created = api.client.post(
        "/api/v1/boards", json={"key": "docs", "name": "D", **OWNER, "workflow": value}
    )
    assert_error(created, 400)
    assert created.json()["error"] == "workflow must be an object"
    api.board("alpha")
    assert_error(api.replace("alpha", value), 400)
    assert api.boards() == ["alpha"]


def test_lengths_are_counted_in_code_points_over_http(api: Api) -> None:
    data = document_review()
    lane_of(data, "drafted")["name"] = "\U0001f600" * 40
    lane_of(data, "revising")["skill"] = "\u00e9" * 100
    assert api.board("docs", data).status_code == 201
    lanes = api.workflow("docs").json()["lanes"]
    assert lanes[0]["name"] == "\U0001f600" * 40
    assert lanes[2]["skill"] == "\u00e9" * 100
    too_long = document_review()
    too_long["actors"]["owner"] = ["owner", "o" * 101]
    response = api.board("other", too_long)
    assert_error(response, 400)
    assert "actors.owner[1]" in response.json()["error"]


# 5.2 every board has one workflow


def test_create_a_board_with_a_workflow(api: Api) -> None:
    response = api.board("docs", document_review())
    assert response.status_code == 201
    assert set(response.json()) == {"key", "name", "created"}
    workflow = api.workflow("docs").json()
    assert workflow["start"] == "drafted"
    assert [lane["slug"] for lane in workflow["lanes"]] == [
        "drafted",
        "open-for-comment",
        "revising",
        "awaiting-decision",
        "decided",
    ]
    assert api.client.get("/api/v1/boards/docs/cards").json() == {"cards": []}
    assert api.events() == []  # a board create emits nothing


def test_both_examples_are_accepted(api: Api) -> None:
    for key, example in (("docs", document_review()), ("build", factory())):
        response = api.board(key, example)
        assert response.status_code == 201
        assert set(response.json()) == {"key", "name", "created"}
    assert set(api.boards()) == {"docs", "build"}


def test_keys_of_a_returned_definition(api: Api) -> None:
    api.board("docs", document_review())
    body = api.workflow("docs").json()
    assert set(body) == {
        "start",
        "lanes",
        "transitions",
        "actors",
        "outcomes",
        "aging",
    }
    assert body["outcomes"] == {}
    assert body["aging"] == {}
    assert all(set(lane) == LANE_KEYS for lane in body["lanes"])
    assert all(set(row) == {"from", "to", "by"} for row in body["transitions"])
    assert set(body["actors"]) == {"owner", "dispatcher"}
    revising = body["lanes"][2]
    assert revising == {
        "slug": "revising",
        "name": "Revising",
        "kind": "agent",
        "display": "column",
        "skill": "revise-document",
        "runner": "writer",
        "skills_by_type": None,
    }
    decided = body["lanes"][4]
    assert (decided["kind"], decided["display"]) == ("done", "rail")
    assert (decided["skill"], decided["runner"]) == (None, None)


def test_display_hints_of_the_factory_example(api: Api) -> None:
    api.board("build", factory())
    lanes = api.workflow("build").json()["lanes"]
    assert (lanes[0]["slug"], lanes[0]["kind"], lanes[0]["display"]) == (
        "backlog",
        "queue",
        "rail",
    )
    assert lanes[1]["slug"] == "inbox"
    assert (lanes[-1]["slug"], lanes[-1]["kind"], lanes[-1]["display"]) == (
        "archive",
        "done",
        "rail",
    )
    assert {lane["display"] for lane in lanes[1:-1]} == {"column"}


def test_default_workflow_in_full(api: Api) -> None:
    make_board(api.client)
    response = api.workflow("alpha")
    assert response.status_code == 200
    assert response.json() == DEFAULT_IN_FULL


def test_workflow_of_an_unknown_board(api: Api) -> None:
    assert_error(api.workflow("nosuch"), 404)


def test_left_out_keys_are_filled_in(api: Api) -> None:
    small = {
        "start": "todo",
        "lanes": [
            {"slug": "todo", "name": "To do", "kind": "queue"},
            {"slug": "done", "name": "Done", "kind": "done"},
        ],
        "transitions": [{"from": "todo", "to": "done", "by": ["owner"]}],
    }
    assert api.board("small", small).status_code == 201
    assert api.workflow("small").json() == {
        "start": "todo",
        "lanes": [
            {
                "slug": "todo",
                "name": "To do",
                "kind": "queue",
                "display": "column",
                "skill": None,
                "runner": None,
                "skills_by_type": None,
            },
            {
                "slug": "done",
                "name": "Done",
                "kind": "done",
                "display": "column",
                "skill": None,
                "runner": None,
                "skills_by_type": None,
            },
        ],
        "transitions": [{"from": "todo", "to": "done", "by": ["owner"]}],
        "actors": {"owner": ["owner"], "dispatcher": ["dispatcher"]},
        "outcomes": {},
        "aging": {},
    }

    minimal = {
        "start": "todo",
        "lanes": [
            {"slug": "todo", "kind": "queue"},
            {"slug": "done", "kind": "done"},
        ],
    }
    assert api.board("minimal", minimal).status_code == 201
    assert api.workflow("minimal").json() == {
        "start": "todo",
        "lanes": [
            {
                "slug": "todo",
                "name": "todo",
                "kind": "queue",
                "display": "column",
                "skill": None,
                "runner": None,
                "skills_by_type": None,
            },
            {
                "slug": "done",
                "name": "done",
                "kind": "done",
                "display": "column",
                "skill": None,
                "runner": None,
                "skills_by_type": None,
            },
        ],
        "transitions": [],
        "actors": {"owner": ["owner"], "dispatcher": ["dispatcher"]},
        "outcomes": {},
        "aging": {},
    }
    card = api.card("minimal")
    assert_error(api.move(card, "done", "dispatcher"), 409)
    assert api.move(card, "done", "owner").status_code == 200


def test_a_board_whose_workflow_has_a_lane_done_takes_it(api: Api) -> None:
    small = {
        "start": "todo",
        "lanes": [
            {"slug": "todo", "name": "To do", "kind": "queue"},
            {"slug": "done", "name": "Done", "kind": "done"},
        ],
        "transitions": [{"from": "todo", "to": "done", "by": ["agent"]}],
    }
    api.board("small", small)
    card = api.card("small")
    moved = api.move(card, "done", "agent:x")
    assert moved.status_code == 200 and moved.json()["lane"] == "done"
    listed = api.client.get("/api/v1/boards/small/cards?lane=done").json()["cards"]
    assert [c["id"] for c in listed] == [card["id"]]
    # On a board without a workflow, `done` is still no lane at all.
    make_board(api.client)
    other = api.card("alpha")
    before = snapshot(api.data_dir)
    assert_error(api.move(other, "done"), 400)
    assert_error(api.client.get("/api/v1/boards/alpha/cards?lane=done"), 400)
    assert snapshot(api.data_dir) == before


def longest(count: int) -> dict[str, Any]:
    first = "a" * 30
    lanes = [{"slug": first, "name": "First", "kind": "queue"}]
    lanes += [
        {"slug": f"lane-{n}", "name": f"Lane {n}", "kind": "queue"}
        for n in range(2, count)
    ]
    lanes.append({"slug": "last", "name": "Last", "kind": "done"})
    return {
        "start": first,
        "lanes": lanes,
        "transitions": [{"from": first, "to": "last", "by": ["owner"]}],
    }


def test_longest_slug_and_most_lanes_are_accepted(api: Api) -> None:
    assert api.board("wide", longest(20)).status_code == 201


def rename_drafted(slug: str) -> dict[str, Any]:
    data = document_review()
    lane_of(data, "drafted")["slug"] = slug
    data["start"] = slug
    data["transitions"][0]["from"] = slug
    return data


def with_transition(source: str, target: str, by: str) -> dict[str, Any]:
    data = document_review()
    data["transitions"].append({"from": source, "to": target, "by": [by]})
    return data


def changed(change: Any) -> dict[str, Any]:
    data = document_review()
    change(data)
    return data


INVALID_DEFINITIONS: dict[str, dict[str, Any]] = {
    "unknown kind": changed(lambda d: lane_of(d, "revising").update(kind="robot")),
    "name too long": changed(lambda d: lane_of(d, "drafted").update(name="n" * 41)),
    "unknown display": changed(
        lambda d: lane_of(d, "decided").update(display="hidden")
    ),
    "underscore slug": rename_drafted("first_draft"),
    "reserved slug": rename_drafted("updated"),
    "duplicate slugs": changed(lambda d: lane_of(d, "revising").update(slug="drafted")),
    "too many lanes": changed(lambda d: d.update(longest(21))),
    "actor name too long": docs_example(actors={"owner": ["owner", "o" * 101]}),
    "no done lane": changed(lambda d: lane_of(d, "decided").update(kind="queue")),
    "start names a missing lane": docs_example(start="inbox"),
    "start is a done lane": docs_example(start="decided"),
    "transition to a missing lane": with_transition("drafted", "published", "owner"),
    "unknown actor kind": changed(
        lambda d: d["transitions"][0].update(by=["reviewer"])
    ),
    "transition to its own lane": with_transition("drafted", "drafted", "owner"),
    "previous lane as a source": with_transition("@previous", "decided", "owner"),
    "repeated transition": with_transition("drafted", "open-for-comment", "dispatcher"),
    "a name under two kinds": docs_example(
        actors={"owner": ["owner"], "dispatcher": ["owner"]}
    ),
    "agent names": docs_example(actors={"owner": ["owner"], "agent": ["writer"]}),
    "unknown key": docs_example(nudges={}),
    "unknown lane key": changed(lambda d: lane_of(d, "drafted").update(color=None)),
}


@pytest.mark.parametrize(
    "definition", INVALID_DEFINITIONS.values(), ids=INVALID_DEFINITIONS.keys()
)
def test_an_invalid_definition_is_refused_and_writes_nothing(
    api: Api, definition: dict[str, Any]
) -> None:
    before = snapshot(api.data_dir)
    key = "wide" if len(definition["lanes"]) > 5 else "docs"
    assert_error(api.board(key, definition), 400)
    assert api.boards() == []
    assert not (api.data_dir / "boards" / key).exists()
    assert snapshot(api.data_dir) == before


def test_null_workflow_on_board_create(api: Api) -> None:
    response = api.client.post(
        "/api/v1/boards",
        json={"key": "other", "name": "Other", **OWNER, "workflow": None},
    )
    assert_error(response, 400)
    assert api.boards() == []


def test_other_create_refusals_still_hold(api: Api) -> None:
    make_board(api.client)
    before = snapshot(api.data_dir)
    for body in (
        {"key": "other", "name": "Other", **OWNER, "lanes": []},
        {"key": "Alpha-1", "name": "A", **OWNER, "workflow": document_review()},
        {"key": "other", "name": "", **OWNER},
    ):
        assert_error(api.client.post("/api/v1/boards", json=body), 400)
    duplicate = api.board("alpha", document_review())
    assert_error(duplicate, 409)
    assert api.boards() == ["alpha"]
    assert snapshot(api.data_dir) == before
    assert api.workflow("alpha").json() == DEFAULT_IN_FULL


def test_error_messages_name_the_field(api: Api) -> None:
    message = api.board("docs", docs_example(start="decided")).json()["error"]
    assert "start" in message
    message = api.board("docs", INVALID_DEFINITIONS["unknown kind"]).json()["error"]
    assert "kind" in message


# Moves on a board's own workflow


def docs_with_card(api: Api, actor: str = "owner") -> dict[str, Any]:
    api.board("docs", document_review())
    return api.card("docs", actor)


def test_create_in_the_workflow_start_lane(api: Api) -> None:
    card = docs_with_card(api, "agent:writer")
    assert (card["lane"], card["revision"], card["lane_revision"]) == ("drafted", 1, 1)
    assert card["previous_lane"] is None
    [event] = api.events()
    assert (event["board"], event["lane"], event["from"], event["revision"]) == (
        "docs",
        "drafted",
        None,
        1,
    )
    assert event["key"] == f"{card['id']}:drafted:1"


def test_document_review_from_draft_to_decision(api: Api) -> None:
    card = docs_with_card(api)
    lanes: list[str] = []
    for lane, actor in (
        ("open-for-comment", "owner"),
        ("revising", "dispatcher"),
        ("awaiting-decision", "dispatcher"),
        ("decided", "owner"),
    ):
        response = api.move(card, lane, actor)
        assert response.status_code == 200 and response.json()["lane"] == lane
        lanes.append(lane)
    last = response.json()
    assert (last["revision"], last["lane_revision"], last["previous_lane"]) == (
        5,
        5,
        "awaiting-decision",
    )
    moves = [(e["from"], e["lane"]) for e in api.events() if e["card"] == card["id"]]
    assert moves == [
        (None, "drafted"),
        ("drafted", "open-for-comment"),
        ("open-for-comment", "revising"),
        ("revising", "awaiting-decision"),
        ("awaiting-decision", "decided"),
    ]
    assert api.read(card)["lane"] == "decided"


def test_sent_back_for_another_round_of_comments(api: Api) -> None:
    card = api.walk(
        docs_with_card(api),
        ("open-for-comment", "owner"),
        ("revising", "owner"),
        ("awaiting-decision", "dispatcher"),
    )
    response = api.move(card, "open-for-comment", "owner")
    assert response.status_code == 200
    assert response.json()["lane"] == "open-for-comment"


def assert_refused_without_effect(
    api: Api, card: dict[str, Any], lane: str, actor: str, status: int
) -> None:
    api.events()
    before = snapshot(api.data_dir)
    read = api.read(card)
    assert_error(api.move(card, lane, actor), status)
    assert snapshot(api.data_dir) == before
    assert api.read(card) == read
    assert api.events() == []


def test_a_move_the_workflow_does_not_list(api: Api) -> None:
    card = docs_with_card(api)
    assert_refused_without_effect(api, card, "decided", "dispatcher", 409)
    read = api.read(card)
    assert (read["lane"], read["revision"]) == ("drafted", 1)
    moved = api.move(card, "decided", "owner")
    assert moved.status_code == 200 and moved.json()["lane"] == "decided"


def test_wrong_kinds_of_actor(api: Api) -> None:
    card = docs_with_card(api)
    assert_refused_without_effect(api, card, "open-for-comment", "agent:writer", 403)
    assert_refused_without_effect(api, card, "open-for-comment", "Owner", 403)
    card = api.walk(
        card,
        ("open-for-comment", "owner"),
        ("revising", "owner"),
        ("awaiting-decision", "dispatcher"),
    )
    assert_refused_without_effect(api, card, "decided", "dispatcher", 403)


def test_a_listed_name_counts_as_its_kind(api: Api) -> None:
    data = document_review()
    data["actors"]["owner"] = ["owner", "desk"]
    api.board("docs", data)
    card = api.card("docs")
    response = api.move(card, "open-for-comment", "desk")
    assert response.status_code == 200
    assert response.json()["lane"] == "open-for-comment"


def test_factory_backlog_and_archive_rules(api: Api) -> None:
    api.board("build", factory())
    card = api.walk(api.card("build"), ("propose", "owner"))
    assert_refused_without_effect(api, card, "approve", "agent:helper", 403)
    assert api.move(card, "backlog", "owner").json()["lane"] == "backlog"
    assert api.move(card, "archive", "owner").json()["lane"] == "archive"
    assert api.move(card, "inbox", "owner").json()["lane"] == "inbox"
    assert_refused_without_effect(api, card, "implement", "dispatcher", 409)
    other = api.walk(api.card("build"), ("backlog", "owner"))
    assert_refused_without_effect(api, other, "propose", "dispatcher", 409)
    assert api.move(other, "inbox", "owner").json()["lane"] == "inbox"
    assert_refused_without_effect(api, other, "backlog", "agent:helper", 403)
    assert api.move(other, "propose", "owner").json()["lane"] == "propose"


def test_factory_backwards_moves_allowed_and_forward_skips_refused(api: Api) -> None:
    api.board("build", factory())
    # needs-input -> backlog, inbox, propose, archive, and @previous (implement)
    for target in ("backlog", "inbox", "propose", "archive"):
        card = api.walk(
            api.card("build"), ("propose", "owner"), ("needs-input", "dispatcher")
        )
        assert api.move(card, target, "owner").json()["lane"] == target
    from_impl = api.walk(
        api.card("build"),
        ("propose", "owner"),
        ("approve", "dispatcher"),
        ("implement", "owner"),
        ("needs-input", "dispatcher"),
    )
    assert api.move(from_impl, "implement", "owner").json()["lane"] == "implement"

    # propose -> inbox/backlog, approve -> backlog/inbox
    for target in ("backlog", "inbox"):
        c = api.walk(api.card("build"), ("propose", "owner"))
        assert api.move(c, target, "owner").json()["lane"] == target
        a = api.walk(
            api.card("build"), ("propose", "owner"), ("approve", "dispatcher")
        )
        assert api.move(a, target, "owner").json()["lane"] == target

    # implement -> approve, propose, inbox, backlog
    for target in ("approve", "propose", "inbox", "backlog"):
        c = api.walk(
            api.card("build"),
            ("propose", "owner"),
            ("approve", "dispatcher"),
            ("implement", "owner"),
        )
        assert api.move(c, target, "owner").json()["lane"] == target

    # verify -> propose, inbox, backlog
    for target in ("propose", "inbox", "backlog"):
        c = api.walk(
            api.card("build"),
            ("propose", "owner"),
            ("approve", "dispatcher"),
            ("implement", "owner"),
            ("verify", "dispatcher"),
        )
        assert api.move(c, target, "owner").json()["lane"] == target

    # archive -> inbox, backlog
    for target in ("inbox", "backlog"):
        c = api.walk(api.card("build"), ("archive", "owner"))
        assert api.move(c, target, "owner").json()["lane"] == target

    # Owner may jump directly between any two valid lanes; non-owners follow rules.
    c_backlog = api.walk(api.card("build"), ("backlog", "owner"))
    assert_refused_without_effect(api, c_backlog, "propose", "dispatcher", 409)
    assert api.move(c_backlog, "propose", "owner").json()["lane"] == "propose"
    c_inbox = api.card("build")
    assert_refused_without_effect(api, c_inbox, "implement", "dispatcher", 409)
    assert api.move(c_inbox, "implement", "owner").json()["lane"] == "implement"
    c_propose = api.walk(api.card("build"), ("propose", "owner"))
    assert_refused_without_effect(api, c_propose, "approve", "agent:worker", 403)
    assert api.move(c_propose, "approve", "owner").json()["lane"] == "approve"
    c_needs = api.walk(
        api.card("build"), ("propose", "owner"), ("needs-input", "dispatcher")
    )
    assert_refused_without_effect(api, c_needs, "implement", "dispatcher", 409)
    assert api.move(c_needs, "implement", "owner").json()["lane"] == "implement"


def test_needs_input_goes_back_where_it_came_from(api: Api) -> None:
    api.board("build", factory())
    card = api.walk(
        api.card("build"), ("propose", "owner"), ("needs-input", "dispatcher")
    )
    assert_refused_without_effect(api, card, "propose", "dispatcher", 403)
    response = api.move(card, "propose", "owner")
    assert response.status_code == 200 and response.json()["lane"] == "propose"


def test_same_lane_move_on_a_strict_board(api: Api) -> None:
    card = docs_with_card(api)
    api.events()
    before = snapshot(api.data_dir)
    response = api.move(card, "drafted", "agent:writer")
    assert response.status_code == 200 and response.json()["revision"] == 1
    assert snapshot(api.data_dir) == before and api.events() == []


def test_lanes_are_the_board_own(api: Api) -> None:
    card = docs_with_card(api)
    assert_refused_without_effect(api, card, "propose", "owner", 400)
    make_board(api.client)
    alpha_card = api.card("alpha")
    assert_refused_without_effect(api, alpha_card, "drafted", "owner", 400)


def test_filter_by_a_lane_of_the_board_workflow(api: Api) -> None:
    card = docs_with_card(api)
    api.card("docs")
    api.move(card, "open-for-comment")
    listed = api.client.get("/api/v1/boards/docs/cards?lane=open-for-comment")
    assert listed.status_code == 200
    assert [c["id"] for c in listed.json()["cards"]] == [card["id"]]
    assert_error(api.client.get("/api/v1/boards/docs/cards?lane=inbox"), 400)


def test_any_actor_makes_any_move_on_a_default_board(api: Api) -> None:
    make_board(api.client)
    card = api.walk(api.card("alpha"), ("archive", "owner"))
    response = api.move(card, "inbox", "agent:anything")
    assert response.status_code == 200 and response.json()["lane"] == "inbox"


# Replacing a workflow


def test_default_board_adopts_the_factory_example(api: Api) -> None:
    make_board(api.client)
    api.walk(api.card("alpha"), ("propose", "owner"))
    api.card("alpha")
    cards = api.client.get("/api/v1/boards/alpha/cards").json()
    with sqlite3.connect(api.data_dir / DB_FILE) as conn:
        before = conn.execute("SELECT * FROM cards ORDER BY seq").fetchall()
    api.events()
    response = api.replace("alpha", factory())
    assert response.status_code == 200
    assert response.json() == api.workflow("alpha").json()
    assert response.json()["lanes"][0]["slug"] == "backlog"
    with sqlite3.connect(api.data_dir / DB_FILE) as conn:
        after = conn.execute("SELECT * FROM cards ORDER BY seq").fetchall()
    assert after == before
    assert api.client.get("/api/v1/boards/alpha/cards").json() == cards
    [event] = api.events()
    assert event["kind"] == "workflow.replaced"


def test_new_rules_apply_at_once(api: Api) -> None:
    make_board(api.client)
    card = api.card("alpha")
    api.replace("alpha", factory())
    assert_refused_without_effect(api, card, "verify", "dispatcher", 409)
    moved = api.move(card, "verify", "owner")
    assert moved.status_code == 200 and moved.json()["lane"] == "verify"


def test_invalid_replacement(api: Api) -> None:
    api.board("docs", document_review())
    workflow = api.workflow("docs").json()
    stored_before = api.stored_workflow("docs")
    no_done = changed(lambda d: lane_of(d, "decided").update(kind="queue"))
    for body in (
        {**OWNER, "workflow": no_done},
        {"workflow": document_review()},
        {**OWNER, "workflow": document_review(), "force": True},
        {**OWNER, "workflow": None},
        {**OWNER},
    ):
        response = api.client.put("/api/v1/boards/docs/workflow", json=body)
        assert_error(response, 400)
    assert api.workflow("docs").json() == workflow
    assert api.stored_workflow("docs") == stored_before
    assert api.events() == []


def test_replacement_on_an_unknown_board(api: Api) -> None:
    before = snapshot(api.data_dir)
    assert_error(api.replace("nosuch", document_review()), 404)
    assert snapshot(api.data_dir) == before


def test_replacement_would_remove_lanes_with_cards(api: Api) -> None:
    make_board(api.client)
    api.walk(api.card("alpha"), ("implement", "owner"))
    api.walk(api.card("alpha"), ("verify", "owner"))
    smaller = copy.deepcopy(DEFAULT_IN_FULL)
    gone = {"approve", "implement", "verify"}
    smaller["lanes"] = [lane for lane in smaller["lanes"] if lane["slug"] not in gone]
    api.events()
    response = api.replace("alpha", smaller)
    assert response.status_code == 409
    body = response.json()
    assert set(body) == {"error", "lanes"}
    assert isinstance(body["error"], str) and body["error"]
    assert body["lanes"] == ["implement", "verify"]
    assert api.workflow("alpha").json() == DEFAULT_IN_FULL
    assert api.stored_workflow("alpha") is None
    assert api.events() == []


def test_an_empty_lane_may_go(api: Api) -> None:
    docs_with_card(api)
    response = api.replace("docs", without_revising())
    assert response.status_code == 200
    assert "revising" not in [lane["slug"] for lane in response.json()["lanes"]]


def test_agent_replaces_the_rules(api: Api) -> None:
    api.board("docs", document_review())
    workflow = api.workflow("docs").json()
    stored_before = api.stored_workflow("docs")
    everyone = document_review()
    for row in everyone["transitions"]:
        row["by"] = ["owner", "dispatcher", "agent"]
    assert_error(api.replace("docs", everyone, "agent:writer"), 403)
    assert api.workflow("docs").json() == workflow
    assert api.stored_workflow("docs") == stored_before
    assert api.events() == []


def test_same_workflow_again(api: Api) -> None:
    api.board("docs", document_review())
    before = snapshot(api.data_dir)
    response = api.replace("docs", document_review())
    assert response.status_code == 200
    assert response.json() == api.workflow("docs").json()
    # What GET returns can be sent back as is, and changes nothing either.
    assert api.replace("docs", api.workflow("docs").json()).status_code == 200
    assert snapshot(api.data_dir) == before
    assert api.events() == []


def test_the_default_sent_to_a_default_board_writes_nothing(api: Api) -> None:
    make_board(api.client)
    before = snapshot(api.data_dir)
    assert api.replace("alpha", DEFAULT_IN_FULL).status_code == 200
    assert api.stored_workflow("alpha") is None
    assert snapshot(api.data_dir) == before
    assert api.events() == []


# Persistence


def test_create_persists_the_workflow(api: Api) -> None:
    api.board("docs", document_review())
    raw = api.stored_workflow("docs")
    assert raw is not None
    data = json.loads(raw)
    assert set(data) <= {"start", "lanes", "transitions", "actors"}
    assert {"start", "lanes", "transitions"} <= set(data)
    assert data["start"] == "drafted"
    assert [lane["slug"] for lane in data["lanes"]] == [
        lane["slug"] for lane in document_review()["lanes"]
    ]


def test_replacement_updates_persisted_workflow(api: Api) -> None:
    api.board("docs", document_review())
    renamed = changed(lambda d: lane_of(d, "revising").update(name="Rewriting"))
    assert api.replace("docs", renamed).status_code == 200
    raw = api.stored_workflow("docs")
    assert raw is not None
    data = json.loads(raw)
    assert lane_of(data, "revising")["name"] == "Rewriting"


def test_default_workflow_stored_as_null(api: Api) -> None:
    make_board(api.client)
    api.walk(api.card("alpha"), ("propose", "owner"))
    assert api.stored_workflow("alpha") is None


def test_workflows_survive_a_restart(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    app, _ = build_app_and_hub(data_dir)
    with TestClient(app, base_url="http://localhost") as client:
        client.post(
            "/api/v1/boards",
            json={
                "key": "docs",
                "name": "Docs",
                **OWNER,
                "workflow": document_review(),
            },
        )
        make_board(client)
        read = client.get("/api/v1/boards/docs/workflow").json()
    app, _ = build_app_and_hub(data_dir)
    with TestClient(app, base_url="http://localhost") as client:
        assert client.get("/api/v1/boards/docs/workflow").json() == read
        default = client.get("/api/v1/boards/alpha/workflow").json()
        assert default == DEFAULT_IN_FULL
        assert all(set(lane) == LANE_KEYS for lane in default["lanes"])
        assert default["lanes"][0]["skill"] is None


# 5.3 request safety and the order of checks


def test_plain_text_workflow_replacement_is_refused(api: Api) -> None:
    make_board(api.client)
    response = api.client.put(
        "/api/v1/boards/alpha/workflow",
        content=json.dumps({**OWNER, "workflow": factory()}),
        headers={"Content-Type": "text/plain"},
    )
    assert_error(response, 415)
    assert api.workflow("alpha").json() == DEFAULT_IN_FULL
    assert api.stored_workflow("alpha") is None and api.events() == []


def test_foreign_origin_on_a_workflow_replacement(api: Api) -> None:
    make_board(api.client)
    response = api.client.put(
        "/api/v1/boards/alpha/workflow",
        json={**OWNER, "workflow": factory()},
        headers={"Origin": "https://evil.example"},
    )
    assert_error(response, 403)
    assert api.workflow("alpha").json() == DEFAULT_IN_FULL
    assert api.stored_workflow("alpha") is None


def test_workflow_replacement_from_the_web_app_development_server(api: Api) -> None:
    make_board(api.client)
    response = api.client.put(
        "/api/v1/boards/alpha/workflow",
        content=json.dumps({**OWNER, "workflow": factory()}),
        headers={
            "Content-Type": "application/json; charset=utf-8",
            "Origin": "http://localhost:5173",
        },
    )
    assert response.status_code == 200


def test_put_without_a_content_type_is_415(api: Api) -> None:
    make_board(api.client)
    response = api.client.put(
        "/api/v1/boards/alpha/workflow", content=json.dumps({**OWNER})
    )
    assert_error(response, 415)


def test_put_size_and_host_checks(api: Api) -> None:
    response = api.client.put(
        "/api/v1/boards/nosuch/workflow",
        content=b"{" + b" " * 1_048_577 + b"}",
        headers=JSON,
    )
    assert_error(response, 413)
    response = api.client.put(
        "/api/v1/boards/nosuch/workflow",
        json={},
        headers={"Host": "rebind.example", "Origin": "https://evil.example"},
    )
    assert response.status_code == 421


def test_unknown_board_before_body_validation_on_put(api: Api) -> None:
    response = api.client.put("/api/v1/boards/nosuch/workflow", json={"x": 1})
    assert_error(response, 404)


def test_unknown_lane_before_the_workflow_rules(api: Api) -> None:
    card = docs_with_card(api)
    assert_error(api.move(card, "nosuch", "agent:writer"), 400)


def test_disallowed_move_before_the_actor_kind(api: Api) -> None:
    card = docs_with_card(api)
    assert_error(api.move(card, "decided", "agent:writer"), 409)


def test_the_workflow_rules_before_a_stale_revision(api: Api) -> None:
    card = docs_with_card(api)
    response = api.client.post(
        f"/api/v1/boards/docs/cards/{card['id']}/move",
        json={"lane": "open-for-comment", "actor": "agent:writer", "revision": 7},
    )
    assert_error(response, 403)
    stale = api.client.post(
        f"/api/v1/boards/docs/cards/{card['id']}/move",
        json={"lane": "open-for-comment", "actor": "owner", "revision": 7},
    )
    assert stale.status_code == 409 and "card" in stale.json()


def test_non_owner_before_lanes_that_hold_cards(api: Api) -> None:
    make_board(api.client)
    api.walk(api.card("alpha"), ("implement", "owner"))
    assert_error(api.replace("alpha", document_review(), "agent:writer"), 403)
    assert api.replace("alpha", document_review()).status_code == 409


def test_invalid_definition_before_the_owner_check(api: Api) -> None:
    api.board("docs", document_review())
    assert_error(api.replace("docs", docs_example(start="nowhere"), "agent"), 400)


# OpenAPI


def test_openapi_describes_the_workflow_routes(api: Api) -> None:
    schema = api.client.get("/api/openapi.json").json()
    components = schema["components"]["schemas"]
    item = schema["paths"]["/api/v1/boards/{board}/workflow"]
    assert set(item) == {"get", "put"}
    put = item["put"]
    # The request form.
    body = put["requestBody"]["content"]["application/json"]["schema"]
    assert set(body["properties"]) == {"actor", "workflow"}
    request_form = body["properties"]["workflow"]
    assert set(request_form["properties"]) == {
        "start",
        "lanes",
        "transitions",
        "actors",
        "outcomes",
        "aging",
    }
    assert set(request_form["required"]) == {"start", "lanes"}
    assert "from" in body["$defs"]["TransitionIn"]["properties"]
    assert set(body["$defs"]["LaneIn"]["properties"]) == LANE_KEYS
    assert set(body["$defs"]["LaneIn"]["required"]) == {"slug", "kind"}
    # The full form, as the answer of GET and of a successful PUT.
    for operation in (item["get"], put):
        answer = operation["responses"]["200"]["content"]["application/json"]
        assert answer["schema"] == {"$ref": "#/components/schemas/WorkflowOut"}
    full = components["WorkflowOut"]
    assert set(full["required"]) == {
        "start",
        "lanes",
        "transitions",
        "actors",
        "outcomes",
        "aging",
    }
    assert set(components["LaneOut"]["required"]) == LANE_KEYS
    assert set(components["TransitionOut"]["required"]) == {"from", "to", "by"}
    assert set(components["ActorsOut"]["required"]) == {"owner", "dispatcher"}
    # The 409 body that names the lanes in use.
    assert {"403", "409"} <= set(put["responses"])
    conflict = put["responses"]["409"]["content"]["application/json"]["schema"]
    assert conflict["$ref"].endswith("/LanesInUseBody")
    assert set(components["LanesInUseBody"]["required"]) == {"error", "lanes"}
    move = schema["paths"]["/api/v1/boards/{board}/cards/{card_id}/move"]["post"]
    assert {"403", "409"} <= set(move["responses"])
    create = schema["paths"]["/api/v1/boards"]["post"]["requestBody"]
    create_body = create["content"]["application/json"]["schema"]
    assert "workflow" in create_body["properties"]
    assert "workflow" not in create_body.get("required", [])
    # `null` is refused, so the description does not offer it as a default.
    assert "default" not in create_body["properties"]["workflow"]


def test_the_answers_match_the_described_full_form(api: Api) -> None:
    api.board("build", factory())
    components = api.client.get("/api/openapi.json").json()["components"]["schemas"]
    answer = api.workflow("build").json()
    assert set(answer) == set(components["WorkflowOut"]["properties"])
    for lane in answer["lanes"]:
        assert set(lane) == set(components["LaneOut"]["properties"])
    for row in answer["transitions"]:
        assert set(row) == set(components["TransitionOut"]["properties"])


# 4.7 the order of refusals for a replacement


def test_non_owner_comes_before_everything_else(api: Api) -> None:
    docs_with_card(api)
    before = snapshot(api.data_dir)
    # Changes nothing: still 403 for a non-owner.
    assert_error(api.replace("docs", document_review(), "agent:writer"), 403)
    # Lanes in use: still 403 for a non-owner.
    assert_error(api.replace("docs", factory(), "agent:writer"), 403)
    assert snapshot(api.data_dir) == before
    # But a malformed body is 400 before any of it.
    assert_error(
        api.replace("docs", docs_example(start="nowhere"), "agent:writer"), 400
    )


# 5.6 PUT outside the API space goes through the safety checks


def test_put_outside_the_api_goes_through_the_checks(tmp_path: Path) -> None:
    from tests.helpers import build_app
    from tests.web_helpers import make_web_dir

    web = make_web_dir(tmp_path)
    index = (web / "index.html").read_bytes()
    app = build_app(tmp_path / "data", web_dir=web)
    with TestClient(app, base_url="http://localhost") as client:
        no_type = client.put("/index.html", content=b"{}")
        assert_error(no_type, 415)
        foreign = client.put(
            "/index.html",
            content=b"{}",
            headers={**JSON, "Origin": "https://evil.example"},
        )
        assert_error(foreign, 403)
        # A PUT that passes the checks is then refused for its method.
        assert_error(client.put("/index.html", content=b"{}", headers=JSON), 405)
    assert (web / "index.html").read_bytes() == index


def test_amy_workflow_interactive_agent_inbox_transitions(api: Api) -> None:
    from tests.workflow_helpers import amy

    assert api.board("amy", amy()).status_code == 201
    inbox_card = api.card("amy", "agent:interactive")
    later_card = api.card("amy", "owner")

    # Unlisted actor names count as agent and may move inbox -> process.
    assert api.move(inbox_card, "process", "agent:interactive").status_code == 200
    assert api.move(later_card, "later", "owner").status_code == 200
    assert api.move(later_card, "process", "agent:interactive").status_code == 403
    assert api.move(later_card, "process", "owner").status_code == 200

    # Dispatcher still cannot pull from inbox; agent cannot finish process -> done.
    third = api.card("amy")
    assert api.move(third, "process", "dispatcher").status_code == 403
    assert api.move(inbox_card, "done", "agent:interactive").status_code == 403


def test_amy_workflow_process_lane_and_skills_by_type_round_trip(api: Api) -> None:
    from tests.workflow_helpers import amy

    assert api.board("amy", amy()).status_code == 201
    wf = api.workflow("amy").json()
    process = next(lane for lane in wf["lanes"] if lane["slug"] == "process")
    assert process["skills_by_type"] == {
        "slack-amy": {"skill": "amy-slack-intake", "runner": None},
        "duty:*": {"skill": "amy-ritual", "runner": None},
    }
    assert wf["outcomes"] == {
        "process": {"done": "done", "needs-input": None, "failed": None}
    }

    card = api.card("amy")
    card = api.walk(card, ("process", "owner"), ("done", "dispatcher"))
    assert card["lane"] == "done"

    second = api.card("amy")
    second = api.walk(second, ("later", "owner"), ("process", "owner"))
    assert api.move(second, "process", "dispatcher").status_code == 200
    assert api.move(second, "inbox", "dispatcher").status_code == 403
    assert api.move(second, "done", "dispatcher").status_code == 200


def test_personal_workflow_owner_and_agent_transitions(api: Api) -> None:
    from tests.workflow_helpers import personal

    assert api.board("personal", personal()).status_code == 201

    # Owner moves freely across all 6 lanes.
    card = api.card("personal")
    assert card["lane"] == "inbox"
    card = api.walk(
        card,
        ("backlog", "owner"),
        ("up-next", "owner"),
        ("in-progress", "owner"),
        ("waiting", "owner"),
        ("done", "owner"),
        ("inbox", "owner"),
    )
    assert card["lane"] == "inbox"

    # Agent (e.g. amy-capture) can triage inbox -> backlog and inbox -> up-next,
    # and is refused inbox -> in-progress, inbox -> done, and backlog -> done.
    captured_backlog = api.card("personal", "agent:amy-capture")
    assert api.move(captured_backlog, "backlog", "agent:amy-capture").status_code == 200
    assert api.move(captured_backlog, "done", "agent:amy-capture").status_code == 403

    captured_urgent = api.card("personal", "agent")
    assert api.move(captured_urgent, "up-next", "agent").status_code == 200

    parked = api.card("personal")
    assert api.move(parked, "in-progress", "agent").status_code == 403
    assert api.move(parked, "done", "agent").status_code == 403
