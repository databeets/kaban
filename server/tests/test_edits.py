"""`BoardService.edit_card` and the `card.updated` event, on an in-memory store."""

import pytest

from kaban.board_service import (
    ConflictError,
    InvalidError,
    NotFoundError,
    StaleRevisionError,
)
from kaban.events import AnyEvent, Subscription, UpdatedEvent
from kaban.identity import ActorClaim
from kaban.models import Card, CardChanges, NewCard
from tests.test_board_service import Setup, run


def drain(subscription: Subscription) -> list[AnyEvent]:
    found: list[AnyEvent] = []
    while not subscription.queue.empty():
        found.append(subscription.queue.get_nowait())
    return found


async def new_card(s: Setup, **fields: object) -> Card:
    if s.store.get_board("alpha") is None:
        await s.service.create_board(
            "alpha", "Alpha", actor=ActorClaim.unproven("owner")
        )
    return await s.service.create_card(
        "alpha",
        NewCard(title="T", **fields),  # type: ignore[arg-type]
        ActorClaim.unproven("me"),
    )


async def edit(
    s: Setup, card: Card, changes: CardChanges, revision: int | None = None
) -> Card:
    return await s.service.edit_card(
        card.board,
        card.id,
        changes,
        card.revision if revision is None else revision,
        ActorClaim.unproven("agent:orchestrator"),
    )


def test_edit_replaces_named_fields_only() -> None:
    async def scenario(s: Setup) -> None:
        card = await new_card(s, body="b", impact=2, goal="g")
        s.clock.advance(30)
        edited = await edit(s, card, {"title": "New", "goal": None})
        assert edited == Card(
            id=card.id,
            board="alpha",
            title="New",
            lane="inbox",
            revision=2,
            created=card.created,
            updated="2026-11-27T18:00:30Z",
            # An edit keeps the time the card entered its lane.
            lane_entered=card.created,
            lane_revision=1,
            body="b",
            impact=2,
            goal=None,
        )
        assert s.store.cards[("alpha", card.id)] == edited

    run(scenario)


def test_edit_publishes_one_updated_event() -> None:
    async def scenario(s: Setup) -> None:
        card = await new_card(s)
        listener = s.listen()
        s.clock.advance(5)
        edited = await edit(s, card, {"title": "New", "goal": "g1"})
        [event] = drain(listener)
        assert isinstance(event, UpdatedEvent)
        assert event.to_json() == {
            "id": event.id,
            "at": edited.updated,
            "source": "board",
            "kind": "card.updated",
            "board": "alpha",
            "card": card.id,
            "lane": "inbox",
            "revision": 2,
            "fields": ["goal", "title"],
            "key": f"{card.id}:updated:2",
            "actor": "agent:orchestrator",
        }

    run(scenario)


def test_the_event_lists_only_values_that_changed() -> None:
    async def scenario(s: Setup) -> None:
        card = await new_card(s, impact=2)
        listener = s.listen()
        await edit(s, card, {"impact": 2, "urgency": 3})
        [event] = drain(listener)
        assert isinstance(event, UpdatedEvent) and event.fields == ("urgency",)

    run(scenario)


def test_events_of_moves_and_edits_share_one_ordered_id_sequence() -> None:
    async def scenario(s: Setup) -> None:
        card = await new_card(s)
        listener = s.listen()
        moved = await s.service.move_card(
            "alpha", card.id, "propose", ActorClaim.unproven("me")
        )
        await edit(s, moved, {"title": "Again"})
        first, second = drain(listener)
        assert (first.kind, second.kind) == ("card.moved", "card.updated")
        assert first.id < second.id

    run(scenario)


def test_an_edit_does_not_change_lane_or_lane_revision() -> None:
    async def scenario(s: Setup) -> None:
        card = await new_card(s)
        moved = await s.service.move_card(
            "alpha", card.id, "needs-input", ActorClaim.unproven("me")
        )
        edited = await edit(s, moved, {"body": "a question"})
        assert (edited.lane, edited.revision, edited.lane_revision) == (
            "needs-input",
            3,
            2,
        )

    run(scenario)


def test_no_op_edit_changes_nothing_and_says_nothing() -> None:
    async def scenario(s: Setup) -> None:
        card = await new_card(s, impact=2)
        listener = s.listen()
        saves = s.store.saves
        s.clock.advance(60)
        same = await edit(s, card, {"title": "T", "impact": 2, "body": ""})
        assert same == card
        assert s.store.saves == saves and drain(listener) == []

    run(scenario)


