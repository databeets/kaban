"""The `mcp` command in the client's grammar (task 4.7)."""

import pytest

from tests.helpers import run


def test_kaban_help_names_mcp(capsys: pytest.CaptureFixture[str]) -> None:
    done = run(capsys, "--help")
    assert done.code == 0 and "  mcp " in done.out


def test_mcp_help(capsys: pytest.CaptureFixture[str]) -> None:
    done = run(capsys, "mcp", "--help")
    assert done.code == 0 and done.err == ""
    for words in ("--all-boards", "KABAN_CARD", "KABAN_RUN", "--card", "--run"):
        assert words in done.out


@pytest.mark.parametrize(
    "argv",
    [
        ("mcp", "--json", "--board", "alpha", "--actor", "a"),
        ("--json", "mcp", "--board", "alpha", "--actor", "a"),
        ("mcp", "--colour", "red", "--board", "alpha"),
        ("mcp", "--board", "alpha", "--all-boards", "--actor", "a"),
        ("mcp", "--actor", "a"),
        ("mcp", "--board", "a", "--actor", "a", "extra"),
    ],
)
def test_start_up_refusals_are_exit_2_with_nothing_on_standard_output(
    capsys: pytest.CaptureFixture[str], argv: tuple[str, ...]
) -> None:
    done = run(capsys, *argv, url="http://127.0.0.1:9")
    assert (done.code, done.out) == (2, "")
    assert done.err.count("\n") == 1
