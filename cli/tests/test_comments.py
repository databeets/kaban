"""`card comments`, `card comment`, and comment events in `watch` and `card wait`
(tasks 4.1 to 4.4), against stand-ins that record what they receive."""

import io
import json
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from kaban_client.client import Client
from kaban_client.errors import UnexpectedAnswer
from tests.helpers import Run, run
from tests.standin import Reply, Seen, StandIn, Writer

MakeStandIn = Callable[..., StandIn]

ENV = {"KABAN_BOARD": "alpha", "KABAN_ACTOR": "agent:test"}
PATH = "/api/v1/boards/alpha/cards/task-0001/comments"
TOKEN = "kaban_" + "0123456789abcdef" * 4
ESC, CR, TAB = chr(0x1B), chr(0x0D), chr(0x09)
RLO, LINE_SEPARATOR = chr(0x202E), chr(0x2028)


def comment(
    number: int = 1,
    kind: str = "comment",
    answers: str | None = None,
    author: str = "agent:test",
    text: str = "Hi",
) -> dict[str, Any]:
    return {
        "id": f"c{number}",
        "kind": kind,
        "answers": answers,
        "author": author,
        "created": f"2026-01-02T03:04:0{number}Z",
        "text": text,
    }


def comments(*items: dict[str, Any]) -> Reply:
    return Reply(200, {"comments": list(items)})


def sent(server: StandIn) -> list[tuple[str, str, Any]]:
    return [(s.method, s.target, s.json() if s.body else None) for s in server.seen]


def add(
    capsys: pytest.CaptureFixture[str],
    server: StandIn,
    *argv: str,
    env: dict[str, str] | None = None,
) -> Run:
    return run(
        capsys,
        "card",
        "comment",
        "task-0001",
        *argv,
        url=server.url,
        env=ENV if env is None else env,
    )


def listing(capsys: pytest.CaptureFixture[str], server: StandIn, *argv: str) -> Run:
    return run(capsys, "card", "comments", "task-0001", *argv, url=server.url, env=ENV)


# 4.1 The client's two calls


def test_list_comments_sends_one_get(stand_in: MakeStandIn) -> None:
    server = stand_in(comments(comment()))
    body = Client(server.url).list_comments("alpha", "task-0001")
    assert body == {"comments": [comment()]}
    assert sent(server) == [("GET", PATH, None)]


def test_add_comment_sends_exactly_actor_and_text(stand_in: MakeStandIn) -> None:
    server = stand_in(Reply(201, comment()))
    Client(server.url).add_comment("alpha", "task-0001", "agent:test", "Hi")
    assert sent(server) == [("POST", PATH, {"actor": "agent:test", "text": "Hi"})]
    assert server.seen[0].headers["content-type"] == "application/json"


def test_add_comment_with_kind_and_answers(stand_in: MakeStandIn) -> None:
    server = stand_in(Reply(201, comment(2, "answer", "c1")))
    Client(server.url).add_comment("alpha", "task-0001", None, "Y", "answer", "c1")
    assert sent(server)[0][2] == {"kind": "answer", "answers": "c1", "text": "Y"}


@pytest.mark.parametrize(
    "answer",
    [
        {"comments": "none"},
        {"comments": [{"id": "c1"}]},
        {"comments": [comment() | {"text": 5}]},
        {"comments": [comment(1, "answer", None)]},
        {"boards": []},
    ],
)
def test_a_malformed_list_is_exit_6(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn, answer: Any
) -> None:
    server = stand_in(Reply(200, answer))
    with pytest.raises(UnexpectedAnswer):
        Client(server.url).list_comments("alpha", "task-0001")
    result = listing(capsys, server)
    assert (result.code, result.out) == (6, "")


