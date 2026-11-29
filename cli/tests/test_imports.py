"""Keeps "HTTP only" structural: the client cannot reach into the server."""

import ast
from pathlib import Path

SRC = Path(__file__).parent.parent / "src"
FORBIDDEN = {"kaban", "fastapi", "starlette", "uvicorn", "pydantic", "httpx"}


def imported_modules(path: Path) -> set[str]:
    """Top-level names of every module a file imports (absolute imports only)."""
    names: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            names.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            names.add(node.module.split(".")[0])
    return names


def test_sources_are_found() -> None:
    assert list((SRC / "kaban_client").glob("*.py"))
    assert list((SRC / "kaban_cli").glob("*.py"))


def test_no_module_imports_the_server_or_its_libraries() -> None:
    for path in SRC.rglob("*.py"):
        assert imported_modules(path) & FORBIDDEN == set(), path.name


def test_the_core_does_not_import_the_command_line() -> None:
    for path in (SRC / "kaban_client").glob("*.py"):
        assert "kaban_cli" not in imported_modules(path), path.name


def test_the_core_imports_neither_the_command_line_nor_the_mcp_program() -> None:
    for path in (SRC / "kaban_client").glob("*.py"):
        assert {"kaban_cli", "kaban_mcp"} & imported_modules(path) == set(), path.name


def test_the_mcp_program_does_no_argument_parsing_or_printing() -> None:
    files = list((SRC / "kaban_mcp").glob("*.py"))
    assert files
    for path in files:
        text = path.read_text(encoding="utf-8")
        assert "argparse" not in imported_modules(path), path.name
        assert "kaban_cli.output" not in text and "kaban_cli.commands" not in text


def test_the_mcp_program_never_reads_the_event_stream() -> None:
    # No tool waits on events (proposal item 22), so a `stream.ping` can reach
    # none of them: no module opens the stream or imports its reader.
    for path in (SRC / "kaban_mcp").glob("*.py"):
        text = path.read_text(encoding="utf-8")
        assert "open_stream" not in text and "events/stream" not in text, path.name
        assert "kaban_client.stream" not in imported_names(path), path.name


def imported_names(path: Path) -> set[str]:
    names: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module)
        elif isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
    return names
