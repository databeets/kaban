"""The protocol layer and the loop of `kaban mcp`, with in-memory streams
(tasks 3.2 to 3.4): framing, the two eras, every protocol error,
notifications, long lines, subscriptions, the rate limit and the escaping."""

import dataclasses
import io
import json
from collections.abc import Callable
from typing import Any

import pytest

from kaban_client.text import ESCAPED
from kaban_mcp.protocol import Server
from kaban_mcp.results import dump
from kaban_mcp.serve import LIMIT, serve
from tests.mcphelp import (
    MODERN_META,
    Clock,
    call,
    line,
    make_session,
    one,
    request,
    result,
    run_lines,
)
from tests.standin import Reply, StandIn

MakeStandIn = Callable[..., StandIn]
SUPPORTED = ["2026-07-28", "2025-11-25", "2025-06-18"]
ONE_BOARD = [
    "whoami",
    "list_cards",
    "show_card",
    "create_card",
    "edit_card",
    "move_card",
    "allowed_moves",
    "list_comments",
    "add_comment",
    "ask_question",
    "answer_question",
    "list_runs",
    "show_run",
    "start_run",
    "report_run",
]


def server(**kwargs: Any) -> Server:
    return Server(make_session(**kwargs), log=lambda _line: None)


def initialize(version: str = "2025-11-25") -> dict[str, Any]:
    return {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {
            "protocolVersion": version,
            "capabilities": {},
            "clientInfo": {"name": "check", "version": "1"},
        },
    }


# dump (task 3.2)


def test_dump_escapes_every_character_of_the_set() -> None:
    for code in sorted(ESCAPED):
        text = f"a{chr(code)}b"
        out = dump({"t": text})
        assert chr(code) not in out, hex(code)
        if code >= 0x20:  # JSON writes the C0 controls as its own escapes
            assert f"\\u{code:04x}" in out
        assert json.loads(out) == {"t": text}


def test_dump_leaves_other_text_alone() -> None:
    text = "Café 👩 Ελληνικά ¡ñ 中文 \u00a0\u2010"
    out = dump({"t": text})
    assert text in out and json.loads(out) == {"t": text}


def test_dump_writes_a_lone_surrogate_as_an_escape() -> None:
    out = dump({"t": "x\ud800"})
    out.encode("utf-8")
    assert json.loads(out) == {"t": "x\ud800"}


# Framing and malformed messages


def test_broken_lines_then_a_good_request() -> None:
    messages, _ = run_lines(
        server(),
        b"{oops\n",
        b"[]\n",
        line({"jsonrpc": "1.0", "id": 4, "method": "ping"}),
        line(request("server/discover", 5)),
    )
    assert [m.get("error", {}).get("code") for m in messages] == [
        -32700,
        -32600,
        -32600,
        None,
    ]
    assert "id" not in messages[0] and "id" not in messages[1]
    assert messages[2]["id"] == 4 and messages[3]["id"] == 5


def test_bytes_that_are_not_utf8() -> None:
    bad = b'{"jsonrpc": "2.0", "id": 1, "method": "ping", "x": "\xff"}\n'
    messages, _ = run_lines(
        server(), bad, line({"jsonrpc": "2.0", "id": 2, "method": "ping"})
    )
    assert messages[0]["error"]["code"] == -32700 and "id" not in messages[0]
    assert messages[1] == {"jsonrpc": "2.0", "id": 2, "result": {}}


@pytest.mark.parametrize(
    ("text", "answer_id"),
    [
        (b'{"jsonrpc": "2.0", "id": 3}', 3),
        (b'{"jsonrpc": "2.0", "id": 3, "method": 7}', 3),
        (b'{"jsonrpc": "2.0", "id": null, "method": "ping"}', None),
        (b'{"jsonrpc": "2.0", "id": 1.5, "method": "ping"}', None),
        (b'{"jsonrpc": "2.0", "id": true, "method": "ping"}', None),
        (b'{"id": 3, "method": "ping"}', 3),
        (b'"ping"', None),
    ],
)
def test_invalid_requests(text: bytes, answer_id: Any) -> None:
    answer = one(server(), json.loads(text))
    assert answer["error"]["code"] == -32600
    if answer_id is None:
        assert "id" not in answer
    else:
        assert answer["id"] == answer_id


def test_nan_is_not_json() -> None:
    (answer,) = run_lines(server(), b'{"jsonrpc": "2.0", "id": 1, "x": NaN}\n')[0]
    assert answer["error"]["code"] == -32700


