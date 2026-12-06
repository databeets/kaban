"""The start-up settings of `kaban mcp` (task 2.3): every refusal is a
`UsageError` before anything is read or sent, and none holds the token."""

from pathlib import Path
from typing import Any

import pytest

from kaban_cli.errors import UsageError
from kaban_cli.settings import Session, mcp_session

TOKEN = "kaban_" + "ab" * 32


def session(env: dict[str, str] | None = None, **flags: Any) -> Session:
    given: dict[str, Any] = {
        "url": None,
        "board": None,
        "all_boards": False,
        "card": None,
        "run": None,
        "actor": None,
    }
    given.update(flags)
    return mcp_session(env=env or {}, **given)


BASE = {"KABAN_BOARD": "alpha", "KABAN_ACTOR": "agent:test"}


def refused(env: dict[str, str], **flags: Any) -> str:
    with pytest.raises(UsageError) as caught:
        session(env, **flags)
    return str(caught.value)


def test_a_plain_session() -> None:
    made = session({**BASE, "KABAN_URL": "http://127.0.0.1:9"})
    assert made == Session(
        "http://127.0.0.1:9", "alpha", False, None, None, "agent:test", None
    )


def test_options_win_over_the_environment() -> None:
    made = session(
        {**BASE, "KABAN_CARD": "task-1", "KABAN_RUN": "r1"},
        board="beta",
        actor="agent:other",
        card="task-2",
        run="r2",
    )
    assert (made.board, made.actor, made.card, made.run) == (
        "beta",
        "agent:other",
        "task-2",
        "r2",
    )


@pytest.mark.parametrize("value", [None, ""])
def test_no_board(value: str | None) -> None:
    env = {"KABAN_ACTOR": "a"}
    if value is not None:
        env["KABAN_BOARD"] = value
    assert "board" in refused(env)


def test_board_and_all_boards() -> None:
    assert "not both" in refused(BASE, board="alpha", all_boards=True)


def test_all_boards_ignores_the_board_setting() -> None:
    made = session(BASE, all_boards=True)
    assert (made.board, made.all_boards) == (None, True)


@pytest.mark.parametrize(
    ("env", "flags"),
    [
        ({**BASE, "KABAN_CARD": "task-1"}, {"all_boards": True}),
        (BASE, {"all_boards": True, "card": "task-1"}),
        (BASE, {"all_boards": True, "run": "r1"}),
    ],
)
def test_card_or_run_with_all_boards(env: dict[str, str], flags: Any) -> None:
    refused(env, **flags)


def test_a_run_without_a_card() -> None:
    assert "needs a card" in refused({**BASE, "KABAN_RUN": "r1"})
    assert session({**BASE, "KABAN_RUN": "r1", "KABAN_CARD": "c"}).run == "r1"


def test_empty_card_and_run_count_as_unset() -> None:
    made = session({**BASE, "KABAN_CARD": "", "KABAN_RUN": ""})
    assert (made.card, made.run) == (None, None)


@pytest.mark.parametrize("actor", [None, ""])
def test_no_actor_and_no_token_defaults_to_owner(actor: str | None) -> None:
    env = {"KABAN_BOARD": "alpha"}
    if actor is not None:
        env["KABAN_ACTOR"] = actor
    made = session(env)
    assert made.actor == "owner" and made.token is None


def test_explicit_blank_actor_flag_is_refused() -> None:
    assert "actor" in refused({"KABAN_BOARD": "alpha"}, actor="")


def test_a_token_is_enough() -> None:
    made = session({"KABAN_BOARD": "alpha", "KABAN_TOKEN": TOKEN})
    assert made.actor is None and made.token is not None
    assert TOKEN not in repr(made)


def test_unusable_token_settings(tmp_path: Path) -> None:
    bad = "kaban_secret-typo"
    message = refused({**BASE, "KABAN_TOKEN": bad})
    assert "secret" not in message and "typo" not in message
    refused({**BASE, "KABAN_TOKEN_FILE": str(tmp_path / "missing")})
    file = tmp_path / "token"
    file.write_text(TOKEN + "\n")
    both = refused({**BASE, "KABAN_TOKEN": TOKEN, "KABAN_TOKEN_FILE": str(file)})
    assert TOKEN not in both
    plain = refused(
        {**BASE, "KABAN_TOKEN": TOKEN, "KABAN_URL": "http://kaban.example:1"}
    )
    assert TOKEN not in plain and TOKEN[6:] not in plain
    assert session({**BASE, "KABAN_TOKEN_FILE": str(file)}).token is not None


def test_a_malformed_address() -> None:
    refused(BASE, url="http://127.0.0.1:1/api/v1")
    refused({**BASE, "KABAN_URL": "ftp://x"})
