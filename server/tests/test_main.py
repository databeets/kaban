import os
import signal
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import httpx
import pytest


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port: int = sock.getsockname()[1]
        return port


def start(env: dict[str, str]) -> subprocess.Popen[str]:
    base = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith("KABAN_") and k != "DATABEETS_CONFIG"
    }
    return subprocess.Popen(
        [sys.executable, "-m", "kaban"],
        env={**base, "KABAN_NO_CONFIG": "1", **env},
        stderr=subprocess.PIPE,
        text=True,
    )


def test_serves_on_configured_port_and_stops_on_sigterm(tmp_path: Path) -> None:
    port = free_port()
    process = start({"KABAN_DATA_DIR": str(tmp_path / "d"), "KABAN_PORT": str(port)})
    try:
        deadline = time.monotonic() + 10
        while True:
            try:
                response = httpx.get(f"http://127.0.0.1:{port}/api/v1/boards")
                break
            except httpx.TransportError:
                assert time.monotonic() < deadline, "server did not start"
                time.sleep(0.1)
        assert response.status_code == 200
        process.send_signal(signal.SIGTERM)
        # Uvicorn finishes its shutdown, then re-raises the signal it caught.
        assert process.wait(timeout=10) in (0, -signal.SIGTERM)
    finally:
        if process.poll() is None:
            process.kill()
        if process.stderr:
            process.stderr.close()


def test_bad_config_exits_with_status_2_and_one_line(tmp_path: Path) -> None:
    for bad in ({"KABAN_PORT": "notaport"}, {"KABAN_STORAGE": "markdown"}):
        process = start({"KABAN_DATA_DIR": str(tmp_path / "d"), **bad})
        _, stderr = process.communicate(timeout=10)
        assert process.returncode == 2
        assert len(stderr.strip().splitlines()) == 1


def test_corrupt_db_exits_with_status_2_and_leaves_it(tmp_path: Path) -> None:
    db_file = tmp_path / "kaban.db"
    db_file.write_bytes(b"garbage")
    process = start({"KABAN_DATA_DIR": str(tmp_path), "KABAN_PORT": str(free_port())})
    _, stderr = process.communicate(timeout=10)
    assert process.returncode == 2
    assert "kaban.db" in stderr
    assert db_file.read_bytes() == b"garbage"


def test_data_dir_that_is_a_file_exits_with_status_2(tmp_path: Path) -> None:
    blocked = tmp_path / "file"
    blocked.write_text("x")
    process = start({"KABAN_DATA_DIR": str(blocked), "KABAN_PORT": str(free_port())})
    _, stderr = process.communicate(timeout=10)
    assert process.returncode == 2
    assert len(stderr.strip().splitlines()) == 1


