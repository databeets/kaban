"""End-to-end MCP stdio protocol tests using the official `mcp==2.3.0` Python SDK.

Exercises `kaban mcp` against a real `kaban-server` in all three SDK protocol
modes (`auto` -> `2026-07-28`, pinned `2026-07-28`, and `legacy` -> `2025-11-25`)
plus malformed JSON-RPC error recovery.
"""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
from pathlib import Path
from typing import Any, Literal

import pytest
from mcp import Client, StdioServerParameters

from conftest import ServerHandle

SDK_TIMEOUT = 30.0
SdkMode = Literal["auto", "2026-07-28", "legacy"]


def _cli_bin(repo_root: Path) -> Path:
    cli_bin = repo_root / "cli" / ".venv" / "bin" / "kaban"
    if not cli_bin.is_file():
        pytest.fail(
            f"kaban CLI binary not found at {cli_bin}; run `uv sync` in cli/ first.",
            pytrace=False,
        )
    return cli_bin


def _mcp_env(server: ServerHandle) -> dict[str, str]:
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith("KABAN_") and k != "DATABEETS_CONFIG" and k != "VIRTUAL_ENV"
    }
    env.update(
        {
            "KABAN_NO_CONFIG": "1",
            "KABAN_URL": server.url,
            "KABAN_ACTOR": "agent:e2e",
            "KABAN_BOARD": "alpha",
        }
    )
    return env


@pytest.mark.parametrize(
    ("mode", "expected_version"),
    [
        pytest.param("auto", "2026-07-28", id="auto-discovery"),
        pytest.param("2026-07-28", "2026-07-28", id="pinned-modern"),
        pytest.param("legacy", "2025-11-25", id="legacy-handshake"),
    ],
)
def test_mcp_sdk_session_modes(
    kaban_server: ServerHandle,
    mode: SdkMode,
    expected_version: str,
) -> None:
    """Open an SDK session per mode, list tools/cards, and check 404 tool errors."""
    kaban_server.create_board("alpha", name="Alpha project")
    card_id: str = kaban_server.create_card("alpha", "MCP smoke card")["id"]

    cli_bin = _cli_bin(kaban_server.repo_root)
    params = StdioServerParameters(
        command=str(cli_bin),
        args=["mcp"],
        env=_mcp_env(kaban_server),
    )

    async def _run() -> dict[str, Any]:
        async with Client(params, mode=mode) as client:
            tools_result = await client.list_tools()
            listed = await client.call_tool("list_cards", {})
            missing = await client.call_tool("show_card", {"card": "task-999999"})
            return {
                "version": client.protocol_version,
                "tools": [tool.name for tool in tools_result.tools],
                "list_error": listed.is_error,
                "list_content": listed.structured_content,
                "show_error": missing.is_error,
                "show_content": missing.structured_content,
            }

    outcome = asyncio.run(asyncio.wait_for(_run(), timeout=SDK_TIMEOUT))

    assert outcome["version"] == expected_version
    assert "list_cards" in outcome["tools"]
    assert "show_card" in outcome["tools"]

    assert not outcome["list_error"]
    assert isinstance(outcome["list_content"], dict)
    cards = outcome["list_content"].get("cards")
    assert isinstance(cards, list)
    assert any(isinstance(c, dict) and c.get("id") == card_id for c in cards)

    assert outcome["show_error"] is True
    assert isinstance(outcome["show_content"], dict)
    assert outcome["show_content"].get("status") == 404


def test_malformed_jsonrpc_line_returns_null_id(kaban_server: ServerHandle) -> None:
    """Malformed JSON returns -32700 with `id: null` and keeps serving requests."""
    kaban_server.create_board("alpha")
    cli_bin = _cli_bin(kaban_server.repo_root)

    wire_input = (
        b"{not valid json\n"
        b'{"jsonrpc": "2.0", "id": 1, "method": "ping"}\n'
    )
    completed = subprocess.run(
        [str(cli_bin), "mcp"],
        input=wire_input,
        capture_output=True,
        env=_mcp_env(kaban_server),
        timeout=15.0,
        check=False,
    )

    stderr_text = completed.stderr.decode(errors="replace")
    assert completed.returncode == 0, (
        f"kaban mcp exited {completed.returncode}; stderr={stderr_text}"
    )
    lines = [line for line in completed.stdout.splitlines() if line.strip()]
    assert len(lines) == 2, f"expected 2 JSON-RPC responses, got {lines!r}"

    parse_err = json.loads(lines[0])
    assert parse_err.get("jsonrpc") == "2.0"
    assert "id" in parse_err and parse_err["id"] is None
    assert "result" not in parse_err
    assert isinstance(parse_err.get("error"), dict)
    assert parse_err["error"].get("code") == -32700

    ping_reply = json.loads(lines[1])
    assert ping_reply.get("jsonrpc") == "2.0"
    assert ping_reply.get("id") == 1
    assert "result" in ping_reply
