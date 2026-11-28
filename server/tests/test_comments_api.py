"""Comments through the HTTP API (tasks 3.4 to 3.6)."""

import json
import re
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from kaban.events import EventHub, Subscription
from tests.helpers import (
    OWNER,
    assert_error,
    build_app_and_hub,
    make_board,
    make_card,
    move,
    snapshot,
)
from tests.identity_helpers import bearer, drain, identity_app
from tests.workflow_helpers import factory

TIMESTAMP = r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$"
COMMENT_KEYS = ["id", "kind", "answers", "author", "created", "text"]
BELL, LINE_SEPARATOR, LONE_SURROGATE = chr(0x07), chr(0x2028), chr(0xD800)


@dataclass
class Api:
    client: TestClient
    hub: EventHub
    data_dir: Path
    listener: Subscription

    def comments_url(self, card: dict[str, Any] | str, board: str = "alpha") -> str:
        card_id = card if isinstance(card, str) else card["id"]
        return f"/api/v1/boards/{board}/cards/{card_id}/comments"

    def add(self, card: dict[str, Any] | str, board: str = "alpha", **body: Any) -> Any:
        return self.client.post(self.comments_url(card, board), json=body)

    def comment(self, card: dict[str, Any], text: str = "x", **body: Any) -> Any:
        response = self.add(card, **{"actor": "owner", "text": text, **body})
        assert response.status_code == 201, response.text
        return response.json()

    def comments(self, card: dict[str, Any] | str, board: str = "alpha") -> Any:
        response = self.client.get(self.comments_url(card, board))
        assert response.status_code == 200
        return response.json()["comments"]

    def card(self, card: dict[str, Any] | str, board: str = "alpha") -> Any:
        card_id = card if isinstance(card, str) else card["id"]
        return self.client.get(f"/api/v1/boards/{board}/cards/{card_id}").json()

    def events(self) -> list[dict[str, Any]]:
        return [event.to_json() for event in drain(self.listener)]

    def comments_file(self, card: dict[str, Any], board: str = "alpha") -> Path:
        return self.data_dir / f"boards/{board}/cards/{card['id']}.comments.jsonl"

    def card_file(self, card: dict[str, Any], board: str = "alpha") -> Path:
        return self.data_dir / f"boards/{board}/cards/{card['id']}.md"


@pytest.fixture
def api(tmp_path: Path) -> Iterator[Api]:
    data_dir = tmp_path / "data"
    app, hub = build_app_and_hub(data_dir)
    with TestClient(app, base_url="http://localhost") as client:
        make_board(client)
        yield Api(client, hub, data_dir, hub.subscribe())


@pytest.fixture
def card(api: Api) -> dict[str, Any]:
    made = make_card(api.client)
    api.events()  # the create's event is not what these tests look at
    return made


def build_board(api: Api, key: str = "build") -> None:
    response = api.client.post(
        "/api/v1/boards",
        json={"key": key, "name": key.title(), "workflow": factory(), **OWNER},
    )
    assert response.status_code == 201, response.text


# card-comments: Add a comment, values, ids, list


def test_add_a_comment(api: Api, card: dict[str, Any]) -> None:
    response = api.add(card, actor="agent:writer", text="Started on the parser.")
    assert response.status_code == 201
    body = response.json()
    assert list(body) == COMMENT_KEYS
    assert body["id"] == "c1" and body["kind"] == "comment"
    assert body["answers"] is None and body["author"] == "agent:writer"
    assert body["text"] == "Started on the parser."
    assert api.comments(card) == [body]
    assert "location" not in response.headers


def test_text_kept_exactly(api: Api, card: dict[str, Any]) -> None:
    body = api.comment(card, "Line one\n\tLine two\r\n")
    assert body["text"] == "Line one\n\tLine two\r\n"
    assert re.fullmatch(TIMESTAMP, body["created"])


def test_ids_per_card_and_in_order(api: Api, card: dict[str, Any]) -> None:
    other = make_card(api.client)
    assert [api.comment(card, t)["id"] for t in ("one", "two", "three")] == [
        "c1",
        "c2",
        "c3",
    ]
    assert api.comment(other)["id"] == "c1"
    assert [(c["id"], c["text"]) for c in api.comments(card)] == [
        ("c1", "one"),
        ("c2", "two"),
        ("c3", "three"),
    ]


def test_a_card_without_comments(api: Api, card: dict[str, Any]) -> None:
    response = api.client.get(api.comments_url(card))
    assert (response.status_code, response.json()) == (200, {"comments": []})
    assert not api.comments_file(card).exists()
    assert api.events() == []


