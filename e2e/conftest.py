"""Fixtures for the Kaban end-to-end smoke suite.

Starts the real `kaban-server` binary on an ephemeral loopback port backed by a
fresh temporary `KABAN_DATA_DIR` and the built web app in `web/dist/`, and
provides an isolated Playwright browser page that fails on JS runtime errors.
"""

from __future__ import annotations

import os
import signal
import socket
import subprocess
import time
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
import pytest
from playwright.sync_api import Browser, ConsoleMessage, Page, sync_playwright

REPO_ROOT = Path(__file__).resolve().parents[1]
VALID_BROWSERS = ("chromium", "webkit")
SERVER_START_TIMEOUT = 15.0
SERVER_STOP_TIMEOUT = 5.0


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        "--browser",
        action="store",
        default=None,
        choices=VALID_BROWSERS,
        help="Playwright browser engine for web smoke tests (default: chromium).",
    )


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        port: int = sock.getsockname()[1]
        return port


def _clean_env(extra: dict[str, str]) -> dict[str, str]:
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith("KABAN_") and k != "DATABEETS_CONFIG" and k != "VIRTUAL_ENV"
    }
    env["KABAN_NO_CONFIG"] = "1"
    env.update(extra)
    return env


def _read_log_tail(log_path: Path, max_chars: int = 3000) -> str:
    if not log_path.exists():
        return "<no server log>"
    text = log_path.read_text(encoding="utf-8", errors="replace")
    return text[-max_chars:] if len(text) > max_chars else text


@dataclass(frozen=True)
class ServerHandle:
    """Handle to a running `kaban-server` instance for one test."""

    url: str
    port: int
    data_dir: Path
    repo_root: Path
    client: httpx.Client

    def create_board(
        self,
        key: str,
        name: str | None = None,
        actor: str = "owner",
        workflow: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "key": key,
            "name": name or f"{key.capitalize()} project",
            "actor": actor,
        }
        if workflow is not None:
            payload["workflow"] = workflow
        resp = self.client.post("/api/v1/boards", json=payload)
        assert resp.status_code == 201, (
            f"create_board({key!r}) failed: {resp.status_code} {resp.text}"
        )
        data: dict[str, Any] = resp.json()
        return data

    def create_card(
        self, board: str, title: str, actor: str = "owner", **fields: Any
    ) -> dict[str, Any]:
        payload = {"title": title, "actor": actor, **fields}
        resp = self.client.post(f"/api/v1/boards/{board}/cards", json=payload)
        assert resp.status_code == 201, (
            f"create_card({board!r}, {title!r}) failed: {resp.status_code} {resp.text}"
        )
        data: dict[str, Any] = resp.json()
        return data

    def move_card(
        self, board: str, card_id: str, lane: str, actor: str = "owner"
    ) -> dict[str, Any]:
        resp = self.client.post(
            f"/api/v1/boards/{board}/cards/{card_id}/move",
            json={"lane": lane, "actor": actor},
        )
        assert resp.status_code == 200, (
            f"move_card({board!r}, {card_id!r}, {lane!r}) failed: "
            f"{resp.status_code} {resp.text}"
        )
        data: dict[str, Any] = resp.json()
        return data

    def get_card(self, board: str, card_id: str) -> dict[str, Any]:
        resp = self.client.get(f"/api/v1/boards/{board}/cards/{card_id}")
        assert resp.status_code == 200, (
            f"get_card({board!r}, {card_id!r}) failed: {resp.status_code} {resp.text}"
        )
        data: dict[str, Any] = resp.json()
        return data

    def list_cards(self, board: str, lane: str | None = None) -> list[dict[str, Any]]:
        params = {"lane": lane} if lane is not None else None
        resp = self.client.get(f"/api/v1/boards/{board}/cards", params=params)
        assert resp.status_code == 200, (
            f"list_cards({board!r}) failed: {resp.status_code} {resp.text}"
        )
        cards: list[dict[str, Any]] = resp.json()["cards"]
        return cards

    def claim_run(
        self,
        board: str,
        card_id: str,
        lane_revision: int,
        actor: str = "dispatcher",
    ) -> dict[str, Any]:
        resp = self.client.post(
            f"/api/v1/boards/{board}/cards/{card_id}/runs",
            json={"actor": actor, "lane_revision": lane_revision},
        )
        assert resp.status_code == 201, (
            f"claim_run({board!r}, {card_id!r}) failed: {resp.status_code} {resp.text}"
        )
        data: dict[str, Any] = resp.json()
        return data

    def set_eta(
        self,
        board: str,
        card_id: str,
        *,
        eta: str | None = None,
        eta_status: str | None = None,
        eta_note: str | None = None,
        actor: str = "dispatcher",
    ) -> dict[str, Any]:
        resp = self.client.put(
            f"/api/v1/boards/{board}/cards/{card_id}/eta",
            json={
                "actor": actor,
                "eta": eta,
                "eta_status": eta_status,
                "eta_note": eta_note,
            },
        )
        assert resp.status_code == 200, (
            f"set_eta({board!r}, {card_id!r}) failed: {resp.status_code} {resp.text}"
        )
        data: dict[str, Any] = resp.json()
        return data

    def report_run(
        self,
        board: str,
        card_id: str,
        run_id: str,
        state: str,
        actor: str = "owner",
    ) -> dict[str, Any]:
        resp = self.client.post(
            f"/api/v1/boards/{board}/cards/{card_id}/runs/{run_id}/report",
            json={"actor": actor, "state": state},
        )
        assert resp.status_code == 200, (
            f"report_run({board!r}, {card_id!r}, {run_id!r}) failed: "
            f"{resp.status_code} {resp.text}"
        )
        data: dict[str, Any] = resp.json()
        return data


