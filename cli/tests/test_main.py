"""Help, usage errors, error output and exit codes."""

import json
from collections.abc import Callable

import pytest

from tests.helpers import Run, run
from tests.standin import Reply, StandIn

MakeStandIn = Callable[..., StandIn]

COMMANDS = [
    "board list",
    "board create",
    "board rename",
    "card list",
    "card show",
    "card add",
    "card edit",
    "card move",
    "card wait",
    "watch",
]


def test_help_names_every_command(capsys: pytest.CaptureFixture[str]) -> None:
    result = run(capsys, "--help")
    assert result.code == 0
    assert all(command in result.out for command in COMMANDS)


def test_a_command_help_exits_0(capsys: pytest.CaptureFixture[str]) -> None:
    result = run(capsys, "card", "add", "--help")
    assert result.code == 0
    assert "--depends-on" in result.out


def test_no_command_is_usage_naming_the_server_command(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(200, {"boards": []}))
    result = run(capsys, url=server.url)
    assert (result.code, result.out) == (2, "")
    assert "kaban-server" in result.err
    assert all(command in result.err for command in COMMANDS)
    assert server.seen == []


def test_no_command_as_json(capsys: pytest.CaptureFixture[str]) -> None:
    result = run(capsys, "--json")
    assert result.code == 2
    error = json.loads(result.err)
    assert error["status"] is None and "kaban-server" in error["error"]


@pytest.mark.parametrize(
    "argv",
    [
        ("card", "delete", "task-0001"),
        ("board",),
        ("frobnicate",),
        ("card", "add", "A", "--colour", "red"),
        ("card", "add", "A", "--imp", "2"),  # no abbreviations
        ("board", "list", "extra"),
    ],
)
def test_unknown_commands_and_options_are_usage_errors_with_no_request(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn, argv: tuple[str, ...]
) -> None:
    server = stand_in(Reply(200, {"boards": [], "cards": []}))
    result = run(
        capsys, *argv, url=server.url, env={"KABAN_ACTOR": "x", "KABAN_BOARD": "alpha"}
    )
    assert (result.code, result.out) == (2, "")
    assert result.err.startswith("kaban: ")
    assert server.seen == []


def test_usage_error_as_json_has_null_status(
    capsys: pytest.CaptureFixture[str],
) -> None:
    result = run(capsys, "card", "delete", "x", "--json")
    assert result.code == 2
    error = json.loads(result.err)
    assert error["status"] is None and error["error"]


def test_settings_flags_work_before_and_after_the_command(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(200, {"boards": []}))
    before = run(capsys, "--json", "--url", server.url, "board", "list")
    after = run(capsys, "board", "list", "--json", "--url", server.url)
    assert before == after == Run(0, '{"boards":[]}\n', "")


@pytest.mark.parametrize(
    ("reply", "code"),
    [
        (Reply(400, {"error": "bad"}), 1),
        (Reply(405, {"error": "bad"}), 1),
        (Reply(421, {"error": "wrong host"}), 1),
        (Reply(404, {"error": "no such thing"}), 4),
        (Reply(409, {"error": "exists"}), 5),
        (Reply(500, {"error": "internal error"}), 6),
        (Reply(302, "", headers={"Location": "http://127.0.0.1:1/"}), 6),
        (Reply(200, "<html></html>", content_type="text/html"), 6),
    ],
)
def test_exit_codes_and_the_servers_text_on_stderr(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn, reply: Reply, code: int
) -> None:
    server = stand_in(reply)
    result = run(capsys, "board", "list", url=server.url)
    assert (result.code, result.out) == (code, "")
    if isinstance(reply.body, dict) and code in (1, 4, 5):
        assert result.err == f"kaban: {reply.body['error']}\n"


def test_refusal_as_json_has_status_and_the_servers_text(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(409, {"error": "board alpha exists"}))
    result = run(capsys, "board", "list", "--json", url=server.url)
    assert result.out == ""
    assert json.loads(result.err) == {"error": "board alpha exists", "status": 409}
    assert result.err.count("\n") == 1


def test_unreachable_is_exit_3_naming_the_address(
    capsys: pytest.CaptureFixture[str], closed_port: int
) -> None:
    result = run(capsys, "board", "list", url=f"http://127.0.0.1:{closed_port}")
    assert (result.code, result.out) == (3, "")
    assert f"127.0.0.1:{closed_port}" in result.err


def test_unreachable_as_json_has_null_status(
    capsys: pytest.CaptureFixture[str], closed_port: int
) -> None:
    result = run(
        capsys, "board", "list", "--json", url=f"http://127.0.0.1:{closed_port}"
    )
    error = json.loads(result.err)
    assert result.code == 3 and error["status"] is None and error["error"]
