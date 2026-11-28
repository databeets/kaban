"""The lane entry time: the model, the card file and what sets it (group 3)."""

import asyncio
from collections.abc import Coroutine
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
import yaml

from kaban.board_service import BoardService
from kaban.events import EventHub, EventIdGenerator
from kaban.frontmatter import FileFormatError, card_from_text, card_to_text
from kaban.identity import ActorClaim
from kaban.markdown_store import MarkdownStore
from kaban.models import Card, InvalidValue, NewCard, card_json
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


def frontmatter_keys(text: str) -> list[str]:
    head = text.split("---\n")[1]
    return [line.split(":")[0] for line in head.splitlines() if not line[0].isspace()]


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


# 3.2 the file


def test_a_card_entered_at_updated_writes_todays_keys() -> None:
    text = card_to_text(make_card())
    assert frontmatter_keys(text) == [
        "id",
        "board",
        "title",
        "lane",
        "revision",
        "lane_revision",
        "created",
        "updated",
    ]


def test_an_edit_after_a_move_writes_it_right_after_updated() -> None:
    card = make_card(updated=T1, lane_entered=T0)
    text = card_to_text(card)
    keys = frontmatter_keys(text)
    assert keys[-2:] == ["updated", "lane_entered"]
    assert yaml.safe_load(text.split("---\n")[1])["lane_entered"] == T0
    assert card_from_text(text) == card


def test_a_file_without_the_key_reads_updated() -> None:
    text = card_to_text(make_card(updated=T1))
    assert "lane_entered" not in text
    assert card_from_text(text).lane_entered == T1


def test_a_lane_entry_time_that_is_not_a_timestamp_is_a_format_error() -> None:
    text = card_to_text(make_card())
    for bad in ("soon", "''", "1764324000", "2026-11-27"):
        broken = text.replace(
            f"updated: '{T0}'\n", f"updated: '{T0}'\nlane_entered: {bad}\n"
        )
        assert "lane_entered" in broken
        with pytest.raises(FileFormatError, match="lane_entered"):
            card_from_text(broken)


def test_a_bad_lane_entry_time_stops_the_server_naming_the_file(
    tmp_path: Path,
) -> None:
    data_dir = tmp_path / "data"
    service, _ = new_service(data_dir)
    run(service.create_board("alpha", "Alpha", actor=OWNER))
    card = run(service.create_card("alpha", NewCard(title="A"), OWNER))
    path = data_dir / "boards/alpha/cards" / f"{card.id}.md"
    text = path.read_text()
    path.write_text(text.replace("\n---\n", "\nlane_entered: soon\n---\n", 1))
    before = path.read_bytes()
    result = start_fails(base_env(KABAN_DATA_DIR=data_dir))
    assert result.status != 0
    assert f"{card.id}.md" in result.stderr
    assert path.read_bytes() == before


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


def new_service(data_dir: Path) -> tuple[BoardService, MarkdownStore]:
    store = MarkdownStore(data_dir)
    return BoardService(store, EventHub(), EventIdGenerator(), now=Clock()), store


def entered(store: MarkdownStore, board: str, card_id: str) -> str:
    card = store.get_card(board, card_id)
    assert card is not None
    return card.lane_entered


def test_create_and_lane_changing_moves_set_it(tmp_path: Path) -> None:
    service, store = new_service(tmp_path)
    run(service.create_board("build", "Build", parse_workflow(factory()), actor=OWNER))
    card = run(service.create_card("build", NewCard(title="A"), OWNER))
    assert card.lane_entered == card.created == entered(store, "build", card.id)
    moved = run(service.move_card("build", card.id, "propose", OWNER))
    assert moved.lane_entered == moved.updated != card.created
    assert entered(store, "build", card.id) == moved.updated


def test_nothing_else_touches_it(tmp_path: Path) -> None:
    service, store = new_service(tmp_path)
    run(service.create_board("build", "Build", parse_workflow(factory()), actor=OWNER))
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
    # A restart reads it back from the file.
    _, restarted = new_service(tmp_path)
    assert entered(restarted, "build", card.id) == since
    # The move that ends the open run sets it, as any lane change does.
    ended = run(service.move_card("build", card.id, "approve", DISPATCHER))
    assert ended.lane_entered == ended.updated != since
    assert entered(store, "build", card.id) == ended.updated


def test_the_file_holds_it_only_after_an_edit_and_loses_it_on_the_next_move(
    tmp_path: Path,
) -> None:
    service, _ = new_service(tmp_path)
    run(service.create_board("alpha", "Alpha", actor=OWNER))
    card = run(service.create_card("alpha", NewCard(title="A"), OWNER))
    path = tmp_path / "boards/alpha/cards" / f"{card.id}.md"
    assert "lane_entered" not in path.read_text()
    moved = run(service.move_card("alpha", card.id, "verify", OWNER))
    assert "lane_entered" not in path.read_text()
    run(service.edit_card("alpha", card.id, {"title": "B"}, moved.revision, OWNER))
    keys = frontmatter_keys(path.read_text())
    assert keys[keys.index("updated") + 1] == "lane_entered"
    assert yaml.safe_load(path.read_text().split("---\n")[1])["lane_entered"] == (
        moved.updated
    )
    run(service.move_card("alpha", card.id, "archive", OWNER))
    assert "lane_entered" not in path.read_text()
