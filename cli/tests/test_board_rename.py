"""`board rename`, `Client.rename_board`, and `board.renamed` in `watch`."""

import json
import shutil
from collections.abc import Callable
from typing import Any

import pytest

from kaban_cli import output
from kaban_client.client import Client
from kaban_client.errors import ApiRefused, UnexpectedAnswer
from kaban_client.shapes import BOARD_RENAMED
from kaban_client.stream import EVENT_TYPES, parse_events
from tests.helpers import BOARD_ALPHA, run
from tests.standin import Reply, Seen, StandIn, Writer
from tests.test_end_to_end import data_dir, server_url  # noqa: F401 - fixtures

MakeStandIn = Callable[..., StandIn]
TOKEN = "kaban_" + "ab" * 32
RENAMED_AT = "2026-11-28T09:30:05Z"
RENAMED_ALPHA = {**BOARD_ALPHA, "name": "👩‍💻 amy"}


# --- Client.rename_board ------------------------------------------------------


def test_client_rename_board_sends_patch_and_utf8_byte_for_byte(
    stand_in: MakeStandIn,
) -> None:
    server = stand_in(Reply(200, RENAMED_ALPHA))
    result = Client(server.url).rename_board("alpha", "👩‍💻 amy", actor="owner")
    assert result == RENAMED_ALPHA
    (seen,) = server.seen
    assert (seen.method, seen.target) == ("PATCH", "/api/v1/boards/alpha")
    assert "👩‍💻 amy".encode() in seen.body
    assert seen.json() == {"name": "👩‍💻 amy", "actor": "owner"}
    assert "authorization" not in seen.headers


def test_client_rename_board_with_token_omits_actor_and_escapes_key(
    stand_in: MakeStandIn,
) -> None:
    server = stand_in(Reply(200, RENAMED_ALPHA))
    Client(server.url, token=TOKEN).rename_board("a/../b", "New")
    (seen,) = server.seen
    assert seen.target == "/api/v1/boards/a%2F..%2Fb"
    assert seen.json() == {"name": "New"}
    assert seen.headers["authorization"] == f"Bearer {TOKEN}"


def test_client_rename_board_errors(stand_in: MakeStandIn) -> None:
    bad = stand_in(Reply(403, {"error": "only an owner may rename"}))
    with pytest.raises(ApiRefused) as err:
        Client(bad.url).rename_board("alpha", "New", "agent:x")
    assert err.value.status == 403

    weird = stand_in(Reply(200, {"key": "alpha"}))
    with pytest.raises(UnexpectedAnswer):
        Client(weird.url).rename_board("alpha", "New", "owner")


# --- kaban board rename CLI ---------------------------------------------------


def test_cli_rename_board_text_and_json(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(200, RENAMED_ALPHA))
    text = run(
        capsys,
        "board",
        "rename",
        "alpha",
        "👩‍💻 amy",
        "--actor",
        "owner",
        url=server.url,
    )
    assert text.code == 0 and text.err == ""
    assert text.out == f"alpha\t{output.safe('👩‍💻 amy')}\n"
    assert server.seen[0].json() == {"name": "👩‍💻 amy", "actor": "owner"}

    as_json = run(
        capsys,
        "board",
        "rename",
        "alpha",
        "👩‍💻 amy",
        "--json",
        url=server.url,
        env={"KABAN_ACTOR": "owner"},
    )
    assert as_json.code == 0 and as_json.err == ""
    assert json.loads(as_json.out) == RENAMED_ALPHA


def test_cli_rename_board_with_token_and_no_actor(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(200, RENAMED_ALPHA))
    result = run(
        capsys,
        "board",
        "rename",
        "alpha",
        "👩‍💻 amy",
        url=server.url,
        env={"KABAN_TOKEN": TOKEN},
    )
    assert result.code == 0, result.err
    (seen,) = server.seen
    assert seen.json() == {"name": "👩‍💻 amy"}
    assert seen.headers["authorization"] == f"Bearer {TOKEN}"
    assert TOKEN not in result.out + result.err


