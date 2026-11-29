"""Board deletion: events, hub, SSE stream, service, API, identity, overview."""

from __future__ import annotations

import asyncio
import json
import sqlite3
import threading
import time
from collections.abc import Coroutine
from http.client import HTTPConnection
from pathlib import Path
from typing import Any

import pytest
import uvicorn
from fastapi.testclient import TestClient

from kaban.api import create_app
from kaban.board_service import (
    BoardBusyError,
    BoardService,
    DeleteFailedError,
    ForbiddenError,
)
from kaban.events import (
    AnyEvent,
    BoardDeleted,
    EventHub,
    EventIdGenerator,
    Subscription,
)
from kaban.identity import ActorClaim
from kaban.models import NewCard, StoreError
from kaban.sqlite_store import DB_FILE, SqliteStore
from tests.helpers import OWNER, assert_error, build_app, make_board, make_card, move
from tests.identity_helpers import add_token, bearer
from tests.test_board_service import FakeClock, MemoryStore
from tests.workflow_helpers import document_review

OWNER_CLAIM = ActorClaim.unproven("owner")
AGENT_CLAIM = ActorClaim.unproven("agent:writer")
DISPATCHER_CLAIM = ActorClaim.unproven("dispatcher")


def run[T](coro: Coroutine[Any, Any, T]) -> T:
    return asyncio.run(coro)


def drain(subscription: Subscription) -> list[AnyEvent]:
    items: list[AnyEvent] = []
    while not subscription.queue.empty():
        items.append(subscription.queue.get_nowait())
    return items


def claim(client: TestClient, board: str, card_id: str, lane_revision: int) -> Any:
    return client.post(
        f"/api/v1/boards/{board}/cards/{card_id}/runs",
        json={"actor": "dispatcher", "lane_revision": lane_revision},
    )


def report(
    client: TestClient, board: str, card_id: str, run_id: str, state: str
) -> Any:
    return client.post(
        f"/api/v1/boards/{board}/cards/{card_id}/runs/{run_id}/report",
        json={"actor": "dispatcher", "state": state},
    )


def _delete(
    client: TestClient,
    board: str = "alpha",
    body: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
) -> Any:
    payload = {"actor": "owner", "confirm": board} if body is None else body
    return client.post(
        f"/api/v1/boards/{board}/delete", json=payload, headers=headers or {}
    )


# --- Events & EventHub --------------------------------------------------------


def test_board_deleted_event_shape_and_id_order() -> None:
    ids = EventIdGenerator(clock_ms=lambda: 1_700_000_000_000)
    first_id = ids.next_id()
    second_id = ids.next_id()
    event = BoardDeleted(
        id=second_id,
        at="2026-11-29T14:00:00Z",
        board="alpha",
        actor="owner",
    )
    data = event.to_json()
    assert data == {
        "id": second_id,
        "at": "2026-11-29T14:00:00Z",
        "source": "board",
        "kind": "board.deleted",
        "board": "alpha",
        "actor": "owner",
    }
    assert set(data) == {"id", "at", "source", "kind", "board", "actor"}
    assert second_id > first_id


def test_hub_marks_filtered_subscription_ending_and_unsubscribes() -> None:
    hub = EventHub()
    unfiltered = hub.subscribe()
    alpha_sub = hub.subscribe("alpha")
    beta_sub = hub.subscribe("beta")
    assert hub.subscriber_count == 3

    deleted = BoardDeleted(
        id="0000000000001-000000",
        at="2026-11-29T14:00:00Z",
        board="alpha",
        actor="owner",
    )
    hub.publish(deleted)

    assert hub.subscriber_count == 2
    assert alpha_sub.ending is True
    assert not unfiltered.ending
    assert not beta_sub.ending
    assert drain(alpha_sub) == [deleted]
    assert drain(unfiltered) == [deleted]
    assert drain(beta_sub) == []

    # A later event for a recreated board with the same key never reaches alpha_sub.
    later = BoardDeleted(
        id="0000000000002-000000",
        at="2026-11-29T14:00:05Z",
        board="alpha",
        actor="owner",
    )
    hub.publish(later)
    assert drain(alpha_sub) == []
    assert drain(unfiltered) == [later]


# --- BoardService unit tests --------------------------------------------------


