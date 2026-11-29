"""BoardService's run operations, with an in-memory store and with the files store."""

import asyncio
import json
from collections.abc import Coroutine
from pathlib import Path
from typing import Any

import pytest

from kaban.board_service import (
    BoardService,
    ConflictError,
    ForbiddenError,
    InvalidError,
    NotFoundError,
    RunConflict,
    StaleRevisionError,
)
from kaban.events import Event, EventHub, EventIdGenerator, RunChanged, Subscription
from kaban.identity import ActorClaim
from kaban.markdown_store import MarkdownStore
from kaban.models import Card, NewCard
from kaban.runs import Claim, RunHistory, run_summary
from tests.test_board_service import MemoryStore, Setup

OWNER = ActorClaim.unproven("owner")
DISPATCHER = ActorClaim.unproven("dispatcher")


def run[T](coroutine: Coroutine[Any, Any, T]) -> T:
    return asyncio.run(coroutine)


def drain(subscription: Subscription) -> list[object]:
    found: list[object] = []
    while not subscription.queue.empty():
        found.append(subscription.queue.get_nowait())
    return found


def card_in(setup: Setup, lane: str = "propose", **fields: Any) -> Card:
    if "alpha" not in setup.store.boards:
        run(setup.service.create_board("alpha", "Alpha", actor=OWNER))
    new = NewCard(title="T", **fields)
    card = run(setup.service.create_card("alpha", new, OWNER))
    if lane != card.lane:
        card = run(setup.service.move_card("alpha", card.id, lane, OWNER))
    return card


def test_claim_records_the_lane_and_publishes_once() -> None:
    setup = Setup()
    card = card_in(setup)
    listener = setup.listen()
    claimed = run(setup.service.claim_run("alpha", card.id, 2, DISPATCHER, "agent:x"))
    assert (claimed.id, claimed.lane, claimed.reporter) == ("r1", "propose", "agent:x")
    assert setup.store.get_runs("alpha", card.id).runs == (claimed,)
    (event,) = drain(listener)
    assert isinstance(event, RunChanged) and event.key == f"{card.id}:run:r1:claimed"
    assert setup.service.visit_run(setup.service.get_card("alpha", card.id)) == claimed


@pytest.mark.parametrize(
    ("lane", "lane_revision", "actor", "error", "reason"),
    [
        ("propose", 2, "owner", ForbiddenError, None),
        ("propose", 2, "agent:x", ForbiddenError, None),
        ("inbox", 1, "dispatcher", RunConflict, "not-agent-lane"),
        ("archive", 2, "dispatcher", RunConflict, "not-agent-lane"),
        ("propose", 1, "dispatcher", RunConflict, "lane-revision"),
        ("propose", 0, "dispatcher", InvalidError, None),
    ],
)
def test_refused_claims_leave_store_and_hub_untouched(
    lane: str, lane_revision: int, actor: str, error: type[Exception], reason: str
) -> None:
    setup = Setup()
    card = card_in(setup, lane)
    saves = setup.store.saves
    listener = setup.listen()
    with pytest.raises(error) as caught:
        run(
            setup.service.claim_run(
                "alpha", card.id, lane_revision, ActorClaim.unproven(actor)
            )
        )
    if reason is not None:
        assert isinstance(caught.value, RunConflict)
        assert caught.value.reason == reason
    assert setup.store.saves == saves and drain(listener) == []
    assert setup.store.get_runs("alpha", card.id).runs == ()