def test_cli_rename_board_dash_name_and_control_char_escaping(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(
        Reply(200, {**BOARD_ALPHA, "name": "-WIP\x1b[2J\u202e"})
    )
    result = run(
        capsys,
        "board",
        "rename",
        "alpha",
        "--actor",
        "owner",
        "--",
        "-WIP",
        url=server.url,
    )
    assert result.code == 0
    assert server.seen[0].json()["name"] == "-WIP"
    assert "\x1b" not in result.out and "\u202e" not in result.out
    assert result.out == "alpha\t-WIP\\u001b[2J\\u202e\n"


def test_cli_rename_board_kaban_board_env_ignored(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(200, RENAMED_ALPHA))
    result = run(
        capsys,
        "board",
        "rename",
        "alpha",
        "👩‍💻 amy",
        url=server.url,
        env={"KABAN_ACTOR": "owner", "KABAN_BOARD": "beta"},
    )
    assert result.code == 0
    assert server.seen[0].target == "/api/v1/boards/alpha"


@pytest.mark.parametrize(
    "argv",
    [
        ("board", "rename", "alpha"),
        ("board", "rename"),
        ("board", "rename", "alpha", "New", "--board", "alpha", "--actor", "owner"),
        ("board", "rename", "alpha", "New", "--actor", ""),
    ],
)
def test_cli_rename_board_usage_errors_send_nothing(
    capsys: pytest.CaptureFixture[str],
    stand_in: MakeStandIn,
    argv: tuple[str, ...],
) -> None:
    server = stand_in(Reply(200, RENAMED_ALPHA))
    result = run(capsys, *argv, url=server.url, env={})
    assert result.code == 2 and result.out == "" and result.err != ""
    assert server.seen == []


def test_cli_rename_board_without_actor_defaults_to_owner(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(200, RENAMED_ALPHA))
    result = run(
        capsys, "board", "rename", "alpha", "New", url=server.url, env={}
    )
    assert result.code == 0 and server.seen[0].json() == {
        "name": "New",
        "actor": "owner",
    }


@pytest.mark.parametrize(
    ("status", "code", "body"),
    [
        (400, 1, {"error": "name must not be blank"}),
        (401, 1, {"error": "unauthorized"}),
        (403, 1, {"error": "only an owner may rename alpha"}),
        (404, 4, {"error": "board not found"}),
        (409, 5, {"error": "conflict"}),
        (500, 6, {"error": "internal error"}),
    ],
)
def test_cli_rename_board_refusal_exit_codes(
    capsys: pytest.CaptureFixture[str],
    stand_in: MakeStandIn,
    status: int,
    code: int,
    body: dict[str, Any],
) -> None:
    server = stand_in(Reply(status, body))
    result = run(
        capsys,
        "board",
        "rename",
        "alpha",
        "New",
        "--actor",
        "owner",
        url=server.url,
    )
    assert result.code == code and result.out == ""
    if status < 500:
        assert body["error"] in result.err
    else:
        assert "500" in result.err


def test_cli_rename_board_help(capsys: pytest.CaptureFixture[str]) -> None:
    top = run(capsys, "--help")
    assert top.code == 0 and "board rename" in top.out
    sub = run(capsys, "board", "rename", "--help")
    assert sub.code == 0 and "KEY" in sub.out and "NAME" in sub.out


# --- board.renamed SSE stream & watch -----------------------------------------


def test_board_renamed_stream_parsing_and_watch(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    assert BOARD_RENAMED == "board.renamed"
    assert BOARD_RENAMED in EVENT_TYPES

    payload = {
        "id": "0000000000001-000000",
        "at": RENAMED_AT,
        "source": "board",
        "kind": "board.renamed",
        "board": "alpha",
        "name": "👩‍💻 amy",
        "actor": "owner",
    }
    raw = (
        f"event: board.renamed\nid: {payload['id']}\ndata: "
        f"{json.dumps(payload)}\n\n"
    ).encode()
    assert list(parse_events(raw.splitlines(keepends=True))) == [payload]
    assert output.event_line(payload) == (
        f"{RENAMED_AT}\talpha\t-\trenamed\t{output.safe('👩‍💻 amy')}\towner"
    )

    bad = {k: v for k, v in payload.items() if k != "name"}
    bad_raw = f"event: board.renamed\nid: 1\ndata: {json.dumps(bad)}\n\n".encode()
    with pytest.raises(UnexpectedAnswer):
        list(parse_events(bad_raw.splitlines(keepends=True)))

    def script(write: Writer) -> None:
        write(b": open\n\n")
        write(raw)

    def handle(_seen: Seen) -> Reply:
        return Reply(
            200, content_type="text/event-stream; charset=utf-8", stream=script
        )

    server = stand_in(handle)
    res = run(capsys, "watch", "--board", "alpha", url=server.url)
    assert res.code == 3
    assert res.out == (
        f"{RENAMED_AT}\talpha\t-\trenamed\t{output.safe('👩‍💻 amy')}\towner\n"
    )


@pytest.mark.skipif(
    shutil.which("uv") is None,
    reason="uv is not on the PATH, so the server cannot start",
)
def test_board_rename_end_to_end_against_real_server(
    capsys: pytest.CaptureFixture[str],
    server_url: str,  # noqa: F811
) -> None:
    url = server_url
    created = run(
        capsys,
        "board",
        "create",
        "amy",
        "Amy",
        url=url,
        env={"KABAN_ACTOR": "owner"},
    )
    assert created.code == 0, created.err
    card = run(
        capsys,
        "card",
        "add",
        "Keep me",
        "-b",
        "amy",
        url=url,
        env={"KABAN_ACTOR": "owner"},
    )
    assert card.code == 0, card.err

    # Non-owner refused with exit 1.
    denied = run(
        capsys,
        "board",
        "rename",
        "amy",
        "Nope",
        url=url,
        env={"KABAN_ACTOR": "agent:coder"},
    )
    assert (denied.code, denied.out) == (1, "")

    # Missing board refused with exit 4.
    missing = run(
        capsys,
        "board",
        "rename",
        "nosuch",
        "Nope",
        url=url,
        env={"KABAN_ACTOR": "owner"},
    )
    assert (missing.code, missing.out) == (4, "")

    # Owner rename with emoji succeeds and keeps cards intact.
    renamed = run(
        capsys,
        "board",
        "rename",
        "amy",
        "👩‍💻 amy",
        "--json",
        url=url,
        env={"KABAN_ACTOR": "owner"},
    )
    assert renamed.code == 0, renamed.err
    assert json.loads(renamed.out)["name"] == "👩‍💻 amy"

    listed = run(capsys, "board", "list", url=url)
    assert listed.code == 0 and listed.out == f"amy\t{output.safe('👩‍💻 amy')}\n"
    listed_json = run(capsys, "board", "list", "--json", url=url)
    assert listed_json.code == 0
    assert json.loads(listed_json.out)["boards"][0]["name"] == "👩‍💻 amy"

    cards = run(capsys, "card", "list", "-b", "amy", url=url)
    assert cards.code == 0 and "Keep me" in cards.out
