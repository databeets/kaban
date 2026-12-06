"""`kaban mcp` against the real server, identity off and on (task 5.2 and the
scenarios of the `mcp-server` and `mcp-tools` specs that need a real server)."""

import json
import threading
import urllib.request
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

import pytest

from tests.mcpserver import Api, Mcp, add_token, kaban_server, needs_uv, protocol_only

pytestmark = needs_uv


@pytest.fixture(scope="module")
def off(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Api]:
    with kaban_server(tmp_path_factory.mktemp("mcp-off")) as url:
        api = Api(url)
        api.board("alpha", actor="owner")
        api.board("beta", actor="owner")
        api.board("docs", "document-review", actor="owner")
        yield api


@dataclass
class Identity:
    api: Api
    owner: str
    dispatcher: str
    writer: str


@pytest.fixture(scope="module")
def on(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Identity]:
    folder = tmp_path_factory.mktemp("mcp-on")
    keys = folder / "keys"
    keys.mkdir(mode=0o700)
    tokens = keys / "tokens.json"
    owner, dispatcher, writer = (
        add_token(tokens, name) for name in ("owner", "dispatcher", "agent:writer")
    )
    with kaban_server(folder / "data", tokens) as url:
        api = Api(url, owner)
        api.board("alpha")
        api.board("docs", "document-review")
        yield Identity(api, owner, dispatcher, writer)


def mcp(api: Api, *argv: str, **settings: str) -> Mcp:
    base = {"KABAN_ACTOR": "agent:test", "KABAN_BOARD": "alpha"}
    return Mcp(api.url, *argv, **{**base, **settings})


def in_propose(api: Api, title: str, board: str = "alpha", **actor: str) -> str:
    card = api.card(board, title, **actor)
    api.move(board, card["id"], "propose", **actor)
    return str(card["id"])


def claim(
    api: Api, board: str, card: str, reporter: str | None, token: str | None = None
) -> None:
    now = api.get(f"/boards/{board}/cards/{card}")
    body: dict[str, Any] = {"lane_revision": now["lane_revision"]}
    if token is None:
        body["actor"] = "dispatcher"
    if reporter is not None:
        body["reporter"] = reporter
    api.ok("POST", f"/boards/{board}/cards/{card}/runs", body, token)


# Identity off


def test_an_agents_session(off: Api) -> None:
    with mcp(off, KABAN_BOARD="alpha") as session:
        who = session.ok("whoami")
        assert who == {
            "identity": False,
            "actor": "agent:test",
            "board": "alpha",
            "all_boards": False,
            "card": None,
            "run": None,
        }
        made = session.ok(
            "create_card", title="Fix the login page", body="The button does nothing."
        )
        assert (made["title"], made["lane"], made["revision"]) == (
            "Fix the login page",
            "inbox",
            1,
        )
        card = made["id"]
        shown = session.ok("show_card", card=card)
        assert shown == off.get(f"/boards/alpha/cards/{card}")
        edited = session.ok("edit_card", card=card, revision=1, body="Result: done.")
        assert (edited["revision"], edited["body"]) == (2, "Result: done.")
        stale = session.refused("edit_card", card=card, revision=1, title="Late")
        assert stale["status"] == 409 and stale["card"]["revision"] == 2
        assert "show_card" in stale["hint"]
        moved = session.ok("move_card", card=card, lane="Propose")
        assert (moved["lane"], moved["revision"]) == ("propose", 3)
        lane_stale = session.refused(
            "move_card", card=card, lane="approve", lane_revision=1
        )
        assert lane_stale["status"] == 409 and "allowed_moves" in lane_stale["hint"]
        assert lane_stale["card"]["lane_revision"] == 3
        claim(off, "alpha", card, "agent:test")
        assert session.ok("start_run", card=card, run="r1")["state"] == "running"
        question = session.ok("ask_question", card=card, text="Which store?")
        assert (question["kind"], question["author"]) == ("question", "agent:test")
        reported = session.ok(
            "report_run",
            card=card,
            run="r1",
            outcome="needs-input",
            question=question["id"],
            note="Waiting.",
            cost_usd=1.5,
        )
        assert reported["state"] == "needs-input"
        runs = session.ok("list_runs", card=card)
        assert runs == off.get(f"/boards/alpha/cards/{card}/runs")
        run = off.get(f"/boards/alpha/cards/{card}/runs/r1")
        assert (run["ended_by"], run["cost_usd"], run["question"]) == (
            "agent:test",
            1.5,
            question["id"],
        )
        assert off.get(f"/boards/alpha/cards/{card}")["lane"] == "propose"
        moves = session.ok("allowed_moves", card=card)
        assert [m["lane"] for m in moves["moves"]] == [
            "backlog",
            "inbox",
            "approve",
            "implement",
            "verify",
            "needs-input",
            "archive",
        ]
        code, out, err = session.close()
    assert code == 0
    protocol_only(out)
    assert err == b"kaban mcp: serving board alpha as agent:test\n"