def test_run_exists_carries_the_visit_run_and_blocked_and_file_changed() -> None:
    setup = Setup()
    card = card_in(setup)
    first = run(setup.service.claim_run("alpha", card.id, 2, DISPATCHER))
    with pytest.raises(RunConflict) as caught:
        run(setup.service.claim_run("alpha", card.id, 2, DISPATCHER))
    assert caught.value.reason == "run-exists" and caught.value.run == first
    assert set(run_summary(first)) == {
        "id", "state", "runner", "claimed_by", "claimed", "started", "ended"
    }  # fmt: skip
    blocker = card_in(setup, "inbox")
    blocked = card_in(setup, depends_on=(blocker.id,))
    with pytest.raises(RunConflict) as caught:
        run(setup.service.claim_run("alpha", blocked.id, 2, DISPATCHER))
    assert caught.value.reason == "blocked"
    edited = card_in(setup)
    setup.store.hand_edited_runs.add(edited.id)
    with pytest.raises(RunConflict) as caught:
        run(setup.service.claim_run("alpha", edited.id, 2, DISPATCHER))
    assert caught.value.reason == "file-changed"


def test_runs_full() -> None:
    setup = Setup()
    card = card_in(setup)
    history = RunHistory()
    for visit in range(1, 201):
        history = history.claim(claim_for(card.id, visit if visit != 2 else 300))[0]
        last = history.runs[-1].id
        history = history.report(last, "failed", actor="d", at=card.updated)[0]
    setup.store.runs[("alpha", card.id)] = history
    with pytest.raises(RunConflict) as caught:
        run(setup.service.claim_run("alpha", card.id, 2, DISPATCHER))
    assert caught.value.reason == "runs-full"


def claim_for(card_id: str, visit: int) -> Claim:
    return Claim(
        board="alpha",
        card=card_id,
        lane="propose",
        lane_revision=visit,
        skill=None,
        runner=None,
        claimed_by="dispatcher",
        reporter=None,
        claimed="2026-11-27T18:00:00Z",
    )


def test_reports_and_their_refusals() -> None:
    setup = Setup()
    card = card_in(setup)
    run(setup.service.claim_run("alpha", card.id, 2, DISPATCHER, "agent:p"))
    listener = setup.listen()
    saves = setup.store.saves
    with pytest.raises(ForbiddenError):
        run(
            setup.service.report_run(
                "alpha", card.id, "r1", "done", ActorClaim.unproven("agent:q")
            )
        )
    with pytest.raises(ForbiddenError):
        run(setup.service.report_run("alpha", card.id, "r1", "done", OWNER))
    with pytest.raises(NotFoundError):
        run(setup.service.report_run("alpha", card.id, "r9", "done", DISPATCHER))
    with pytest.raises(InvalidError):
        run(
            setup.service.report_run(
                "alpha", card.id, "r1", "needs-input", DISPATCHER, question="c1"
            )
        )
    assert setup.store.saves == saves and drain(listener) == []
    agent = ActorClaim.unproven("agent:p")
    started = run(setup.service.report_run("alpha", card.id, "r1", "running", agent))
    again = run(setup.service.report_run("alpha", card.id, "r1", "running", agent))
    assert again == started and len(drain(listener)) == 1
    setup.clock.advance(5)
    done = run(
        setup.service.report_run(
            "alpha", card.id, "r1", "done", agent, note="ok", cost_usd=2
        )
    )
    assert (done.state, done.ended_by, done.cost_usd) == ("done", "agent:p", 2)
    with pytest.raises(RunConflict) as caught:
        run(setup.service.report_run("alpha", card.id, "r1", "failed", OWNER))
    assert caught.value.reason == "run-ended"
    assert setup.service.get_card("alpha", card.id).revision == card.revision


def test_a_question_must_be_a_question_comment_of_the_card() -> None:
    """Answered or not; a plain comment, an answer, another card's question or
    an id the card does not have is refused with 400."""
    setup = Setup()
    card = card_in(setup)
    other = card_in(setup)
    service = setup.service
    run(service.add_comment("alpha", card.id, "Hi", OWNER))  # c1, a comment
    run(service.add_comment("alpha", card.id, "Which?", OWNER, kind="question"))
    run(
        service.add_comment(
            "alpha", card.id, "This.", OWNER, kind="answer", answers="c2"
        )
    )  # c3 answers c2
    run(service.add_comment("alpha", other.id, "Other?", OWNER, kind="question"))
    run(service.claim_run("alpha", card.id, 2, DISPATCHER))
    for refused in ("c1", "c3", "c4", "c9"):
        with pytest.raises(InvalidError):
            run(
                service.report_run(
                    "alpha", card.id, "r1", "needs-input", DISPATCHER, question=refused
                )
            )
    asked = run(
        service.report_run(
            "alpha", card.id, "r1", "needs-input", DISPATCHER, question="c2"
        )
    )
    assert (asked.state, asked.question) == ("needs-input", "c2")


