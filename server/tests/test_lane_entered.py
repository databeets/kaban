"""The lane entry time: the model, storage validation and what sets it (group 3)."""

import asyncio
import sqlite3
from collections.abc import Coroutine
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from kaban.board_service import BoardService
from kaban.events import EventHub, EventIdGenerator
from kaban.identity import ActorClaim
from kaban.models import Card, InvalidValue, NewCard, card_json
from kaban.sqlite_store import DB_FILE, SqliteStore
from kaban.workflow import parse_workflow
from tests.process_helpers import base_env, start_fails
from tests.workflow_helpers import factory

T0 = "2026-11-27T18:02:11Z"
T1 = "2026-11-27T19:00:00Z"


def make_card(**changes: Any) -> Card:
    fields: dict[str, Any] = {
        "id": "task-0001",
        "board": "alpha",
        "title": "A title",
        "lane": "approve",
        "revision": 2,
        "lane_revision": 2,
        "created": T0,
        "updated": T0,
    }
    return Card(**{**fields, **changes})


# 3.1 the model


def test_a_card_without_it_entered_its_lane_at_updated() -> None:
    assert make_card(updated=T1).lane_entered == T1


def test_an_invalid_lane_entry_time_is_refused() -> None:
    for bad in ("soon", "2026-11-27 18:02:11", "2026-13-01T00:00:00Z"):
        with pytest.raises(InvalidValue, match="lane_entered"):
            make_card(lane_entered=bad)


def test_it_is_not_in_the_card_object() -> None:
    card = make_card(lane_entered=T1, updated=T1)
    assert "lane_entered" not in card_json(card, with_body=True)
    assert "lane_entered" not in card_json(card, with_body=False)


# 3.2 storage validation


def test_a_bad_lane_entry_time_stops_the_server(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    service, store = new_service(data_dir)
    run(service.create_board("alpha", "Alpha", actor=OWNER))
    card = run(service.create_card("alpha", NewCard(title="A"), OWNER))
    store.close()
    with sqlite3.connect(data_dir / DB_FILE) as conn:
        conn.execute(
            "UPDATE cards SET lane_entered = 'soon' "
            "WHERE board_key = 'alpha' AND id = ?",
            (card.id,),
        )
    result = start_fails(base_env(KABAN_DATA_DIR=data_dir))
    assert result.status != 0
    assert DB_FILE in result.stderr


# 3.3 what sets it

OWNER = ActorClaim.unproven("owner")
DISPATCHER = ActorClaim.unproven("dispatcher")


class Clock:
    """A clock that moves one minute on at each reading."""

    def __init__(self) -> None:
        self.moment = datetime(2026, 11, 28, 9, 0, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        self.moment += timedelta(minutes=1)
        return self.moment


def run[T](coroutine: Coroutine[Any, Any, T]) -> T:
    return asyncio.run(coroutine)


def new_service(data_dir: Path) -> tuple[BoardService, SqliteStore]:
    store = SqliteStore(data_dir)
    return BoardService(store, EventHub(), EventIdGenerator(), now=Clock()), store


def entered(store: SqliteStore, board: str, card_id: str) -> str:
    card = store.get_card(board, card_id)
    assert card is not None
    return card.lane_entered


def test_create_and_lane_changing_moves_set_it(tmp_path: Path) -> None:
    service, store = new_service(tmp_path)
    try:
        run(
            service.create_board(
                "build", "Build", parse_workflow(factory()), actor=OWNER
            )
        )
        card = run(service.create_card("build", NewCard(title="A"), OWNER))
        assert card.lane_entered == card.created == entered(store, "build", card.id)
        moved = run(service.move_card("build", card.id, "propose", OWNER))
        assert moved.lane_entered == moved.updated != card.created
        assert entered(store, "build", card.id) == moved.updated
    finally:
        store.close()


def test_nothing_else_touches_it(tmp_path: Path) -> None:
    service, store = new_service(tmp_path)
    try:
        run(
            service.create_board(
                "build", "Build", parse_workflow(factory()), actor=OWNER
            )
        )
        card = run(service.create_card("build", NewCard(title="A"), OWNER))
        moved = run(service.move_card("build", card.id, "propose", OWNER))
        since = moved.updated
        # A move to the card's own lane.
        run(service.move_card("build", card.id, "propose", OWNER))
        # An edit.
        edited = run(
            service.edit_card("build", card.id, {"title": "B"}, moved.revision, OWNER)
        )
        assert edited.updated != since and edited.lane_entered == since
        # A comment, a claim and a report.
        run(service.add_comment("build", card.id, "Why?", OWNER, kind="question"))
        claimed = run(service.claim_run("build", card.id, moved.revision, DISPATCHER))
        run(service.report_run("build", card.id, claimed.id, "running", DISPATCHER))
        # A workflow replacement.
        with_aging = factory()
        with_aging["aging"] = {"propose": {"stuck_after": "1d"}}
        run(service.replace_workflow("build", parse_workflow(with_aging), OWNER))
        assert entered(store, "build", card.id) == since
        # A restart reads it back from SQLite.
        _, restarted = new_service(tmp_path)
        try:
            assert entered(restarted, "build", card.id) == since
        finally:
            restarted.close()
        # The move that ends the open run sets it, as any lane change does.
        ended = run(service.move_card("build", card.id, "approve", DISPATCHER))
        assert ended.lane_entered == ended.updated != since
        assert entered(store, "build", card.id) == ended.updated
    finally:
        store.close()