def _terminate_process(proc: subprocess.Popen[bytes]) -> None:
    if proc.poll() is not None:
        return
    try:
        os.killpg(proc.pid, signal.SIGTERM)
    except ProcessLookupError:
        return
    try:
        proc.wait(timeout=SERVER_STOP_TIMEOUT)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            return
        proc.wait(timeout=SERVER_STOP_TIMEOUT)


@pytest.fixture
def kaban_server(tmp_path: Path) -> Iterator[ServerHandle]:
    """Run a fresh `kaban-server` on 127.0.0.1 with empty data dir and `web/dist/`."""
    server_bin = REPO_ROOT / "server" / ".venv" / "bin" / "kaban-server"
    if not server_bin.is_file():
        pytest.fail(
            f"kaban-server binary not found at {server_bin}; "
            "run `uv sync` in server/ first.",
            pytrace=False,
        )

    web_dir = REPO_ROOT / "web" / "dist"
    if not (web_dir / "index.html").is_file():
        pytest.fail(
            f"Built web app not found at {web_dir / 'index.html'}; "
            "run `npm run build` in web/ first.",
            pytrace=False,
        )

    data_dir = tmp_path / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    log_path = tmp_path / "kaban-server.log"
    port = _free_port()
    url = f"http://127.0.0.1:{port}"

    env = _clean_env(
        {
            "KABAN_DATA_DIR": str(data_dir),
            "KABAN_PORT": str(port),
            "KABAN_WEB_DIR": str(web_dir),
        }
    )

    with log_path.open("wb") as log_file:
        proc = subprocess.Popen(
            [str(server_bin)],
            cwd=REPO_ROOT,
            env=env,
            stdout=log_file,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            start_new_session=True,
        )

    client = httpx.Client(base_url=url, trust_env=False, timeout=10.0)
    try:
        deadline = time.monotonic() + SERVER_START_TIMEOUT
        last_error = "no response"
        while time.monotonic() < deadline:
            if proc.poll() is not None:
                pytest.fail(
                    f"kaban-server exited early with status {proc.returncode}.\n"
                    f"--- server log ---\n{_read_log_tail(log_path)}",
                    pytrace=False,
                )
            try:
                resp = client.get("/api/v1/boards", timeout=0.5)
                if resp.status_code == 200:
                    break
                last_error = f"HTTP {resp.status_code}: {resp.text[:200]}"
            except httpx.HTTPError as exc:
                last_error = f"{type(exc).__name__}: {exc}"
            time.sleep(0.1)
        else:
            pytest.fail(
                f"kaban-server not ready at {url} within {SERVER_START_TIMEOUT}s "
                f"({last_error}).\n--- server log ---\n{_read_log_tail(log_path)}",
                pytrace=False,
            )

        yield ServerHandle(
            url=url,
            port=port,
            data_dir=data_dir,
            repo_root=REPO_ROOT,
            client=client,
        )
    finally:
        client.close()
        _terminate_process(proc)


@pytest.fixture(scope="session")
def browser_name(request: pytest.FixtureRequest) -> str:
    cli_choice = request.config.getoption("--browser")
    env_choice = os.environ.get("KABAN_E2E_BROWSER", "chromium").strip().lower()
    chosen = cli_choice or env_choice
    if chosen not in VALID_BROWSERS:
        valid = ", ".join(VALID_BROWSERS)
        raise pytest.UsageError(
            f"Unsupported browser {chosen!r}; expected one of {valid}."
        )
    return str(chosen)


@pytest.fixture(scope="session")
def browser(browser_name: str) -> Iterator[Browser]:
    with sync_playwright() as pw:
        launcher = getattr(pw, browser_name)
        launched = launcher.launch(headless=True)
        try:
            yield launched
        finally:
            launched.close()


@pytest.fixture
def page(browser: Browser) -> Iterator[Page]:
    """Fresh isolated browser page; fails if any console or page error occurs."""
    context = browser.new_context(viewport={"width": 1440, "height": 900})
    context.set_default_timeout(10_000)
    page_obj = context.new_page()

    console_errors: list[str] = []
    page_errors: list[str] = []

    def _on_console(msg: ConsoleMessage) -> None:
        if msg.type == "error":
            console_errors.append(msg.text)

    def _on_page_error(exc: Exception) -> None:
        page_errors.append(str(exc))

    page_obj.on("console", _on_console)
    page_obj.on("pageerror", _on_page_error)

    try:
        yield page_obj
    finally:
        context.close()

    assert not console_errors, f"Unexpected browser console errors: {console_errors}"
    assert not page_errors, f"Unexpected uncaught page errors: {page_errors}"
