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
from kaban.comments import Comment, CommentThread
from kaban.events import (
    CommentedEvent,
    EventHub,
    EventIdGenerator,
    Subscription,
    UpdatedEvent,
)
from kaban.identity import ActorClaim, ActorMismatchError
from kaban.models import Card, NewCard
from tests.test_board_service import FakeClock, MemoryStore

OWNER = ActorClaim.unproven("owner")
DISPATCHER = ActorClaim.unproven("dispatcher")


class CommentStore(MemoryStore):
    """A MemoryStore that counts comment writes."""

    def __init__(self) -> None:
        super().__init__()
        self.comment_saves = 0

    def add_comment(self, board: str, card_id: str, comment: Comment) -> CommentThread:
        thread = self.comment_thread(board, card_id).added(comment)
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


# Auto-resume on owner answer


async def _needs_input_card(
    s: Setup, *, with_run_question: bool = True
) -> tuple[Card, str]:
    card = await s.card()
    moved = await s.service.move_card("alpha", card.id, "propose", OWNER)
    claimed = await s.service.claim_run(
        "alpha", card.id, moved.lane_revision, DISPATCHER
    )
    q = await s.add(
        card, "Which store?", kind="question", actor=ActorClaim.unproven("agent:w")
    )
    await s.service.report_run(
        "alpha",
        card.id,
        claimed.id,
        "needs-input",
        DISPATCHER,
        question=q.id if with_run_question else None,
    )
    return moved, q.id


def test_owner_answer_auto_resumes_needs_input_run_in_agent_lane() -> None:
    async def scenario(s: Setup) -> None:
        card, qid = await _needs_input_card(s)
        listener = s.hub.subscribe()
        s.clock.advance(10)
        answer = await s.add(
            card, "Use SQLite.", kind="answer", answers=qid, actor=OWNER
        )
        events = []
        while not listener.queue.empty():
            events.append(listener.queue.get_nowait())
        assert len(events) == 2
        commented_ev, updated_ev = events
        assert isinstance(commented_ev, CommentedEvent)
        assert isinstance(updated_ev, UpdatedEvent)
        assert commented_ev.id < updated_ev.id
        assert updated_ev.board == "alpha"
        assert updated_ev.card == card.id
        assert updated_ev.lane == "propose"
        assert updated_ev.revision == card.revision + 1
        assert updated_ev.fields == ("lane_revision",)
        assert updated_ev.actor == "owner"
        assert updated_ev.at == answer.created

        reloaded = s.service.get_card("alpha", card.id)
        assert reloaded.revision == card.revision + 1
        assert reloaded.lane_revision == card.revision + 1
        assert reloaded.updated == answer.created
        assert reloaded.lane_entered == card.lane_entered

        # A fresh run can now be claimed in the same lane at the bumped lane_revision.
        resumed = await s.service.claim_run(
            "alpha", card.id, reloaded.lane_revision, DISPATCHER
        )
        assert (resumed.id, resumed.lane, resumed.lane_revision) == (
            "r2",
            "propose",
            reloaded.lane_revision,
        )

    run(scenario)


def test_owner_answer_resumes_when_run_question_is_none_and_all_resolved() -> None:
    async def scenario(s: Setup) -> None:
        card, qid = await _needs_input_card(s, with_run_question=False)
        listener = s.hub.subscribe()
        await s.add(card, "Done.", kind="answer", answers=qid, actor=OWNER)
        kinds = []
        while not listener.queue.empty():
            kinds.append(listener.queue.get_nowait().kind)
        assert kinds == ["card.commented", "card.updated"]
        assert s.service.get_card("alpha", card.id).lane_revision == card.revision + 1

    run(scenario)


def test_owner_answer_to_unrelated_question_does_not_auto_resume() -> None:
    async def scenario(s: Setup) -> None:
        card, q1 = await _needs_input_card(s, with_run_question=True)
        q2 = await s.add(card, "Extra question?", kind="question", actor=OWNER)
        listener = s.hub.subscribe()
        # Answering q2 leaves q1 (the run's question) open -> no auto-resume.
        await s.add(card, "Side note.", kind="answer", answers=q2.id, actor=OWNER)
        assert [e.kind for e in commented(listener)] == ["card.commented"]
        assert s.service.get_card("alpha", card.id).lane_revision == card.lane_revision

        # Answering q1 (matching visit.question) auto-resumes even with q2 answered.
        await s.add(card, "Main answer.", kind="answer", answers=q1, actor=OWNER)
        assert s.service.get_card("alpha", card.id).lane_revision == card.revision + 1

    run(scenario)


@pytest.mark.parametrize("actor_name", ["agent:helper", "dispatcher"])
def test_non_owner_answer_does_not_auto_resume(actor_name: str) -> None:
    async def scenario(s: Setup) -> None:
        card, qid = await _needs_input_card(s)
        listener = s.hub.subscribe()
        await s.add(
            card,
            "I think so.",
            kind="answer",
            answers=qid,
            actor=ActorClaim.unproven(actor_name),
        )
        assert [e.kind for e in commented(listener)] == ["card.commented"]
        reloaded = s.service.get_card("alpha", card.id)
        assert reloaded.revision == card.revision
        assert reloaded.lane_revision == card.lane_revision

    run(scenario)


def test_non_needs_input_states_and_non_agent_lanes_do_not_auto_resume() -> None:
    async def scenario(s: Setup) -> None:
        # 1. Non-agent lane (inbox / approve) with open question.
        q_card = await s.card()
        q1 = await s.add(q_card, "Q?", kind="question", actor=OWNER)
        listener = s.hub.subscribe()
        await s.add(q_card, "A.", kind="answer", answers=q1.id, actor=OWNER)
        assert [e.kind for e in commented(listener)] == ["card.commented"]
        assert (
            s.service.get_card("alpha", q_card.id).lane_revision
            == q_card.lane_revision
        )

        # 2. Agent lane with failed run (not needs-input).
        f_card = await s.card()
        moved = await s.service.move_card("alpha", f_card.id, "propose", OWNER)
        q2 = await s.add(moved, "Q?", kind="question", actor=OWNER)
        r = await s.service.claim_run(
            "alpha", f_card.id, moved.lane_revision, DISPATCHER
        )
        await s.service.report_run("alpha", f_card.id, r.id, "failed", DISPATCHER)
        while not listener.queue.empty():
            listener.queue.get_nowait()
        await s.add(moved, "A.", kind="answer", answers=q2.id, actor=OWNER)
        assert [e.kind for e in commented(listener)] == ["card.commented"]
        assert (
            s.service.get_card("alpha", f_card.id).lane_revision == moved.lane_revision
        )

        # 3. Agent lane with previous-visit needs-input run, no run on current visit.
        p_card = await s.card()
        p1 = await s.service.move_card("alpha", p_card.id, "propose", OWNER)
        pq = await s.add(p1, "Q?", kind="question", actor=OWNER)
        pr = await s.service.claim_run("alpha", p_card.id, p1.lane_revision, DISPATCHER)
        await s.service.report_run(
            "alpha", p_card.id, pr.id, "needs-input", DISPATCHER, question=pq.id
        )
        await s.service.move_card("alpha", p_card.id, "inbox", OWNER)
        p2 = await s.service.move_card("alpha", p_card.id, "propose", OWNER)
        while not listener.queue.empty():
            listener.queue.get_nowait()
        await s.add(p2, "A.", kind="answer", answers=pq.id, actor=OWNER)
        assert [e.kind for e in commented(listener)] == ["card.commented"]
        assert s.service.get_card("alpha", p_card.id).lane_revision == p2.lane_revision

    run(scenario)