def test_ask_and_answer(api: Api) -> None:
    build_board(api)
    card = make_card(api.client, board="build")
    assert move(api.client, card, "propose").status_code == 200
    response = api.add(
        card,
        board="build",
        actor="agent:writer",
        kind="question",
        text="Which store should it use?",
    )
    assert response.status_code == 201
    assert (response.json()["kind"], response.json()["answers"]) == ("question", None)
    assert api.card(card, "build")["lane"] == "propose"
    answer = api.add(
        card,
        board="build",
        actor="owner",
        kind="answer",
        answers="c1",
        text="Use files.",
    )
    assert answer.status_code == 201
    assert {k: answer.json()[k] for k in ("id", "kind", "answers", "author")} == {
        "id": "c2",
        "kind": "answer",
        "answers": "c1",
        "author": "owner",
    }


# card-comments: Open questions on the card (cards: Card fields, Read one card)


def test_a_new_card_has_the_two_keys(api: Api, card: dict[str, Any]) -> None:
    assert (card["comment_count"], card["open_questions"]) == (0, [])
    assert list(card)[-1] == "body"


def test_the_list_carries_the_open_questions(api: Api, card: dict[str, Any]) -> None:
    api.comment(card)
    api.comment(card, kind="question")
    (entry,) = api.client.get("/api/v1/boards/alpha/cards").json()["cards"]
    assert (entry["comment_count"], entry["open_questions"]) == (2, ["c2"])
    assert "body" not in entry
    read = api.card(card)
    assert (read["comment_count"], read["open_questions"]) == (2, ["c2"])


def test_an_answered_question_is_no_longer_open(api: Api, card: dict[str, Any]) -> None:
    api.comment(card, kind="question")
    api.comment(card, kind="question")
    api.comment(card, kind="answer", answers="c1")
    read = api.card(card)
    assert (read["comment_count"], read["open_questions"]) == (3, ["c2"])


def test_moves_edits_and_conflicts_carry_the_open_questions(
    api: Api, card: dict[str, Any]
) -> None:
    api.comment(card, kind="question")
    moved = move(api.client, card, "propose")
    assert moved.status_code == 200
    assert (moved.json()["comment_count"], moved.json()["open_questions"]) == (
        1,
        ["c1"],
    )
    url = f"/api/v1/boards/alpha/cards/{card['id']}"
    edited = api.client.patch(url, json={"revision": 2, "title": "New", **OWNER})
    assert edited.status_code == 200
    assert (edited.json()["comment_count"], edited.json()["open_questions"]) == (
        1,
        ["c1"],
    )
    late = api.client.patch(url, json={"revision": 1, "title": "Late", **OWNER})
    assert late.status_code == 409
    stale = late.json()["card"]
    assert (stale["comment_count"], stale["open_questions"]) == (1, ["c1"])
    assert stale["body"] == ""


# card-comments: A comment leaves the card as it is


def test_revision_updated_and_file_unchanged(api: Api, card: dict[str, Any]) -> None:
    url = f"/api/v1/boards/alpha/cards/{card['id']}"
    edited = api.client.patch(url, json={"revision": 1, "title": "B", **OWNER}).json()
    file_bytes = api.card_file(card).read_bytes()
    api.events()
    api.comment(card, kind="question")
    read = api.card(card)
    assert (read["revision"], read["updated"]) == (2, edited["updated"])
    assert api.card_file(card).read_bytes() == file_bytes
    assert [event["kind"] for event in api.events()] == ["card.commented"]


def test_an_edit_based_on_the_revision_before_the_comment(
    api: Api, card: dict[str, Any]
) -> None:
    api.comment(card)
    url = f"/api/v1/boards/alpha/cards/{card['id']}"
    edited = api.client.patch(url, json={"revision": 1, "title": "New", **OWNER})
    assert (edited.status_code, edited.json()["revision"]) == (200, 2)


# card-comments: every lane and every actor


def test_comment_on_an_archived_card(api: Api, card: dict[str, Any]) -> None:
    assert move(api.client, card, "archive").status_code == 200
    assert api.add(card, actor="owner", text="Done.").status_code == 201


def test_question_from_an_agent_the_workflow_lets_move_nothing(api: Api) -> None:
    build_board(api)
    card = make_card(api.client, board="build")
    for lane in ("propose", "needs-input"):
        response = api.client.post(
            f"/api/v1/boards/build/cards/{card['id']}/move",
            json={
                "lane": lane,
                "actor": "owner" if lane == "propose" else "dispatcher",
            },
        )
        assert response.status_code == 200, response.text
    added = api.add(
        card, board="build", actor="agent:writer", kind="question", text="Why?"
    )
    assert added.status_code == 201
    assert api.card(card, "build")["open_questions"] == [added.json()["id"]]