@pytest.mark.parametrize(
    "answer", [{"id": "c1"}, comment() | {"author": None}, comment(1, "answer")]
)
def test_a_malformed_added_comment_is_exit_6(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn, answer: Any
) -> None:
    result = add(capsys, stand_in(Reply(201, answer)), "--text", "x")
    assert (result.code, result.out) == (6, "")


# 4.2 The commands and their usage errors


def test_help_names_both_commands(capsys: pytest.CaptureFixture[str]) -> None:
    result = run(capsys, "--help")
    assert result.code == 0
    assert "card comments" in result.out
    at = result.out.find("card comment")
    found = []
    while at != -1:
        found.append(
            result.out[at + len("card comment") : at + len("card comment") + 1]
        )
        at = result.out.find("card comment", at + 1)
    assert "s" in found and any(char != "s" for char in found)
    assert run(capsys, "card", "comment", "--help").code == 0


def test_no_board_is_exit_2_without_a_request(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(200, {}))
    env = {"KABAN_ACTOR": "agent:test"}
    for argv in (
        ("card", "comments", "task-0001"),
        ("card", "comment", "task-0001", "--text", "x"),
    ):
        assert run(capsys, *argv, url=server.url, env=env).code == 2
    assert server.seen == []


def test_a_comment_defaults_to_owner_and_refuses_empty_actor_flag(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(201, comment(author="owner", text="x")))
    no_actor = {"KABAN_BOARD": "alpha"}
    result = add(capsys, server, "--text", "x", env=no_actor)
    assert result.code == 0 and sent(server) == [
        ("POST", PATH, {"text": "x", "actor": "owner"})
    ]
    refused = add(capsys, server, "--text", "x", "--actor", "", env=no_actor)
    assert refused.code == 2 and len(server.seen) == 1
    list_server = stand_in(comments())
    listed = run(
        capsys, "card", "comments", "task-0001", url=list_server.url, env=no_actor
    )
    assert listed.code == 0 and len(list_server.seen) == 1


def test_a_token_stands_in_for_the_actor(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(201, comment(author="dispatcher", text="x")))
    env = {"KABAN_BOARD": "alpha", "KABAN_TOKEN": TOKEN}
    result = add(capsys, server, "--text", "x", env=env)
    assert result.code == 0
    assert sent(server) == [("POST", PATH, {"text": "x"})]
    assert server.seen[0].headers["authorization"] == f"Bearer {TOKEN}"


