"""`card list`, `card move` and `card add` through `main()`."""

import io
import json
from collections.abc import Callable
from pathlib import Path

import pytest

from tests.helpers import card, run
from tests.standin import Reply, StandIn

MakeStandIn = Callable[..., StandIn]

ENV = {"KABAN_BOARD": "alpha", "KABAN_ACTOR": "agent:test"}


def test_card_list_text_follows_the_apis_order(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    cards = [
        card("task-0002", "propose", "Second"),
        card("task-0001", "inbox", "First"),
    ]
    server = stand_in(Reply(200, {"cards": cards}))
    result = run(capsys, "card", "list", url=server.url, env=ENV)
    assert result.code == 0 and result.err == ""
    assert result.out == "task-0002\tpropose\tSecond\ntask-0001\tinbox\tFirst\n"
    assert server.seen[0].target == "/api/v1/boards/alpha/cards"


def test_card_list_lane_is_normalised_and_sent_as_a_filter(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    body = {"cards": [card(lane="needs-input")]}
    server = stand_in(Reply(200, body))
    result = run(
        capsys,
        "card",
        "list",
        "--lane",
        "Needs_Input",
        "--json",
        url=server.url,
        env=ENV,
    )
    assert json.loads(result.out) == body
    assert server.seen[0].target == "/api/v1/boards/alpha/cards?lane=needs-input"


def test_card_list_with_no_cards_prints_nothing(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(200, {"cards": []}))
    result = run(capsys, "card", "list", url=server.url, env=ENV)
    assert (result.code, result.out, result.err) == (0, "", "")


def test_card_list_board_flag_wins_and_needs_no_actor(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(200, {"cards": []}))
    run(
        capsys,
        "card",
        "list",
        "-b",
        "beta",
        url=server.url,
        env={"KABAN_BOARD": "alpha"},
    )
    assert server.seen[0].target == "/api/v1/boards/beta/cards"


@pytest.mark.parametrize(
    "argv",
    [
        ("card", "list"),
        ("card", "add", "A"),
        ("card", "move", "task-0001", "propose"),
    ],
)
def test_card_commands_without_a_board_send_nothing(
    capsys: pytest.CaptureFixture[str],
    stand_in: MakeStandIn,
    argv: tuple[str, ...],
) -> None:
    server = stand_in(Reply(200, {"cards": []}))
    result = run(capsys, *argv, url=server.url, env={"KABAN_ACTOR": "x"})
    assert (result.code, result.out) == (2, "") and result.err
    assert server.seen == []


def test_unknown_board_is_exit_4(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(404, {"error": "no such board"}))
    result = run(capsys, "card", "list", "--board", "nosuch", url=server.url)
    assert (result.code, result.out) == (4, "")
    assert "no such board" in result.err


def test_card_move_sends_the_lane_normalised_and_the_actor(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(200, card(lane="needs-input", revision=2)))
    result = run(
        capsys, "card", "move", "task-0001", "Needs input", url=server.url, env=ENV
    )
    assert (result.code, result.err) == (0, "")
    assert result.out == "task-0001\tneeds-input\trevision 2\n"
    (seen,) = server.seen
    assert seen.target == "/api/v1/boards/alpha/cards/task-0001/move"
    assert seen.json() == {"lane": "needs-input", "actor": "agent:test"}


def test_card_move_json_is_the_body(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    moved = card(lane="verify", revision=2)
    server = stand_in(Reply(200, moved))
    result = run(
        capsys, "card", "move", "task-0001", "VERIFY", "--json", url=server.url, env=ENV
    )
    assert json.loads(result.out) == moved


def test_card_move_without_an_actor_defaults_to_owner(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(200, card()))
    result = run(
        capsys,
        "card",
        "move",
        "task-0001",
        "propose",
        url=server.url,
        env={"KABAN_BOARD": "alpha"},
    )
    assert result.code == 0
    assert server.seen[0].json() == {"lane": "propose", "actor": "owner"}


def test_card_move_with_empty_actor_flag_sends_nothing(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(200, card()))
    result = run(
        capsys,
        "card",
        "move",
        "task-0001",
        "propose",
        "--actor",
        "",
        url=server.url,
        env={"KABAN_BOARD": "alpha"},
    )
    assert result.code == 2 and server.seen == []


@pytest.mark.parametrize(
    ("status", "message", "code"),
    [(404, "no such card", 4), (400, "unknown lane", 1)],
)
def test_card_move_refusals_pass_the_servers_text_on(
    capsys: pytest.CaptureFixture[str],
    stand_in: MakeStandIn,
    status: int,
    message: str,
    code: int,
) -> None:
    server = stand_in(Reply(status, {"error": message}))
    result = run(capsys, "card", "move", "task-9", "done", url=server.url, env=ENV)
    assert (result.code, result.out) == (code, "")
    assert result.err == f"kaban: {message}\n"


# card add


def added(server: StandIn) -> dict[str, object]:
    (seen,) = server.seen
    assert seen.target == "/api/v1/boards/alpha/cards"
    body: dict[str, object] = seen.json()
    return body


def test_card_add_sends_only_the_title_and_actor(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(201, card(title="Fix the login page")))
    result = run(capsys, "card", "add", "Fix the login page", url=server.url, env=ENV)
    assert (result.code, result.err) == (0, "")
    assert result.out.startswith("task-0001\t")
    assert result.out == "task-0001\tinbox\tFix the login page\n"
    assert added(server) == {"title": "Fix the login page", "actor": "agent:test"}


def test_card_add_json_is_the_body(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    created = card(title="A")
    server = stand_in(Reply(201, created))
    result = run(capsys, "card", "add", "A", "--json", url=server.url, env=ENV)
    assert json.loads(result.out) == created


def test_card_add_every_field(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(201, card(title="B")))
    result = run(
        capsys, "card", "add", "B",
        "--type", "duty:triage", "--goal", "g2", "--impact", "2", "--urgency", "3",
        "--source", "agent", "--repo", "kaban", "--change", "add-x",
        "--depends-on", "task-0002", "--depends-on", "task-0001",
        "--ai-budget-usd", "2.5", "--external-ref", "ABC-123",
        "--start-date", "2026-12-01", "--due-date", "2026-12-15",
        "--parent-id", "task-0001",
        "--body", "Text", "--actor", "owner",
        url=server.url, env=ENV,
    )  # fmt: skip
    assert result.code == 0
    assert added(server) == {
        "title": "B",
        "actor": "owner",
        "type": "duty:triage",
        "goal": "g2",
        "impact": 2,
        "urgency": 3,
        "source": "agent",
        "repo": "kaban",
        "change": "add-x",
        "depends_on": ["task-0002", "task-0001"],
        "ai_budget_usd": 2.5,
        "external_ref": "ABC-123",
        "start_date": "2026-12-01",
        "due_date": "2026-12-15",
        "parent_id": "task-0001",
        "body": "Text",
    }


def test_text_arguments_are_sent_unchanged(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(201, card()))
    title = "  Café déjà vu 👩‍💻  "
    run(
        capsys,
        "card",
        "add",
        title,
        "--body",
        " x\n",
        "--goal",
        "",
        url=server.url,
        env=ENV,
    )
    assert added(server) == {
        "title": title,
        "body": " x\n",
        "goal": "",
        "actor": "agent:test",
    }


@pytest.mark.parametrize(
    "bad",
    [
        ("--impact", "two"),
        ("--impact", "2.5"),
        ("--impact", "2_0"),
        ("--urgency", ""),
        ("--ai-budget-usd", "cheap"),
        ("--ai-budget-usd", "nan"),
        ("--body", "x", "--body-file", "-"),
        ("--body-file", "no-such-file"),
    ],
)
def test_bad_values_are_usage_errors_before_any_request(
    capsys: pytest.CaptureFixture[str],
    stand_in: MakeStandIn,
    bad: tuple[str, ...],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    server = stand_in(Reply(201, card()))
    result = run(capsys, "card", "add", "A", *bad, url=server.url, env=ENV)
    assert (result.code, result.out) == (2, "")
    assert server.seen == []


def test_integers_and_numbers_are_parsed_as_such(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(201, card()))
    run(
        capsys,
        "card",
        "add",
        "A",
        "--impact",
        "-1",
        "--ai-budget-usd",
        "3",
        url=server.url,
        env=ENV,
    )
    body = added(server)
    assert body["impact"] == -1 and body["ai_budget_usd"] == 3


def test_body_from_a_file_is_unchanged(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn, tmp_path: Path
) -> None:
    path = tmp_path / "body.txt"
    path.write_bytes(b"Line one\n\tLine two\r\n")
    server = stand_in(Reply(201, card()))
    result = run(
        capsys, "card", "add", "A", "--body-file", str(path), url=server.url, env=ENV
    )
    assert result.code == 0
    assert added(server)["body"] == "Line one\n\tLine two\r\n"


def test_body_from_standard_input(
    capsys: pytest.CaptureFixture[str],
    stand_in: MakeStandIn,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("sys.stdin", io.TextIOWrapper(io.BytesIO(b"Piped text")))
    server = stand_in(Reply(201, card()))
    run(capsys, "card", "add", "A", "--body-file", "-", url=server.url, env=ENV)
    assert added(server)["body"] == "Piped text"


def test_a_body_file_that_is_not_utf8_is_refused_before_any_request(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn, tmp_path: Path
) -> None:
    path = tmp_path / "bad.bin"
    path.write_bytes(b"\xff\xfe")
    server = stand_in(Reply(201, card()))
    result = run(
        capsys, "card", "add", "A", "--body-file", str(path), url=server.url, env=ENV
    )
    assert (result.code, result.out) == (2, "")
    assert "UTF-8" in result.err and server.seen == []


def test_a_directory_as_body_file_is_a_usage_error(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn, tmp_path: Path
) -> None:
    server = stand_in(Reply(201, card()))
    result = run(
        capsys,
        "card",
        "add",
        "A",
        "--body-file",
        str(tmp_path),
        url=server.url,
        env=ENV,
    )
    assert result.code == 2 and server.seen == []


def test_card_add_refusals(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(400, {"error": "impact must be 1 to 3"}))
    result = run(capsys, "card", "add", "A", "--impact", "5", url=server.url, env=ENV)
    assert (result.code, result.out) == (1, "")
    assert result.err == "kaban: impact must be 1 to 3\n"


def test_card_add_unknown_board_is_exit_4(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(404, {"error": "no such board"}))
    result = run(capsys, "card", "add", "A", "-b", "nosuch", url=server.url, env=ENV)
    assert result.code == 4