def test_service_delete_board_rules_and_errors(tmp_path: Path) -> None:
    class FailingDeleteStore(MemoryStore):
        fail_delete = False

        def delete_board(self, key: str, deleted_at: str) -> None:
            if self.fail_delete:
                self.fail_delete = False
                raise StoreError("disk full")
            super().delete_board(key, deleted_at)

    store = FailingDeleteStore()
    hub = EventHub()
    clock = FakeClock()
    service = BoardService(store, hub, EventIdGenerator(), clock)
    listener = hub.subscribe()

    run(service.create_board("alpha", "Alpha", actor=OWNER_CLAIM))
    c1 = run(service.create_card("alpha", NewCard(title="One"), OWNER_CLAIM))
    c2 = run(service.create_card("alpha", NewCard(title="Two"), OWNER_CLAIM))
    run(service.move_card("alpha", c1.id, "propose", OWNER_CLAIM))
    run(service.move_card("alpha", c2.id, "propose", OWNER_CLAIM))
    r1 = run(service.claim_run("alpha", c1.id, 2, DISPATCHER_CLAIM))
    r2 = run(service.claim_run("alpha", c2.id, 2, DISPATCHER_CLAIM))
    run(service.report_run("alpha", c2.id, r2.id, "running", DISPATCHER_CLAIM))
    drain(listener)

    # Non-owners refused before busy check.
    with pytest.raises(ForbiddenError):
        run(service.delete_board("alpha", AGENT_CLAIM))
    with pytest.raises(ForbiddenError):
        run(service.delete_board("alpha", DISPATCHER_CLAIM))
    with pytest.raises(ForbiddenError):
        run(service.delete_board("alpha", ActorClaim.unproven("Owner")))
    assert drain(listener) == []

    # Open runs block with ascending card ids.
    with pytest.raises(BoardBusyError) as busy:
        run(service.delete_board("alpha", OWNER_CLAIM))
    assert busy.value.cards == [c1.id, c2.id]
    assert c1.id in str(busy.value) and c2.id in str(busy.value)
    assert drain(listener) == []

    # Ending both runs unblocks delete.
    run(service.report_run("alpha", c1.id, r1.id, "failed", OWNER_CLAIM))
    run(service.report_run("alpha", c2.id, r2.id, "done", DISPATCHER_CLAIM))
    drain(listener)

    # Storage error becomes DeleteFailedError and emits nothing.
    store.fail_delete = True
    with pytest.raises(DeleteFailedError):
        run(service.delete_board("alpha", OWNER_CLAIM))
    assert store.get_board("alpha") is not None
    assert drain(listener) == []

    # Successful delete emits exactly one board.deleted event with matching at.
    deleted_board, card_count, deleted_at = run(
        service.delete_board("alpha", OWNER_CLAIM)
    )
    assert deleted_board.key == "alpha"
    assert card_count == 2
    events = drain(listener)
    assert len(events) == 1
    assert isinstance(events[0], BoardDeleted)
    assert events[0].board == "alpha"
    assert events[0].actor == "owner"
    assert events[0].at == deleted_at


# --- HTTP API tests -----------------------------------------------------------


