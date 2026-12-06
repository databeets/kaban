"""`board list` and `board create` through `main()`, against a stand-in."""

import json
from collections.abc import Callable

import pytest

from tests.helpers import BOARD_ALPHA, run
from tests.standin import Reply, StandIn

MakeStandIn = Callable[..., StandIn]

BOARD_BETA = {"key": "beta", "name": "Beta work", "created": "2026-01-02T03:04:06Z"}


def test_board_list_text_is_sorted_by_key(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(200, {"boards": [BOARD_BETA, BOARD_ALPHA]}))
    result = run(capsys, "board", "list", url=server.url)
    assert result.code == 0 and result.err == ""
    assert result.out == "alpha\tAlpha project\nbeta\tBeta work\n"
    assert (server.seen[0].method, server.seen[0].target) == ("GET", "/api/v1/boards")


def test_board_list_with_no_boards_prints_nothing(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(200, {"boards": []}))
    text = run(capsys, "board", "list", url=server.url)
    as_json = run(capsys, "board", "list", "--json", url=server.url)
    assert (text.code, text.out, text.err) == (0, "", "")
    assert (as_json.code, json.loads(as_json.out)) == (0, {"boards": []})


def test_board_list_json_is_the_body_in_the_servers_order(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    body = {"boards": [BOARD_BETA, BOARD_ALPHA], "extra": [1, "é"]}
    server = stand_in(Reply(200, body))
    result = run(capsys, "board", "list", "--json", url=server.url)
    assert json.loads(result.out) == body
    assert result.out.count("\n") == 1 and "é" in result.out


def test_board_list_needs_no_actor(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(200, {"boards": []}))
    assert run(capsys, "board", "list", url=server.url, env={}).code == 0


def test_board_create_sends_key_name_and_actor(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(201, BOARD_ALPHA))
    result = run(
        capsys,
        "board",
        "create",
        "alpha",
        "Alpha project",
        url=server.url,
        env={"KABAN_ACTOR": "agent:test"},
    )
    assert (result.code, result.out, result.err) == (0, "alpha\tAlpha project\n", "")
    (seen,) = server.seen
    assert (seen.method, seen.target) == ("POST", "/api/v1/boards")
    assert seen.json() == {
        "key": "alpha",
        "name": "Alpha project",
        "actor": "agent:test",
    }


def test_board_create_json_is_the_body(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(201, BOARD_ALPHA))
    result = run(
        capsys,
        "board",
        "create",
        "alpha",
        "A",
        "--json",
        "--actor",
        "owner",
        url=server.url,
    )
    assert json.loads(result.out) == BOARD_ALPHA


def test_actor_flag_wins_over_the_setting(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(201, BOARD_ALPHA))
    run(
        capsys,
        "board",
        "create",
        "alpha",
        "A",
        "--actor",
        "agent:triage",
        url=server.url,
        env={"KABAN_ACTOR": "agent:test"},
    )
    assert server.seen[0].json()["actor"] == "agent:triage"


@pytest.mark.parametrize("env", [{}, {"KABAN_ACTOR": ""}])
def test_board_create_without_an_actor_defaults_to_owner(
    capsys: pytest.CaptureFixture[str],
    stand_in: MakeStandIn,
    env: dict[str, str],
) -> None:
    server = stand_in(Reply(201, BOARD_ALPHA))
    result = run(capsys, "board", "create", "other", "Other", url=server.url, env=env)
    assert result.code == 0
    assert server.seen[0].json() == {"key": "other", "name": "Other", "actor": "owner"}


def test_board_create_with_empty_actor_flag_sends_nothing(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(201, BOARD_ALPHA))
    result = run(
        capsys,
        "board",
        "create",
        "other",
        "Other",
        "--actor",
        "",
        url=server.url,
        env={},
    )
    assert (result.code, result.out) == (2, "")
    assert server.seen == []


def test_board_create_without_a_name_sends_nothing(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(201, BOARD_ALPHA))
    result = run(
        capsys, "board", "create", "alpha", url=server.url, env={"KABAN_ACTOR": "x"}
    )
    assert result.code == 2 and server.seen == []


def test_board_create_duplicate_is_exit_5(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(409, {"error": "board alpha exists"}))
    result = run(
        capsys,
        "board",
        "create",
        "alpha",
        "A",
        url=server.url,
        env={"KABAN_ACTOR": "x"},
    )
    assert (result.code, result.out) == (5, "")
    assert "board alpha exists" in result.err
