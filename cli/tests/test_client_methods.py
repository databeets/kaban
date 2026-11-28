"""What each client method sends: method, path, query and JSON body."""

from collections.abc import Callable

from kaban_client.client import Client
from tests.standin import Reply, StandIn

MakeStandIn = Callable[..., StandIn]

CARD = {"id": "task-0001", "lane": "inbox", "title": "T", "revision": 1}


def test_list_boards(stand_in: MakeStandIn) -> None:
    server = stand_in(Reply(200, {"boards": []}))
    assert Client(server.url).list_boards() == {"boards": []}
    (seen,) = server.seen
    assert (seen.method, seen.target, seen.body) == ("GET", "/api/v1/boards", b"")


def test_create_board(stand_in: MakeStandIn) -> None:
    server = stand_in(Reply(201, {"key": "alpha", "name": "Alpha", "created": "x"}))
    Client(server.url).create_board("alpha", "Alpha", "owner")
    (seen,) = server.seen
    assert (seen.method, seen.target) == ("POST", "/api/v1/boards")
    assert seen.json() == {"key": "alpha", "name": "Alpha", "actor": "owner"}


def test_list_cards_without_and_with_a_lane(stand_in: MakeStandIn) -> None:
    server = stand_in(Reply(200, {"cards": []}))
    client = Client(server.url)
    client.list_cards("alpha")
    client.list_cards("alpha", "needs-input")
    assert [(s.method, s.target) for s in server.seen] == [
        ("GET", "/api/v1/boards/alpha/cards"),
        ("GET", "/api/v1/boards/alpha/cards?lane=needs-input"),
    ]


def test_create_card_sends_exactly_the_fields_given(stand_in: MakeStandIn) -> None:
    server = stand_in(Reply(201, CARD))
    Client(server.url).create_card("alpha", {"title": "A", "actor": "owner"})
    (seen,) = server.seen
    assert (seen.method, seen.target) == ("POST", "/api/v1/boards/alpha/cards")
    assert seen.json() == {"title": "A", "actor": "owner"}


def test_text_is_sent_byte_for_byte(stand_in: MakeStandIn) -> None:
    server = stand_in(Reply(201, CARD))
    title = "Café déjà vu 👩‍💻"
    body = "Line one\n\tLine two\r\n"
    Client(server.url).create_card(
        "alpha", {"title": title, "body": body, "actor": "owner"}
    )
    (seen,) = server.seen
    # Not \u-escaped on the wire, and read back identical.
    assert title.encode("utf-8") in seen.body
    assert seen.json() == {"title": title, "body": body, "actor": "owner"}


def test_move_card(stand_in: MakeStandIn) -> None:
    server = stand_in(Reply(200, CARD))
    Client(server.url).move_card("alpha", "task-0001", "propose", "agent:x")
    (seen,) = server.seen
    assert (seen.method, seen.target) == (
        "POST",
        "/api/v1/boards/alpha/cards/task-0001/move",
    )
    assert seen.json() == {"lane": "propose", "actor": "agent:x"}


def test_a_key_cannot_change_the_path(stand_in: MakeStandIn) -> None:
    server = stand_in(Reply(200, CARD))
    Client(server.url).move_card("a/../b", "x?y", "propose", "owner")
    assert server.seen[0].target == "/api/v1/boards/a%2F..%2Fb/cards/x%3Fy/move"


def test_a_trailing_slash_on_the_address_is_harmless(stand_in: MakeStandIn) -> None:
    server = stand_in(Reply(200, {"boards": []}))
    Client(server.url + "/").list_boards()
    assert server.seen[0].target == "/api/v1/boards"


def test_get_card(stand_in: MakeStandIn) -> None:
    server = stand_in(Reply(200, {**CARD, "body": "Text"}))
    assert Client(server.url).get_card("alpha", "task-0001")["body"] == "Text"
    (seen,) = server.seen
    assert (seen.method, seen.target, seen.body) == (
        "GET",
        "/api/v1/boards/alpha/cards/task-0001",
        b"",
    )


def test_edit_card_sends_revision_actor_and_the_changes_only(
    stand_in: MakeStandIn,
) -> None:
    server = stand_in(Reply(200, CARD))
    changes = {"title": "New", "goal": None, "depends_on": ["a", "b"]}
    Client(server.url).edit_card("alpha", "task-0001", 3, changes, "agent:x")
    (seen,) = server.seen
    assert (seen.method, seen.target) == (
        "PATCH",
        "/api/v1/boards/alpha/cards/task-0001",
    )
    # A cleared field is `null`, not left out.
    assert seen.json() == {
        "revision": 3,
        "actor": "agent:x",
        "title": "New",
        "goal": None,
        "depends_on": ["a", "b"],
    }


def test_edit_card_text_is_sent_byte_for_byte(stand_in: MakeStandIn) -> None:
    server = stand_in(Reply(200, CARD))
    body = "Café 👩\u200d💻\n\tTwo\r\n"
    Client(server.url).edit_card("alpha", "task-0001", 1, {"body": body}, "owner")
    (seen,) = server.seen
    # Not \\u-escaped on the wire, and read back identical.
    assert "Café 👩".encode() in seen.body
    assert seen.json()["body"] == body


def test_move_card_sends_revision_only_when_given(stand_in: MakeStandIn) -> None:
    server = stand_in(Reply(200, CARD))
    client = Client(server.url)
    client.move_card("alpha", "task-0001", "propose", "agent:x", revision=4)
    client.move_card("alpha", "task-0001", "propose", "agent:x")
    first, second = server.seen
    assert first.json() == {"lane": "propose", "actor": "agent:x", "revision": 4}
    assert second.json() == {"lane": "propose", "actor": "agent:x"}