def test_api_delete_board_happy_path_and_cleanup(tmp_path: Path) -> None:
    app = build_app(tmp_path)
    with TestClient(app, base_url="http://localhost") as client:
        alpha = make_board(client, "alpha")
        make_board(client, "beta")
        c1 = make_card(client, "alpha", title="First")
        c2 = make_card(client, "alpha", title="Second")
        move(client, c1, "approve")
        b1 = make_card(client, "beta", title="Beta card")
        move(client, b1, "approve")

        # Add a comment and an ended run on alpha before deleting.
        assert (
            client.post(
                f"/api/v1/boards/alpha/cards/{c1['id']}/comments",
                json={"text": "note", **OWNER},
            ).status_code
            == 201
        )
        assert move(client, c2, "propose").status_code == 200
        claimed = claim(client, "alpha", c2["id"], 2)
        assert claimed.status_code == 201
        assert (
            report(client, "alpha", c2["id"], claimed.json()["id"], "done").status_code
            == 200
        )

        # Overview sees both boards before delete.
        before_ov = client.get("/api/v1/overview?group=waiting-on-me").json()
        assert before_ov["groups"][0]["count"] == 2

        response = _delete(client, "alpha")
        assert response.status_code == 200
        body = response.json()
        assert set(body) == {"board", "cards", "deleted_at"}
        assert body["board"] == alpha
        assert body["cards"] == 2
        assert isinstance(body["deleted_at"], str) and body["deleted_at"].endswith("Z")

        # Board and all its resources are 404.
        assert [b["key"] for b in client.get("/api/v1/boards").json()["boards"]] == [
            "beta"
        ]
        for path in (
            "/api/v1/boards/alpha/cards",
            f"/api/v1/boards/alpha/cards/{c1['id']}",
            "/api/v1/boards/alpha/workflow",
            f"/api/v1/boards/alpha/cards/{c1['id']}/comments",
            f"/api/v1/boards/alpha/cards/{c2['id']}/runs",
            "/api/v1/boards/alpha/open-runs",
            "/api/v1/events/stream?board=alpha",
        ):
            assert client.get(path).status_code == 404, path
        assert (
            client.post(
                f"/api/v1/boards/alpha/cards/{c1['id']}/move",
                json={"lane": "propose", **OWNER},
            ).status_code
            == 404
        )

        # Gone from overview; beta untouched.
        after_ov = client.get("/api/v1/overview?group=waiting-on-me").json()
        assert after_ov["groups"][0]["count"] == 1
        assert after_ov["groups"][0]["entries"][0]["card"]["id"] == b1["id"]

        # Card numbers continue without reuse.
        b2 = make_card(client, "beta", title="Next")
        assert b2["id"] == "task-0004"

        # Recreating alpha gives an empty board; old cards cannot be dependencies.
        recreated = make_board(client, "alpha")
        assert recreated["key"] == "alpha"
        assert client.get("/api/v1/boards/alpha/cards").json() == {"cards": []}
        bad_dep = client.post(
            "/api/v1/boards/alpha/cards",
            json={"title": "Dep", "depends_on": [c1["id"]], **OWNER},
        )
        assert bad_dep.status_code == 400

        # Deleting the last boards leaves {"boards": []}.
        assert _delete(client, "alpha").json()["cards"] == 0
        assert _delete(client, "beta").status_code == 200
        assert client.get("/api/v1/boards").json() == {"boards": []}

    # Verify rows remain in SQLite (nothing erased).
    with sqlite3.connect(tmp_path / DB_FILE) as conn:
        deleted_boards = conn.execute(
            "SELECT COUNT(*) FROM boards WHERE deleted_at IS NOT NULL"
        ).fetchone()[0]
        total_cards = conn.execute("SELECT COUNT(*) FROM cards").fetchone()[0]
        total_comments = conn.execute("SELECT COUNT(*) FROM comments").fetchone()[0]
        total_runs = conn.execute("SELECT COUNT(*) FROM runs").fetchone()[0]
        assert deleted_boards == 3
        assert total_cards == 4
        assert total_comments == 1
        assert total_runs == 1


def test_api_delete_confirmation_owner_busy_and_order_of_checks(tmp_path: Path) -> None:
    app = build_app(tmp_path)
    with TestClient(app, base_url="http://localhost") as client:
        make_board(client, "alpha")
        make_board(client, "beta")
        c1 = make_card(client, "alpha", title="Busy")
        move(client, c1, "propose")
        claimed = claim(client, "alpha", c1["id"], 2)
        assert claimed.status_code == 201

        # 404 before body validation.
        assert_error(_delete(client, "nosuch", {"confirm": 7}), 404)

        # Confirmation checks -> 400 (including before owner check).
        for bad_body in (
            {"actor": "owner", "confirm": "beta"},
            {"actor": "owner"},
            {"actor": "owner", "confirm": "Alpha"},
            {"actor": "owner", "confirm": " alpha"},
            {"actor": "owner", "confirm": True},
            {"actor": "owner", "confirm": "alpha", "force": True},
            {"confirm": "alpha"},
            {"actor": "agent:writer", "confirm": "beta"},
        ):
            assert_error(_delete(client, "alpha", bad_body), 400)

        # Owner check (403) before busy check (409).
        assert_error(
            _delete(client, "alpha", {"actor": "agent:writer", "confirm": "alpha"}), 403
        )
        assert_error(
            _delete(client, "alpha", {"actor": "dispatcher", "confirm": "alpha"}), 403
        )
        assert_error(
            _delete(client, "alpha", {"actor": "Owner", "confirm": "alpha"}), 403
        )

        # Busy check -> 409 with exact keys {"error", "cards"}.
        busy = _delete(client, "alpha")
        assert busy.status_code == 409
        busy_body = busy.json()
        assert set(busy_body) == {"error", "cards"}
        assert busy_body["cards"] == [c1["id"]]
        assert c1["id"] in busy_body["error"]

        # Request safety checks: 415 plain text, 403 foreign origin, 405 wrong methods.
        plain = client.post(
            "/api/v1/boards/beta/delete",
            content='{"actor": "owner", "confirm": "beta"}',
            headers={"Content-Type": "text/plain"},
        )
        assert plain.status_code == 415
        foreign = _delete(client, "beta", headers={"Origin": "https://evil.example"})
        assert foreign.status_code == 403
        assert client.get("/api/v1/boards/beta/delete").status_code == 405
        assert client.delete("/api/v1/boards/beta").status_code in (404, 405)
        assert client.delete("/api/v1/boards/beta/delete").status_code in (404, 405)

        # Dev origin allowed.
        dev_ok = _delete(
            client,
            "beta",
            headers={
                "Content-Type": "application/json; charset=utf-8",
                "Origin": "http://localhost:5173",
            },
        )
        assert dev_ok.status_code == 200

        # Custom workflow owner.
        wf = document_review()
        wf["actors"] = {"owner": ["desk"], "dispatcher": ["dispatcher"]}
        assert (
            client.post(
                "/api/v1/boards",
                json={"key": "docs", "name": "Docs", "workflow": wf, **OWNER},
            ).status_code
            == 201
        )
        assert_error(
            _delete(client, "docs", {"actor": "owner", "confirm": "docs"}), 403
        )
        assert (
            _delete(client, "docs", {"actor": "desk", "confirm": "docs"}).status_code
            == 200
        )


