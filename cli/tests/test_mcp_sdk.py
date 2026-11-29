"""`kaban mcp` driven by the official MCP SDK client in its three modes
(task 5.3, "An independent client" in the `mcp-server` spec).

The SDK runs from a throwaway environment that `uv` makes outside the project,
so neither `pyproject.toml` nor `uv.lock` changes. Fetching it needs the
network, so the check runs only when `MCP_SDK_CHECK=1` is set; it is skipped
with that reason otherwise, and when `uv` cannot fetch the package.
"""

import json
import os
import shutil
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

import pytest

from tests.standin import Reply, Seen, StandIn

MakeStandIn = Callable[..., StandIn]
SCRIPT = Path(__file__).parent / "sdk" / "sdk_session.py"
CLI = Path(__file__).parent.parent
UV_ENV = [
    "uv",
    "run",
    "--isolated",
    "--no-project",
    "--exclude-newer",
    "2026-11-13T00:00:00Z",
    "--with",
    "mcp==2.3.0",
    "python",
    "-I",
]
CARD = {
    "id": "task-0001",
    "board": "alpha",
    "lane": "inbox",
    "title": "A",
    "revision": 1,
}


def test_the_sdk_is_no_dependency_of_the_client() -> None:
    for name in ("pyproject.toml", "uv.lock"):
        text = (CLI / name).read_text(encoding="utf-8")
        assert '"mcp' not in text and 'name = "mcp"' not in text, name


@pytest.mark.skipif(
    os.environ.get("MCP_SDK_CHECK") != "1",
    reason="set MCP_SDK_CHECK=1 to fetch the MCP SDK (network) and run this check",
)
@pytest.mark.skipif(shutil.which("uv") is None, reason="uv is not on the PATH")
@pytest.mark.parametrize(
    ("mode", "version"),
    [("auto", "2026-07-28"), ("2026-07-28", "2026-07-28"), ("legacy", "2025-11-25")],
)
def test_an_independent_client(stand_in: MakeStandIn, mode: str, version: str) -> None:
    def handle(seen: Seen) -> Reply:
        if seen.target == "/api/v1/boards/alpha/cards":
            return Reply(200, {"cards": [CARD]})
        return Reply(404, {"error": "no such card"})

    stand = stand_in(handle)
    done = subprocess.run(
        [
            *UV_ENV,
            str(SCRIPT),
            mode,
            stand.url,
            sys.executable,
            "-m",
            "kaban_cli",
            "mcp",
        ],
        capture_output=True,
        text=True,
        timeout=300,
        cwd=SCRIPT.parent,
    )
    if done.returncode != 0 and "mcp" in done.stderr and "No solution" in done.stderr:
        pytest.skip(f"uv could not fetch the MCP SDK: {done.stderr.strip()[-200:]}")
    assert done.returncode == 0, done.stderr
    report = json.loads(done.stdout.splitlines()[-1])
    assert "raised" not in report, report
    assert report["version"] == version
    assert "show_card" in report["tools"]
    found_error, found = report["list_cards"]
    assert found_error is False and found["cards"][0]["id"] == "task-0001"
    missing_error, missing = report["show_card"]
    assert missing_error is True and missing["status"] == 404