def test_reports_list_and_open_runs() -> None:
    setup = Setup()
    first = card_in(setup)
    second = card_in(setup, "implement")
    run(setup.service.claim_run("alpha", second.id, 2, DISPATCHER))
    run(setup.service.claim_run("alpha", first.id, 2, DISPATCHER))
    assert [r.card for r in setup.service.open_runs("alpha")] == [first.id, second.id]
    run(setup.service.report_run("alpha", first.id, "r1", "failed", DISPATCHER))
    assert [r.card for r in setup.service.open_runs("alpha")] == [second.id]
    run(setup.service.move_card("alpha", first.id, "inbox", OWNER))
    run(setup.service.move_card("alpha", first.id, "propose", OWNER))
    run(setup.service.claim_run("alpha", first.id, 4, DISPATCHER))
    assert [r.id for r in setup.service.list_runs("alpha", first.id)] == ["r2", "r1"]
    with pytest.raises(NotFoundError):
        setup.service.get_run("alpha", first.id, "r3")


def test_a_move_ends_the_open_run_and_publishes_two_events() -> None:
    setup = Setup()
    card = card_in(setup)
    run(setup.service.claim_run("alpha", card.id, 2, DISPATCHER))
    listener = setup.listen()
    moved = run(setup.service.move_card("alpha", card.id, "inbox", OWNER))
    ended = setup.store.get_runs("alpha", card.id).get("r1")
    assert ended is not None
    assert (ended.state, ended.end_reason, ended.ended_by) == (
        "failed",
        "card-moved",
        "owner",
    )
    assert ended.ended == moved.updated
    first, second = drain(listener)
    assert isinstance(first, RunChanged) and isinstance(second, Event)


def test_a_same_lane_move_and_a_stale_lane_revision() -> None:
    setup = Setup()
    card = card_in(setup)
    run(setup.service.claim_run("alpha", card.id, 2, DISPATCHER))
    run(setup.service.move_card("alpha", card.id, "propose", OWNER))
    assert setup.store.get_runs("alpha", card.id).open_run is not None
    saves = setup.store.saves
    with pytest.raises(StaleRevisionError) as caught:
        run(setup.service.move_card("alpha", card.id, "inbox", OWNER, lane_revision=1))
    assert caught.value.card.lane == "propose" and caught.value.run is not None
    assert setup.store.saves == saves


def test_a_hand_edited_runs_file_refuses_a_move_that_would_end_a_run() -> None:
    setup = Setup()
    card = card_in(setup)
    run(setup.service.claim_run("alpha", card.id, 2, DISPATCHER))
    setup.store.hand_edited_runs.add(card.id)
    saves = setup.store.saves
    listener = setup.listen()
    with pytest.raises(RunConflict) as caught:
        run(setup.service.move_card("alpha", card.id, "inbox", OWNER))
    assert caught.value.reason == "file-changed" and caught.value.run is None
    assert setup.store.saves == saves and drain(listener) == []
    assert setup.service.get_card("alpha", card.id).lane == "propose"


class CardWriteFails(MarkdownStore):
    """A files store whose next card write fails, as a crash would stop it."""

    fail_next_card = False

    def save_card(self, card: Card) -> None:
        if self.fail_next_card:
            self.fail_next_card = False
            raise OSError("disk full")
        super().save_card(card)