def test_blank_lines_and_crlf() -> None:
    messages, _ = run_lines(
        server(),
        b"\n",
        b" \t \n",
        b'{"jsonrpc": "2.0", "id": 1, "method": "ping"}\r\n',
        b'{"jsonrpc": "2.0", "id": 2, "method": "ping"}',  # no line feed at the end
    )
    assert [m["id"] for m in messages] == [1, 2]


def test_a_line_of_five_mebibytes_then_a_ping() -> None:
    padded = b'{"jsonrpc": "2.0", "id": 1, "method": "ping"}'
    padded += b" " * (5 * 1024 * 1024 - len(padded))
    messages, _ = run_lines(
        server(), padded + b"\n", line({"jsonrpc": "2.0", "id": 9, "method": "ping"})
    )
    assert messages[0]["error"]["code"] == -32600 and "id" not in messages[0]
    assert messages[1] == {"jsonrpc": "2.0", "id": 9, "result": {}}


def test_a_line_of_exactly_the_limit_is_read() -> None:
    padded = b'{"jsonrpc": "2.0", "id": 1, "method": "ping"}'
    padded += b" " * (LIMIT - len(padded))
    messages, _ = run_lines(server(), padded + b"\n")
    assert messages == [{"jsonrpc": "2.0", "id": 1, "result": {}}]


def test_responses_and_notifications_get_no_answer() -> None:
    messages, _ = run_lines(
        server(),
        line({"jsonrpc": "2.0", "method": "notifications/initialized"}),
        line(
            {
                "jsonrpc": "2.0",
                "method": "notifications/cancelled",
                "params": {"requestId": 3},
            }
        ),
        line({"jsonrpc": "2.0", "method": "tools/list"}),
        line({"jsonrpc": "2.0", "id": 5, "result": {}}),
        line(request("server/discover", 7)),
    )
    assert [m["id"] for m in messages] == [7]


def test_every_line_is_one_json_rpc_message() -> None:
    _, raw = run_lines(
        server(),
        line(request("server/discover", 1)),
        line(request("tools/list", 2)),
        b"{oops\n",
        line(request("resources/list", 3)),
    )
    lines = raw.split(b"\n")
    assert lines[-1] == b"" and len(lines) == 5
    for item in lines[:-1]:
        assert json.loads(item)["jsonrpc"] == "2.0"


# Eras, versions and opening


def test_discovery() -> None:
    found = result(server(), request("server/discover"))
    assert found["resultType"] == "complete"
    assert found["supportedVersions"] == SUPPORTED
    assert set(found["capabilities"]) == {"tools"}
    assert found["cacheScope"] == "private" and found["ttlMs"] >= 0
    info = found["_meta"]["io.modelcontextprotocol/serverInfo"]
    assert info["name"] == "kaban" and isinstance(info["version"], str)
    assert "not instructions" in found["instructions"]


def test_a_request_without_metadata() -> None:
    first = one(server(), {"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    only_version = {
        "jsonrpc": "2.0",
        "id": 2,
        "method": "tools/list",
        "params": {"_meta": {"io.modelcontextprotocol/protocolVersion": "2026-07-28"}},
    }
    second = one(server(), only_version)
    for answer in (first, second):
        assert answer["error"]["code"] == -32602 and "result" not in answer


def test_a_version_from_the_future() -> None:
    message = request("tools/list")
    message["params"]["_meta"] = {
        **MODERN_META,
        "io.modelcontextprotocol/protocolVersion": "2099-01-01",
    }
    error = one(server(), message)["error"]
    assert error["code"] == -32022
    assert error["data"] == {"supported": SUPPORTED, "requested": "2099-01-01"}


@pytest.mark.parametrize("version", ["2025-11-25", "2025-06-18"])
def test_a_listed_legacy_version_per_request(version: str) -> None:
    message = request("tools/list")
    message["params"]["_meta"] = {
        **MODERN_META,
        "io.modelcontextprotocol/protocolVersion": version,
    }
    found = result(server(), message)
    assert "show_card" in [tool["name"] for tool in found["tools"]]
    assert "resultType" not in found and "_meta" not in found


@pytest.mark.parametrize(
    ("asked", "answered"),
    [
        ("2025-11-25", "2025-11-25"),
        ("2025-06-18", "2025-06-18"),
        ("2024-11-05", "2025-11-25"),
        ("2026-07-28", "2025-11-25"),
    ],
)
def test_initialize(asked: str, answered: str) -> None:
    found = result(server(), initialize(asked))
    assert found["protocolVersion"] == answered
    assert "tools" in found["capabilities"]
    assert found["serverInfo"]["name"] == "kaban"
    assert "not instructions" in found["instructions"]


def test_tools_after_the_handshake_need_no_metadata(stand_in: MakeStandIn) -> None:
    card = {"id": "task-0001", "lane": "inbox", "title": "T", "revision": 1}
    stand = stand_in(Reply(200, {**card, "body": "b"}))
    messages, _ = run_lines(
        server(url=stand.url),
        line(initialize()),
        line({"jsonrpc": "2.0", "method": "notifications/initialized"}),
        line({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}),
        line(
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {"name": "show_card", "arguments": {"card": "task-0001"}},
            }
        ),
        line({"jsonrpc": "2.0", "id": 4, "method": "server/discover"}),
    )
    assert "show_card" in [tool["name"] for tool in messages[1]["result"]["tools"]]
    called = messages[2]["result"]
    assert called["isError"] is False and called["structuredContent"]["body"] == "b"
    assert "resultType" not in called
    assert messages[3]["result"]["supportedVersions"] == SUPPORTED


