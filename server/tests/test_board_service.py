import asyncio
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
from kaban.events import Event, EventHub, EventIdGenerator, Subscription
from kaban.identity import ActorClaim
from kaban.markdown_store import MarkdownStore
from kaban.models import (
    Board,
    Card,
    CardFileChanged,
    NewCard,
    WorkflowFileChanged,
    card_number,
)
from kaban.runs import RunHistory, RunsFileChanged
from kaban.workflow import DEFAULT_WORKFLOW, Workflow


class MemoryStore:
    """A Store that keeps everything in memory and counts saves."""

    def __init__(self) -> None:
        self.boards: dict[str, Board] = {}
        self.cards: dict[tuple[str, str], Card] = {}
        self.saves = 0
        # Ids of cards whose file a person is pretended to have changed.
        self.hand_edited: set[str] = set()
        self.workflows: dict[str, Workflow] = {}
        # Boards whose workflow file a person is pretended to have changed.
        self.hand_edited_workflows: set[str] = set()
        self.runs: dict[tuple[str, str], RunHistory] = {}
        # Ids of cards whose runs file a person is pretended to have changed.
        self.hand_edited_runs: set[str] = set()
        self.threads: dict[tuple[str, str], CommentThread] = {}

    def list_boards(self) -> list[Board]:
        return list(self.boards.values())

    def get_board(self, key: str) -> Board | None:
        return self.boards.get(key)

    def save_board(self, board: Board, workflow: Workflow | None = None) -> None:
        self.saves += 1
        if workflow is not None:
            self.workflows[board.key] = workflow
        self.boards[board.key] = board

    def get_workflow(self, board: str) -> Workflow:
        return self.workflows.get(board, DEFAULT_WORKFLOW)

    def check_workflow_file(self, board: str) -> None:
        if board in self.hand_edited_workflows:
            raise WorkflowFileChanged("changed on the disk")

    def save_workflow(self, board: str, workflow: Workflow) -> None:
        self.check_workflow_file(board)
        self.saves += 1
        self.workflows[board] = workflow

    def list_cards(self, board: str, lane: str | None = None) -> list[Card]:
        found = [c for (b, _), c in self.cards.items() if b == board]
        found = [c for c in found if lane is None or c.lane == lane]
        return sorted(found, key=lambda c: card_number(c.id))

    def get_card(self, board: str, card_id: str) -> Card | None:
        return self.cards.get((board, card_id))

    def next_card_id(self) -> str:
        highest = max((card_number(c.id) for c in self.cards.values()), default=0)
        return f"task-{highest + 1:04d}"

    def check_card_file(self, board: str, card_id: str) -> None:
        if card_id in self.hand_edited:
            raise CardFileChanged("changed on the disk")

    def save_card(self, card: Card) -> None:
        self.check_card_file(card.board, card.id)
        self.saves += 1
        self.cards[(card.board, card.id)] = card

    # Runs: added with `add-runs`, which grew the Store protocol.

    def get_runs(self, board: str, card_id: str) -> RunHistory:
        return self.runs.get((board, card_id), RunHistory())

    def check_runs_file(self, board: str, card_id: str) -> None:
        if card_id in self.hand_edited_runs:
            raise RunsFileChanged("changed on the disk")

    def save_runs(self, board: str, card_id: str, history: RunHistory) -> None:
        self.check_runs_file(board, card_id)
        self.saves += 1
        self.runs[(board, card_id)] = history

    # Comments (the add-card-comments change): kept in memory, never refused
    # for a changed file. The comment service tests use their own store.
    def comment_thread(self, board: str, card_id: str) -> CommentThread:
        return self.threads.get((board, card_id), EMPTY_THREAD)

    def add_comment(self, board: str, card_id: str, comment: Comment) -> CommentThread:
        thread = self.comment_thread(board, card_id).added(comment)
        self.threads[(board, card_id)] = thread
        return thread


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
            service = BoardService(MarkdownStore(data_dir), hub, EventIdGenerator())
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
