"""A bad comments file stops the real server's start (task 2.4)."""

import json
from pathlib import Path

import httpx
import pytest

from tests.process_helpers import base_env, running_server, start_fails

OWNER = {"actor": "owner"}


@pytest.fixture
def data_dir(tmp_path: Path) -> Path:
    """A data directory with board `alpha` and its card `task-0001`, made by the
    server itself, which is stopped again."""
    data = tmp_path / "data"
    with running_server(tmp_path, base_env(KABAN_DATA_DIR=data)) as server:
        api = f"{server.url}/api/v1/boards"
        httpx.post(api, json={"key": "alpha", "name": "Alpha", **OWNER})
        httpx.post(f"{api}/alpha/cards", json={"title": "A", **OWNER})
        response = httpx.post(
            f"{api}/alpha/cards/task-0001/comments",
            json={"kind": "question", "text": "Which store?", **OWNER},
        )
        assert response.status_code == 201
    return data


def snapshot(directory: Path) -> dict[str, bytes]:
    return {
        str(path.relative_to(directory)): path.read_bytes()
        for path in sorted(directory.rglob("*"))
        if path.is_file()
    }


def test_a_bad_line_stops_the_start_naming_the_file(data_dir: Path) -> None:
    path = data_dir / "boards/alpha/cards/task-0001.comments.jsonl"
    with path.open("a") as handle:
        handle.write("remember the milk\n")
    before = snapshot(data_dir)
    result = start_fails(base_env(KABAN_DATA_DIR=data_dir))
    assert result.status != 0
    assert len(result.stderr.strip().splitlines()) == 1
    assert "task-0001.comments.jsonl" in result.stderr
    assert snapshot(data_dir) == before


def test_a_comments_file_without_its_card_stops_the_start(data_dir: Path) -> None:
    line = {
        "id": "c1",
        "kind": "comment",
        "answers": None,
        "author": "owner",
        "created": "2026-01-02T03:04:05Z",
        "text": "Orphan",
    }
    orphan = data_dir / "boards/alpha/cards/task-9999.comments.jsonl"
    orphan.write_text(json.dumps(line) + "\n")
    result = start_fails(base_env(KABAN_DATA_DIR=data_dir))
    assert result.status != 0
    assert len(result.stderr.strip().splitlines()) == 1
    assert "task-9999.comments.jsonl" in result.stderr


def test_a_restart_serves_the_same_comments(data_dir: Path, tmp_path: Path) -> None:
    with running_server(tmp_path, base_env(KABAN_DATA_DIR=data_dir)) as server:
        card = httpx.get(f"{server.url}/api/v1/boards/alpha/cards/task-0001").json()
        assert (card["comment_count"], card["open_questions"]) == (1, ["c1"])
        answered = httpx.post(
            f"{server.url}/api/v1/boards/alpha/cards/task-0001/comments",
            json={"text": "Files.", "kind": "answer", "answers": "c1", **OWNER},
        )
        assert answered.json()["id"] == "c2"