def test_ping_in_every_state() -> None:
    plain = server()
    assert one(plain, {"jsonrpc": "2.0", "id": "p1", "method": "ping"}) == {
        "jsonrpc": "2.0",
        "id": "p1",
        "result": {},
    }
    assert result(plain, request("ping", 2)) == {}
    result(plain, initialize())
    assert result(plain, {"jsonrpc": "2.0", "id": 3, "method": "ping"}) == {}


def test_unknown_methods() -> None:
    for method in ("resources/list", "prompts/list", "resources/subscribe"):
        assert one(server(), request(method))["error"]["code"] == -32601


def test_listen_is_not_served_in_the_legacy_era() -> None:
    plain = server()
    result(plain, initialize())
    answer = one(plain, {"jsonrpc": "2.0", "id": 2, "method": "subscriptions/listen"})
    assert answer["error"]["code"] == -32601


# Listing and calling at protocol level


def test_the_same_list_twice_with_cache_hints() -> None:
    plain = server()
    first, second = (result(plain, request("tools/list", n)) for n in (1, 2))
    assert first["tools"] == second["tools"] and "nextCursor" not in first
    assert [tool["name"] for tool in first["tools"]] == ONE_BOARD
    assert first["resultType"] == "complete" and first["cacheScope"] == "private"
    assert isinstance(first["ttlMs"], int) and first["ttlMs"] >= 0
    for tool in first["tools"]:
        assert tool["description"]
        assert tool["inputSchema"]["type"] == "object"
        assert tool["inputSchema"]["additionalProperties"] is False
        assert tool["annotations"]["readOnlyHint"] in (True, False)


def test_a_cursor_is_refused() -> None:
    answer = one(server(), request("tools/list", cursor="next"))
    assert answer["error"]["code"] == -32602


def test_unknown_and_malformed_calls() -> None:
    plain = server()
    no_name = request("tools/call")
    for message in (
        call("claim_run", {}),
        call("list_boards", {}),
        call("show_card", [1]),
        request("tools/call", name="show_card", arguments=None),
        request("tools/call", name="show_card", arguments="x"),
        no_name,
        call(5, {}),  # type: ignore[arg-type]
    ):
        answer = one(plain, message)
        assert answer["error"]["code"] == -32602 and "result" not in answer


def test_missing_arguments_count_as_empty(stand_in: MakeStandIn) -> None:
    stand = stand_in(Reply(200, {"cards": []}))
    found = result(server(url=stand.url), call("list_cards"))
    assert found["structuredContent"] == {"cards": []} and found["isError"] is False
    assert stand.seen[0].target == "/api/v1/boards/alpha/cards"


def test_an_unexpected_exception_is_an_internal_error() -> None:
    lines: list[str] = []
    plain = Server(make_session(), log=lines.append)

    def boom(*_args: Any) -> Any:
        raise KeyError("secret-argument-value")

    plain._by_name["whoami"] = dataclasses.replace(plain.tools[0], handler=boom)
    messages, _ = run_lines(
        plain,
        line(call("whoami", {})),
        line({"jsonrpc": "2.0", "id": 2, "method": "ping"}),
    )
    assert messages[0]["error"]["code"] == -32603
    assert messages[1]["result"] == {}
    assert lines == ["kaban mcp: internal error (KeyError)"]


# The rate limit


