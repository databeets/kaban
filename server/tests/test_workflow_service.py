"""The service enforces each board's workflow: start lane, moves, replacement."""

from collections.abc import Callable, Coroutine
from typing import Any

import pytest

from kaban.board_service import (
    ForbiddenError,
    InvalidError,
    LanesInUseError,
    MoveNotAllowedError,
    StaleRevisionError,
)
from kaban.events import AnyEvent, Event, Subscription, WorkflowReplaced
from kaban.identity import ActorClaim
from kaban.models import Card, NewCard
from kaban.workflow import DEFAULT_WORKFLOW, Workflow, parse_workflow
from tests.test_board_service import Setup, run
from tests.workflow_helpers import document_review, factory

DOCS = parse_workflow(document_review())
FACTORY = parse_workflow(factory())


def drained(subscription: Subscription) -> list[AnyEvent]:
    found: list[AnyEvent] = []
    while not subscription.queue.empty():
        found.append(subscription.queue.get_nowait())
    return found


def without(data: dict[str, Any], slugs: set[str]) -> Workflow:
    """A definition without these lanes and the transitions that name them."""
    data["lanes"] = [lane for lane in data["lanes"] if lane["slug"] not in slugs]
    data["transitions"] = [
        row
        for row in data["transitions"]
        if row["from"] not in slugs and row["to"] not in slugs
    ]
    return parse_workflow(data)


Scenario = Callable[[Setup], Coroutine[Any, Any, None]]


async def docs_card(s: Setup) -> Card:
    """Board `docs` with the document-review example and one new card on it."""
    await s.service.create_board(
        "docs", "Docs", DOCS, actor=ActorClaim.unproven("owner")
    )
    return await s.service.create_card(
        "docs", NewCard(title="Review"), ActorClaim.unproven("owner")
    )


async def walk(s: Setup, card: Card, *steps: tuple[str, str]) -> Card:
    for lane, actor in steps:
        card = await s.service.move_card(
            card.board, card.id, lane, ActorClaim.unproven(actor)
        )
    return card


async def refused_without_effect(
    s: Setup, error: type[Exception], card: Card, lane: str, actor: str
) -> None:
    """The move raises `error`, and the store and the hub are left untouched."""
    listener = s.listen()
    saves = s.store.saves
    with pytest.raises(error):
        await s.service.move_card(card.board, card.id, lane, ActorClaim.unproven(actor))
    assert s.store.saves == saves
    assert s.store.cards[(card.board, card.id)] == card
    assert drained(listener) == []


# 4.1 boards with a workflow, and the start lane


def test_boards_are_created_with_each_example() -> None:
    async def scenario(s: Setup) -> None:
        listener = s.listen()
        await s.service.create_board(
            "docs", "Docs", DOCS, actor=ActorClaim.unproven("owner")
        )
        await s.service.create_board(
            "build", "Build", FACTORY, actor=ActorClaim.unproven("owner")
        )
        await s.service.create_board(
            "alpha", "Alpha", actor=ActorClaim.unproven("owner")
        )
        assert s.service.get_workflow("docs") == DOCS
        assert s.service.get_workflow("build") == FACTORY
        assert s.service.get_workflow("alpha") is DEFAULT_WORKFLOW
        assert drained(listener) == []  # creating a board emits nothing

    run(scenario)


def test_a_card_starts_in_the_workflow_start_lane() -> None:
    async def scenario(s: Setup) -> None:
        await s.service.create_board(
            "docs", "Docs", DOCS, actor=ActorClaim.unproven("owner")
        )
        listener = s.listen()
        card = await s.service.create_card(
            "docs", NewCard(title="R"), ActorClaim.unproven("agent:writer")
        )
        assert (card.lane, card.revision, card.lane_revision) == ("drafted", 1, 1)
        assert card.previous_lane is None
        [event] = drained(listener)
        assert isinstance(event, Event)
        assert (event.lane, event.from_lane, event.key) == (
            "drafted",
            None,
            f"{card.id}:drafted:1",
        )

    run(scenario)


# 4.2 moves follow the workflow


