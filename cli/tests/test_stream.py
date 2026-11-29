"""Reading the event stream: the parser, and a stream over a real socket."""

import json
import time
from collections.abc import Callable

import pytest

from kaban_client.client import Client
from kaban_client.errors import ApiRefused, UnexpectedAnswer, Unreachable
from kaban_client.stream import parse_events
from tests.standin import Reply, StandIn, Writer

MakeStandIn = Callable[..., StandIn]


def event(card: str, lane: str, **extra: object) -> dict[str, object]:
    return {
        "at": "t",
        "board": "alpha",
        "card": card,
        "from": None,
        "lane": lane,
        "actor": "owner",
        **extra,
    }


def message(data: dict[str, object], kind: str = "card.moved") -> bytes:
    return f"event: {kind}\nid: 1\ndata: {json.dumps(data)}\n\n".encode()


def lines(raw: bytes) -> list[bytes]:
    return raw.splitlines(keepends=True)


def test_two_events_among_noise_come_out_in_order() -> None:
    first, second = event("task-1", "inbox"), event("task-2", "propose")
    raw = (
        b": opening comment\n\n"
        + message(first)
        + b": keep-alive\n\n"
        + message(event("task-9", "inbox"), kind="card.other")
        + b"event: card.moved\ndata: "
        + json.dumps(second)[:10].encode()
        + b"\ndata: "
        + json.dumps(second)[10:].encode()
        + b"\n\n"
    )
    assert list(parse_events(lines(raw))) == [first, second]
    assert second["card"] == "task-2"


def test_a_stream_ping_between_two_moves_is_skipped() -> None:
    first, second = event("task-1", "inbox"), event("task-2", "propose")
    ping = (
        b"event: stream.ping\n"
        b'data: {"kind":"stream.ping","at":"2026-01-02T03:04:05Z"}\n\n'
    )
    raw = message(first) + ping + message(second)
    assert list(parse_events(lines(raw))) == [first, second]


def test_crlf_line_ends_and_no_space_after_the_colon() -> None:
    wanted = event("t", "inbox")
    raw = b"event:card.moved\r\ndata:" + json.dumps(wanted).encode() + b"\r\n\r\n"
    assert list(parse_events(lines(raw))) == [wanted]


def test_a_message_cut_off_by_the_end_is_dropped() -> None:
    raw = message(event("t", "inbox")) + b"event: card.moved\ndata: {}"
    assert len(list(parse_events(lines(raw)))) == 1


@pytest.mark.parametrize(
    "data",
    ["not json", "[1]", '{"card": 1}', '{"card": "c", "lane": NaN}'],
    ids=["text", "array", "shape", "nan"],
)
def test_event_data_that_is_not_an_event_is_unexpected(data: str) -> None:
    raw = f"event: card.moved\ndata: {data}\n\n".encode()
    with pytest.raises(UnexpectedAnswer):
        list(parse_events(lines(raw)))


def updated(card: str, fields: object = ["body"], **extra: object) -> dict[str, object]:
    data = event(card, "inbox", kind="card.updated", fields=fields)
    del data["from"]  # an edit has no previous lane
    data.update(extra)
    return data


def test_edits_and_moves_come_out_in_order_and_other_messages_do_not() -> None:
    moved = event("task-1", "inbox", kind="card.moved")
    edited = updated("task-1")
    raw = (
        message(moved, "card.moved")
        + b": a comment\n\n"
        # Since add-card-comments `card.commented` is a known kind, so the
        # message of a kind this client does not know is another one.
        + message({"kind": "card.archived", "card": "task-1"}, "card.archived")
        + message(edited, "card.updated")
    )
    assert list(parse_events(lines(raw))) == [moved, edited]


@pytest.mark.parametrize(
    "data",
    [
        {k: v for k, v in updated("t").items() if k != "fields"},
        updated("t", fields="body"),
        updated("t", fields=["body", 1]),
        updated("t", kind="card.moved"),
        {k: v for k, v in updated("t").items() if k != "kind"},
    ],
    ids=[
        "no-fields",
        "fields-text",
        "fields-mixed",
        "wrong-kind",
        "no-kind",
    ],
)
def test_a_malformed_edit_event_is_unexpected(data: dict[str, object]) -> None:
    with pytest.raises(UnexpectedAnswer):
        list(parse_events(lines(message(data, "card.updated"))))


def test_a_move_claiming_to_be_an_edit_is_unexpected() -> None:
    with pytest.raises(UnexpectedAnswer):
        list(parse_events(lines(message(updated("t"), "card.moved"))))