def test_a_failed_card_write_rolls_back_the_run_and_emits_nothing(
    tmp_path: Path,
) -> None:
    store = CardWriteFails(tmp_path)
    hub = EventHub()
    service = BoardService(store, hub, EventIdGenerator())
    run(service.create_board("alpha", "Alpha", actor=OWNER))
    card = run(service.create_card("alpha", NewCard(title="T"), OWNER))
    card = run(service.move_card("alpha", card.id, "propose", OWNER))
    run(service.claim_run("alpha", card.id, 2, DISPATCHER))
    runs_file = tmp_path / f"boards/alpha/cards/{card.id}.runs.jsonl"
    runs_before = runs_file.read_bytes()
    listener = hub.subscribe()
    store.fail_next_card = True
    with pytest.raises(OSError):
        run(service.move_card("alpha", card.id, "inbox", OWNER))
    in_memory = store.get_runs("alpha", card.id).get("r1")
    assert in_memory is not None and in_memory.state == "claimed"
    assert in_memory.end_reason is None
    assert runs_file.read_bytes() == runs_before
    on_disk = json.loads(runs_file.read_text())
    assert (on_disk["state"], on_disk["end_reason"]) == ("claimed", None)
    assert service.get_card("alpha", card.id).lane == "propose"
    assert drain(listener) == []
    # A restart accepts both files; the visit keeps its open run.
    reloaded = MarkdownStore(tmp_path)
    reloaded_card = reloaded.get_card("alpha", card.id)
    assert reloaded_card is not None and reloaded_card.lane == "propose"
    visit = reloaded.get_runs("alpha", card.id).run_for(reloaded_card.lane_revision)
    assert visit is not None and visit.state == "claimed"
    # Retrying the move succeeds, ends the run, and publishes both events.
    moved = run(service.move_card("alpha", card.id, "inbox", OWNER))
    assert moved.lane == "inbox"
    ended = store.get_runs("alpha", card.id).get("r1")
    assert ended is not None and (ended.state, ended.end_reason) == (
        "failed",
        "card-moved",
    )
    first, second = drain(listener)
    assert isinstance(first, RunChanged) and first.state == "failed"
    assert isinstance(second, Event) and second.lane == "inbox"


class CardChangesAfterRunsSave(MarkdownStore):
    """Simulates a hand edit to the card file right after runs are written."""

    corrupt_on_runs_save = False

    def save_runs(self, board: str, card_id: str, history: RunHistory) -> None:
        super().save_runs(board, card_id, history)
        if self.corrupt_on_runs_save:
            self.corrupt_on_runs_save = False
            path = self._card_path(board, card_id)
            path.write_text(
                path.read_text(encoding="utf-8").replace("title: T", "title: Hand"),
                encoding="utf-8",
            )


def test_card_file_changed_during_move_rolls_back_the_run_and_emits_nothing(
    tmp_path: Path,
) -> None:
    store = CardChangesAfterRunsSave(tmp_path)
    hub = EventHub()
    service = BoardService(store, hub, EventIdGenerator())
    run(service.create_board("alpha", "Alpha", actor=OWNER))
    card = run(service.create_card("alpha", NewCard(title="T"), OWNER))
    card = run(service.move_card("alpha", card.id, "propose", OWNER))
    run(service.claim_run("alpha", card.id, 2, DISPATCHER))
    runs_file = tmp_path / f"boards/alpha/cards/{card.id}.runs.jsonl"
    runs_before = runs_file.read_bytes()
    listener = hub.subscribe()
    store.corrupt_on_runs_save = True
    with pytest.raises(ConflictError):
        run(service.move_card("alpha", card.id, "inbox", OWNER))
    in_memory = store.get_runs("alpha", card.id).get("r1")
    assert in_memory is not None and in_memory.state == "claimed"
    assert in_memory.end_reason is None
    assert runs_file.read_bytes() == runs_before
    assert service.get_card("alpha", card.id).lane == "propose"
    assert "title: Hand" in (tmp_path / f"boards/alpha/cards/{card.id}.md").read_text()
    assert drain(listener) == []


def test_memory_store_is_still_a_store() -> None:
    BoardService(MemoryStore(), EventHub(), EventIdGenerator())