def test_document_review_from_draft_to_decision() -> None:
    async def scenario(s: Setup) -> None:
        card = await docs_card(s)
        listener = s.listen()
        done = await walk(
            s,
            card,
            ("open-for-comment", "owner"),
            ("revising", "dispatcher"),
            ("awaiting-decision", "dispatcher"),
            ("decided", "owner"),
        )
        assert (done.lane, done.revision, done.lane_revision) == ("decided", 5, 5)
        assert done.previous_lane == "awaiting-decision"
        moves = [e for e in drained(listener) if isinstance(e, Event)]
        assert [(e.from_lane, e.lane) for e in moves] == [
            ("drafted", "open-for-comment"),
            ("open-for-comment", "revising"),
            ("revising", "awaiting-decision"),
            ("awaiting-decision", "decided"),
        ]

    run(scenario)


def test_sent_back_for_another_round_of_comments() -> None:
    async def scenario(s: Setup) -> None:
        card = await walk(
            s,
            await docs_card(s),
            ("open-for-comment", "owner"),
            ("revising", "owner"),
            ("awaiting-decision", "dispatcher"),
        )
        back = await walk(s, card, ("open-for-comment", "owner"))
        assert back.lane == "open-for-comment"

    run(scenario)


def test_a_move_the_workflow_does_not_list_is_409() -> None:
    async def scenario(s: Setup) -> None:
        card = await docs_card(s)
        await refused_without_effect(
            s, MoveNotAllowedError, card, "decided", "dispatcher"
        )
        moved = await walk(s, card, ("decided", "owner"))
        assert moved.lane == "decided"

    run(scenario)


def test_no_transition_comes_before_the_actor_kind() -> None:
    async def scenario(s: Setup) -> None:
        card = await docs_card(s)
        await refused_without_effect(
            s, MoveNotAllowedError, card, "decided", "agent:writer"
        )

    run(scenario)


@pytest.mark.parametrize(
    ("steps", "lane", "actor"),
    [
        ((), "open-for-comment", "agent:writer"),
        ((), "open-for-comment", "Owner"),  # names match exactly
        (
            (
                ("open-for-comment", "owner"),
                ("revising", "owner"),
                ("awaiting-decision", "dispatcher"),
            ),
            "decided",
            "dispatcher",
        ),
    ],
    ids=["agent", "unlisted name", "dispatcher decides"],
)
def test_the_wrong_kind_of_actor_is_403(
    steps: tuple[tuple[str, str], ...], lane: str, actor: str
) -> None:
    async def scenario(s: Setup) -> None:
        card = await walk(s, await docs_card(s), *steps)
        await refused_without_effect(s, ForbiddenError, card, lane, actor)

    run(scenario)


def test_a_listed_name_counts_as_its_kind() -> None:
    async def scenario(s: Setup) -> None:
        data = document_review()
        data["actors"]["owner"] = ["owner", "desk"]
        await s.service.create_board(
            "docs", "Docs", parse_workflow(data), actor=ActorClaim.unproven("owner")
        )
        card = await s.service.create_card(
            "docs", NewCard(title="R"), ActorClaim.unproven("owner")
        )
        moved = await walk(s, card, ("open-for-comment", "desk"))
        assert moved.lane == "open-for-comment"

    run(scenario)


async def factory_card(s: Setup, *steps: tuple[str, str]) -> Card:
    await s.service.create_board(
        "build", "Build", FACTORY, actor=ActorClaim.unproven("owner")
    )
    card = await s.service.create_card(
        "build", NewCard(title="Change"), ActorClaim.unproven("owner")
    )
    return await walk(s, card, *steps)


def test_backlog_rules_of_the_factory_example() -> None:
    async def scenario(s: Setup) -> None:
        card = await factory_card(s, ("propose", "owner"))
        await refused_without_effect(s, ForbiddenError, card, "approve", "agent:helper")
        parked = await walk(s, card, ("backlog", "owner"))
        assert parked.lane == "backlog"
        archived = await walk(s, parked, ("archive", "owner"))
        assert archived.lane == "archive"
        reopened = await walk(s, archived, ("inbox", "owner"))
        assert reopened.lane == "inbox"
        await refused_without_effect(
            s, MoveNotAllowedError, reopened, "implement", "dispatcher"
        )
        assert (await walk(s, reopened, ("implement", "owner"))).lane == "implement"

    run(scenario)


