"""A real Kaban server and a real `kaban mcp` process for the end-to-end
tests of the MCP program. The server is started as its own executable, so
the process id held is the server's; nothing is imported from the server."""

import json
import os
import queue
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from collections import deque
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest
import yaml

from tests.mcphelp import MODERN_META
from tests.test_end_to_end import SERVER_PROJECT, free_port

EXAMPLES = Path(__file__).parent.parent.parent / "examples" / "workflows"

needs_uv = pytest.mark.skipif(
    shutil.which("uv") is None,
    reason="uv is not on the PATH, so the server cannot start",
)


def clean_env(**settings: str) -> dict[str, str]:
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith("KABAN_") and k != "DATABEETS_CONFIG"
    }
    return {**env, "KABAN_NO_CONFIG": "1", **settings}


def server_command() -> list[str]:
    """The server's own executable, from its project's environment."""
    done = subprocess.run(
        [
            "uv",
            "run",
            "--project",
            str(SERVER_PROJECT),
            "python",
            "-c",
            "import sys; print(sys.executable)",
        ],
        capture_output=True,
        text=True,
        timeout=120,
        check=True,
    )
    return [str(Path(done.stdout.strip()).parent / "kaban-server")]


def add_token(tokens_file: Path, actor: str) -> str:
    done = subprocess.run(
        [*server_command(), "token", "add", actor],
        env=clean_env(KABAN_TOKENS_FILE=str(tokens_file)),
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
    )
    return done.stdout.removesuffix("\n")


@contextmanager
def kaban_server(data: Path, tokens_file: Path | None = None) -> Iterator[str]:
    port = free_port()
    settings = {"KABAN_DATA_DIR": str(data), "KABAN_PORT": str(port)}
    if tokens_file is not None:
        settings["KABAN_TOKENS_FILE"] = str(tokens_file)
    process = subprocess.Popen(
        server_command(),
        env=clean_env(**settings),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    url = f"http://127.0.0.1:{port}"
    try:
        deadline = time.monotonic() + 60
        while True:
            try:
                urllib.request.urlopen(f"{url}/api/v1/boards", timeout=2).close()
                break
            except urllib.error.URLError, OSError:
                assert process.poll() is None, "the server exited"
                assert time.monotonic() < deadline, "the server did not start"
                time.sleep(0.2)
        yield url
    finally:
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=10)


class Api:
    """The API straight over HTTP, for setting up and for comparing."""

    def __init__(self, url: str, token: str | None = None) -> None:
        self.url = url
        self.token = token

    def send(
        self, method: str, path: str, body: Any = None, token: str | None = None
    ) -> tuple[int, Any]:
        data = None if body is None else json.dumps(body).encode("utf-8")
        request = urllib.request.Request(
            f"{self.url}/api/v1{path}", data=data, method=method
        )
        if data is not None:
            request.add_header("Content-Type", "application/json")
        given = token or self.token
        if given is not None:
            request.add_header("Authorization", f"Bearer {given}")
        try:
            with urllib.request.urlopen(request, timeout=10) as answer:
                return answer.status, json.load(answer)
        except urllib.error.HTTPError as error:
            return error.code, json.load(error)

    def get(self, path: str) -> Any:
        status, body = self.send("GET", path)
        assert status == 200, (path, body)
        return body

    def ok(self, method: str, path: str, body: Any, token: str | None = None) -> Any:
        status, answer = self.send(method, path, body, token)
        assert status in (200, 201), (path, status, answer)
        return answer

    def board(self, key: str, example: str | None = None, **actor: str) -> None:
        body: dict[str, Any] = {"key": key, "name": key.title(), **actor}
        if example is not None:
            text = (EXAMPLES / f"{example}.yaml").read_text(encoding="utf-8")
            body["workflow"] = yaml.safe_load(text)
        self.ok("POST", "/boards", body)

    def card(self, board: str, title: str, **actor: str) -> dict[str, Any]:
        found: dict[str, Any] = self.ok(
            "POST", f"/boards/{board}/cards", {"title": title, **actor}
        )
        return found

    def move(self, board: str, card: str, lane: str, **actor: str) -> dict[str, Any]:
        found: dict[str, Any] = self.ok(
            "POST", f"/boards/{board}/cards/{card}/move", {"lane": lane, **actor}
        )
        return found


class Mcp:
    """A `kaban mcp` process driven line by line, with a time limit on every
    read."""

    def __init__(self, url: str, *argv: str, **settings: str) -> None:
        env = clean_env(KABAN_URL=url, **settings)
        for name, value in list(env.items()):
            if value == "<unset>":
                del env[name]
        self.process = subprocess.Popen(
            [sys.executable, "-m", "kaban_cli", "mcp", *argv],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=env,
        )
        self.lines: queue.Queue[bytes] = queue.Queue()
        self.raw: list[bytes] = []
        self._next = 0
        self._calls: deque[float] = deque(maxlen=10)
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self) -> None:
        assert self.process.stdout is not None
        for item in self.process.stdout:
            self.raw.append(item)
            self.lines.put(item)

    def send(self, message: Any) -> dict[str, Any]:
        assert self.process.stdin is not None
        self.process.stdin.write(json.dumps(message).encode("utf-8") + b"\n")
        self.process.stdin.flush()
        answer: dict[str, Any] = json.loads(self.lines.get(timeout=20))
        return answer

    def request(self, method: str, **params: Any) -> dict[str, Any]:
        self._next += 1
        return self.send(
            {
                "jsonrpc": "2.0",
                "id": self._next,
                "method": method,
                "params": {**params, "_meta": MODERN_META},
            }
        )

    def call(self, name: str, **arguments: Any) -> dict[str, Any]:
        # A harness within the program's rate limit of 10 calls a second,
        # counted from each answer, which comes after the program started it.
        if len(self._calls) == 10:
            time.sleep(max(0.0, self._calls[0] + 1.05 - time.monotonic()))
        found: dict[str, Any] = self.request(
            "tools/call", name=name, arguments=arguments
        )["result"]
        self._calls.append(time.monotonic())
        assert json.loads(found["content"][0]["text"]) == found["structuredContent"]
        return found

    def ok(self, name: str, **arguments: Any) -> Any:
        found = self.call(name, **arguments)
        assert found["isError"] is False, found
        return found["structuredContent"]

    def refused(self, name: str, **arguments: Any) -> dict[str, Any]:
        found = self.call(name, **arguments)
        assert found["isError"] is True, found
        error: dict[str, Any] = found["structuredContent"]
        return error

    def close(self) -> tuple[int, bytes, bytes]:
        """End the input; the exit status, all of standard output and error."""
        assert self.process.stdin is not None and self.process.stderr is not None
        self.process.stdin.close()
        code = self.process.wait(timeout=10)
        err = self.process.stderr.read()
        self.process.stderr.close()
        time.sleep(0.05)
        if self.process.stdout is not None:
            self.process.stdout.close()
        return code, b"".join(self.raw), err

    def __enter__(self) -> Mcp:
        return self

    def __exit__(self, *_exc: object) -> None:
        if self.process.poll() is None:
            self.process.kill()
            self.process.wait(timeout=10)
        for stream in (self.process.stdin, self.process.stdout, self.process.stderr):
            if stream is not None and not stream.closed:
                stream.close()


def protocol_only(out: bytes) -> None:
    """Every line of standard output is one JSON-RPC message."""
    for item in out.split(b"\n")[:-1]:
        assert json.loads(item)["jsonrpc"] == "2.0"
    assert out.endswith(b"\n") or out == b""
