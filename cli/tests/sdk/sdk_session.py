"""Drive `kaban mcp` with the official MCP SDK client (an independent
implementation of the protocol), in one of its three modes.

Run by `tests/test_mcp_sdk.py` from a throwaway environment that holds the
SDK; pytest does not collect it, and the client project never depends on it.

    python -I sdk_session.py MODE STAND_IN_URL PROGRAM [ARGS...]

Prints one JSON line: the session's protocol version, the tool names, and
both calls' `is_error` and structured content, or the error raised.
"""

import json
import sys
from typing import Any

import anyio
from mcp import Client, MCPError, StdioServerParameters


async def session(mode: str, url: str, command: list[str]) -> dict[str, Any]:
    server = StdioServerParameters(
        command=command[0],
        args=command[1:],
        env={
            "KABAN_NO_CONFIG": "1",
            "KABAN_URL": url,
            "KABAN_BOARD": "alpha",
            "KABAN_ACTOR": "agent:sdk",
        },
    )
    report: dict[str, Any] = {"mode": mode}
    try:
        async with Client(server, mode=mode) as client:
            report["version"] = client.protocol_version
            listed = await client.list_tools()
            report["tools"] = [tool.name for tool in listed.tools]
            found = await client.call_tool("list_cards", {})
            report["list_cards"] = [found.is_error, found.structured_content]
            missing = await client.call_tool("show_card", {"card": "task-999999"})
            report["show_card"] = [missing.is_error, missing.structured_content]
    except MCPError as error:
        report["raised"] = f"MCPError {error.code}: {error.message}"
    return report


def main() -> None:
    mode, url, *command = sys.argv[1:]
    print(json.dumps(anyio.run(session, mode, url, command)))


if __name__ == "__main__":
    main()