def test_factory_backwards_moves_from_active_lanes() -> None:
    async def scenario(s: Setup) -> None:
        await s.service.create_board(
            "build", "Build", FACTORY, actor=ActorClaim.unproven("owner")
        )

        async def new_card(*steps: tuple[str, str]) -> Card:
            card = await s.service.create_card(
                "build", NewCard(title="Change"), ActorClaim.unproven("owner")
            )
            return await walk(s, card, *steps)

        for target in ("backlog", "inbox", "propose", "archive"):
            card = await new_card(("propose", "owner"), ("needs-input", "dispatcher"))
            assert (await walk(s, card, (target, "owner"))).lane == target

        for target in ("approve", "propose", "inbox", "backlog"):
            card = await new_card(
                ("propose", "owner"), ("approve", "dispatcher"), ("implement", "owner")
            )
            assert (await walk(s, card, (target, "owner"))).lane == target

        for target in ("propose", "inbox", "backlog"):
            card = await new_card(
                ("propose", "owner"),
                ("approve", "dispatcher"),
                ("implement", "owner"),
                ("verify", "dispatcher"),
            )
            assert (await walk(s, card, (target, "owner"))).lane == target

    run(scenario)


def test_backlog_leads_only_back_to_inbox_or_archive() -> None:
    async def scenario(s: Setup) -> None:
        card = await factory_card(s, ("backlog", "owner"))
        await refused_without_effect(
            s, MoveNotAllowedError, card, "propose", "dispatcher"
        )
        assert (await walk(s, card, ("propose", "owner"))).lane == "propose"
        second = await s.service.create_card(
            "build", NewCard(title="Second"), ActorClaim.unproven("owner")
        )
        second = await walk(s, second, ("backlog", "owner"))
        assert (await walk(s, second, ("inbox", "owner"))).lane == "inbox"

    run(scenario)


def test_an_agent_cannot_move_a_card_into_backlog() -> None:
    async def scenario(s: Setup) -> None:
        card = await factory_card(s)
        await refused_without_effect(s, ForbiddenError, card, "backlog", "agent:helper")

    run(scenario)


def test_needs_input_goes_back_where_it_came_from() -> None:
    async def scenario(s: Setup) -> None:
        card = await factory_card(
            s, ("propose", "owner"), ("needs-input", "dispatcher")
        )
        assert card.previous_lane == "propose"
        await refused_without_effect(s, ForbiddenError, card, "propose", "dispatcher")
        back = await walk(s, card, ("propose", "owner"))
        assert (back.lane, back.previous_lane) == ("propose", "needs-input")
        other = await s.service.create_card(
            "build", NewCard(title="Other"), ActorClaim.unproven("owner")
        )
        other = await walk(
            s, other, ("propose", "owner"), ("needs-input", "dispatcher")
        )
        assert (await walk(s, other, ("implement", "owner"))).lane == "implement"

    run(scenario)


def test_previous_lane_null_matches_no_way_back() -> None:
    async def scenario(s: Setup) -> None:
        data = factory()
        data["start"] = "needs-input"
        data["transitions"] = [
            row
            for row in data["transitions"]
            if (row["from"], row["to"]) != ("needs-input", "@previous")
        ] + [{"from": "needs-input", "to": "@previous", "by": ["dispatcher"]}]
        await s.service.create_board(
            "build", "Build", parse_workflow(data), actor=ActorClaim.unproven("owner")
        )
        card = await s.service.create_card(
            "build", NewCard(title="C"), ActorClaim.unproven("owner")
        )
        assert card.previous_lane is None
        for lane in ("approve", "implement", "verify"):
            await refused_without_effect(
                s, MoveNotAllowedError, card, lane, "dispatcher"
            )
        assert (await walk(s, card, ("implement", "owner"))).lane == "implement"

    run(scenario)


def test_same_lane_move_on_a_strict_board_skips_the_rules() -> None:
    async def scenario(s: Setup) -> None:
        card = await docs_card(s)
        listener = s.listen()
        saves = s.store.saves
        same = await s.service.move_card(
            "docs", card.id, "drafted", ActorClaim.unproven("agent:writer")
        )
        assert same == card
        assert s.store.saves == saves and drained(listener) == []

    run(scenario)


@pytest.mark.parametrize("lane", ["propose", "inbox", "nosuch", "Drafted", ""])
def test_a_lane_the_board_lacks_is_400_before_the_rules(lane: str) -> None:
    async def scenario(s: Setup) -> None:
        card = await docs_card(s)
        await refused_without_effect(s, InvalidError, card, lane, "agent:writer")

    run(scenario)