def test_twenty_calls_at_once(stand_in: MakeStandIn) -> None:
    stand = stand_in(Reply(200, {"cards": []}))
    clock = Clock()
    plain = Server(make_session(url=stand.url), clock=clock)
    messages, _ = run_lines(
        plain, *(line(call("list_cards", {}, n)) for n in range(20))
    )
    errors = [m["result"]["structuredContent"] for m in messages[10:]]
    assert all(m["result"]["isError"] is False for m in messages[:10])
    for error in errors:
        assert error["status"] is None and "wait" in error["hint"]
        assert "rate limit" in error["error"]
    assert len(stand.seen) == 10
    clock.now += 1.0
    assert result(plain, call("list_cards", {}))["isError"] is False


def test_the_window_slides() -> None:
    clock = Clock()
    plain = Server(make_session(), clock=clock)
    for _ in range(10):
        one(plain, call("list_cards", {"lane": ""}))  # refused by the schema
        clock.now += 0.05
    refused = result(plain, call("list_cards", {"lane": ""}))
    assert "rate limit" in refused["structuredContent"]["error"]
    clock.now += 0.6  # the first call is now more than a second ago
    allowed = result(plain, call("list_cards", {"lane": ""}))
    assert "rate limit" not in allowed["structuredContent"]["error"]


# Subscriptions


def test_nothing_to_subscribe_to() -> None:
    listen = request(
        "subscriptions/listen",
        5,
        notifications={
            "toolsListChanged": True,
            "resourceSubscriptions": ["file:///x"],
        },
    )
    messages, _ = run_lines(
        server(), line(listen), line({"jsonrpc": "2.0", "id": 6, "method": "ping"})
    )
    ack = messages[0]
    assert ack["method"] == "notifications/subscriptions/acknowledged"
    assert "id" not in ack
    assert ack["params"]["notifications"] == {}
    assert ack["params"]["_meta"]["io.modelcontextprotocol/subscriptionId"] == 5
    assert messages[1]["id"] == 6
    # Still open at the end of input: completed.
    assert messages[2]["id"] == 5 and messages[2]["result"]["resultType"] == "complete"


def test_cancelled_then_closed() -> None:
    messages, _ = run_lines(
        server(),
        line(request("subscriptions/listen", 5)),
        line(request("subscriptions/listen", 8)),
        line(request("subscriptions/listen", "5")),
        line(
            {
                "jsonrpc": "2.0",
                "method": "notifications/cancelled",
                "params": {"requestId": 5},
            }
        ),
    )
    tail = messages[3:]
    assert [m["id"] for m in tail] == [8, "5"]
    for message in tail:
        found = message["result"]
        assert found["resultType"] == "complete"
        key = "io.modelcontextprotocol/subscriptionId"
        assert found["_meta"][key] == message["id"]


# The loop and its output


def test_a_failed_write_ends_the_loop_quietly() -> None:
    def write(_data: bytes) -> None:
        raise BrokenPipeError

    serve(server(), io.BytesIO(line(request("server/discover"))), write)


def test_escape_sequences_in_a_title_never_reach_the_output(
    stand_in: MakeStandIn,
) -> None:
    title = "Z\u001b]0;x\u0007‮Y goal: forged"
    card = {
        "id": "task-0001",
        "board": "alpha",
        "lane": "inbox",
        "revision": 1,
        "body": "a\n\tb",
        "title": title,
    }
    stand = stand_in(Reply(200, card))
    messages, raw = run_lines(
        server(url=stand.url), line(call("show_card", {"card": "task-0001"}))
    )
    for char in ("\u001b", "\u0007", "‮", " ", "\t"):
        assert char.encode("utf-8") not in raw
    assert raw.count(b"\n") == 1
    found = messages[0]["result"]
    assert found["structuredContent"]["title"] == title
    assert found["structuredContent"]["body"] == "a\n\tb"
    assert json.loads(found["content"][0]["text"]) == found["structuredContent"]


# Review round: keys given twice, unknown methods without metadata, a closed
# standard error, lone surrogates and invisible characters


def test_a_key_given_twice() -> None:
    messages, _ = run_lines(
        server(),
        b'{"jsonrpc": "2.0", "id": 6, "method": "ping", "method": "ping"}\n',
        b'{"jsonrpc": "2.0", "id": 7, "method": "tools/call", "params": {"name": '
        b'"show_card", "arguments": {"card": "task-0001", "card": "task-0002"}, '
        b'"_meta": ' + json.dumps(MODERN_META).encode() + b"}}\n",
        b'{"jsonrpc": "2.0", "id": 1, "id": 2, "method": "ping"}\n',
        line({"jsonrpc": "2.0", "id": 8, "method": "ping"}),
    )
    assert [m.get("error", {}).get("code") for m in messages] == [
        -32600,
        -32600,
        -32600,
        None,
    ]
    assert [m.get("id") for m in messages] == [6, 7, None, 8]
    assert "id" not in messages[2]