def test_api_delete_with_identity_on(tmp_path: Path) -> None:
    tokens_file = tmp_path / "tokens.json"
    owner_token, _ = add_token(tokens_file, "owner")
    disp_token, _ = add_token(tokens_file, "dispatcher")
    hub = EventHub()
    service = BoardService(SqliteStore(tmp_path), hub, EventIdGenerator())
    app = create_app(service, hub, tokens_file=tokens_file)

    with TestClient(app, base_url="http://localhost") as client:
        assert (
            client.post(
                "/api/v1/boards",
                json={"key": "alpha", "name": "Alpha"},
                headers=bearer(owner_token),
            ).status_code
            == 201
        )
        # Missing token -> 401.
        assert _delete(client, "alpha").status_code == 401
        # Dispatcher token -> 403.
        assert (
            _delete(
                client, "alpha", {"confirm": "alpha"}, headers=bearer(disp_token)
            ).status_code
            == 403
        )
        # Owner token with mismatched body actor -> 403.
        assert (
            _delete(
                client,
                "alpha",
                {"actor": "dispatcher", "confirm": "alpha"},
                headers=bearer(owner_token),
            ).status_code
            == 403
        )
        # Owner token without actor -> 200.
        ok = _delete(client, "alpha", {"confirm": "alpha"}, headers=bearer(owner_token))
        assert ok.status_code == 200
        assert ok.json()["board"]["key"] == "alpha"


def test_openapi_describes_board_delete(tmp_path: Path) -> None:
    app = build_app(tmp_path)
    with TestClient(app, base_url="http://localhost") as client:
        spec = client.get("/api/openapi.json").json()
    op = spec["paths"]["/api/v1/boards/{board}/delete"]["post"]
    req_schema = op["requestBody"]["content"]["application/json"]["schema"]
    assert set(req_schema["properties"]) == {"actor", "confirm"}
    assert set(req_schema["required"]) == {"actor", "confirm"}

    schemas = spec["components"]["schemas"]
    deleted_ref = op["responses"]["200"]["content"]["application/json"]["schema"][
        "$ref"
    ]
    deleted_schema = schemas[deleted_ref.rsplit("/", 1)[-1]]
    assert set(deleted_schema["properties"]) == {"board", "cards", "deleted_at"}
    assert set(deleted_schema["required"]) == {"board", "cards", "deleted_at"}

    busy_ref = op["responses"]["409"]["content"]["application/json"]["schema"]["$ref"]
    busy_schema = schemas[busy_ref.rsplit("/", 1)[-1]]
    assert set(busy_schema["properties"]) == {"error", "cards"}
    assert set(busy_schema["required"]) == {"error", "cards"}


# --- Real-socket SSE stream ending test ---------------------------------------