def test_stale_and_future_revisions_are_refused_with_the_card() -> None:
    async def scenario(s: Setup) -> None:
        card = await new_card(s)
        current = await s.service.move_card(
            "alpha", card.id, "propose", ActorClaim.unproven("me")
        )
        listener = s.listen()
        saves = s.store.saves
        for revision in (1, 9):
            with pytest.raises(StaleRevisionError) as refused:
                await edit(s, card, {"title": "Late"}, revision=revision)
            assert refused.value.card == current
        assert s.store.saves == saves and drain(listener) == []
        assert s.store.cards[("alpha", card.id)] == current

    run(scenario)


def test_stale_revision_is_a_conflict_error() -> None:
    assert issubclass(StaleRevisionError, ConflictError)


def test_a_bad_value_is_refused_before_the_revision_is_looked_at() -> None:
    async def scenario(s: Setup) -> None:
        card = await new_card(s)
        with pytest.raises(InvalidError):
            await edit(s, card, {"impact": 4}, revision=7)
        with pytest.raises(InvalidError):
            await edit(s, card, {"title": None}, revision=7)  # type: ignore[typeddict-item]
        with pytest.raises(InvalidError):
            await s.service.edit_card(
                "alpha", card.id, {"title": "x"}, 1, ActorClaim.unproven(" ")
            )

    run(scenario)


def test_unknown_card_and_board_are_not_found() -> None:
    async def scenario(s: Setup) -> None:
        card = await new_card(s)
        with pytest.raises(NotFoundError):
            await s.service.edit_card(
                "alpha", "task-9999", {"title": "x"}, 1, ActorClaim.unproven("me")
            )
        with pytest.raises(NotFoundError):
            await s.service.edit_card(
                "nosuch", card.id, {"title": "x"}, 1, ActorClaim.unproven("me")
            )
        await s.service.create_board("beta", "Beta", actor=ActorClaim.unproven("owner"))
        with pytest.raises(NotFoundError):
            await s.service.edit_card(
                "beta", card.id, {"title": "x"}, 1, ActorClaim.unproven("me")
            )

    run(scenario)


def test_refusals_leave_the_store_and_the_hub_alone() -> None:
    async def scenario(s: Setup) -> None:
        card = await new_card(s)
        listener = s.listen()
        saves = s.store.saves
        attempts: list[tuple[CardChanges, int]] = [
            ({"impact": 9}, 1),
            ({"depends_on": (card.id,)}, 1),
            ({"depends_on": ("task-0099",)}, 1),
            ({"title": "x"}, 5),
        ]
        for changes, revision in attempts:
            with pytest.raises((InvalidError, StaleRevisionError)):
                await edit(s, card, changes, revision=revision)
        assert s.store.saves == saves and drain(listener) == []
        assert s.store.cards[("alpha", card.id)] == card

    run(scenario)


def test_dependencies_follow_the_create_rules() -> None:
    async def scenario(s: Setup) -> None:
        a = await new_card(s)
        card = await new_card(s)
        with pytest.raises(InvalidError, match="repeat"):
            await edit(s, card, {"depends_on": (a.id, a.id)})
        with pytest.raises(InvalidError, match="not on this board"):
            await edit(s, card, {"depends_on": ("task-0099",)})
        await s.service.create_board("beta", "Beta", actor=ActorClaim.unproven("owner"))
        foreign = await s.service.create_card(
            "beta", NewCard(title="B"), ActorClaim.unproven("me")
        )
        with pytest.raises(InvalidError, match="not on this board"):
            await edit(s, card, {"depends_on": (foreign.id,)})
        edited = await edit(s, card, {"depends_on": (a.id,)})
        assert edited.depends_on == (a.id,)
        cleared = await edit(s, edited, {"depends_on": ()})
        assert cleared.depends_on == ()

    run(scenario)


def test_a_card_cannot_depend_on_itself() -> None:
    async def scenario(s: Setup) -> None:
        card = await new_card(s)
        with pytest.raises(InvalidError, match="itself"):
            await edit(s, card, {"depends_on": (card.id,)})

    run(scenario)


def test_a_two_card_cycle_is_refused() -> None:
    async def scenario(s: Setup) -> None:
        a = await new_card(s)
        b = await new_card(s, depends_on=(a.id,))
        with pytest.raises(InvalidError, match="cycle"):
            await edit(s, a, {"depends_on": (b.id,)})

    run(scenario)