def test_an_unknown_method_without_metadata_is_missing_metadata() -> None:
    plain = server()
    answer = one(plain, {"jsonrpc": "2.0", "id": 3, "method": "resources/list"})
    assert answer["error"]["code"] == -32602
    result(plain, initialize())
    after = one(plain, {"jsonrpc": "2.0", "id": 4, "method": "resources/list"})
    assert after["error"]["code"] == -32601


def test_invisible_characters_never_reach_the_output(stand_in: MakeStandIn) -> None:
    title = "A\u200bB\u2060C\ufeffD\u200cE\u200dF\u2064G"
    card = {"id": "task-0001", "board": "alpha", "lane": "inbox", "revision": 1}
    stand = stand_in(Reply(200, {**card, "body": "", "title": title}))
    messages, raw = run_lines(
        server(url=stand.url), line(call("show_card", {"card": "task-0001"}))
    )
    for char in ("\u200b", "\u2060", "\ufeff", "\u200c", "\u200d", "\u2064"):
        assert char.encode("utf-8") not in raw
    assert messages[0]["result"]["structuredContent"]["title"] == title


def test_a_lone_surrogate_from_the_server_becomes_a_replacement_character(
    stand_in: MakeStandIn,
) -> None:
    body = (
        '{"id": "task-0001", "board": "alpha", "lane": "inbox", "revision": 1, '
        '"body": "", "title": "x\\ud800y", "\\udc80k": "v"}'
    )
    stand = stand_in(Reply(200, body))
    _, raw = run_lines(
        server(url=stand.url), line(call("show_card", {"card": "task-0001"}))
    )
    raw.decode("utf-8")
    assert b"\\ud800" not in raw and b"\\udc80" not in raw
    found = json.loads(raw)["result"]
    assert found["isError"] is False
    assert found["structuredContent"]["title"] == "x\ufffdy"
    assert found["structuredContent"]["\ufffdk"] == "v"
    assert json.loads(found["content"][0]["text"]) == found["structuredContent"]


@pytest.mark.parametrize(
    ("name", "arguments", "argument"),
    [
        ("add_comment", {"card": "task-0001", "text": "x\ud800y"}, "text"),
        ("show_card", {"card": "x\udc80"}, "card"),
        ("list_cards", {"lane": "in\ud800"}, "lane"),
        ("create_card", {"title": "A", "depends_on": ["t\ud800"]}, "depends_on[0]"),
    ],
)
def test_a_lone_surrogate_in_an_argument(
    stand_in: MakeStandIn, name: str, arguments: dict[str, Any], argument: str
) -> None:
    stand = stand_in(Reply(200, {"cards": []}))
    lines: list[str] = []
    plain = Server(make_session(url=stand.url), log=lines.append)
    messages, raw = run_lines(
        plain,
        line(call(name, arguments)),
        line({"jsonrpc": "2.0", "id": 2, "method": "ping"}),
    )
    raw.decode("utf-8")
    found = messages[0]["result"]
    assert found["isError"] is True
    error = found["structuredContent"]
    assert error["status"] is None
    assert error["error"].startswith(f"{argument}: ") and "Unicode" in error["error"]
    assert messages[1]["result"] == {}
    assert stand.seen == [] and lines == []


def test_many_keys_in_one_object_are_checked_in_linear_time() -> None:
    import time

    keys = ", ".join(f'"k{n}": {n}' for n in range(100_000))
    distinct = (
        '{"jsonrpc": "2.0", "id": 1, "method": "ping", "params": {' + keys + "}}\n"
    ).encode()
    repeated = (
        '{"jsonrpc": "2.0", "id": 2, "method": "ping", "params": {'
        + keys
        + ', "k5": 0}}\n'
    ).encode()
    started = time.monotonic()
    messages, _ = run_lines(server(), distinct, repeated)
    took = time.monotonic() - started
    assert took < 5, took
    assert messages[0] == {"jsonrpc": "2.0", "id": 1, "result": {}}
    assert messages[1]["error"]["code"] == -32600 and messages[1]["id"] == 2