class _RunningServer:
    def __init__(self, data_dir: Path) -> None:
        self._app = build_app(data_dir, ping_seconds=60.0)
        self._config = uvicorn.Config(
            self._app, host="127.0.0.1", port=0, log_level="warning"
        )
        self._server = uvicorn.Server(self._config)
        self._thread: threading.Thread | None = None
        self.port = 0

    def __enter__(self) -> _RunningServer:
        self._thread = threading.Thread(target=self._server.run, daemon=True)
        self._thread.start()
        deadline = time.monotonic() + 5.0
        while not self._server.started:
            assert time.monotonic() < deadline, "uvicorn failed to start"
            time.sleep(0.02)
        sockets = self._server.servers[0].sockets
        self.port = int(sockets[0].getsockname()[1])
        return self

    def __exit__(self, *args: object) -> None:
        self._server.should_exit = True
        if self._thread is not None:
            self._thread.join(timeout=5.0)


def _http_json(
    port: int, method: str, path: str, body: dict[str, Any] | None = None
) -> tuple[int, dict[str, Any]]:
    conn = HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        headers = {"Content-Type": "application/json"} if body is not None else {}
        raw = json.dumps(body).encode() if body is not None else None
        conn.request(method, path, body=raw, headers=headers)
        resp = conn.getresponse()
        data = json.loads(resp.read().decode())
        return resp.status, data
    finally:
        conn.close()


def _read_sse_event(resp: Any) -> dict[str, str] | None:
    event_type = ""
    event_id = ""
    data_lines: list[str] = []
    while True:
        raw = resp.readline()
        if not raw:
            return None
        line = raw.decode().rstrip("\r\n")
        if line == "":
            if data_lines:
                return {
                    "event": event_type,
                    "id": event_id,
                    "data": "\n".join(data_lines),
                }
            event_type = ""
            event_id = ""
            data_lines = []
            continue
        if line.startswith(":"):
            continue
        field, _, value = line.partition(":")
        value = value.removeprefix(" ")
        if field == "event":
            event_type = value
        elif field == "id":
            event_id = value
        elif field == "data":
            data_lines.append(value)


def test_real_socket_filtered_stream_ends_after_board_deleted(tmp_path: Path) -> None:
    with _RunningServer(tmp_path) as server:
        status, _ = _http_json(
            server.port,
            "POST",
            "/api/v1/boards",
            {"key": "alpha", "name": "Alpha", **OWNER},
        )
        assert status == 201
        status, _ = _http_json(
            server.port,
            "POST",
            "/api/v1/boards",
            {"key": "beta", "name": "Beta", **OWNER},
        )
        assert status == 201

        filtered_conn = HTTPConnection("127.0.0.1", server.port, timeout=3)
        unfiltered_conn = HTTPConnection("127.0.0.1", server.port, timeout=3)
        try:
            filtered_conn.request("GET", "/api/v1/events/stream?board=alpha")
            filtered_resp = filtered_conn.getresponse()
            assert filtered_resp.status == 200
            assert filtered_resp.readline() == b": connected\n"
            assert filtered_resp.readline() == b"\n"

            unfiltered_conn.request("GET", "/api/v1/events/stream")
            unfiltered_resp = unfiltered_conn.getresponse()
            assert unfiltered_resp.status == 200
            assert unfiltered_resp.readline() == b": connected\n"
            assert unfiltered_resp.readline() == b"\n"

            status, deleted_body = _http_json(
                server.port,
                "POST",
                "/api/v1/boards/alpha/delete",
                {"actor": "owner", "confirm": "alpha"},
            )
            assert status == 200

            # Filtered stream gets board.deleted then cleanly ends (EOF).
            msg = _read_sse_event(filtered_resp)
            assert msg is not None
            assert msg["event"] == "board.deleted"
            payload = json.loads(msg["data"])
            assert payload["kind"] == "board.deleted"
            assert payload["board"] == "alpha"
            assert payload["actor"] == "owner"
            assert payload["at"] == deleted_body["deleted_at"]
            assert msg["id"] == payload["id"]
            assert _read_sse_event(filtered_resp) is None

            # Unfiltered stream gets board.deleted and stays open for later beta events.
            unfiltered_msg = _read_sse_event(unfiltered_resp)
            assert unfiltered_msg is not None
            assert unfiltered_msg["event"] == "board.deleted"

            status, _ = _http_json(
                server.port,
                "POST",
                "/api/v1/boards/beta/cards",
                {"title": "Still live", **OWNER},
            )
            assert status == 201
            next_msg = _read_sse_event(unfiltered_resp)
            assert next_msg is not None
            assert next_msg["event"] == "card.moved"
            assert json.loads(next_msg["data"])["board"] == "beta"
        finally:
            filtered_conn.close()
            unfiltered_conn.close()