def test_listing_sends_no_token(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(comments())
    env = {**ENV, "KABAN_TOKEN": TOKEN}
    run(capsys, "card", "comments", "task-0001", url=server.url, env=env)
    assert "authorization" not in server.seen[0].headers


def test_question_and_answers_at_once_is_exit_2(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(201, comment()))
    result = add(capsys, server, "--question", "--answers", "c1", "--text", "x")
    assert result.code == 2 and result.err and server.seen == []


def test_refused_text_sources_are_exit_2(
    capsys: pytest.CaptureFixture[str],
    stand_in: MakeStandIn,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    server = stand_in(Reply(201, comment()))
    readable = tmp_path / "readable.txt"
    readable.write_text("hello")
    broken = tmp_path / "broken.txt"
    broken.write_bytes(bytes([0xFF, 0xFE]))
    for argv in (
        (),
        ("--text", "x", "--text-file", str(readable)),
        ("--text-file", str(tmp_path / "missing.txt")),
        ("--text-file", str(tmp_path)),
        ("--text-file", str(broken)),
    ):
        result = add(capsys, server, *argv)
        assert (result.code, result.out) == (2, ""), argv
        assert result.err.startswith("kaban: "), argv
    monkeypatch.setattr("sys.stdin", io.TextIOWrapper(io.BytesIO(b"")))
    result = add(capsys, server, "--text-file", "-")
    assert result.code == 2 and result.err
    assert server.seen == []


def test_text_from_standard_input_is_sent_unchanged(
    capsys: pytest.CaptureFixture[str],
    stand_in: MakeStandIn,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    server = stand_in(Reply(201, comment()))
    text = "Line one\n" + TAB + "Line two"
    monkeypatch.setattr("sys.stdin", io.TextIOWrapper(io.BytesIO(text.encode())))
    assert add(capsys, server, "--text-file", "-").code == 0
    assert sent(server)[0][2] == {"actor": "agent:test", "text": text}


def test_text_from_a_file(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn, tmp_path: Path
) -> None:
    server = stand_in(Reply(201, comment()))
    path = tmp_path / "answer.md"
    path.write_text("Café\n")
    assert add(capsys, server, "--text-file", str(path)).code == 0
    assert sent(server)[0][2]["text"] == "Café\n"


def test_question_and_answer_are_sent_as_given(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(201, comment(kind="question")))
    assert add(capsys, server, "--question", "--text", "Why?").code == 0
    refusal = Reply(400, {"error": "answers: no such question"})
    other = stand_in(refusal)
    result = add(capsys, other, "--answers", "C01", "--text", "x")
    assert (result.code, result.out) == (1, "")
    assert sent(server)[0][2] == {
        "actor": "agent:test",
        "kind": "question",
        "text": "Why?",
    }
    assert sent(other) == [
        (
            "POST",
            PATH,
            {"actor": "agent:test", "kind": "answer", "answers": "C01", "text": "x"},
        )
    ]


@pytest.mark.parametrize(
    ("status", "message", "code"),
    [
        (404, "card not found", 4),
        (409, "question c1 already has an answer", 5),
        (409, "the card's comments are full", 5),
        (400, "answers: no such question", 1),
    ],
)
def test_refusals_and_their_exit_codes(
    capsys: pytest.CaptureFixture[str],
    stand_in: MakeStandIn,
    status: int,
    message: str,
    code: int,
) -> None:
    result = add(capsys, stand_in(Reply(status, {"error": message})), "--text", "x")
    assert (result.code, result.out) == (code, "")
    assert result.err.splitlines() == [f"kaban: {message}"]


def test_listing_an_unknown_card_is_exit_4(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    result = listing(capsys, stand_in(Reply(404, {"error": "card not found"})))
    assert (result.code, result.out) == (4, "")


# 4.3 Text output


def test_the_add_line(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(201, comment(2, "question")))
    result = add(capsys, server, "--question", "--text", "Why?")
    assert result.out == "task-0001\tc2\tquestion\n"


def test_json_is_the_comment_as_answered(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(201, comment()))
    result = add(capsys, server, "--text", "Hi", "--json")
    assert json.loads(result.out) == comment()
    listed = listing(capsys, stand_in(comments(comment(), comment(2))), "--json")
    assert json.loads(listed.out) == {"comments": [comment(), comment(2)]}


def test_only_the_comments_are_read(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(comments())
    result = listing(capsys, server)
    assert (result.code, result.out) == (0, "")
    assert sent(server) == [("GET", PATH, None)]


def test_question_answer_and_an_open_question(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(
        comments(
            comment(1, "question", author="agent:writer", text="Which store?"),
            comment(2, "answer", "c1", author="owner", text="Files."),
            comment(3, "question", author="agent:writer", text="And the format?"),
        )
    )
    lines = listing(capsys, server).out.splitlines()
    headers = [line for line in lines if line and not line.startswith("  ")]
    assert len(headers) == 3
    first, second, third = headers
    assert first.startswith("c1") and "2026-01-02T03:04:01Z" in first
    assert "agent:writer" in first and "question" in first and "open" not in first
    assert second.startswith("c2") and "owner" in second
    assert "answer" in second and "answers c1" in second
    assert third.startswith("c3") and "question" in third and "open" in third


def test_comments_apart(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(comments(comment(1, text="one"), comment(2, text="two")))
    lines = listing(capsys, server).out.split("\n")
    assert lines[-1] == ""
    lines = lines[:-1]
    assert len(lines) == 5
    assert lines[0].startswith("c1") and lines[1] == "  one" and lines[2] == ""
    assert lines[3].startswith("c2") and lines[4] == "  two"


def test_text_under_its_header_and_long_text_kept_whole(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(comments(comment(text="Steps:\n1. Look")))
    lines = listing(capsys, server).out.splitlines()
    assert len(lines) == 3 and "c1" in lines[0]
    assert lines[1:] == ["  Steps:", "  1. Look"]
    long = stand_in(comments(comment(text="a" * 5000)))
    lines = listing(capsys, long).out.splitlines()
    assert lines[1:] == ["  " + "a" * 5000]


def test_line_feeds_and_tabs_kept_everything_else_escaped(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    text = "one\n" + TAB + "two" + CR + "\nZ" + ESC + "[31m"
    server = stand_in(comments(comment(author="owner", text=text)))
    out = listing(capsys, server).out
    lines = out.split("\n")
    at = lines.index("  one")
    assert lines[at + 1] == "  " + TAB + "two\\u000d"
    assert CR not in out and ESC not in out and "Z\\u001b[31m" in out


def test_separators_and_direction_characters_escaped(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    item = comment(author="x" + RLO + "y", text="a" + LINE_SEPARATOR + "b")
    out = listing(capsys, stand_in(comments(item))).out
    assert RLO not in out and LINE_SEPARATOR not in out
    assert "x\\u202ey" in out and "a\\u2028b" in out


# 4.4 `watch` and `card wait`


def message(kind: str, data: dict[str, Any]) -> bytes:
    return f"event: {kind}\ndata: {json.dumps(data)}\n\n".encode()


ANSWER_EVENT: dict[str, Any] = {
    "id": "e5", "at": "2026-01-02T03:04:05Z", "source": "board",
    "kind": "card.commented", "board": "alpha", "card": "task-0001",
    "lane": "needs-input", "comment": "c2", "comment_kind": "answer",
    "answers": "c1", "comment_count": 2, "open_questions": [],
    "key": "task-0001:comment:c2", "actor": "owner",
}  # fmt: skip
QUESTION_EVENT = ANSWER_EVENT | {
    "comment": "c1", "comment_kind": "question", "answers": None,
    "comment_count": 1, "open_questions": ["c1"], "key": "task-0001:comment:c1",
    "actor": "agent:writer",
}  # fmt: skip
MOVED_EVENT: dict[str, Any] = {
    "id": "e2", "at": "2026-01-02T03:04:05Z", "source": "board",
    "kind": "card.moved", "board": "alpha", "card": "task-0001", "lane": "propose",
    "from": "inbox", "revision": 2, "key": "task-0001:propose:2", "actor": "owner",
}  # fmt: skip


def stream_of(stand_in: MakeStandIn, *messages: bytes) -> StandIn:
    def script(write: Writer) -> None:
        write(b": open\n\n")
        for item in messages:
            write(item)

    return stand_in(Reply(200, content_type="text/event-stream", stream=script))


def test_a_comment_and_an_answer_as_lines(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stream_of(
        stand_in,
        message("card.commented", QUESTION_EVENT),
        message("card.commented", ANSWER_EVENT),
        message("card.archived", {"id": "e9", "kind": "card.archived"}),
    )
    result = run(capsys, "watch", "--all-boards", url=server.url)
    question, answer = (line.split("\t") for line in result.out.splitlines())
    assert question == [
        "2026-01-02T03:04:05Z", "alpha", "task-0001", "commented", "c1", "question",
        "-", "agent:writer",
    ]  # fmt: skip
    assert answer == [
        "2026-01-02T03:04:05Z", "alpha", "task-0001", "commented", "c2", "answer",
        "answers c1", "owner",
    ]  # fmt: skip


def test_json_lines_pass_the_events_through_in_order(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stream_of(
        stand_in,
        message("card.moved", MOVED_EVENT),
        message("card.commented", ANSWER_EVENT | {"note": "extra keys are fine"}),
        message("card.archived", {"id": "e9", "kind": "card.archived"}),
    )
    result = run(capsys, "watch", "--all-boards", "--json", url=server.url)
    assert [json.loads(line) for line in result.out.splitlines()] == [
        MOVED_EVENT,
        ANSWER_EVENT | {"note": "extra keys are fine"},
    ]


@pytest.mark.parametrize(
    "data",
    [
        {k: v for k, v in ANSWER_EVENT.items() if k != "comment"},
        ANSWER_EVENT | {"answers": None},
        ANSWER_EVENT | {"kind": "card.updated"},
    ],
)
def test_a_malformed_comment_event_is_exit_6(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn, data: dict[str, Any]
) -> None:
    server = stream_of(stand_in, message("card.commented", data))
    assert run(capsys, "watch", "--all-boards", url=server.url).code == 6


def test_a_comment_event_does_not_end_a_wait(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    state = {"lane": "inbox"}
    moved = MOVED_EVENT

    def handler(seen: Seen) -> Reply:
        if seen.target.startswith("/api/v1/events/stream"):

            def script(write: Writer) -> None:
                # A comment for another card, then for the awaited one (even a
                # malformed one), then the move.
                write(message("card.commented", QUESTION_EVENT | {"card": "x"}))
                write(message("card.commented", ANSWER_EVENT))
                write(message("card.commented", {"kind": "card.commented"}))
                time.sleep(0.5)
                state["lane"] = "propose"
                write(message("card.moved", moved))

            return Reply(200, content_type="text/event-stream", stream=script)
        card = {"id": "task-0001", "lane": state["lane"], "title": "A", "revision": 1}
        in_lane = "lane=propose" not in seen.target or state["lane"] == "propose"
        return Reply(200, {"cards": [card] if in_lane else []})

    server = stand_in(handler)
    started = time.monotonic()
    result = run(
        capsys, "card", "wait", "task-0001", "propose", url=server.url, env=ENV
    )
    assert (result.code, result.out) == (0, "task-0001\tpropose\n")
    assert time.monotonic() - started >= 0.5


# Review round 1, item 7: the header's fields are separated by tabs.


def test_header_fields_are_tab_separated(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(
        comments(
            comment(1, "question", author="agent:writer", text="Why?"),
            comment(2, "answer", "c1", author="owner", text="Because."),
            comment(3, "question", author="agent:writer", text="And?"),
        )
    )
    headers = [
        line.split("\t")
        for line in listing(capsys, server).out.splitlines()
        if line and not line.startswith("  ")
    ]
    assert headers == [
        ["c1", "2026-01-02T03:04:01Z", "agent:writer", "question"],
        ["c2", "2026-01-02T03:04:02Z", "owner", "answer", "answers c1"],
        ["c3", "2026-01-02T03:04:03Z", "agent:writer", "question", "open"],
    ]


# Merge of main (the stream ping): `watch` prints comment events and nothing for a ping.


def test_watch_prints_comments_and_no_ping(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    ping = message("stream.ping", {"kind": "stream.ping", "at": "2026-01-02T03:04:05Z"})
    server = stream_of(
        stand_in,
        ping,
        message("card.commented", QUESTION_EVENT),
        ping,
        message("card.commented", ANSWER_EVENT),
        ping,
    )
    text = run(capsys, "watch", "--all-boards", url=server.url).out.splitlines()
    assert [line.split("\t")[3:6] for line in text] == [
        ["commented", "c1", "question"],
        ["commented", "c2", "answer"],
    ]
    server = stream_of(stand_in, ping, message("card.commented", ANSWER_EVENT), ping)
    lines = run(
        capsys, "watch", "--all-boards", "--json", url=server.url
    ).out.splitlines()
    assert [json.loads(line) for line in lines] == [ANSWER_EVENT]