# card-comments: unknown cards


def test_unknown_card_and_board(api: Api) -> None:
    make_board(api.client, "beta")
    other = make_card(api.client, board="beta")
    api.events()
    before = snapshot(api.data_dir)
    assert_error(api.client.get(api.comments_url("task-999999")), 404)
    assert_error(api.client.get(api.comments_url("task-0001", "nosuch")), 404)
    assert_error(api.add("task-999999", actor="owner", text="Hello"), 404)
    assert_error(api.add(other, actor="owner", text="Hello"), 404)
    assert_error(api.add("task-999999", text=None), 404)
    assert snapshot(api.data_dir) == before
    assert api.comments(other, "beta") == []
    assert api.events() == []


# card-comments: Invalid comment, Kind and answers agree


INVALID_BODIES: list[Any] = [
    {"actor": "owner", "text": " \n\t "},
    ["owner", "x"],
    {"actor": "  ", "text": "x"},
    {"actor": "owner", "text": 5},
    {"actor": "owner", "kind": "note", "text": "x"},
    {"text": "x"},
    {"actor": "owner", "text": "x", "lane": "propose"},
    {"actor": "owner", "kind": "answer", "text": "Yes"},
    {"actor": "owner", "kind": "answer", "answers": None, "text": "Yes"},
    {"actor": "owner", "kind": "answer", "answers": 1, "text": "Yes"},
    {"actor": "owner", "answers": "c1", "text": "Yes"},
    {"actor": "owner", "kind": None, "answers": "c1", "text": "Yes"},
    {"actor": "owner", "kind": "comment", "answers": "c1", "text": "Yes"},
    {"actor": "owner", "kind": "question", "answers": "c1", "text": "Why?"},
    {"actor": "owner", "kind": "answer", "answers": "c9", "text": "Yes"},
    {"actor": "owner", "kind": "answer", "answers": "c1" + LINE_SEPARATOR, "text": "Y"},
    {"actor": "owner", "kind": "answer", "answers": "c1", "text": ""},
    {"actor": "owner", "text": "Ring" + BELL},
    {"actor": "owner", "text": "broken " + LONE_SURROGATE + " text"},
]


@pytest.mark.parametrize("body", INVALID_BODIES, ids=range(len(INVALID_BODIES)))
def test_an_invalid_comment_is_refused_without_effect(
    api: Api, card: dict[str, Any], body: Any
) -> None:
    api.comment(card, kind="question")  # c1
    api.events()
    before = snapshot(api.data_dir)
    data = json.dumps(body).encode("utf-8", "surrogatepass")
    response = api.client.post(
        api.comments_url(card),
        content=data,
        headers={"Content-Type": "application/json"},
    )
    assert_error(response, 400)
    assert snapshot(api.data_dir) == before
    assert api.card(card)["open_questions"] == ["c1"]
    assert api.card(card)["comment_count"] == 1
    assert api.events() == []


def test_null_kind_is_a_plain_comment(api: Api, card: dict[str, Any]) -> None:
    response = api.add(card, actor="owner", kind=None, answers=None, text="x")
    assert (response.status_code, response.json()["kind"]) == (201, "comment")


def test_an_answer_to_a_plain_comment_or_another_cards_question(
    api: Api, card: dict[str, Any]
) -> None:
    other = make_card(api.client)
    api.comment(card, kind="question")
    api.comment(other)
    api.events()
    answer = {"actor": "owner", "kind": "answer", "answers": "c1", "text": "Yes"}
    assert_error(api.add(other, **answer), 400)
    assert api.card(card)["open_questions"] == ["c1"]
    assert api.card(other)["comment_count"] == 1
    assert api.events() == []


# card-comments: One answer per question, Comments per card


def test_a_second_answer_is_409(api: Api, card: dict[str, Any]) -> None:
    api.comment(card, kind="question")
    api.comment(card, kind="answer", answers="c1")
    api.events()
    file_bytes = api.comments_file(card).read_bytes()
    response = api.add(
        card, actor="agent:x", kind="answer", answers="c1", text="Also yes"
    )
    assert_error(response, 409)
    assert api.card(card)["comment_count"] == 2
    assert api.comments_file(card).read_bytes() == file_bytes
    assert api.events() == []