def test_the_rules_come_before_a_stale_revision() -> None:
    async def scenario(s: Setup) -> None:
        card = await docs_card(s)
        with pytest.raises(ForbiddenError):
            await s.service.move_card(
                "docs",
                card.id,
                "open-for-comment",
                ActorClaim.unproven("agent:writer"),
                revision=7,
            )
        with pytest.raises(StaleRevisionError):
            await s.service.move_card(
                "docs",
                card.id,
                "open-for-comment",
                ActorClaim.unproven("owner"),
                revision=7,
            )

    run(scenario)


@pytest.mark.parametrize("actor", ["owner", "dispatcher", "agent:anything", "Owner"])
def test_any_actor_makes_any_move_on_a_default_board(actor: str) -> None:
    async def scenario(s: Setup) -> None:
        await s.service.create_board(
            "alpha", "Alpha", actor=ActorClaim.unproven("owner")
        )
        card = await s.service.create_card(
            "alpha", NewCard(title="T"), ActorClaim.unproven("owner")
        )
        for lane in ("archive", "inbox", "verify", "needs-input", "propose"):
            card = await walk(s, card, (lane, actor))
            assert card.lane == lane

    run(scenario)


# 4.3 the list filter


def test_list_filter_uses_the_board_lanes() -> None:
    async def scenario(s: Setup) -> None:
        card = await docs_card(s)
        await s.service.create_card(
            "docs", NewCard(title="Other"), ActorClaim.unproven("owner")
        )
        await walk(s, card, ("open-for-comment", "owner"))
        listed = s.service.list_cards("docs", "open-for-comment")
        assert [c.id for c in listed] == [card.id]
        assert len(s.service.list_cards("docs", "drafted")) == 1
        with pytest.raises(InvalidError, match="^lane"):
            s.service.list_cards("docs", "inbox")

    run(scenario)


# 4.4 reading and replacing


async def replaced(s: Setup, board: str, workflow: Workflow, actor: str) -> Workflow:
    return await s.service.replace_workflow(board, workflow, ActorClaim.unproven(actor))


def test_a_default_board_adopts_the_factory_example() -> None:
    async def scenario(s: Setup) -> None:
        await s.service.create_board(
            "alpha", "Alpha", actor=ActorClaim.unproven("owner")
        )
        first = await s.service.create_card(
            "alpha", NewCard(title="A"), ActorClaim.unproven("owner")
        )
        second = await walk(
            s,
            await s.service.create_card(
                "alpha", NewCard(title="B"), ActorClaim.unproven("owner")
            ),
            ("propose", "owner"),
        )
        cards = dict(s.store.cards)
        listener = s.listen()
        assert await replaced(s, "alpha", FACTORY, "owner") == FACTORY
        assert s.service.get_workflow("alpha") == FACTORY
        assert s.store.cards == cards  # every card keeps its lane and revision
        [event] = drained(listener)
        assert isinstance(event, WorkflowReplaced)
        assert (event.board, event.actor) == ("alpha", "owner")
        # The new rules apply to the next move at once.
        await refused_without_effect(
            s, MoveNotAllowedError, first, "verify", "dispatcher"
        )
        moved = await walk(s, second, ("approve", "dispatcher"))
        assert moved.lane == "approve"
        assert (await walk(s, first, ("verify", "owner"))).lane == "verify"

    run(scenario)


def test_only_an_owner_replaces_a_workflow() -> None:
    async def scenario(s: Setup) -> None:
        await s.service.create_board(
            "docs", "Docs", DOCS, actor=ActorClaim.unproven("owner")
        )
        listener = s.listen()
        saves = s.store.saves
        for actor in ("agent:writer", "dispatcher", "Owner"):
            with pytest.raises(ForbiddenError):
                await replaced(s, "docs", FACTORY, actor)
        assert s.service.get_workflow("docs") == DOCS
        assert s.store.saves == saves and drained(listener) == []

    run(scenario)


def test_owner_is_judged_by_the_current_workflow() -> None:
    async def scenario(s: Setup) -> None:
        data = document_review()
        data["actors"]["owner"] = ["desk"]
        await s.service.create_board(
            "docs", "Docs", parse_workflow(data), actor=ActorClaim.unproven("owner")
        )
        with pytest.raises(ForbiddenError):
            await replaced(s, "docs", DOCS, "owner")
        assert await replaced(s, "docs", DOCS, "desk") == DOCS

    run(scenario)


