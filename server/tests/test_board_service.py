import asyncio
import json
import time
from collections.abc import Callable, Coroutine
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from kaban.board_service import (
    BoardService,
    ConflictError,
    InvalidError,
    NotFoundError,
)
from kaban.comments import EMPTY_THREAD, Comment, CommentThread
from kaban.events import (
    AnyEvent,
    Event,
    EventHub,
    EventIdGenerator,
    StoredEvent,
    Subscription,
)
from kaban.identity import ActorClaim
from kaban.models import (
    Board,
    BoardNotFoundError,
    Card,
    NewCard,
    StoreError,
    card_number,
    check_board_name,
)
from kaban.runs import RunHistory
from kaban.sqlite_store import SqliteStore
from kaban.workflow import DEFAULT_WORKFLOW, Workflow


class MemoryStore:
    """A Store that keeps everything in memory and counts saves."""

    def __init__(self) -> None:
        self.boards: dict[str, Board] = {}
        self.deleted_boards: list[tuple[Board, str]] = []
        self.cards: dict[tuple[str, str], Card] = {}
        self._highest_card = 0
        self.saves = 0
        self.workflows: dict[str, Workflow] = {}
        self.runs: dict[tuple[str, str], RunHistory] = {}
        self.threads: dict[tuple[str, str], CommentThread] = {}
        self.events: list[StoredEvent] = []

    def close(self) -> None:
        pass

    def list_boards(self) -> list[Board]:
        return list(self.boards.values())

    def get_board(self, key: str) -> Board | None:
        return self.boards.get(key)

    def save_board(self, board: Board, workflow: Workflow | None = None) -> None:
        self.saves += 1
        if workflow is not None:
            self.workflows[board.key] = workflow
        self.boards[board.key] = board

    def delete_board(self, key: str, deleted_at: str) -> None:
        board = self.boards.pop(key)
        self.deleted_boards.append((board, deleted_at))
        self.workflows.pop(key, None)
        for pair in [pair for pair in self.cards if pair[0] == key]:
            self.cards.pop(pair, None)
        for pair in [pair for pair in self.runs if pair[0] == key]:
            self.runs.pop(pair, None)
        for pair in [pair for pair in self.threads if pair[0] == key]:
            self.threads.pop(pair, None)

    def rename_board(self, key: str, name: str) -> Board:
        check_board_name(name)
        existing = self.boards.get(key)
        if existing is None:
            raise BoardNotFoundError(f"board not found: {key}")
        updated = replace(existing, name=name)
        self.saves += 1
        self.boards[key] = updated
        return updated

    def get_workflow(self, board: str) -> Workflow:
        return self.workflows.get(board, DEFAULT_WORKFLOW)

    def save_workflow(self, board: str, workflow: Workflow) -> None:
        self.saves += 1
        self.workflows[board] = workflow

    def list_cards(self, board: str, lane: str | None = None) -> list[Card]:
        found = [c for (b, _), c in self.cards.items() if b == board]
        found = [c for c in found if lane is None or c.lane == lane]
        return sorted(found, key=lambda c: card_number(c.id))

    def get_card(self, board: str, card_id: str) -> Card | None:
        return self.cards.get((board, card_id))

    def next_card_id(self) -> str:
        highest = max(
            (card_number(c.id) for c in self.cards.values()),
            default=0,
        )
        return f"task-{max(highest, self._highest_card) + 1:04d}"

    def save_card(self, card: Card) -> None:
        self.saves += 1
        self._highest_card = max(self._highest_card, card_number(card.id))
        self.cards[(card.board, card.id)] = card

    def save_card_eta(
        self,
        board: str,
        card_id: str,
        *,
        eta: str | None,
        eta_status: str | None,
        eta_note: str | None,
        eta_updated: str | None,
    ) -> Card:
        card = self.cards.get((board, card_id))
        if card is None:
            raise StoreError(f"card not found: {board}/{card_id}")
        updated = replace(
            card,
            eta=eta,
            eta_status=eta_status,
            eta_note=eta_note,
            eta_updated=eta_updated,
        )
        self.saves += 1
        self.cards[(board, card_id)] = updated
        return updated

    def get_runs(self, board: str, card_id: str) -> RunHistory:
        return self.runs.get((board, card_id), RunHistory())

    def save_runs(self, board: str, card_id: str, history: RunHistory) -> None:
        self.saves += 1
        self.runs[(board, card_id)] = history

    def save_move_with_runs(self, card: Card, history: RunHistory) -> None:
        prior = self.runs.get((card.board, card.id))
        self.save_runs(card.board, card.id, history)
        try:
            self.save_card(card)
        except BaseException:
            if prior is None:
                self.runs.pop((card.board, card.id), None)
            else:
                self.runs[(card.board, card.id)] = prior
            raise

    def comment_thread(self, board: str, card_id: str) -> CommentThread:
        return self.threads.get((board, card_id), EMPTY_THREAD)

    def add_comment(self, board: str, card_id: str, comment: Comment) -> CommentThread:
        thread = self.comment_thread(board, card_id).added(comment)
        self.threads[(board, card_id)] = thread
        return thread

    def record_event(self, event: AnyEvent) -> None:
        self.events.append(
            StoredEvent(
                event_id=event.id,
                kind=event.kind,
                payload_json=json.dumps(event.to_json(), separators=(",", ":")),
                created_at=event.at,
            )
        )

    def list_events_after(
        self, last_event_id: str, board: str | None = None
    ) -> list[StoredEvent]:
        for index, stored in enumerate(self.events):
            if stored.event_id == last_event_id:
                after = self.events[index + 1 :]
                if board is None:
                    return list(after)
                return [
                    item
                    for item in after
                    if json.loads(item.payload_json).get("board") == board
                ]
        return []

    def latest_event_id(self) -> str | None:
        return self.events[-1].event_id if self.events else None


