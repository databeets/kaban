"""Tests for Model A file-backed workflow sync (`workflows_dir` + `WorkflowSync`)."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import subprocess
import sys
import threading
import time
from http.client import HTTPConnection
from pathlib import Path
from typing import Any

import httpx
import pytest
import uvicorn
import yaml
from fastapi.testclient import TestClient

from kaban.api import create_app
from kaban.board_service import BoardService
from kaban.config import ConfigError, load_settings
from kaban.events import (
    BoardRenamedEvent,
    EventHub,
    EventIdGenerator,
    WorkflowReplaced,
)
from kaban.identity import ActorClaim
from kaban.logs import KABAN_LOGGER
from kaban.models import Board, NewCard
from kaban.sqlite_store import SqliteStore
from kaban.workflow import DEFAULT_WORKFLOW, parse_workflow, workflow_json
from kaban.workflows_sync import (
    WorkflowSync,
    check_workflows_dir,
    dump_board_yaml,
)
from tests.helpers import OWNER
from tests.process_helpers import free_port, running_server, start_fails
from tests.workflow_helpers import amy, document_review, factory

OWNER_CLAIM = ActorClaim.unproven("owner")


def _read_sse_event(response: Any) -> tuple[str, str, dict[str, Any]]:
    event_type = ""
    event_id = ""
    data_lines: list[str] = []
    while True:
        raw = response.readline()
        if not raw:
            raise AssertionError("unexpected EOF on SSE stream")
        line = raw.decode("utf-8").rstrip("\r\n")
        if line == "":
            if event_type and data_lines:
                return event_type, event_id, json.loads("\n".join(data_lines))
            event_type, event_id, data_lines = "", "", []
            continue
        if line.startswith(":"):
            continue
        key, _, val = line.partition(":")
        val = val.removeprefix(" ")
        if key == "event":
            event_type = val
        elif key == "id":
            event_id = val
        elif key == "data":
            data_lines.append(val)


def _write_yaml(path: Path, doc: dict[str, Any]) -> None:
    path.write_text(
        yaml.safe_dump(doc, sort_keys=False, allow_unicode=True),
        encoding="utf-8",
    )


def _poll_until(
    predicate: Any,
    timeout: float = 3.0,
    interval: float = 0.02,
    message: str = "condition not met before timeout",
) -> None:
    deadline = time.monotonic() + timeout
    while not predicate():
        assert time.monotonic() < deadline, message
        time.sleep(interval)


# --- 1. Directory validation & startup checks ---------------------------------


def test_check_workflows_dir_creates_missing_and_rejects_file_or_overlap(
    tmp_path: Path,
) -> None:
    data = tmp_path / "data"
    web = tmp_path / "web"
    wf = tmp_path / "nested" / "workflows"

    check_workflows_dir(wf, data, web)
    assert wf.is_dir()

    regular = tmp_path / "not_a_dir"
    regular.write_text("x", encoding="utf-8")
    with pytest.raises(ConfigError, match="not a folder"):
        check_workflows_dir(regular, data, web)

    with pytest.raises(ConfigError, match="overlap"):
        check_workflows_dir(data / "workflows", data, web)
    with pytest.raises(ConfigError, match="overlap"):
        check_workflows_dir(web / "workflows", data, web)


def test_server_exits_2_when_workflows_dir_is_file_or_empty(tmp_path: Path) -> None:
    blocked = tmp_path / "blocked"
    blocked.write_text("file", encoding="utf-8")
    for bad in ("", str(blocked)):
        data = tmp_path / "data"
        result = start_fails({"KABAN_DATA_DIR": str(data), "KABAN_WORKFLOWS_DIR": bad})
        assert result.status == 2
        assert len(result.stderr.strip().splitlines()) == 1
        assert "KABAN_WORKFLOWS_DIR" in result.stderr


# --- 2. Startup sync & bootstrap ----------------------------------------------


def test_startup_sync_creates_preserves_name_updates_and_bootstraps(
    tmp_path: Path,
) -> None:
    data_dir = tmp_path / "data"
    wf_dir = tmp_path / "workflows"
    wf_dir.mkdir()

    # Pre-seed DB with:
    # - `alpha`: "Alpha DB" + DEFAULT_WORKFLOW (YAML omits `name:`, updates wf)
    # - `beta`: "Beta DB" + DEFAULT_WORKFLOW (no YAML -> bootstraps with `name:`)
    # - `code`: "code" + DEFAULT_WORKFLOW (no YAML -> bootstraps without `name:`)
    with SqliteStore(data_dir) as store:
        store.save_board(Board("alpha", "Alpha DB", "2026-11-27T18:00:00Z"))
        store.save_board(Board("beta", "Beta DB", "2026-11-27T18:00:00Z"))
        store.save_board(Board("code", "code", "2026-11-27T18:00:00Z"))

    # YAML files on disk:
    # 1. `amy.yaml` (new board with UTF-8 emoji name)
    _write_yaml(wf_dir / "amy.yaml", {"name": "👩‍💻 amy", **amy()})
    # 2. `alpha.yaml` (existing board, omits `name:` -> keeps "Alpha DB", updates wf)
    (wf_dir / "alpha.yaml").write_text(
        "# keep comment\n"
        + yaml.safe_dump(document_review(), sort_keys=False, allow_unicode=True),
        encoding="utf-8",
    )
    # 3. `docs.yaml` (new board, omits `name:` -> defaults to key "docs")
    _write_yaml(wf_dir / "docs.yaml", document_review())
    # 4. Ignored files/dirs that must not create boards or crash
    (wf_dir / ".hidden.yaml").write_text("not: [valid", encoding="utf-8")
    (wf_dir / "ignore.tmp").write_text("garbage", encoding="utf-8")
    (wf_dir / "amy.yaml~").write_text("garbage", encoding="utf-8")
    (wf_dir / "README.md").write_text("# Workflows\n", encoding="utf-8")
    (wf_dir / "sub.yaml").mkdir()

    sync = WorkflowSync(wf_dir)
    with SqliteStore(data_dir) as store:
        service = BoardService(
            store, EventHub(), EventIdGenerator(), workflow_sync=sync
        )
        app = create_app(service, EventHub(), workflow_sync=sync)
        with TestClient(app, base_url="http://localhost") as client:
            boards = {
                b["key"]: b for b in client.get("/api/v1/boards").json()["boards"]
            }
            assert set(boards) == {"alpha", "amy", "beta", "code", "docs"}
            assert boards["amy"]["name"] == "👩‍💻 amy"
            assert boards["alpha"]["name"] == "Alpha DB"
            assert boards["docs"]["name"] == "docs"
            assert boards["beta"]["name"] == "Beta DB"
            assert boards["code"]["name"] == "code"

            assert (
                client.get("/api/v1/boards/alpha/workflow").json()["start"] == "drafted"
            )
            assert (
                client.get("/api/v1/boards/amy/workflow").json()["outcomes"]["process"][
                    "done"
                ]
                == "done"
            )

    # Bootstrapped files exist with raw UTF-8 and expected `name:` omission/inclusion.
    beta_text = (wf_dir / "beta.yaml").read_text(encoding="utf-8")
    assert beta_text.startswith("name: Beta DB\n")
    code_text = (wf_dir / "code.yaml").read_text(encoding="utf-8")
    assert not code_text.startswith("name:")
    assert "name:" not in code_text.splitlines()[0]
    # Existing YAML files were not overwritten on startup.
    alpha_text = (wf_dir / "alpha.yaml").read_text(encoding="utf-8")
    assert alpha_text.startswith("# keep comment\n")
    assert not alpha_text.startswith("name:")


def test_startup_sync_renames_existing_board_when_explicit_name_differs(
    tmp_path: Path,
) -> None:
    data_dir = tmp_path / "data"
    wf_dir = tmp_path / "workflows"
    wf_dir.mkdir()

    with SqliteStore(data_dir) as store:
        store.save_board(Board("amy", "Old Amy", "2026-11-27T18:00:00Z"))

    _write_yaml(wf_dir / "amy.yaml", {"name": "👩‍💻 amy", **amy()})
    sync = WorkflowSync(wf_dir)
    with SqliteStore(data_dir) as store:
        service = BoardService(
            store, EventHub(), EventIdGenerator(), workflow_sync=sync
        )
        asyncio.run(sync.sync_startup(service))
        assert service.get_board("amy").name == "👩‍💻 amy"
        assert service.get_workflow("amy") == parse_workflow(amy())


# --- 3. Live file-watch sync & SSE events -------------------------------------


def test_live_watch_edits_and_adds_boards_and_emits_sse(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    wf_dir = tmp_path / "workflows"
    wf_dir.mkdir()
    _write_yaml(wf_dir / "docs.yaml", {"name": "Docs", **document_review()})

    store = SqliteStore(data_dir)
    hub = EventHub()
    sync = WorkflowSync(wf_dir, poll_interval=0.05)
    service = BoardService(store, hub, EventIdGenerator(), workflow_sync=sync)
    app = create_app(service, hub, ping_seconds=60.0, workflow_sync=sync)

    server = uvicorn.Server(
        uvicorn.Config(app, host="127.0.0.1", port=0, log_level="error")
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    try:
        _poll_until(lambda: server.started, message="uvicorn did not start")
        port = int(server.servers[0].sockets[0].getsockname()[1])

        stream_conn = HTTPConnection("127.0.0.1", port, timeout=5)
        stream_conn.request("GET", "/api/v1/events/stream")
        stream_resp = stream_conn.getresponse()
        assert stream_resp.status == 200

        # 1. Edit existing docs.yaml on disk: rename + change workflow -> emits SSE.
        updated_doc = factory()
        _write_yaml(wf_dir / "docs.yaml", {"name": "📚 Docs v2", **updated_doc})

        ev1_type, _, ev1_payload = _read_sse_event(stream_resp)
        ev2_type, _, ev2_payload = _read_sse_event(stream_resp)
        assert {ev1_type, ev2_type} == {"board.renamed", "workflow.replaced"}
        if ev1_type == "board.renamed":
            assert ev1_payload["name"] == "📚 Docs v2"
        else:
            assert ev2_payload["name"] == "📚 Docs v2"

        api_conn = HTTPConnection("127.0.0.1", port, timeout=5)
        api_conn.request("GET", "/api/v1/boards")
        boards = json.loads(api_conn.getresponse().read())["boards"]
        assert boards == [
            {"key": "docs", "name": "📚 Docs v2", "created": boards[0]["created"]}
        ]

        # 2. Add a brand new board YAML on disk -> created live!
        _write_yaml(wf_dir / "amy.yaml", {"name": "👩‍💻 amy", **amy()})

        def _amy_exists() -> bool:
            api_conn.request("GET", "/api/v1/boards")
            items = json.loads(api_conn.getresponse().read())["boards"]
            return any(b["key"] == "amy" and b["name"] == "👩‍💻 amy" for b in items)

        _poll_until(_amy_exists, message="amy board was not created live")
        api_conn.request("GET", "/api/v1/boards/amy/workflow")
        amy_wf = json.loads(api_conn.getresponse().read())
        assert amy_wf["outcomes"]["process"]["done"] == "done"

        api_conn.close()
        stream_conn.close()
    finally:
        server.should_exit = True
        thread.join(timeout=5)


def test_live_watch_disappearance_does_not_delete_board_and_recovers(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    data_dir = tmp_path / "data"
    wf_dir = tmp_path / "workflows"
    wf_dir.mkdir()
    _write_yaml(wf_dir / "alpha.yaml", {"name": "Alpha", **document_review()})

    sync = WorkflowSync(wf_dir, poll_interval=0.05)
    with SqliteStore(data_dir) as store:
        service = BoardService(
            store, EventHub(), EventIdGenerator(), workflow_sync=sync
        )

        async def scenario() -> None:
            await sync.sync_startup(service)
            await service.create_card("alpha", NewCard(title="Keep me"), OWNER_CLAIM)

            # Remove alpha.yaml from disk: must NOT delete board or card; warns once.
            (wf_dir / "alpha.yaml").unlink()
            await sync.sync_once(service)
            await sync.sync_once(service)
            assert service.get_board("alpha").name == "Alpha"
            assert len(service.list_cards("alpha")) == 1
            warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
            assert len(warnings) == 1
            assert "alpha.yaml" in warnings[0].getMessage()

            # Restoring alpha.yaml with updated name re-syncs cleanly.
            _write_yaml(
                wf_dir / "alpha.yaml", {"name": "Alpha Restored", **document_review()}
            )
            await sync.sync_once(service)
            assert service.get_board("alpha").name == "Alpha Restored"

        with caplog.at_level(logging.WARNING, logger=KABAN_LOGGER):
            asyncio.run(scenario())


def test_live_watch_works_with_custom_owner_actors(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    wf_dir = tmp_path / "workflows"
    wf_dir.mkdir()
    custom = document_review()
    custom["actors"] = {"owner": ["desk"], "dispatcher": ["dispatcher"]}
    _write_yaml(wf_dir / "docs.yaml", {"name": "Docs", **custom})

    sync = WorkflowSync(wf_dir)
    with SqliteStore(data_dir) as store:
        service = BoardService(
            store, EventHub(), EventIdGenerator(), workflow_sync=sync
        )

        async def scenario() -> None:
            await sync.sync_startup(service)
            updated = factory()
            updated["actors"] = {"owner": ["desk"], "dispatcher": ["dispatcher"]}
            _write_yaml(wf_dir / "docs.yaml", {"name": "Desk Docs", **updated})
            await sync.sync_once(service)
            assert service.get_board("docs").name == "Desk Docs"
            assert service.get_workflow("docs").start == "inbox"

        asyncio.run(scenario())


# --- 4. Card-safety on invalid edit -------------------------------------------


def test_removing_lane_with_card_logs_once_preserves_workflow_and_recovers(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    data_dir = tmp_path / "data"
    wf_dir = tmp_path / "workflows"
    wf_dir.mkdir()
    _write_yaml(wf_dir / "docs.yaml", {"name": "Docs", **document_review()})

    sync = WorkflowSync(wf_dir)
    with SqliteStore(data_dir) as store:
        service = BoardService(
            store, EventHub(), EventIdGenerator(), workflow_sync=sync
        )

        async def scenario() -> None:
            await sync.sync_startup(service)
            card = await service.create_card(
                "docs", NewCard(title="Active card"), OWNER_CLAIM
            )
            await service.move_card("docs", card.id, "revising", OWNER_CLAIM)
            before_wf = service.get_workflow("docs")

            # Remove the occupied `revising` lane from docs.yaml.
            broken = document_review()
            broken["lanes"] = [
                lane for lane in broken["lanes"] if lane["slug"] != "revising"
            ]
            broken["transitions"] = [
                t
                for t in broken["transitions"]
                if "revising" not in (t["from"], t["to"])
            ]
            _write_yaml(wf_dir / "docs.yaml", {"name": "Docs", **broken})

            await sync.sync_once(service)
            await sync.sync_once(service)

            # Old workflow & card are preserved; error logged once naming board & lane.
            assert service.get_workflow("docs") == before_wf
            assert service.get_card("docs", card.id).lane == "revising"
            errors = [r for r in caplog.records if r.levelno == logging.ERROR]
            assert len(errors) == 1
            msg = errors[0].getMessage()
            assert "docs" in msg and "revising" in msg

            # Fix docs.yaml keeping `revising` and renaming a lane -> recovers!
            fixed = document_review()
            fixed["lanes"][2]["name"] = "Revising v2"
            _write_yaml(wf_dir / "docs.yaml", {"name": "Docs", **fixed})
            await sync.sync_once(service)
            revising = service.get_workflow("docs").lane("revising")
            assert revising is not None and revising.name == "Revising v2"

        with caplog.at_level(logging.ERROR, logger=KABAN_LOGGER):
            asyncio.run(scenario())


def test_reverting_partial_rename_after_lanes_in_use_restores_name(
    tmp_path: Path,
) -> None:
    data_dir = tmp_path / "data"
    wf_dir = tmp_path / "workflows"
    wf_dir.mkdir()
    _write_yaml(wf_dir / "docs.yaml", {"name": "Docs", **document_review()})

    sync = WorkflowSync(wf_dir)
    with SqliteStore(data_dir) as store:
        service = BoardService(
            store, EventHub(), EventIdGenerator(), workflow_sync=sync
        )

        async def scenario() -> None:
            await sync.sync_startup(service)
            card = await service.create_card("docs", NewCard(title="C"), OWNER_CLAIM)
            await service.move_card("docs", card.id, "revising", OWNER_CLAIM)

            broken = document_review()
            broken["lanes"] = [
                lane for lane in broken["lanes"] if lane["slug"] != "revising"
            ]
            broken["transitions"] = [
                t
                for t in broken["transitions"]
                if "revising" not in (t["from"], t["to"])
            ]
            _write_yaml(wf_dir / "docs.yaml", {"name": "Renamed", **broken})
            await sync.sync_once(service)

            # Revert back to exact original YAML: name must return to "Docs".
            _write_yaml(wf_dir / "docs.yaml", {"name": "Docs", **document_review()})
            await sync.sync_once(service)
            assert service.get_board("docs").name == "Docs"

        asyncio.run(scenario())


# --- 5. Malformed YAML & invalid board key handling ---------------------------


@pytest.mark.parametrize(
    ("filename", "raw_bytes"),
    [
        ("docs.yaml", b"start: [unclosed\n"),
        ("docs.yaml", b""),
        ("docs.yaml", b"- not-a-mapping\n"),
        ("docs.yaml", b"start: drafted\nstart: drafted\n"),
        ("docs.yaml", b"name: 123\nstart: drafted\n"),
        ("docs.yaml", b"\xff\xfe\x00\x00"),
        ("docs.yaml", b"start: drafted\nlanes:\n  - slug: drafted\n    kind: queue\n"),
    ],
    ids=[
        "syntax",
        "empty",
        "list-root",
        "duplicate-key",
        "non-string-name",
        "bad-utf8",
        "missing-done-lane",
    ],
)
def test_malformed_yaml_logs_once_preserves_valid_and_recovers(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
    filename: str,
    raw_bytes: bytes,
) -> None:
    data_dir = tmp_path / "data"
    wf_dir = tmp_path / "workflows"
    wf_dir.mkdir()
    _write_yaml(wf_dir / "docs.yaml", {"name": "Docs", **document_review()})
    _write_yaml(wf_dir / "BadKey.yaml", document_review())

    sync = WorkflowSync(wf_dir)
    with SqliteStore(data_dir) as store:
        service = BoardService(
            store, EventHub(), EventIdGenerator(), workflow_sync=sync
        )

        async def scenario() -> None:
            await sync.sync_startup(service)
            # Invalid BadKey.yaml did not stop valid docs.yaml from loading.
            assert [b.key for b in service.list_boards()] == ["docs"]
            initial_wf = service.get_workflow("docs")

            caplog.clear()
            (wf_dir / filename).write_bytes(raw_bytes)
            await sync.sync_once(service)
            await sync.sync_once(service)

            # Previous valid workflow stays active, error logged once (no spam).
            assert service.get_workflow("docs") == initial_wf
            errors = [r for r in caplog.records if r.levelno == logging.ERROR]
            assert len(errors) == 1
            assert filename in errors[0].getMessage()

            # Fixing the YAML recovers automatically.
            _write_yaml(wf_dir / "docs.yaml", {"name": "Docs Fixed", **factory()})
            await sync.sync_once(service)
            assert service.get_board("docs").name == "Docs Fixed"
            assert service.get_workflow("docs").start == "inbox"

        with caplog.at_level(logging.ERROR, logger=KABAN_LOGGER):
            asyncio.run(scenario())


# --- 6. API / CLI write-back & no redundant reload ----------------------------


def test_api_write_back_creates_updates_renames_and_deletes_without_reload(
    tmp_path: Path,
) -> None:
    data_dir = tmp_path / "data"
    wf_dir = tmp_path / "workflows"
    wf_dir.mkdir()

    store = SqliteStore(data_dir)
    hub = EventHub()
    sync = WorkflowSync(wf_dir, poll_interval=0.05)
    service = BoardService(store, hub, EventIdGenerator(), workflow_sync=sync)
    app = create_app(service, hub, workflow_sync=sync)

    listener = hub.subscribe()
    with TestClient(app, base_url="http://localhost") as client:
        # 1. Create board with UTF-8 emoji name and custom workflow -> write-back.
        created = client.post(
            "/api/v1/boards",
            json={"key": "amy", "name": "👩‍💻 amy", "workflow": amy(), **OWNER},
        )
        assert created.status_code == 201
        amy_path = wf_dir / "amy.yaml"
        assert amy_path.is_file()
        raw_text = amy_path.read_text(encoding="utf-8")
        assert raw_text.startswith("name: 👩‍💻 amy\n")
        assert "\\U" not in raw_text and "\\u" not in raw_text
        # No leftover temp files.
        assert [p.name for p in wf_dir.iterdir()] == ["amy.yaml"]

        # Wait multiple watch poll cycles: watcher must NOT reload or emit events.
        time.sleep(0.2)
        assert listener.queue.empty()

        # 2. Rename board -> updates YAML with raw UTF-8 emoji; watcher skips.
        renamed = client.patch(
            "/api/v1/boards/amy",
            json={"name": "🚀 Amy Prime", **OWNER},
        )
        assert renamed.status_code == 200
        assert amy_path.read_text(encoding="utf-8").startswith("name: 🚀 Amy Prime\n")
        ev = listener.queue.get_nowait()
        assert isinstance(ev, BoardRenamedEvent)
        time.sleep(0.2)
        assert listener.queue.empty()

        # Rename to key itself -> omits `name:` from YAML.
        same_as_key = client.patch(
            "/api/v1/boards/amy",
            json={"name": "amy", **OWNER},
        )
        assert same_as_key.status_code == 200
        assert not amy_path.read_text(encoding="utf-8").startswith("name:")
        ev = listener.queue.get_nowait()
        assert isinstance(ev, BoardRenamedEvent)
        time.sleep(0.2)
        assert listener.queue.empty()

        # 3. Replace workflow -> updates YAML; watcher skips.
        replaced = client.put(
            "/api/v1/boards/amy/workflow",
            json={"workflow": factory(), **OWNER},
        )
        assert replaced.status_code == 200
        assert "openspec-propose" in amy_path.read_text(encoding="utf-8")
        ev = listener.queue.get_nowait()
        assert isinstance(ev, WorkflowReplaced)
        time.sleep(0.2)
        assert listener.queue.empty()

        # Refused delete (wrong confirm) leaves file intact.
        bad_del = client.post(
            "/api/v1/boards/amy/delete",
            json={"confirm": "wrong", **OWNER},
        )
        assert bad_del.status_code == 400
        assert amy_path.is_file()

        # 4. Delete board -> removes YAML file cleanly; watcher does not warn/recreate.
        deleted = client.post(
            "/api/v1/boards/amy/delete",
            json={"confirm": "amy", **OWNER},
        )
        assert deleted.status_code == 200
        assert not amy_path.exists()
        time.sleep(0.2)
        assert client.get("/api/v1/boards").json() == {"boards": []}


# --- 7. Round-trip proof & subprocess integration -----------------------------


def test_write_back_round_trip_to_fresh_server_startup(tmp_path: Path) -> None:
    wf_dir = tmp_path / "workflows"
    data1 = tmp_path / "data1"
    data2 = tmp_path / "data2"

    rich_wf = factory()
    rich_wf["actors"] = {"owner": ["owner", "desk"], "dispatcher": ["dispatch-bot"]}
    rich_wf["aging"] = {
        "approve": {"stuck_after": "2d"},
        "implement": {"stuck_after": "3d", "run_stuck_after": "4h"},
    }
    rich_wf["lanes"][2]["skills_by_type"] = {
        "duty:triage": "triage-skill",
        "bug:*": {"skill": "debug-skill", "runner": "deep-runner"},
    }

    # Server 1: API writes create + rename + workflow replace -> writes `<key>.yaml`.
    sync1 = WorkflowSync(wf_dir)
    with SqliteStore(data1) as store1:
        svc1 = BoardService(store1, EventHub(), EventIdGenerator(), workflow_sync=sync1)
        app1 = create_app(svc1, EventHub(), workflow_sync=sync1)
        with TestClient(app1, base_url="http://localhost") as c1:
            assert (
                c1.post(
                    "/api/v1/boards",
                    json={"key": "build", "name": "Build", **OWNER},
                ).status_code
                == 201
            )
            assert (
                c1.patch(
                    "/api/v1/boards/build",
                    json={"name": "👩‍💻 build", **OWNER},
                ).status_code
                == 200
            )
            assert (
                c1.put(
                    "/api/v1/boards/build/workflow",
                    json={"workflow": rich_wf, **OWNER},
                ).status_code
                == 200
            )
            assert (
                c1.post(
                    "/api/v1/boards",
                    json={"key": "plain", "name": "plain", **OWNER},
                ).status_code
                == 201
            )
            expected_build_wf = c1.get("/api/v1/boards/build/workflow").json()
            expected_plain_wf = c1.get("/api/v1/boards/plain/workflow").json()

    # Server 2: brand new empty SQLite DB reading ONLY from `wf_dir`.
    sync2 = WorkflowSync(wf_dir)
    with SqliteStore(data2) as store2:
        svc2 = BoardService(store2, EventHub(), EventIdGenerator(), workflow_sync=sync2)
        app2 = create_app(svc2, EventHub(), workflow_sync=sync2)
        with TestClient(app2, base_url="http://localhost") as c2:
            boards = {b["key"]: b for b in c2.get("/api/v1/boards").json()["boards"]}
            assert set(boards) == {"build", "plain"}
            assert boards["build"]["name"] == "👩‍💻 build"
            assert boards["plain"]["name"] == "plain"
            assert c2.get("/api/v1/boards/build/workflow").json() == expected_build_wf
            assert c2.get("/api/v1/boards/plain/workflow").json() == expected_plain_wf


def test_dump_board_yaml_format() -> None:
    text = dump_board_yaml("amy", "👩‍💻 amy", parse_workflow(amy()))
    assert text.startswith("name: 👩‍💻 amy\n")
    assert "\\U" not in text and "\\u" not in text
    assert dump_board_yaml("code", "code", DEFAULT_WORKFLOW).startswith(
        "start: inbox\n"
    )


def test_subprocess_auto_detects_config_workflows_dir_and_syncs(
    tmp_path: Path,
) -> None:
    home = tmp_path / "home"
    cfg_dir = home / ".config" / "databeets"
    wf_dir = cfg_dir / "workflows"
    data_dir = tmp_path / "data"
    wf_dir.mkdir(parents=True)
    (cfg_dir / "config.toml").write_text("[server]\nport = 4180\n", encoding="utf-8")
    _write_yaml(wf_dir / "amy.yaml", {"name": "👩‍💻 amy", **amy()})

    assert load_settings({"HOME": str(home)}).workflows_dir == wf_dir

    # Start real `kaban-server` subprocess with HOME set and NO `KABAN_NO_CONFIG`
    # so `~/.config/databeets/workflows/` activates automatically.
    port = free_port()
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith("KABAN_") and k != "DATABEETS_CONFIG"
    }
    env["HOME"] = str(home)
    env["XDG_CONFIG_HOME"] = str(home / ".config")
    env["KABAN_DATA_DIR"] = str(data_dir)
    env["KABAN_PORT"] = str(port)
    proc = subprocess.Popen(
        [sys.executable, "-m", "kaban"],
        env=env,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=5.0) as client:
            _poll_until(
                lambda: _try_get_ok(client, "/api/v1/boards"),
                timeout=10.0,
                interval=0.1,
                message="kaban-server did not start",
            )
            boards = client.get("/api/v1/boards").json()["boards"]
            assert [b["key"] for b in boards] == ["amy"]
            assert boards[0]["name"] == "👩‍💻 amy"

            # API create writes back into auto-detected workflows_dir.
            res = client.post(
                "/api/v1/boards",
                json={"key": "docs", "name": "Docs", "actor": "owner"},
            )
            assert res.status_code == 201
            assert (wf_dir / "docs.yaml").is_file()
    finally:
        proc.terminate()
        proc.wait(timeout=10)
        if proc.stderr:
            proc.stderr.close()


def _try_get_ok(client: httpx.Client, path: str) -> bool:
    try:
        return client.get(path).status_code == 200
    except httpx.TransportError:
        return False


def test_running_server_helper_isolation_keeps_workflows_dir_disabled(
    tmp_path: Path,
) -> None:
    with running_server(tmp_path, {"KABAN_DATA_DIR": str(tmp_path / "d")}) as server:
        assert httpx.get(f"{server.url}/api/v1/boards").json() == {"boards": []}
        assert workflow_json(DEFAULT_WORKFLOW)["start"] == "inbox"
