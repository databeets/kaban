import tomllib
from pathlib import Path

PYPROJECT = Path(__file__).parent.parent / "pyproject.toml"


def test_server_provides_only_kaban_server() -> None:
    # The plain name `kaban` belongs to the command-line client in `cli/`;
    # an old start line must fail rather than start a server.
    project = tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))["project"]
    assert set(project["scripts"]) == {"kaban-server"}
    assert project["name"] == "kaban-server"
    assert project["version"] == "0.2.0"