class FakeClock:
    def __init__(self) -> None:
        self.moment = datetime(2026, 11, 27, 18, 0, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.moment

    def advance(self, seconds: int) -> None:
        self.moment += timedelta(seconds=seconds)


class Setup:
    def __init__(self) -> None:
        self.store = MemoryStore()
        self.hub = EventHub()
        self.clock = FakeClock()
        self.service = BoardService(
            self.store, self.hub, EventIdGenerator(), self.clock
        )

    def listen(self) -> Subscription:
        return self.hub.subscribe()


def run(make: Callable[[Setup], Coroutine[Any, Any, None]]) -> None:
    """Run one scenario on a fresh event loop; the hub needs a loop."""

    async def scenario() -> None:
        await make(Setup())

    asyncio.run(scenario())


def events(subscription: Subscription) -> list[Event]:
    found: list[Event] = []
    while not subscription.queue.empty():
        item = subscription.queue.get_nowait()
        assert isinstance(item, Event)  # the moves; see test_edits.py for edits
        found.append(item)
    return found


def test_create_board() -> None:
    async def scenario(s: Setup) -> None:
        listener = s.listen()
        board = await s.service.create_board(
            "alpha", "Alpha", actor=ActorClaim.unproven("owner")
        )
        assert s.store.boards["alpha"] == board
        assert board.created == "2026-11-27T18:00:00Z"
        assert events(listener) == []

    run(scenario)


def test_duplicate_board_is_refused() -> None:
    async def scenario(s: Setup) -> None:
        await s.service.create_board(
            "alpha", "Alpha", actor=ActorClaim.unproven("owner")
        )
        saves = s.store.saves
        with pytest.raises(ConflictError):
            await s.service.create_board(
                "alpha", "Other", actor=ActorClaim.unproven("owner")
            )
        assert s.store.saves == saves
        assert s.store.boards["alpha"].name == "Alpha"

    run(scenario)


def test_create_card() -> None:
    async def scenario(s: Setup) -> None:
        await s.service.create_board(
            "alpha", "Alpha", actor=ActorClaim.unproven("owner")
        )
        listener = s.listen()
        card = await s.service.create_card(
            "alpha", NewCard(title="T", body="b"), ActorClaim.unproven("me")
        )
        assert (card.id, card.lane, card.revision) == ("task-0001", "inbox", 1)
        assert card.created == card.updated == "2026-11-27T18:00:00Z"
        assert s.store.cards[("alpha", "task-0001")] == card
        [event] = events(listener)
        assert event.from_lane is None
        assert (event.lane, event.revision, event.actor) == ("inbox", 1, "me")
        assert event.key == "task-0001:inbox:1"

    run(scenario)


def test_create_card_refusals_save_nothing_and_emit_nothing() -> None:
    async def scenario(s: Setup) -> None:
        await s.service.create_board(
            "alpha", "Alpha", actor=ActorClaim.unproven("owner")
        )
        await s.service.create_board("beta", "Beta", actor=ActorClaim.unproven("owner"))
        other = await s.service.create_card(
            "beta", NewCard(title="B"), ActorClaim.unproven("me")
        )
        listener = s.listen()
        saves = s.store.saves
        with pytest.raises(NotFoundError):
            await s.service.create_card(
                "nosuch", NewCard(title="T"), ActorClaim.unproven("me")
            )
        with pytest.raises(InvalidError):
            await s.service.create_card(
                "alpha",
                NewCard(title="T", depends_on=("task-0099",)),
                ActorClaim.unproven("me"),
            )
        with pytest.raises(InvalidError):
            await s.service.create_card(
                "alpha",
                NewCard(title="T", depends_on=(other.id,)),
                ActorClaim.unproven("me"),
            )
        assert s.store.saves == saves
        assert events(listener) == []
        card = await s.service.create_card(
            "alpha", NewCard(title="T"), ActorClaim.unproven("me")
        )
        assert card.id == "task-0002"

    run(scenario)


def test_dependency_on_same_board_is_stored() -> None:
    async def scenario(s: Setup) -> None:
        await s.service.create_board(
            "alpha", "Alpha", actor=ActorClaim.unproven("owner")
        )
        first = await s.service.create_card(
            "alpha", NewCard(title="A"), ActorClaim.unproven("me")
        )
        second = await s.service.create_card(
            "alpha",
            NewCard(title="B", depends_on=(first.id,)),
            ActorClaim.unproven("me"),
        )
        assert second.depends_on == (first.id,)

    run(scenario)


def test_move_card() -> None:
    async def scenario(s: Setup) -> None:
        await s.service.create_board(
            "alpha", "Alpha", actor=ActorClaim.unproven("owner")
        )
        card = await s.service.create_card(
            "alpha", NewCard(title="T", body="b", impact=2), ActorClaim.unproven("me")
        )
        listener = s.listen()
        s.clock.advance(60)
        moved = await s.service.move_card(
            "alpha", card.id, "propose", ActorClaim.unproven("agent")
        )
        assert moved == replace(
            card,
            lane="propose",
            revision=2,
            lane_revision=2,
            previous_lane="inbox",
            updated="2026-11-27T18:01:00Z",
            lane_entered="2026-11-27T18:01:00Z",
        )
        assert s.store.cards[("alpha", card.id)] == moved
        [event] = events(listener)
        assert event.from_lane == "inbox"
        assert (event.lane, event.revision, event.actor) == ("propose", 2, "agent")
        assert event.key == f"{card.id}:propose:2"

    run(scenario)


def test_same_lane_move_changes_nothing() -> None:
    async def scenario(s: Setup) -> None:
        await s.service.create_board(
            "alpha", "Alpha", actor=ActorClaim.unproven("owner")
        )
        card = await s.service.create_card(
            "alpha", NewCard(title="T"), ActorClaim.unproven("me")
        )
        listener = s.listen()
        saves = s.store.saves
        s.clock.advance(60)
        assert (
            await s.service.move_card(
                "alpha", card.id, "inbox", ActorClaim.unproven("me")
            )
            == card
        )
        assert s.store.saves == saves
        assert events(listener) == []

    run(scenario)


def test_move_refusals_leave_everything_untouched() -> None:
    async def scenario(s: Setup) -> None:
        await s.service.create_board(
            "alpha", "Alpha", actor=ActorClaim.unproven("owner")
        )
        await s.service.create_board("beta", "Beta", actor=ActorClaim.unproven("owner"))
        card = await s.service.create_card(
            "beta", NewCard(title="T"), ActorClaim.unproven("me")
        )
        listener = s.listen()
        saves = s.store.saves
        with pytest.raises(NotFoundError):
            await s.service.move_card(
                "nosuch", card.id, "propose", ActorClaim.unproven("me")
            )
        with pytest.raises(NotFoundError):
            await s.service.move_card(
                "alpha", card.id, "propose", ActorClaim.unproven("me")
            )
        with pytest.raises(NotFoundError):
            await s.service.move_card(
                "beta", "task-0999", "propose", ActorClaim.unproven("me")
            )
        assert s.store.saves == saves
        assert s.store.cards[("beta", card.id)] == card
        assert events(listener) == []

    run(scenario)


def test_card_with_dependency_in_inbox_can_move() -> None:
    async def scenario(s: Setup) -> None:
        await s.service.create_board(
            "alpha", "Alpha", actor=ActorClaim.unproven("owner")
        )
        first = await s.service.create_card(
            "alpha", NewCard(title="A"), ActorClaim.unproven("me")
        )
        second = await s.service.create_card(
            "alpha",
            NewCard(title="B", depends_on=(first.id,)),
            ActorClaim.unproven("me"),
        )
        moved = await s.service.move_card(
            "alpha", second.id, "implement", ActorClaim.unproven("me")
        )
        assert moved.lane == "implement"

    run(scenario)


def test_concurrent_creates_get_consecutive_ids_and_ordered_events() -> None:
    async def scenario(s: Setup) -> None:
        await s.service.create_board(
            "alpha", "Alpha", actor=ActorClaim.unproven("owner")
        )
        listener = s.listen()
        cards = await asyncio.gather(
            *(
                s.service.create_card(
                    "alpha", NewCard(title=f"C{n}"), ActorClaim.unproven("me")
                )
                for n in range(20)
            )
        )
        assert [c.id for c in cards] == [f"task-{n:04d}" for n in range(1, 21)]
        received = events(listener)
        assert [e.card for e in received] == [c.id for c in cards]
        assert [e.id for e in received] == sorted(e.id for e in received)
        assert len({e.id for e in received}) == 20

    run(scenario)


def test_event_ids_keep_their_order_across_a_restart(tmp_path: Path) -> None:
    def first_event_id(data_dir: Path) -> str:
        async def scenario() -> str:
            hub = EventHub()
            with SqliteStore(data_dir) as store:
                service = BoardService(store, hub, EventIdGenerator())
                if not service.list_boards():
                    await service.create_board(
                        "alpha", "Alpha", actor=ActorClaim.unproven("owner")
                    )
                listener = hub.subscribe()
                await service.create_card(
                    "alpha", NewCard(title="T"), ActorClaim.unproven("me")
                )
                event = listener.queue.get_nowait()
                assert event is not None
                return event.id

        return asyncio.run(scenario())

    before = first_event_id(tmp_path)
    time.sleep(0.01)
    after = first_event_id(tmp_path)
    assert before < after
