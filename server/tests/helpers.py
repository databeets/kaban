from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient

from kaban.api import PING_SECONDS, create_app
from kaban.board_service import BoardService
from kaban.data_lock import LOCK_FILE
from kaban.events import EventHub, EventIdGenerator
from kaban.sqlite_store import SqliteStore


def build_app_and_hub(
    data_dir: Path, ping_seconds: float = PING_SECONDS, web_dir: Path | None = None
) -> tuple[FastAPI, EventHub]:
    hub = EventHub()
    service = BoardService(SqliteStore(data_dir), hub, EventIdGenerator())
    return create_app(service, hub, ping_seconds, web_dir), hub


def build_app(
    data_dir: Path, ping_seconds: float = PING_SECONDS, web_dir: Path | None = None
) -> FastAPI:
    return build_app_and_hub(data_dir, ping_seconds, web_dir)[0]


def snapshot(directory: Path) -> dict[str, bytes]:
    """Every file under a directory, by relative path, with its bytes.

    The data directory's lock file (`.kaban.lock`, empty, made by the first
    start and never removed) and SQLite's volatile `-shm` index file are left
    out: neither holds durable data.
    """
    return {
        str(path.relative_to(directory)): path.read_bytes()
        for path in sorted(directory.rglob("*"))
        if path.is_file()
        and path.relative_to(directory) != Path(LOCK_FILE)
        and not path.name.endswith("-shm")
    }


OWNER = {"actor": "owner"}


def make_board(client: TestClient, key: str = "alpha") -> dict[str, Any]:
    response = client.post(
        "/api/v1/boards", json={"key": key, "name": key.title(), **OWNER}
    )
    assert response.status_code == 201
    body: dict[str, Any] = response.json()
    return body


def make_card(
    client: TestClient, board: str = "alpha", **fields: Any
) -> dict[str, Any]:
    response = client.post(
        f"/api/v1/boards/{board}/cards", json={"title": "A card", **OWNER, **fields}
    )
    assert response.status_code == 201, response.text
    body: dict[str, Any] = response.json()
    return body


def move(client: TestClient, card: dict[str, Any], lane: str) -> Any:
    return client.post(
        f"/api/v1/boards/{card['board']}/cards/{card['id']}/move",
        json={"lane": lane, **OWNER},
    )


def assert_error(response: Any, status: int) -> None:
    assert response.status_code == status
    body = response.json()
    assert set(body) == {"error"}
    assert isinstance(body["error"], str) and body["error"]