def test_allowed_moves_and_refused_moves_on_a_review_board(off: Api) -> None:
    drafted = off.card("docs", "Draft", actor="owner")["id"]
    gate = off.card("docs", "Gate", actor="owner")["id"]
    off.move("docs", gate, "open-for-comment", actor="owner")
    off.move("docs", gate, "revising", actor="dispatcher")
    off.move("docs", gate, "awaiting-decision", actor="dispatcher")
    with mcp(off, KABAN_BOARD="docs") as agent:
        found = agent.ok("allowed_moves", card=drafted)
        assert (found["kind"], found["moves"]) == ("agent", [])
        assert agent.refused("move_card", card=drafted, lane="decided")["status"] == 409
        forbidden = agent.refused("move_card", card=drafted, lane="open-for-comment")
        assert forbidden["status"] == 403 and "allowed_moves" in forbidden["hint"]
    with mcp(off, KABAN_BOARD="docs", KABAN_ACTOR="owner") as owner:
        found = owner.ok("allowed_moves", card=gate)
        assert found["kind"] == "owner"
        assert found["moves"] == [
            {"lane": "drafted", "name": "Drafted", "kind": "queue"},
            {"lane": "open-for-comment", "name": "Open for comment", "kind": "waiting"},
            {"lane": "revising", "name": "Revising", "kind": "agent"},
            {"lane": "decided", "name": "Decided", "kind": "done"},
        ]
        # Owner can move straight across any two distinct lanes on document-review.
        owner.ok("move_card", card=drafted, lane="decided")
    assert off.get(f"/boards/docs/cards/{drafted}")["lane"] == "decided"

    # Without KABAN_ACTOR or token, MCP defaults to owner and edits without revision.
    card_id = off.card("alpha", "No actor or revision", actor="owner")["id"]
    with Mcp(off.url, KABAN_BOARD="alpha") as default_owner:
        assert default_owner.ok("whoami")["actor"] == "owner"
        edited = default_owner.ok("edit_card", card=card_id, title="Updated by default")
        assert (edited["title"], edited["revision"]) == ("Updated by default", 2)


def test_options_win_over_the_environment(off: Api, closed_port: int) -> None:
    events: list[dict[str, Any]] = []
    ready = threading.Event()

    def listen() -> None:
        with urllib.request.urlopen(f"{off.url}/api/v1/events/stream", timeout=20) as s:
            ready.set()
            for raw in s:
                if raw.startswith(b"data: "):
                    events.append(json.loads(raw[6:]))
                    return

    listener = threading.Thread(target=listen, daemon=True)
    listener.start()
    assert ready.wait(10)
    with Mcp(
        f"http://127.0.0.1:{closed_port}",
        "--url",
        off.url,
        "--board",
        "beta",
        "--actor",
        "agent:other",
        KABAN_BOARD="alpha",
        KABAN_ACTOR="agent:test",
    ) as session:
        made = session.ok("create_card", title="B")
    listener.join(10)
    beta = [c["title"] for c in off.get("/boards/beta/cards")["cards"]]
    assert "B" in beta and made["board"] == "beta"
    assert events and events[0]["actor"] == "agent:other"


