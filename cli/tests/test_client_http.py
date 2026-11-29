"""The HTTP layer of the client, against a stand-in server."""

import time
from collections.abc import Callable

import pytest

from kaban_client.client import REQUEST_TIMEOUT, STREAM_TIMEOUT, Client
from kaban_client.errors import ApiRefused, UnexpectedAnswer, Unreachable
from tests.standin import Reply, StandIn, Writer

MakeStandIn = Callable[..., StandIn]

BOARDS = {"boards": [{"key": "zeta", "name": "Zeta board", "created": "x"}]}


def test_success_body_is_parsed(stand_in: MakeStandIn) -> None:
    server = stand_in(Reply(200, BOARDS))
    assert Client(server.url).list_boards() == BOARDS


@pytest.mark.parametrize("status", [400, 404, 409, 421])
def test_refusal_carries_status_and_servers_text(
    stand_in: MakeStandIn, status: int
) -> None:
    server = stand_in(Reply(status, {"error": f"no, {status}"}))
    with pytest.raises(ApiRefused) as caught:
        Client(server.url).list_boards()
    assert caught.value.status == status
    assert caught.value.message == f"no, {status}"


@pytest.mark.parametrize(
    "reply",
    [
        Reply(500, {"error": "internal error"}),
        Reply(302, "", headers={"Location": "http://127.0.0.1:1/api/v1/boards"}),
        Reply(200, "<html></html>", content_type="text/html"),
        Reply(200, {"cards": []}),  # JSON, but not what was asked for
        Reply(200, "[1, 2]"),
        Reply(404, "not json"),
        Reply(400, {"message": "no error key"}),
        Reply(400, {"error": 7}),
    ],
    ids=["500", "302", "html", "wrong-shape", "array", "404-html", "no-key", "bad-key"],
)
def test_other_answers_are_unexpected(stand_in: MakeStandIn, reply: Reply) -> None:
    server = stand_in(reply)
    with pytest.raises(UnexpectedAnswer):
        Client(server.url).list_boards()


CONFLICT_CARD = {"id": "task-0001", "lane": "inbox", "title": "T", "revision": 2}


def refusal(stand_in: MakeStandIn, status: int, body: dict[str, object]) -> ApiRefused:
    server = stand_in(Reply(status, body))
    with pytest.raises(ApiRefused) as caught:
        Client(server.url).list_boards()
    return caught.value


def test_a_409_with_a_card_object_carries_the_card(stand_in: MakeStandIn) -> None:
    error = refusal(stand_in, 409, {"error": "stale", "card": CONFLICT_CARD})
    assert (error.status, error.message, error.card) == (409, "stale", CONFLICT_CARD)


@pytest.mark.parametrize(
    "body",
    [{"error": "changed"}, {"error": "stale", "card": "task-0001"}],
    ids=["no-card", "card-is-a-string"],
)
def test_a_409_without_a_card_object_has_no_card(
    stand_in: MakeStandIn, body: dict[str, object]
) -> None:
    error = refusal(stand_in, 409, body)
    assert (error.status, error.card) == (409, None)


def test_a_card_in_a_400_is_ignored(stand_in: MakeStandIn) -> None:
    error = refusal(stand_in, 400, {"error": "bad", "card": CONFLICT_CARD})
    assert (error.status, error.card) == (400, None)


def test_a_redirect_is_not_followed(stand_in: MakeStandIn) -> None:
    target = stand_in(Reply(200, BOARDS))
    server = stand_in(
        Reply(302, "", headers={"Location": target.url + "/api/v1/boards"})
    )
    with pytest.raises(UnexpectedAnswer):
        Client(server.url).list_boards()
    assert target.seen == []


def test_closed_port_is_unreachable_and_names_the_address(closed_port: int) -> None:
    address = f"http://127.0.0.1:{closed_port}"
    with pytest.raises(Unreachable) as caught:
        Client(address).list_boards()
    assert f"127.0.0.1:{closed_port}" in str(caught.value)
    assert caught.value.status is None


def test_unresolvable_name_is_unreachable() -> None:
    with pytest.raises(Unreachable):
        Client("http://no-such-host.invalid").list_boards()


def test_no_answer_in_time_is_unreachable(stand_in: MakeStandIn) -> None:
    server = stand_in(Reply(hang=True))
    started = time.monotonic()
    with pytest.raises(Unreachable) as caught:
        Client(server.url, timeout=0.5).list_boards()
    assert 0.4 < time.monotonic() - started < 5
    assert server.url.removeprefix("http://") in str(caught.value)


def test_default_timeouts_are_the_specified_ones() -> None:
    assert REQUEST_TIMEOUT == 10
    assert STREAM_TIMEOUT == 45


def test_request_headers(stand_in: MakeStandIn) -> None:
    server = stand_in(
        Reply(201, {"id": "t", "lane": "inbox", "title": "A", "revision": 1})
    )
    Client(server.url).create_card("alpha", {"title": "A", "actor": "x"})
    (seen,) = server.seen
    assert seen.headers["content-type"] == "application/json"
    assert seen.headers["accept"] == "application/json"
    assert seen.headers["user-agent"].startswith("kaban-cli")
    assert "origin" not in seen.headers
    assert seen.headers["host"] == server.url.removeprefix("http://")


def test_proxy_settings_are_ignored(
    stand_in: MakeStandIn, closed_port: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    dead = f"http://127.0.0.1:{closed_port}"
    for name in ("HTTP_PROXY", "http_proxy", "ALL_PROXY", "all_proxy"):
        monkeypatch.setenv(name, dead)
    server = stand_in(Reply(200, BOARDS))
    assert Client(server.url).list_boards() == BOARDS
    assert len(server.seen) == 1


def trickle(text: bytes, pause: float) -> Reply:
    """An answer that sends its bytes one at a time, slowly."""

    def script(write: Writer) -> None:
        for index in range(len(text)):
            write(text[index : index + 1])
            time.sleep(pause)

    return Reply(200, stream=script)


def test_the_request_time_is_for_the_whole_answer_not_each_read(
    stand_in: MakeStandIn,
) -> None:
    body = b'{"boards": []}' + b" " * 100  # 5 s of bytes at 0.05 s each
    server = stand_in(trickle(body, 0.05))
    started = time.monotonic()
    with pytest.raises(Unreachable) as caught:
        Client(server.url, timeout=1).list_boards()
    assert 0.9 < time.monotonic() - started < 3
    assert "no complete answer" in str(caught.value)


def test_a_deadline_bounds_every_request_together() -> None:
    from kaban_client.client import Client
    from kaban_client.errors import Unreachable

    client = Client("http://127.0.0.1:9").with_deadline(0)
    try:
        client.list_boards()
    except Unreachable as error:
        assert "within 10 seconds" in error.message
    else:
        raise AssertionError("no error")