def test_the_501st_comment_is_409_full(api: Api, card: dict[str, Any]) -> None:
    for _ in range(500):
        api.comment(card)
    api.events()
    file_bytes = api.comments_file(card).read_bytes()
    response = api.add(card, actor="owner", text="One more")
    assert_error(response, 409)
    assert "full" in response.json()["error"]
    assert api.card(card)["comment_count"] == 500
    assert api.comments_file(card).read_bytes() == file_bytes
    assert api.events() == []


def test_text_up_to_10_mib_and_not_past(api: Api, card: dict[str, Any]) -> None:
    other = make_card(api.client)
    for target in (card, other):
        for _ in range(10):
            api.comment(target, "a" * 1_000_000)
    assert api.add(card, actor="owner", text="a" * 485_760).status_code == 201
    assert api.card(card)["comment_count"] == 11
    api.events()
    file_bytes = api.comments_file(other).read_bytes()
    response = api.add(other, actor="owner", text="a" * 485_761)
    assert_error(response, 409)
    assert "full" in response.json()["error"]
    assert api.card(other)["comment_count"] == 10
    assert api.comments_file(other).read_bytes() == file_bytes
    assert api.events() == []


# card-comments: Comment size (request-safety's limit)


def test_long_comment_and_the_request_limit(api: Api, card: dict[str, Any]) -> None:
    api.comment(card, "a" * 1_000_000)
    other = make_card(api.client)
    body = '{"actor": "owner", "text": "' + "a" * 1_048_546 + '"}'
    assert len(body.encode()) == 1_048_576
    response = api.client.post(
        api.comments_url(other),
        content=body,
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 201
    assert api.comments(other)[0]["text"] == "a" * 1_048_546
    third = make_card(api.client)
    over = '{"actor": "owner", "text": "' + "a" * 1_048_547 + '"}'
    response = api.client.post(
        api.comments_url(third),
        content=over,
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 413
    assert api.comments(third) == []


# request-safety: Comment refusals in the order of checks


def test_invalid_body_before_an_answered_question(
    api: Api, card: dict[str, Any]
) -> None:
    api.comment(card, kind="question")
    api.comment(card, kind="answer", answers="c1")
    response = api.add(card, actor="owner", kind="answer", answers="c1", text="")
    assert response.status_code == 400


def test_size_before_an_unknown_card(api: Api) -> None:
    body = json.dumps({"actor": "owner", "text": "a" * 1_048_560})
    assert len(body.encode()) > 1_048_576
    response = api.client.post(
        api.comments_url("task-999999"),
        content=body,
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 413


def test_content_type_and_origin(api: Api, card: dict[str, Any]) -> None:
    body = json.dumps({"actor": "owner", "text": "x"})
    plain = api.client.post(
        api.comments_url(card), content=body, headers={"Content-Type": "text/plain"}
    )
    assert plain.status_code == 415
    foreign = api.client.post(
        api.comments_url(card),
        content=body,
        headers={"Content-Type": "application/json", "Origin": "https://evil.example"},
    )
    assert foreign.status_code == 403
    assert api.comments(card) == []
    assert api.events() == []


# card-events: card.commented


def test_one_event_per_comment_with_its_shape(api: Api, card: dict[str, Any]) -> None:
    assert move(api.client, card, "propose").status_code == 200
    api.comment(card)
    api.events()
    api.add(card, actor="agent:writer", kind="question", text="Which store?")
    (event,) = api.events()
    assert set(event) == {
        "id", "at", "source", "kind", "board", "card", "lane", "comment",
        "comment_kind", "answers", "comment_count", "open_questions", "key", "actor",
    }  # fmt: skip
    assert event["kind"] == "card.commented" and event["lane"] == "propose"
    assert (event["comment"], event["comment_count"], event["open_questions"]) == (
        "c2",
        2,
        ["c2"],
    )
    assert event["key"] == f"{card['id']}:comment:c2"
    assert "Which store?" not in json.dumps(event)


# card-files: through the API


def test_the_file_holds_each_comment_as_answered(
    api: Api, card: dict[str, Any]
) -> None:
    assert not api.comments_file(card).exists()
    first = api.comment(card, "Which store?", kind="question")
    assert api.comments_file(card).is_file()
    second = api.comment(card, "Café", kind="answer", answers="c1")
    third = api.comment(card, "one\ntwo\tthree" + LINE_SEPARATOR + "four")
    raw = api.comments_file(card).read_bytes()
    assert raw.endswith(b"\n")
    lines = raw.decode().split("\n")[:-1]
    assert [json.loads(line) for line in lines] == [first, second, third]
    for line in lines:
        assert list(json.loads(line)) == COMMENT_KEYS
    assert "Café".encode() in raw.split(b"\n")[1]
    assert "\t" not in lines[2] and LINE_SEPARATOR not in lines[2]


def test_hand_edits_are_refused_and_reads_answer_what_the_server_holds(
    api: Api, card: dict[str, Any]
) -> None:
    api.comment(card)
    path = api.comments_file(card)
    by_hand = json.dumps(
        {"id": "c2", "kind": "question", "answers": None, "author": "owner",
         "created": "2026-01-02T03:04:05Z", "text": "By hand"}
    ) + "\n"  # fmt: skip
    with path.open("a") as handle:
        handle.write(by_hand)
    on_disk = path.read_bytes()
    api.events()
    assert_error(api.add(card, actor="owner", text="Mine"), 409)
    assert path.read_bytes() == on_disk
    assert api.events() == []
    assert [c["id"] for c in api.comments(card)] == ["c1"]
    read = api.card(card)
    assert (read["comment_count"], read["open_questions"]) == (1, [])


def test_a_deleted_or_replaced_comments_file_is_refused(
    api: Api, card: dict[str, Any]
) -> None:
    api.comment(card)
    path = api.comments_file(card)
    path.unlink()
    assert api.add(card, actor="owner", text="x").status_code == 409
    assert not path.exists()
    path.mkdir()
    assert api.add(card, actor="owner", text="x").status_code == 409
    assert path.is_dir() and not any(path.iterdir())


def test_a_comments_file_made_by_hand_for_a_card_without_comments(
    api: Api, card: dict[str, Any]
) -> None:
    path = api.comments_file(card)
    line = '{"id": "c1", "kind": "comment", "answers": null, "author": "o", '
    line += '"created": "2026-01-02T03:04:05Z", "text": "x"}\n'
    path.write_text(line)
    assert api.add(card, actor="owner", text="x").status_code == 409
    assert path.read_text() == line


# The API description


def test_openapi_describes_both_routes(api: Api) -> None:
    schema = api.client.get("/api/openapi.json").json()
    item = schema["paths"]["/api/v1/boards/{board}/cards/{card_id}/comments"]
    listed = item["get"]["responses"]["200"]["content"]["application/json"]["schema"]
    assert listed == {"$ref": "#/components/schemas/CommentsOut"}
    post = item["post"]
    assert {"201", "400", "404", "409", "413", "415"} <= set(post["responses"])
    added = post["responses"]["201"]["content"]["application/json"]["schema"]
    assert added == {"$ref": "#/components/schemas/CommentOut"}
    request = post["requestBody"]["content"]["application/json"]["schema"]
    assert set(request["properties"]) == {"actor", "text", "kind", "answers"}
    assert sorted(request["required"]) == ["actor", "text"]
    assert request["additionalProperties"] is False
    out = schema["components"]["schemas"]["CommentOut"]
    assert list(out["properties"]) == COMMENT_KEYS


def test_with_identity_on_the_author_is_the_tokens_actor(tmp_path: Path) -> None:
    with identity_app(tmp_path) as ident:
        card = ident.card()
        url = f"/api/v1/boards/alpha/cards/{card['id']}/comments"
        added = ident.client.post(url, json={"text": "x"}, headers=ident.d)
        assert (added.status_code, added.json()["author"]) == (201, "dispatcher")
        assert ident.client.post(url, json={"text": "x"}).status_code == 401
        mismatch = {"text": "x", "actor": "owner"}
        assert ident.client.post(url, json=mismatch, headers=ident.d).status_code == 403
        # Reads need no token.
        assert ident.client.get(url).status_code == 200
        schema = ident.client.get("/api/openapi.json").json()
        post = schema["paths"]["/api/v1/boards/{board}/cards/{card_id}/comments"]
        request = post["post"]["requestBody"]["content"]["application/json"]["schema"]
        assert "actor" not in request.get("required", [])
        assert post["post"]["security"] == [{"bearer": []}]
        assert bearer(ident.owner)["Authorization"].startswith("Bearer ")


# Review round 1, item 6: through the API.


def test_a_comment_on_a_card_whose_file_was_deleted_is_409(
    api: Api, card: dict[str, Any]
) -> None:
    api.card_file(card).unlink()
    before = snapshot(api.data_dir)
    assert_error(api.add(card, actor="owner", text="x"), 409)
    assert snapshot(api.data_dir) == before
    assert not api.comments_file(card).exists()
    assert api.events() == []
