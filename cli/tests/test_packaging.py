import tomllib
from pathlib import Path

PYPROJECT = Path(__file__).parent.parent / "pyproject.toml"


def test_client_provides_only_kaban() -> None:
    # `kaban` is the client's name; the server's command is `kaban-server`.
    project = tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))["project"]
    assert set(project["scripts"]) == {"kaban"}


def test_client_has_no_runtime_dependencies() -> None:
    project = tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))["project"]
    assert project["dependencies"] == []