def stream_reply(script: Callable[[Writer], None]) -> Reply:
    return Reply(200, content_type="text/event-stream", stream=script)


def test_stream_over_a_socket_yields_events_and_ends_as_unreachable(
    stand_in: MakeStandIn,
) -> None:
    def script(write: Writer) -> None:
        write(b": hello\n\n")
        write(message(event("t1", "inbox")))
        write(message(event("t2", "propose")))

    server = stand_in(stream_reply(script))
    with Client(server.url).open_stream("alpha") as stream:
        assert stream.next_event()["card"] == "t1"
        assert stream.next_event()["card"] == "t2"
        with pytest.raises(Unreachable):
            stream.next_event()
    assert server.seen[0].target == "/api/v1/events/stream?board=alpha"
    assert server.seen[0].headers["accept"] == "text/event-stream"


def test_all_boards_stream_has_no_query(stand_in: MakeStandIn) -> None:
    server = stand_in(stream_reply(lambda write: write(b": hello\n\n")))
    Client(server.url).open_stream().close()
    assert server.seen[0].target == "/api/v1/events/stream"


def test_a_silent_stream_is_unreachable_after_the_read_timeout(
    stand_in: MakeStandIn,
) -> None:
    def script(write: Writer) -> None:
        write(b": hello\n\n")
        time.sleep(5)

    server = stand_in(stream_reply(script))
    started = time.monotonic()
    stream = Client(server.url, stream_timeout=0.5).open_stream()
    with stream, pytest.raises(Unreachable):
        stream.next_event()
    assert 0.4 < time.monotonic() - started < 3


def test_a_shorter_timeout_can_be_given_per_read(stand_in: MakeStandIn) -> None:
    def script(write: Writer) -> None:
        write(b": hello\n\n")
        time.sleep(5)

    server = stand_in(stream_reply(script))
    started = time.monotonic()
    with Client(server.url).open_stream() as stream, pytest.raises(Unreachable):
        stream.next_event(timeout=0.3)
    assert time.monotonic() - started < 3


def test_unknown_board_is_a_refusal(stand_in: MakeStandIn) -> None:
    server = stand_in(Reply(404, {"error": "no such board"}))
    with pytest.raises(ApiRefused) as caught:
        Client(server.url).open_stream("nosuch")
    assert caught.value.status == 404


def test_a_200_that_is_not_a_stream_is_unexpected(stand_in: MakeStandIn) -> None:
    server = stand_in(Reply(200, "<html></html>", content_type="text/html"))
    with pytest.raises(UnexpectedAnswer):
        Client(server.url).open_stream()


def test_headers_that_trickle_in_are_cut_off_at_the_request_limit() -> None:
    import socket
    import threading

    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen()
    port = listener.getsockname()[1]

    def serve() -> None:
        connection, _ = listener.accept()
        try:
            for byte in b"HTTP/1.0 200 OK\r\nContent-Type: text/event-stream\r\n" * 4:
                connection.sendall(bytes([byte]))
                time.sleep(0.05)
        except OSError:
            pass  # the client gave up, as it should
        finally:
            connection.close()

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    started = time.monotonic()
    with pytest.raises(Unreachable) as caught:
        Client(f"http://127.0.0.1:{port}", timeout=0.5).open_stream()
    assert 0.4 < time.monotonic() - started < 3
    assert "no complete answer" in str(caught.value)
    listener.close()


def test_a_status_line_then_trickling_headers_are_unreachable_not_unexpected() -> None:
    import socket
    import threading

    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen()
    port = listener.getsockname()[1]

    def serve() -> None:
        connection, _ = listener.accept()
        try:
            connection.sendall(b"HTTP/1.0 200 OK\r\n")
            for byte in b"X-Slow: " + b"a" * 200:
                connection.sendall(bytes([byte]))
                time.sleep(0.05)
        except OSError:
            pass
        finally:
            connection.close()

    threading.Thread(target=serve, daemon=True).start()
    started = time.monotonic()
    with pytest.raises(Unreachable):
        Client(f"http://127.0.0.1:{port}", timeout=0.5).open_stream()
    assert 0.4 < time.monotonic() - started < 3
    listener.close()


def test_an_edit_event_with_a_from_key_is_accepted() -> None:
    data = updated("t", **{"from": None})  # only the keys relied on are checked
    assert list(parse_events(lines(message(data, "card.updated")))) == [data]


def test_a_malformed_edit_is_skipped_when_only_moves_are_asked_for() -> None:
    moved = event("t", "inbox", kind="card.moved")
    raw = message({"kind": "card.updated"}, "card.updated") + message(moved)
    assert list(parse_events(lines(raw), ("card.moved",))) == [moved]