def test_missing_data_dir_is_created_and_default_is_data_in_cwd(
    tmp_path: Path,
) -> None:
    port = free_port()
    work = tmp_path / "work"
    work.mkdir()
    env = {
        k: v
        for k, v in os.environ.items()
        if k != "KABAN_DATA_DIR" and k != "DATABEETS_CONFIG"
    }
    process = subprocess.Popen(
        [sys.executable, "-m", "kaban"],
        env={**env, "KABAN_NO_CONFIG": "1", "KABAN_PORT": str(port)},
        cwd=work,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        deadline = time.monotonic() + 10
        while True:
            try:
                response = httpx.post(
                    f"http://127.0.0.1:{port}/api/v1/boards",
                    json={"key": "alpha", "name": "A", "actor": "o"},
                )
                break
            except httpx.TransportError:
                assert time.monotonic() < deadline
                time.sleep(0.1)
        assert response.status_code == 201
        assert (work / "data/kaban.db").is_file()
    finally:
        process.send_signal(signal.SIGTERM)
        process.wait(timeout=10)
        if process.stderr:
            process.stderr.close()


def test_bad_web_dir_exits_with_status_2_and_creates_nothing(tmp_path: Path) -> None:
    empty = tmp_path / "empty"
    empty.mkdir()
    for bad in (str(tmp_path / "missing"), "", str(empty)):
        data = tmp_path / "data"
        process = start(
            {
                "KABAN_DATA_DIR": str(data),
                "KABAN_PORT": str(free_port()),
                "KABAN_WEB_DIR": bad,
            }
        )
        _, stderr = process.communicate(timeout=10)
        assert process.returncode == 2
        assert len(stderr.strip().splitlines()) == 1
        assert not data.exists()
    assert not (tmp_path / "missing").exists()


def test_valid_web_dir_serves_the_app_and_the_api(tmp_path: Path) -> None:
    web = tmp_path / "web"
    web.mkdir()
    (web / "index.html").write_text("kaban-test-index")
    port = free_port()
    process = start(
        {
            "KABAN_DATA_DIR": str(tmp_path / "d"),
            "KABAN_PORT": str(port),
            "KABAN_WEB_DIR": str(web),
        }
    )
    try:
        deadline = time.monotonic() + 10
        while True:
            try:
                api = httpx.get(f"http://127.0.0.1:{port}/api/v1/boards")
                break
            except httpx.TransportError:
                assert time.monotonic() < deadline, "server did not start"
                time.sleep(0.1)
        assert api.status_code == 200
        assert httpx.get(f"http://127.0.0.1:{port}/").text == "kaban-test-index"
    finally:
        process.send_signal(signal.SIGTERM)
        process.wait(timeout=10)
        if process.stderr:
            process.stderr.close()


def test_ports_out_of_range_exit_with_status_2(tmp_path: Path) -> None:
    for port in ("0", "65536"):
        process = start({"KABAN_DATA_DIR": str(tmp_path / "d"), "KABAN_PORT": port})
        process.communicate(timeout=10)
        assert process.returncode == 2


def test_sigterm_stops_the_server_even_with_readers_on_the_stream(
    tmp_path: Path,
) -> None:
    port = free_port()
    process = start({"KABAN_DATA_DIR": str(tmp_path / "d"), "KABAN_PORT": str(port)})
    base = f"http://127.0.0.1:{port}"
    stop = threading.Event()
    try:
        deadline = time.monotonic() + 10
        while True:
            try:
                httpx.post(
                    f"{base}/api/v1/boards",
                    json={"key": "alpha", "name": "A", "actor": "o"},
                )
                break
            except httpx.TransportError:
                assert time.monotonic() < deadline
                time.sleep(0.1)

        def read_forever() -> None:
            try:
                with (
                    httpx.Client(timeout=None) as client,
                    client.stream("GET", f"{base}/api/v1/events/stream") as stream,
                ):
                    for _ in stream.iter_lines():
                        if stop.is_set():
                            return
            except httpx.HTTPError:
                return

        def create_cards() -> None:
            while not stop.is_set():
                try:
                    httpx.post(
                        f"{base}/api/v1/boards/alpha/cards",
                        json={"title": "T", "actor": "o"},
                        timeout=2,
                    )
                except httpx.HTTPError:
                    return
                time.sleep(0.05)

        threads = [threading.Thread(target=read_forever, daemon=True) for _ in range(2)]
        threads.append(threading.Thread(target=create_cards, daemon=True))
        for thread in threads:
            thread.start()
        time.sleep(1)  # both readers are connected and receiving events
        started = time.monotonic()
        process.send_signal(signal.SIGTERM)
        process.wait(timeout=15)
        # The grace period is 2 s; allow a margin, but it must not wait for clients.
        assert time.monotonic() - started < 6
    finally:
        stop.set()
        if process.poll() is None:
            process.kill()
        if process.stderr:
            process.stderr.close()


def test_invalid_workflow_in_db_exits_with_status_2_and_names_db(
    tmp_path: Path,
) -> None:
    import json
    import sqlite3

    from kaban.models import Board
    from kaban.sqlite_store import DB_FILE, SqliteStore
    from tests.helpers import snapshot
    from tests.workflow_helpers import document_review

    with SqliteStore(tmp_path) as store:
        store.save_board(Board("docs", "Docs", "2026-11-27T18:02:11Z"))
    bad_workflow = document_review()
    for lane in bad_workflow["lanes"]:
        if lane["kind"] == "done":
            lane["kind"] = "queue"
    with sqlite3.connect(tmp_path / DB_FILE) as conn:
        conn.execute(
            "UPDATE boards SET workflow_json = ? WHERE key = 'docs'",
            (json.dumps(bad_workflow),),
        )
    before = snapshot(tmp_path)
    port = free_port()
    process = start({"KABAN_DATA_DIR": str(tmp_path), "KABAN_PORT": str(port)})
    _, stderr = process.communicate(timeout=10)
    assert process.returncode == 2
    assert DB_FILE in stderr and "done" in stderr
    assert len(stderr.strip().splitlines()) == 1
    assert snapshot(tmp_path) == before
    with socket.socket() as sock:
        assert sock.connect_ex(("127.0.0.1", port)) != 0


@pytest.mark.parametrize(
    "bad_json",
    [
        "{not valid json",
        '{"start": "drafted", "start": "drafted"}',
        '{"start": "drafted", "lanes": [], "transitions": []}',
    ],
    ids=["syntax", "repeated-key", "empty-lanes"],
)
def test_corrupt_workflow_json_in_db_exits_with_status_2(
    tmp_path: Path, bad_json: str
) -> None:
    import sqlite3

    from kaban.models import Board
    from kaban.sqlite_store import DB_FILE, SqliteStore
    from tests.helpers import snapshot

    with SqliteStore(tmp_path) as store:
        store.save_board(Board("docs", "Docs", "2026-11-27T18:02:11Z"))
    with sqlite3.connect(tmp_path / DB_FILE) as conn:
        conn.execute(
            "UPDATE boards SET workflow_json = ? WHERE key = 'docs'",
            (bad_json,),
        )
    before = snapshot(tmp_path)
    port = free_port()
    process = start({"KABAN_DATA_DIR": str(tmp_path), "KABAN_PORT": str(port)})
    _, stderr = process.communicate(timeout=10)
    assert process.returncode == 2
    assert DB_FILE in stderr
    assert snapshot(tmp_path) == before
