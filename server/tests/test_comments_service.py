"""`BoardService` comments with an in-memory store, and the event (3.2, 3.3)."""

import asyncio
from collections.abc import Callable, Coroutine
from dataclasses import dataclass, field
from typing import Any

import pytest

from kaban.board_service import (
    BoardService,
    ConflictError,
    InvalidError,
    NotFoundError,
)
from kaban.comments import Comment, CommentsFileChanged, CommentThread
from kaban.events import CommentedEvent, EventHub, EventIdGenerator, Subscription
from kaban.identity import ActorClaim, ActorMismatchError
from kaban.models import Card, NewCard
from tests.test_board_service import FakeClock, MemoryStore

OWNER = ActorClaim.unproven("owner")


class CommentStore(MemoryStore):
    """A MemoryStore that counts comment writes and can pretend a hand edit."""

    def __init__(self) -> None:
        super().__init__()
        self.comment_saves = 0
        self.hand_edited_comments: set[str] = set()

    def add_comment(self, board: str, card_id: str, comment: Comment) -> CommentThread:
        thread = self.comment_thread(board, card_id).added(comment)
        if card_id in self.hand_edited_comments:
            raise CommentsFileChanged("changed on the disk")
        self.comment_saves += 1
        self.threads[(board, card_id)] = thread
        return thread


@dataclass
class Setup:
    store: CommentStore = field(default_factory=CommentStore)
    hub: EventHub = field(default_factory=EventHub)
    clock: FakeClock = field(default_factory=FakeClock)

    @property
    def service(self) -> BoardService:
        return BoardService(self.store, self.hub, EVENT_IDS, self.clock)

    async def card(self, board: str = "alpha") -> Card:
        if self.store.get_board(board) is None:
            await self.service.create_board(board, board.title(), actor=OWNER)
        return await self.service.create_card(board, NewCard(title="T"), OWNER)

    async def add(self, card: Card, text: str = "x", **options: Any) -> Comment:
        actor = options.pop("actor", OWNER)
        return await self.service.add_comment(
            card.board, card.id, text, actor, **options
        )


EVENT_IDS = EventIdGenerator()


def run(make: Callable[[Setup], Coroutine[Any, Any, None]]) -> None:
    async def scenario() -> None:
        await make(Setup())

    asyncio.run(scenario())


def commented(subscription: Subscription) -> list[CommentedEvent]:
    found: list[CommentedEvent] = []
    while not subscription.queue.empty():
        item = subscription.queue.get_nowait()
        assert isinstance(item, CommentedEvent), item
        found.append(item)
    return found


def test_a_comment_is_added_with_its_values() -> None:
    async def scenario(s: Setup) -> None:
        card = await s.card()
        s.clock.advance(5)
        made = await s.add(card, "Started.", actor=ActorClaim.unproven("agent:w"))
        assert made == Comment(
            id="c1",
            kind="comment",
            answers=None,
            author="agent:w",
            created="2026-11-27T18:00:05Z",
            text="Started.",
        )
        assert s.service.list_comments("alpha", card.id) == (made,)

    run(scenario)


def test_ids_count_per_card() -> None:
    async def scenario(s: Setup) -> None:
        first, second = await s.card(), await s.card()
        assert [(await s.add(first)).id for _ in range(3)] == ["c1", "c2", "c3"]
        assert (await s.add(second)).id == "c1"

    run(scenario)


def test_a_comment_leaves_the_card_as_it_is() -> None:
    async def scenario(s: Setup) -> None:
        card = await s.card()
        saves = s.store.saves
        s.clock.advance(60)
        await s.add(card, kind="question")
        assert s.store.get_card("alpha", card.id) == card
        assert s.store.saves == saves
        # An edit based on the revision read before the comment still applies.
        edited = await s.service.edit_card("alpha", card.id, {"title": "New"}, 1, OWNER)
        assert edited.revision == 2

    run(scenario)


def test_the_author_is_the_tokens_actor() -> None:
    async def scenario(s: Setup) -> None:
        card = await s.card()
        token = ActorClaim(proven="dispatcher", declared=None)
        assert (await s.add(card, actor=token)).author == "dispatcher"
        with pytest.raises(ActorMismatchError):
            await s.add(card, actor=ActorClaim(proven="dispatcher", declared="owner"))

    run(scenario)


def test_a_plain_name_is_refused() -> None:
    async def scenario(s: Setup) -> None:
        card = await s.card()
        plain: Any = "owner"
        with pytest.raises(TypeError, match="ActorClaim"):
            await s.add(card, actor=plain)
        assert s.store.comment_saves == 0

    run(scenario)


# Refusals: each leaves the store and the hub as they were.


async def refused(s: Setup, card: Card, error: type[Exception], **options: Any) -> None:
    listener = s.hub.subscribe()
    saves, before = s.store.comment_saves, s.store.comment_thread("alpha", card.id)
    with pytest.raises(error):
        await s.add(card, **options)
    assert s.store.comment_saves == saves
    assert s.store.comment_thread("alpha", card.id) == before
    assert commented(listener) == []
    s.hub.unsubscribe(listener)


