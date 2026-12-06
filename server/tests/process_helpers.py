"""Running `kaban-server` and its token commands as real processes."""

import os
import re
import socket
import subprocess
import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

import httpx

# The console script installed next to this interpreter, as the README starts it.
SERVER_COMMAND = [str(Path(sys.executable).parent / "kaban-server")]
HEX_RUN = re.compile(r"[0-9a-fA-F]{64}")


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port: int = sock.getsockname()[1]
        return port


def listening(port: int) -> bool:
    with socket.socket() as sock:
        return sock.connect_ex(("127.0.0.1", port)) == 0


def base_env(**settings: str | Path) -> dict[str, str]:
    """The environment without any Kaban setting, plus the given ones."""
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith("KABAN_") and k != "DATABEETS_CONFIG"
    }
    env["KABAN_NO_CONFIG"] = "1"
    env.update({key: str(value) for key, value in settings.items()})
    return env


@dataclass
class Result:
    status: int
    stdout: str
    stderr: str


def run_server_command(
    arguments: list[str], env: dict[str, str], cwd: Path | None = None
) -> Result:
    """Run `kaban-server <arguments>` to its end (10 seconds at most)."""
    done = subprocess.run(
        [*SERVER_COMMAND, *arguments],
        env=env,
        cwd=cwd,
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    return Result(done.returncode, done.stdout, done.stderr)


def token_command(tokens_file: Path, *arguments: str) -> Result:
    return run_server_command(
        ["token", *arguments], base_env(KABAN_TOKENS_FILE=tokens_file)
    )


def add_token(tokens_file: Path, actor: str) -> str:
    result = token_command(tokens_file, "add", actor)
    assert result.status == 0, result.stderr
    return result.stdout.removesuffix("\n")


@dataclass
class Server:
    url: str
    port: int
    process: subprocess.Popen[bytes]
    stdout_path: Path
    stderr_path: Path

    def output(self) -> str:
        return self.stdout_path.read_text() + self.stderr_path.read_text()


@contextmanager
def running_server(
    folder: Path, env: dict[str, str], cwd: Path | None = None
) -> Iterator[Server]:
    """Start the server, wait until it answers, and stop it by its process id."""
    port = free_port()
    stdout_path, stderr_path = folder / "server.out", folder / "server.err"
    with stdout_path.open("wb") as out, stderr_path.open("wb") as err:
        process = subprocess.Popen(
            SERVER_COMMAND,
            env={"KABAN_NO_CONFIG": "1", **env, "KABAN_PORT": str(port)},
            cwd=cwd,
            stdout=out,
            stderr=err,
        )
    server = Server(f"http://127.0.0.1:{port}", port, process, stdout_path, stderr_path)
    try:
        deadline = time.monotonic() + 10
        while True:
            assert process.poll() is None, server.output()
            try:
                httpx.get(f"{server.url}/api/v1/boards", timeout=1)
                break
            except httpx.TransportError:
                assert time.monotonic() < deadline, "the server did not start"
                time.sleep(0.05)
        yield server
    finally:
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=10)


def start_fails(env: dict[str, str], cwd: Path | None = None) -> Result:
    """Start the server where it must refuse; check that it never listened."""
    port = free_port()
    result = run_server_command(
        [], {"KABAN_NO_CONFIG": "1", **env, "KABAN_PORT": str(port)}, cwd
    )
    assert not listening(port)
    return result


def mode_of(path: Path) -> int:
    return path.stat().st_mode & 0o7777