def test_lanes_that_hold_cards_stay() -> None:
    async def scenario(s: Setup) -> None:
        await s.service.create_board(
            "alpha", "Alpha", actor=ActorClaim.unproven("owner")
        )
        for lane in ("verify", "implement", "inbox"):
            card = await s.service.create_card(
                "alpha", NewCard(title=lane), ActorClaim.unproven("owner")
            )
            await walk(s, card, (lane, "owner"))
        listener = s.listen()
        saves = s.store.saves
        smaller = without(
            {
                "start": "inbox",
                "lanes": [
                    {"slug": slug, "name": slug.title(), "kind": "queue"}
                    for slug in ("inbox", "propose", "approve", "implement", "verify")
                ]
                + [
                    {"slug": "needs-input", "name": "Needs input", "kind": "gate"},
                    {"slug": "archive", "name": "Archive", "kind": "done"},
                ],
                "transitions": [],
            },
            {"approve", "implement", "verify"},
        )
        with pytest.raises(LanesInUseError) as refused:
            await replaced(s, "alpha", smaller, "owner")
        assert refused.value.lanes == ["implement", "verify"]  # in board order
        assert s.service.get_workflow("alpha") is DEFAULT_WORKFLOW
        assert s.store.saves == saves and drained(listener) == []

    run(scenario)


def test_the_owner_check_comes_before_lanes_that_hold_cards() -> None:
    async def scenario(s: Setup) -> None:
        await s.service.create_board(
            "alpha", "Alpha", actor=ActorClaim.unproven("owner")
        )
        card = await s.service.create_card(
            "alpha", NewCard(title="T"), ActorClaim.unproven("owner")
        )
        await walk(s, card, ("implement", "owner"))
        with pytest.raises(ForbiddenError):
            await replaced(s, "alpha", DOCS, "agent:writer")
        with pytest.raises(LanesInUseError):
            await replaced(s, "alpha", DOCS, "owner")

    run(scenario)


def test_an_empty_lane_may_go() -> None:
    async def scenario(s: Setup) -> None:
        await docs_card(s)
        smaller = without(document_review(), {"revising"})
        result = await replaced(s, "docs", smaller, "owner")
        assert "revising" not in result.slugs

    run(scenario)


def test_a_replacement_that_changes_nothing() -> None:
    async def scenario(s: Setup) -> None:
        await s.service.create_board(
            "docs", "Docs", DOCS, actor=ActorClaim.unproven("owner")
        )
        listener = s.listen()
        saves = s.store.saves
        same = parse_workflow(document_review())
        assert await replaced(s, "docs", same, "owner") == DOCS
        assert s.store.saves == saves and drained(listener) == []
        # The default, given explicitly to a default board, also changes nothing.
        await s.service.create_board(
            "alpha", "Alpha", actor=ActorClaim.unproven("owner")
        )
        assert await replaced(s, "alpha", DEFAULT_WORKFLOW, "owner") == (
            DEFAULT_WORKFLOW
        )
        assert s.store.saves == saves + 1 and drained(listener) == []

    run(scenario)


# 4.5 the event


def test_the_event_has_its_six_keys_and_sorts_after_earlier_events() -> None:
    async def scenario(s: Setup) -> None:
        await s.service.create_board(
            "alpha", "Alpha", actor=ActorClaim.unproven("owner")
        )
        listener = s.listen()
        card = await s.service.create_card(
            "alpha", NewCard(title="T"), ActorClaim.unproven("owner")
        )
        s.clock.advance(5)
        await replaced(s, "alpha", FACTORY, "owner")
        moved = await walk(s, card, ("backlog", "owner"))
        created, event, move = drained(listener)
        assert isinstance(event, WorkflowReplaced)
        assert event.to_json() == {
            "id": event.id,
            "at": "2026-11-27T18:00:05Z",
            "source": "board",
            "kind": "workflow.replaced",
            "board": "alpha",
            "actor": "owner",
        }
        assert created.id < event.id < move.id
        assert isinstance(move, Event) and move.lane == moved.lane == "backlog"

    run(scenario)


def test_no_event_from_card_writes_or_refusals() -> None:
    async def scenario(s: Setup) -> None:
        listener = s.listen()
        card = await docs_card(s)
        await walk(s, card, ("open-for-comment", "owner"))
        await s.service.edit_card(
            "docs", card.id, {"title": "New"}, 2, ActorClaim.unproven("owner")
        )
        with pytest.raises(InvalidError):
            await replaced(s, "docs", DOCS, " ")
        kinds = [event.kind for event in drained(listener)]
        assert kinds == ["card.moved", "card.moved", "card.updated"]

    run(scenario)
