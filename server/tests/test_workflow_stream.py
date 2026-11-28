"""`workflow.replaced` on the live stream, over a real socket."""

import time
from pathlib import Path

import httpx

from tests.test_stream import OWNER, read_message, running_server
from tests.workflow_helpers import document_review, factory


def replace(api: httpx.Client, board: str, actor: str = "owner") -> httpx.Response:
    return api.put(
        f"/api/v1/boards/{board}/workflow",
        json={"actor": actor, "workflow": factory()},
    )


def test_a_replacement_then_a_move_arrive_in_order(tmp_path: Path) -> None:
    with running_server(tmp_path) as server, httpx.Client(base_url=server.url) as api:
        api.post("/api/v1/boards", json={"key": "alpha", "name": "A", **OWNER})
        card = api.post(
            "/api/v1/boards/alpha/cards", json={"title": "T", **OWNER}
        ).json()
        with api.stream("GET", "/api/v1/events/stream", timeout=5) as stream:
            lines = stream.iter_lines()
            assert replace(api, "alpha").status_code == 200
            responded = time.monotonic()
            replaced = read_message(lines)
            assert time.monotonic() - responded < 1
            assert replaced.fields["event"] == "workflow.replaced"
            assert replaced.fields["id"] == replaced.data["id"]
            assert set(replaced.data) == {
                "id",
                "at",
                "source",
                "kind",
                "board",
                "actor",
            }
            assert (replaced.data["source"], replaced.data["kind"]) == (
                "board",
                "workflow.replaced",
            )
            assert (replaced.data["board"], replaced.data["actor"]) == (
                "alpha",
                "owner",
            )
            moved = api.post(
                f"/api/v1/boards/alpha/cards/{card['id']}/move",
                json={"lane": "backlog", **OWNER},
            )
            assert moved.status_code == 200
            move = read_message(lines)
            assert move.fields["event"] == "card.moved"
            assert move.data["lane"] == "backlog"
            assert move.fields["id"] > replaced.fields["id"]


def test_a_filtered_stream_gets_only_its_board_replacement(tmp_path: Path) -> None:
    with running_server(tmp_path) as server, httpx.Client(base_url=server.url) as api:
        for key in ("alpha", "beta"):
            api.post("/api/v1/boards", json={"key": key, "name": key, **OWNER})
        with api.stream(
            "GET", "/api/v1/events/stream?board=alpha", timeout=5
        ) as stream:
            lines = stream.iter_lines()
            assert replace(api, "beta").status_code == 200
            assert replace(api, "alpha").status_code == 200
            first = read_message(lines)
            assert first.fields["event"] == "workflow.replaced"
            assert first.data["board"] == "alpha"


def test_refused_and_unchanged_replacements_emit_nothing(tmp_path: Path) -> None:
    with (
        running_server(tmp_path, keepalive_seconds=0.2) as server,
        httpx.Client(base_url=server.url) as api,
    ):
        api.post(
            "/api/v1/boards",
            json={"key": "docs", "name": "D", **OWNER, "workflow": document_review()},
        )
        with api.stream("GET", "/api/v1/events/stream", timeout=5) as stream:
            lines = stream.iter_lines()
            assert replace(api, "docs", "agent:writer").status_code == 403
            same = api.put(
                "/api/v1/boards/docs/workflow",
                json={**OWNER, "workflow": document_review()},
            )
            assert same.status_code == 200
            # A board create, with a workflow, emits nothing either.
            api.post(
                "/api/v1/boards",
                json={"key": "more", "name": "M", **OWNER, "workflow": factory()},
            )
            # Then one card event, which must be the first thing to arrive.
            card = api.post(
                "/api/v1/boards/docs/cards", json={"title": "T", **OWNER}
            ).json()
            first = read_message(lines)
            assert first.fields["event"] == "card.moved"
            assert (first.data["card"], first.data["lane"]) == (card["id"], "drafted")
