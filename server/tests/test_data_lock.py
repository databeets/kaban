"""One server per data directory, with two real processes (review item 1)."""

import signal
from pathlib import Path

import httpx

from kaban.data_lock import LOCK_FILE
from tests.helpers import snapshot
from tests.process_helpers import base_env, running_server, start_fails


def test_a_second_server_refuses_while_the_first_runs(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    env = base_env(KABAN_DATA_DIR=data_dir)
    first_folder = tmp_path / "first"
    first_folder.mkdir()
    with running_server(first_folder, env):
        lock = data_dir / LOCK_FILE
        assert lock.is_file() and lock.read_bytes() == b""
        before = snapshot(data_dir)
        refused = start_fails(env)
        assert refused.status != 0
        assert len(refused.stderr.strip().splitlines()) == 1
        assert str(data_dir) in refused.stderr
        assert "another Kaban server is using" in refused.stderr
        assert snapshot(data_dir) == before and lock.is_file()
    # Once the first has exited, a new one starts; the lock file stays.
    second_folder = tmp_path / "second"
    second_folder.mkdir()
    with running_server(second_folder, env):
        assert (data_dir / LOCK_FILE).is_file()


def test_a_server_starts_after_the_first_was_killed(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    env = base_env(KABAN_DATA_DIR=data_dir)
    first_folder = tmp_path / "first"
    first_folder.mkdir()
    with running_server(first_folder, env) as first:
        first.process.send_signal(signal.SIGKILL)
        first.process.wait(timeout=10)
    second_folder = tmp_path / "second"
    second_folder.mkdir()
    with running_server(second_folder, env) as second:
        assert second.process.poll() is None


def test_the_lock_file_is_not_part_of_any_board(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    (data_dir / LOCK_FILE).write_bytes(b"")
    folder = tmp_path / "run"
    folder.mkdir()
    with running_server(folder, base_env(KABAN_DATA_DIR=data_dir)) as server:
        assert httpx.get(f"{server.url}/api/v1/boards").json() == {"boards": []}


def test_a_lock_file_that_cannot_be_used_stops_the_start(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    (data_dir / LOCK_FILE).mkdir(parents=True)  # a folder where the file goes
    before = sorted(p.name for p in data_dir.iterdir())
    refused = start_fails(base_env(KABAN_DATA_DIR=data_dir))
    assert refused.status != 0
    assert len(refused.stderr.strip().splitlines()) == 1
    assert str(data_dir / LOCK_FILE) in refused.stderr
    assert sorted(p.name for p in data_dir.iterdir()) == before
