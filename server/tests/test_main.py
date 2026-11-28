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
    return subprocess.Popen(
        [sys.executable, "-m", "kaban"],
        env={**os.environ, **env},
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
    for bad in ({"KABAN_PORT": "notaport"}, {"KABAN_STORAGE": "sqlite"}):
        process = start({"KABAN_DATA_DIR": str(tmp_path / "d"), **bad})
        _, stderr = process.communicate(timeout=10)
        assert process.returncode == 2
        assert len(stderr.strip().splitlines()) == 1


def test_unparsable_file_exits_with_status_2_and_leaves_it(tmp_path: Path) -> None:
    board = tmp_path / "boards" / "alpha" / "board.md"
    board.parent.mkdir(parents=True)
    board.write_bytes(b"garbage")
    process = start({"KABAN_DATA_DIR": str(tmp_path), "KABAN_PORT": str(free_port())})
    _, stderr = process.communicate(timeout=10)
    assert process.returncode == 2
    assert "board.md" in stderr
    assert board.read_bytes() == b"garbage"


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
    env = {k: v for k, v in os.environ.items() if k != "KABAN_DATA_DIR"}
    process = subprocess.Popen(
        [sys.executable, "-m", "kaban"],
        env={**env, "KABAN_PORT": str(port)},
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
        assert (work / "data/boards/alpha/board.md").is_file()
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


def test_invalid_workflow_file_exits_with_status_2_and_names_it(
    tmp_path: Path,
) -> None:
    from tests.helpers import snapshot
    from tests.workflow_helpers import DOCUMENT_REVIEW_FILE

    folder = tmp_path / "boards" / "docs"
    folder.mkdir(parents=True)
    (folder / "board.md").write_text(
        "---\nkey: docs\nname: Docs\ncreated: '2026-11-27T18:02:11Z'\n---\n\n\n"
    )
    # No lane of kind done any more.
    text = DOCUMENT_REVIEW_FILE.read_text().replace("kind: done", "kind: queue")
    (folder / "workflow.yaml").write_text(text)
    before = snapshot(tmp_path)
    port = free_port()
    process = start({"KABAN_DATA_DIR": str(tmp_path), "KABAN_PORT": str(port)})
    _, stderr = process.communicate(timeout=10)
    assert process.returncode == 2
    assert "workflow.yaml" in stderr and "done" in stderr
    assert len(stderr.strip().splitlines()) == 1
    assert snapshot(tmp_path) == before
    with socket.socket() as sock:
        assert sock.connect_ex(("127.0.0.1", port)) != 0


@pytest.mark.parametrize(
    ("old", "new"),
    [
        # An anchor on the first lane and its alias as one more lane.
        ("  - slug: drafted", "  - &first\n    slug: drafted"),
        ("start: drafted\n", "start: drafted\n1: one\n"),
        ("name: Drafted", "name: off"),
        ("start: drafted\n", "start: drafted\n" + "# padding line\n" * 20_000),
        ("name: Drafted", "name: Half" + chr(0x00BD)),
    ],
    ids=["alias", "key not a string", "plain off", "too large", "one half"],
)
def test_workflow_file_of_the_wrong_form_exits_with_status_2(
    tmp_path: Path, old: str, new: str
) -> None:
    from tests.helpers import snapshot
    from tests.workflow_helpers import DOCUMENT_REVIEW_FILE

    folder = tmp_path / "boards" / "docs"
    folder.mkdir(parents=True)
    (folder / "board.md").write_text(
        "---\nkey: docs\nname: Docs\ncreated: '2026-11-27T18:02:11Z'\n---\n\n\n"
    )
    text = DOCUMENT_REVIEW_FILE.read_text().replace(old, new, 1)
    if "&first" in text:
        text = text.replace("transitions:", "  - *first\ntransitions:", 1)
    (folder / "workflow.yaml").write_text(text)
    before = snapshot(tmp_path)
    port = free_port()
    process = start({"KABAN_DATA_DIR": str(tmp_path), "KABAN_PORT": str(port)})
    _, stderr = process.communicate(timeout=10)
    assert process.returncode == 2
    assert "workflow.yaml" in stderr
    assert snapshot(tmp_path) == before
