"""Client, stream and CLI tests for card ETA (`PUT .../eta` and `card.eta`)."""

import json
from collections.abc import Callable

import pytest

from kaban_cli import output
from kaban_client.client import Client
from kaban_client.errors import UnexpectedAnswer
from kaban_client.stream import CARD_ETA, EVENT_TYPES, parse_events
from tests.helpers import run
from tests.standin import Reply, StandIn

MakeStandIn = Callable[..., StandIn]

CARD = {
    "id": "task-0001",
    "lane": "implement",
    "title": "Build",
    "revision": 2,
    "eta": "2026-12-01T10:00:00Z",
    "eta_status": "on-track",
    "eta_note": "running tests",
    "eta_updated": "2026-12-01T09:00:00Z",
}

CLEARED_CARD = {
    "id": "task-0001",
    "lane": "implement",
    "title": "Build",
    "revision": 2,
    "eta": None,
    "eta_status": None,
    "eta_note": None,
    "eta_updated": None,
}

ETA_EVENT: dict[str, object] = {
    "id": "0000000001000-000000",
    "at": "2026-12-01T09:00:00Z",
    "source": "board",
    "kind": "card.eta",
    "board": "alpha",
    "card": "task-0001",
    "lane": "implement",
    "eta": "2026-12-01T10:00:00Z",
    "eta_status": "on-track",
    "eta_note": "running tests",
    "eta_updated": "2026-12-01T09:00:00Z",
    "key": "task-0001:eta:2026-12-01T09:00:00Z",
    "actor": "agent:coder",
}


def _sse(data: dict[str, object], kind: str = "card.eta") -> list[bytes]:
    raw = f"event: {kind}\nid: 1\ndata: {json.dumps(data)}\n\n".encode()
    return raw.splitlines(keepends=True)


# --- Stream & event formatting ------------------------------------------------


def test_card_eta_is_in_event_types_and_parses_set_and_cleared() -> None:
    assert CARD_ETA == "card.eta"
    assert CARD_ETA in EVENT_TYPES
    assert list(parse_events(_sse(ETA_EVENT))) == [ETA_EVENT]

    cleared = {
        **ETA_EVENT,
        "eta": None,
        "eta_status": None,
        "eta_note": None,
        "eta_updated": None,
    }
    assert list(parse_events(_sse(cleared))) == [cleared]

    assert output.event_line(ETA_EVENT) == (
        "2026-12-01T09:00:00Z\talpha\ttask-0001\teta\timplement\tagent:coder\t"
        "2026-12-01T10:00:00Z\ton-track"
    )
    assert output.event_line(cleared) == (
        "2026-12-01T09:00:00Z\talpha\ttask-0001\teta\timplement\tagent:coder\t-\t-"
    )


@pytest.mark.parametrize(
    "bad",
    [
        {k: v for k, v in ETA_EVENT.items() if k != "eta"},
        {k: v for k, v in ETA_EVENT.items() if k != "eta_status"},
        {k: v for k, v in ETA_EVENT.items() if k != "eta_note"},
        {k: v for k, v in ETA_EVENT.items() if k != "eta_updated"},
        {**ETA_EVENT, "eta": 123},
        {**ETA_EVENT, "eta_status": 456},
        {**ETA_EVENT, "kind": "card.updated"},
        {k: v for k, v in ETA_EVENT.items() if k != "kind"},
    ],
)
def test_malformed_card_eta_event_is_unexpected(bad: dict[str, object]) -> None:
    with pytest.raises(UnexpectedAnswer):
        list(parse_events(_sse(bad)))


# --- HTTP client --------------------------------------------------------------


def test_client_set_card_eta_sends_put_and_fields(stand_in: MakeStandIn) -> None:
    server = stand_in(Reply(200, CARD))
    result = Client(server.url).set_card_eta(
        "alpha",
        "task-0001",
        "agent:coder",
        eta="2026-12-01T10:00:00Z",
        eta_status="on-track",
        eta_note="running tests",
    )
    assert result == CARD
    (seen,) = server.seen
    assert (seen.method, seen.target) == (
        "PUT",
        "/api/v1/boards/alpha/cards/task-0001/eta",
    )
    assert seen.json() == {
        "actor": "agent:coder",
        "eta": "2026-12-01T10:00:00Z",
        "eta_status": "on-track",
        "eta_note": "running tests",
    }


def test_client_set_card_eta_clear_and_token_mode(stand_in: MakeStandIn) -> None:
    server = stand_in(Reply(200, CLEARED_CARD))
    result = Client(server.url, token="kaban_tok_abc").set_card_eta(
        "alpha", "task-0001", None
    )
    assert result == CLEARED_CARD
    (seen,) = server.seen
    assert seen.headers["authorization"] == "Bearer kaban_tok_abc"
    assert seen.json() == {"eta": None, "eta_status": None, "eta_note": None}


# --- CLI command --------------------------------------------------------------


def test_cli_card_eta_with_board_and_card_args(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(200, CARD))
    result = run(
        capsys,
        "card",
        "eta",
        "alpha",
        "task-0001",
        "--eta",
        "2026-12-01T10:00:00Z",
        "--status",
        "on-track",
        "--note",
        "running tests",
        url=server.url,
        env={"KABAN_ACTOR": "agent:coder"},
    )
    assert result.code == 0
    assert (
        result.out
        == "task-0001\t2026-12-01T10:00:00Z\ton-track\trunning tests\n"
    )
    (seen,) = server.seen
    assert (seen.method, seen.target) == (
        "PUT",
        "/api/v1/boards/alpha/cards/task-0001/eta",
    )
    assert seen.json() == {
        "actor": "agent:coder",
        "eta": "2026-12-01T10:00:00Z",
        "eta_status": "on-track",
        "eta_note": "running tests",
    }


def test_cli_card_eta_clear_and_board_from_env(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(200, CLEARED_CARD))
    result = run(
        capsys,
        "card",
        "eta",
        "task-0001",
        "--clear",
        "--json",
        url=server.url,
        env={"KABAN_BOARD": "alpha", "KABAN_ACTOR": "owner"},
    )
    assert result.code == 0
    assert json.loads(result.out) == CLEARED_CARD
    (seen,) = server.seen
    assert seen.json() == {
        "actor": "owner",
        "eta": None,
        "eta_status": None,
        "eta_note": None,
    }


@pytest.mark.parametrize(
    "argv",
    [
        ("card", "eta", "alpha", "task-0001"),
        ("card", "eta", "alpha", "task-0001", "--clear", "--status", "stuck"),
        (
            "card",
            "eta",
            "alpha",
            "task-0001",
            "--clear",
            "--eta",
            "2026-12-01T10:00:00Z",
        ),
        ("card", "eta", "alpha", "task-0001", "--clear", "--note", "hi"),
        ("card", "eta", "alpha", "task-0001", "--board", "beta", "--clear"),
    ],
)
def test_cli_card_eta_usage_errors(
    capsys: pytest.CaptureFixture[str],
    stand_in: MakeStandIn,
    argv: tuple[str, ...],
) -> None:
    server = stand_in(Reply(200, CARD))
    result = run(
        capsys,
        *argv,
        url=server.url,
        env={"KABAN_ACTOR": "owner"},
    )
    assert (result.code, result.out) == (2, "")
    assert result.err.startswith("kaban: ")
    assert server.seen == []