def test_the_handshake_and_the_lane_filter(off: Api) -> None:
    card = in_propose(off, "Handshake", actor="owner")
    with mcp(off) as session:
        opened = session.send(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2025-11-25",
                    "capabilities": {},
                    "clientInfo": {"name": "check", "version": "1"},
                },
            }
        )
        assert opened["result"]["protocolVersion"] == "2025-11-25"
        listed = session.send({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        assert len(listed["result"]["tools"]) == 15
        shown = session.send(
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {"name": "show_card", "arguments": {"card": card}},
            }
        )["result"]
        assert shown["structuredContent"] == off.get(f"/boards/alpha/cards/{card}")
        filtered = session.ok("list_cards", lane="PROPOSE")
        assert filtered == off.get("/boards/alpha/cards?lane=propose")
        assert session.refused("list_cards", lane="done")["status"] == 400
        missing = session.refused("show_card", card="task-999999")
        status, body = off.send("GET", "/boards/alpha/cards/task-999999")
        assert (missing["status"], missing["error"]) == (404, body["error"])
        assert set(missing) == {"error", "status", "hint"}


def test_scope_and_defaults(off: Api) -> None:
    other = off.card("beta", "Other", actor="owner")["id"]
    mine = off.card("alpha", "Mine", actor="owner")["id"]
    with mcp(off, KABAN_CARD=mine) as session:
        assert session.ok("show_card")["id"] == mine
        assert session.refused("show_card", card=other)["status"] == 404
        assert session.refused("show_card", card=other, board="beta")["status"] is None
    with mcp(off, "--all-boards", KABAN_BOARD="alpha") as every:
        assert every.refused("show_card", card=other)["status"] is None
        shown = every.ok("show_card", board="beta", card=other)
        assert shown == off.get(f"/boards/beta/cards/{other}")
        assert every.ok("list_boards") == off.get("/boards")
        approve = off.card("alpha", "Gate", actor="owner")["id"]
        off.move("alpha", approve, "approve", actor="owner")
        over = every.ok("overview", group="waiting-on-me")
        api_over = off.get("/overview?group=waiting-on-me")
        assert over["groups"] == api_over["groups"]


def test_comments_and_answers(off: Api) -> None:
    card = off.card("alpha", "Questions", actor="owner")["id"]
    with mcp(off) as agent:
        refused = agent.refused("add_comment", card=card, text="x", actor="owner")
        assert refused["status"] is None
        comment = agent.ok("add_comment", card=card, text="Started.")
        assert (comment["id"], comment["author"]) == ("c1", "agent:test")
        asked = agent.ok("ask_question", card=card, text="Which store?")
        assert off.get(f"/boards/alpha/cards/{card}")["open_questions"] == [asked["id"]]
    with mcp(off, KABAN_ACTOR="owner") as owner:
        answer = owner.ok("answer_question", card=card, question=asked["id"], text="F")
        assert (answer["kind"], answer["answers"], answer["author"]) == (
            "answer",
            asked["id"],
            "owner",
        )
        again = owner.refused(
            "answer_question", card=card, question=asked["id"], text="F"
        )
        assert again["status"] == 409
        wrong = owner.refused("answer_question", card=card, question="c9", text="F")
        assert wrong["status"] == 400
        assert owner.ok("list_comments", card=card) == off.get(
            f"/boards/alpha/cards/{card}/comments"
        )
        assert owner.refused("list_comments", card="task-999999")["status"] == 404


def test_refused_reports(off: Api) -> None:
    ended = in_propose(off, "Ended", actor="owner")
    claim(off, "alpha", ended, None)
    off.ok(
        "POST",
        f"/boards/alpha/cards/{ended}/runs/r1/report",
        {"actor": "dispatcher", "state": "failed"},
    )
    nobody = in_propose(off, "No reporter", actor="owner")
    claim(off, "alpha", nobody, None)
    with mcp(off, KABAN_ACTOR="dispatcher") as dispatcher:
        assert (
            dispatcher.refused("report_run", card=ended, run="r1", outcome="done")[
                "status"
            ]
            == 409
        )
        assert (
            dispatcher.refused("report_run", card=ended, run="r9", outcome="done")[
                "status"
            ]
            == 404
        )
    with mcp(off, KABAN_ACTOR="agent:other") as other:
        forbidden = other.refused("start_run", card=nobody, run="r1")
        assert forbidden["status"] == 403 and "show_run" in forbidden["hint"]
    assert off.get(f"/boards/alpha/cards/{nobody}/runs/r1")["state"] == "claimed"


# Identity on


def test_an_agents_run_from_start_to_end(on: Identity) -> None:
    api = on.api
    card = in_propose(api, "Run")
    claim(api, "alpha", card, "agent:writer", token=on.dispatcher)
    with mcp(
        api,
        KABAN_TOKEN=on.writer,
        KABAN_ACTOR="<unset>",
        KABAN_CARD=card,
        KABAN_RUN="r1",
    ) as session:
        who = session.ok("whoami")
        assert (who["identity"], who["actor"], who["card"]) == (
            True,
            "agent:writer",
            card,
        )
        assert session.ok("start_run")["state"] == "running"
        assert session.ok("show_card")["revision"] == 2
        session.ok("edit_card", revision=2, body="Plan: use files.")
        asked = session.ok("ask_question", text="Which store?")
        session.ok(
            "report_run",
            outcome="needs-input",
            question=asked["id"],
            note="Waiting on the store.",
            cost_usd=0.5,
        )
        code, out, err = session.close()
    assert code == 0
    protocol_only(out)
    for stream in (out, err):
        assert on.writer.encode() not in stream and on.writer[6:].encode() not in stream
    assert api.get(f"/boards/alpha/cards/{card}")["body"] == "Plan: use files."
    comment = api.get(f"/boards/alpha/cards/{card}/comments")["comments"][0]
    assert (comment["id"], comment["kind"], comment["author"]) == (
        asked["id"],
        "question",
        "agent:writer",
    )
    run = api.get(f"/boards/alpha/cards/{card}/runs/r1")
    assert (run["state"], run["question"], run["ended_by"], run["cost_usd"]) == (
        "needs-input",
        asked["id"],
        "agent:writer",
        0.5,
    )


def test_the_dispatchers_token_on_a_review_board(on: Identity) -> None:
    api = on.api
    card = api.card("docs", "Review")["id"]
    api.move("docs", card, "open-for-comment")
    api.move("docs", card, "revising")
    with mcp(
        api, KABAN_BOARD="docs", KABAN_TOKEN=on.dispatcher, KABAN_ACTOR="<unset>"
    ) as s:
        found = s.ok("allowed_moves", card=card)
    assert (found["actor"], found["kind"]) == ("dispatcher", "dispatcher")
    assert found["moves"] == [
        {"lane": "awaiting-decision", "name": "Awaiting decision", "kind": "gate"}
    ]
    with mcp(
        api, "--all-boards", KABAN_TOKEN=on.dispatcher, KABAN_ACTOR="<unset>"
    ) as s:
        who = s.ok("whoami")
    assert (who["actor"], who["board"], who["all_boards"]) == ("dispatcher", None, True)


def test_refused_and_missing_tokens(on: Identity) -> None:
    unknown = "kaban_" + "0f" * 32
    with mcp(on.api, KABAN_TOKEN=unknown, KABAN_ACTOR="<unset>") as session:
        assert session.refused("whoami")["status"] == 401
        refused = session.refused("create_card", title="A")
        assert refused["status"] == 401
        code, out, err = session.close()
    for stream in (out, err):
        assert unknown.encode() not in stream and unknown[6:].encode() not in stream
    with mcp(on.api) as session:
        missing = session.refused("show_card", card="task-999999")
        assert missing["status"] == 404 and "list_cards" in missing["hint"]
        no_token = session.refused("create_card", title="A")
        assert no_token["status"] == 401
        assert (
            "KABAN_TOKEN" in no_token["hint"] and "KABAN_TOKEN_FILE" in no_token["hint"]
        )