def test_unknown_board_and_card_are_404() -> None:
    async def scenario(s: Setup) -> None:
        card = await s.card()
        beta = await s.card("beta")
        for board, card_id in (("nosuch", card.id), ("alpha", "task-9999")):
            with pytest.raises(NotFoundError):
                await s.service.add_comment(board, card_id, "x", OWNER)
            with pytest.raises(NotFoundError):
                s.service.list_comments(board, card_id)
        with pytest.raises(NotFoundError):
            await s.service.add_comment("alpha", beta.id, "x", OWNER)
        assert s.store.comment_saves == 0

    run(scenario)


def test_an_answer_that_names_no_question_is_400() -> None:
    async def scenario(s: Setup) -> None:
        card = await s.card()
        other = await s.card()
        await s.add(card)  # c1, a plain comment
        await s.add(other, kind="question")  # c1 of another card
        for target in ("c1", "c9", "C01"):
            await refused(s, card, InvalidError, kind="answer", answers=target)

    run(scenario)


def test_the_400_comes_before_the_actor_check() -> None:
    async def scenario(s: Setup) -> None:
        card = await s.card()
        mismatch = ActorClaim(proven="dispatcher", declared="owner")
        await refused(
            s, card, InvalidError, kind="answer", answers="c9", actor=mismatch
        )
        await refused(
            s, card, InvalidError, actor=ActorClaim.unproven(None)
        )  # actor required with identity off

    run(scenario)


def test_a_second_answer_is_409() -> None:
    async def scenario(s: Setup) -> None:
        card = await s.card()
        await s.add(card, kind="question")
        await s.add(card, kind="answer", answers="c1")
        await refused(s, card, ConflictError, kind="answer", answers="c1")

    run(scenario)


def test_a_full_card_is_409() -> None:
    async def scenario(s: Setup) -> None:
        card = await s.card()
        for _ in range(500):
            await s.add(card)
        listener = s.hub.subscribe()
        with pytest.raises(ConflictError, match="full"):
            await s.add(card)
        assert commented(listener) == []

    run(scenario)


def test_a_hand_edited_comments_file_is_409() -> None:
    async def scenario(s: Setup) -> None:
        card = await s.card()
        await s.add(card)
        s.store.hand_edited_comments.add(card.id)
        await refused(s, card, ConflictError)

    run(scenario)


def test_comments_in_every_lane_and_by_every_actor() -> None:
    async def scenario(s: Setup) -> None:
        card = await s.card()
        await s.service.move_card("alpha", card.id, "archive", OWNER)
        made = await s.add(card, kind="question", actor=ActorClaim.unproven("agent:x"))
        assert made.kind == "question"

    run(scenario)


# 3.3 The event


def test_one_event_per_comment_with_the_fourteen_keys() -> None:
    async def scenario(s: Setup) -> None:
        card = await s.card()
        await s.service.move_card("alpha", card.id, "propose", OWNER)
        await s.add(card)
        listener = s.hub.subscribe()
        writer = ActorClaim.unproven("agent:writer")
        await s.add(card, "Which store?", kind="question", actor=writer)
        (event,) = commented(listener)
        data = event.to_json()
        assert data == {
            "id": event.id,
            "at": "2026-11-27T18:00:00Z",
            "source": "board",
            "kind": "card.commented",
            "board": "alpha",
            "card": card.id,
            "lane": "propose",
            "comment": "c2",
            "comment_kind": "question",
            "answers": None,
            "comment_count": 2,
            "open_questions": ["c2"],
            "key": f"{card.id}:comment:c2",
            "actor": "agent:writer",
        }
        assert "Which store?" not in str(data)

    run(scenario)


def test_an_answers_event() -> None:
    async def scenario(s: Setup) -> None:
        card = await s.card()
        await s.add(card, kind="question")
        listener = s.hub.subscribe()
        await s.add(card, "Files.", kind="answer", answers="c1")
        (event,) = commented(listener)
        assert (event.comment, event.comment_kind, event.answers) == (
            "c2",
            "answer",
            "c1",
        )
        assert (event.comment_count, event.open_questions, event.actor) == (
            2,
            (),
            "owner",
        )

    run(scenario)


def test_the_event_shares_the_one_id_sequence() -> None:
    async def scenario(s: Setup) -> None:
        card = await s.card()
        listener = s.hub.subscribe()
        await s.service.move_card("alpha", card.id, "propose", OWNER)
        await s.add(card)
        await s.service.edit_card("alpha", card.id, {"title": "N"}, 2, OWNER)
        kinds, ids = [], []
        while not listener.queue.empty():
            event = listener.queue.get_nowait()
            kinds.append(event.kind)
            ids.append(event.id)
        assert kinds == ["card.moved", "card.commented", "card.updated"]
        assert ids == sorted(ids) and len(set(ids)) == 3

    run(scenario)