def test_a_three_card_cycle_is_refused() -> None:
    async def scenario(s: Setup) -> None:
        a = await new_card(s)
        b = await new_card(s, depends_on=(a.id,))
        c = await new_card(s, depends_on=(b.id,))
        with pytest.raises(InvalidError, match="cycle"):
            await edit(s, a, {"depends_on": (c.id,)})
        # Going the other way round is only a chain.
        d = await new_card(s)
        edited = await edit(s, d, {"depends_on": (c.id, a.id)})
        assert edited.depends_on == (c.id, a.id)

    run(scenario)


def test_a_diamond_is_not_a_cycle() -> None:
    async def scenario(s: Setup) -> None:
        a = await new_card(s)
        b = await new_card(s, depends_on=(a.id,))
        c = await new_card(s, depends_on=(a.id,))
        d = await new_card(s)
        edited = await edit(s, d, {"depends_on": (b.id, c.id)})
        assert edited.depends_on == (b.id, c.id)

    run(scenario)


def test_schedule_and_parent_edits_and_cycles() -> None:
    async def scenario(s: Setup) -> None:
        a = await new_card(s, start_date="2026-12-01", due_date="2026-12-10")
        b = await new_card(s, parent_id=a.id)
        c = await new_card(s, parent_id=b.id)
        listener = s.listen()
        saves = s.store.saves

        # Self, cycle, bad schedule range rejected without write or event.
        for bad in (
            {"parent_id": a.id},
            {"parent_id": b.id},
            {"parent_id": c.id},
            {"parent_id": "task-0099"},
            {"start_date": "2026-12-11"},
            {"due_date": "2026-11-30"},
        ):
            with pytest.raises(InvalidError):
                await edit(s, a, bad)  # type: ignore[arg-type]
        assert s.store.saves == saves and drain(listener) == []

        # Valid edit emits card.updated with sorted field names.
        edited = await edit(
            s, c, {"start_date": "2026-12-02", "due_date": "2026-12-09"}
        )
        [ev] = drain(listener)
        assert isinstance(ev, UpdatedEvent)
        assert ev.fields == ("due_date", "start_date")
        assert (edited.start_date, edited.due_date) == ("2026-12-02", "2026-12-09")

        # Clearing parent_id and dates works cleanly.
        cleared = await edit(
            s, edited, {"start_date": None, "due_date": None, "parent_id": None}
        )
        assert (cleared.start_date, cleared.due_date, cleared.parent_id) == (
            None,
            None,
            None,
        )

    run(scenario)


def test_move_with_a_revision() -> None:
    async def scenario(s: Setup) -> None:
        card = await new_card(s)
        with pytest.raises(StaleRevisionError) as refused:
            await s.service.move_card(
                "alpha", card.id, "propose", ActorClaim.unproven("me"), revision=2
            )
        assert refused.value.card == card
        assert s.store.cards[("alpha", card.id)] == card
        moved = await s.service.move_card(
            "alpha", card.id, "propose", ActorClaim.unproven("me"), revision=1
        )
        assert (moved.lane, moved.revision, moved.lane_revision) == ("propose", 2, 2)

    run(scenario)


def test_a_move_without_a_revision_behaves_as_before() -> None:
    async def scenario(s: Setup) -> None:
        card = await new_card(s)
        await edit(s, card, {"title": "x"})
        moved = await s.service.move_card(
            "alpha", card.id, "verify", ActorClaim.unproven("me")
        )
        assert (moved.revision, moved.lane_revision) == (3, 3)

    run(scenario)


@pytest.mark.parametrize(
    "changes",
    [
        {"lane": "archive"},
        {"revision": 9},
        {"lane_revision": 1},
        {"id": "task-0002"},
        {"title": "ok", "created": "x"},
        {},
    ],
)
def test_the_service_refuses_keys_that_are_not_editable_and_empty_changes(
    changes: dict[str, object],
) -> None:
    async def scenario(s: Setup) -> None:
        card = await new_card(s)
        listener = s.listen()
        saves = s.store.saves
        with pytest.raises(InvalidError):
            await edit(s, card, changes)  # type: ignore[arg-type]
        assert s.store.cards[("alpha", card.id)] == card
        assert s.store.saves == saves and drain(listener) == []

    run(scenario)


def test_a_missing_title_is_named_once_in_the_message() -> None:
    async def scenario(s: Setup) -> None:
        card = await new_card(s)
        with pytest.raises(InvalidError) as refused:
            await edit(s, card, {"title": None})  # type: ignore[typeddict-item]
        assert str(refused.value) == "title must be a string"

    run(scenario)
