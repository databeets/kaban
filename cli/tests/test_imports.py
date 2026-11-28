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
