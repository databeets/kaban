import tomllib
from pathlib import Path

PYPROJECT = Path(__file__).parent.parent / "pyproject.toml"


def test_client_provides_only_kaban() -> None:
    # `kaban` is the client's name; the server's command is `kaban-server`.
    project = tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))["project"]
    assert set(project["scripts"]) == {"kaban"}
    assert project["version"] == "0.3.1"


def test_client_has_exactly_one_runtime_dependency() -> None:
    # The YAML reader of the workflow file, pinned exactly (design decision 3).
    project = tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))["project"]
    assert project["dependencies"] == ["pyyaml==6.0.3"]
