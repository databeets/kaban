"""The overview as a pure function of held cards and one moment (task 4.2)."""

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from kaban.models import Board, Card, format_timestamp
from kaban.overview import GROUPS, HeldCard, compute_overview, seconds
from kaban.runs import Run
from kaban.workflow import DEFAULT_WORKFLOW, Workflow, parse_workflow
from tests.workflow_helpers import amy, document_review, factory

NOW = datetime(2026, 11, 28, 12, 0, 0, tzinfo=UTC)
AT = "2026-11-28T12:00:00Z"
BUILD = Board(key="build", name="Build", created="2026-11-01T00:00:00Z")
DOCS = Board(key="docs", name="Docs", created="2026-11-01T00:00:00Z")
ALPHA = Board(key="alpha", name="Alpha", created="2026-11-01T00:00:00Z")
AMY = Board(key="amy", name="Amy", created="2026-11-01T00:00:00Z")
FACTORY = parse_workflow(factory())
REVIEW = parse_workflow(document_review())
AMY_WF = parse_workflow(amy())


def ago(**delta: float) -> str:
    return format_timestamp(NOW - timedelta(**delta))


def later(**delta: float) -> str:
    return format_timestamp(NOW + timedelta(**delta))


def with_aging(aging: dict[str, Any]) -> Workflow:
    data = factory()
    data["aging"] = aging
    return parse_workflow(data)


def run(
    card: str,
    state: str = "claimed",
    claimed: str | None = None,
    ended: str | None = None,
    board: str = "build",
    lane: str = "propose",
) -> Run:
    open_run = state in ("claimed", "running")
    return Run(
        id="r1",
        board=board,
        card=card,
        lane=lane,
        lane_revision=2,
        state=state,  # type: ignore[arg-type]
        skill=None,
        runner="planner",
        claimed_by="dispatcher",
        reporter=None,
        claimed=claimed or ago(minutes=5),
        started=None if state == "claimed" else ago(minutes=4),
        ended=None if open_run else (ended or ago(minutes=3)),
        end_reason=None if open_run else "reported",
        ended_by=None if open_run else "dispatcher",
    )


def held(
    number: int,
    lane: str,
    board: Board = BUILD,
    workflow: Workflow = FACTORY,
    entered: str | None = None,
    the_run: Run | None = None,
    title: str = "A card",
    eta_status: str | None = None,
    eta_note: str | None = None,
    start_date: str | None = None,
    due_date: str | None = None,
    parent_id: str | None = None,
    has_open_questions: bool = False,
) -> HeldCard:
    card_id = f"task-{number:04d}"
    stamp = entered or ago(minutes=1)
    card = Card(
        id=card_id,
        board=board.key,
        title=title,
        lane=lane,
        revision=2,
        lane_revision=2,
        created=ago(days=30),
        updated=stamp,
        lane_entered=stamp,
        eta_status=eta_status,
        eta_note=eta_note,
        start_date=start_date,
        due_date=due_date,
        parent_id=parent_id,
    )
    entry: dict[str, Any] = {
        "id": card_id,
        "board": board.key,
        "lane": lane,
        "title": title,
    }
    if eta_status is not None:
        entry["eta_status"] = eta_status
    if eta_note is not None:
        entry["eta_note"] = eta_note
    if start_date is not None:
        entry["start_date"] = start_date
    if due_date is not None:
        entry["due_date"] = due_date
    if parent_id is not None:
        entry["parent_id"] = parent_id
    return HeldCard(
        board=board,
        workflow=workflow,
        card=card,
        entry=lambda: dict(entry),
        run=the_run,
        has_open_questions=has_open_questions,
    )


def answer(cards: list[HeldCard], **options: Any) -> dict[str, Any]:
    return compute_overview(cards, NOW, options.pop("last_event", None), **options)


def group(body: dict[str, Any], name: str) -> dict[str, Any]:
    found: dict[str, Any] = next(g for g in body["groups"] if g["group"] == name)
    return found


def ids(body: dict[str, Any], name: str) -> list[str]:
    return [entry["card"]["id"] for entry in group(body, name)["entries"]]


def entry_of(body: dict[str, Any], name: str, card_id: str) -> dict[str, Any]:
    found: dict[str, Any] = next(
        e for e in group(body, name)["entries"] if e["card"]["id"] == card_id
    )
    return found


def membership(body: dict[str, Any], card_id: str) -> list[str]:
    return [name for name in GROUPS if card_id in ids(body, name)]


# Shape


def test_exact_keys_of_the_answer_a_group_and_an_entry() -> None:
    body = answer([held(1, "approve")], last_event="1764324000000-000003")
    assert list(body) == ["at", "last_event", "groups"]
    assert body["at"] == AT and body["last_event"] == "1764324000000-000003"
    assert [g["group"] for g in body["groups"]] == list(GROUPS)
    for item in body["groups"]:
        assert list(item) == ["group", "count", "entries"]
    entry = group(body, "waiting-on-me")["entries"][0]
    assert list(entry) == ["card", "board_name", "lane_name", "lane_entered", "reasons"]
    assert entry["board_name"] == "Build" and entry["lane_name"] == "Approve"
    assert entry["reasons"] == []


def test_an_empty_server() -> None:
    body = answer([])
    assert body["last_event"] is None
    assert body["groups"] == [{"group": g, "count": 0, "entries": []} for g in GROUPS]


def test_at_is_whole_seconds() -> None:
    body = compute_overview([], NOW + timedelta(microseconds=999_999), None)
    assert body["at"] == AT


# The groups


def test_gate_lanes_of_two_workflows() -> None:
    cards = [
        held(1, "approve"),
        held(2, "verify"),
        held(3, "needs-input"),
        held(4, "inbox"),
        held(5, "awaiting-decision", DOCS, REVIEW),
        held(6, "open-for-comment", DOCS, REVIEW),
    ]
    body = answer(cards)
    assert group(body, "waiting-on-me")["count"] == 4
    assert sorted(ids(body, "waiting-on-me")) == [
        "task-0001",
        "task-0002",
        "task-0003",
        "task-0005",
    ]
    assert ids(body, "waiting-outside") == ["task-0006"]
    assert membership(body, "task-0004") == []


def test_backlog_and_queue_lanes_are_in_no_group() -> None:
    body = answer([held(1, "backlog"), held(2, "drafted", DOCS, REVIEW)])
    assert all(g["count"] == 0 for g in body["groups"])


def test_open_runs_in_any_lane_are_working() -> None:
    cards = [
        held(1, "propose", the_run=run("task-0001", "running")),
        held(2, "revising", DOCS, REVIEW, the_run=run("task-0002", board="docs")),
        held(3, "propose"),
    ]
    body = answer(cards)
    assert group(body, "agents-working")["count"] == 2
    assert set(ids(body, "agents-working")) == {"task-0001", "task-0002"}
    assert membership(body, "task-0003") == []


def test_an_ended_run_is_not_working() -> None:
    for state in ("done", "needs-input", "failed"):
        body = answer([held(1, "propose", the_run=run("task-0001", state, ended=AT))])
        assert ids(body, "agents-working") == []


def test_a_card_whose_run_is_null_after_a_move_is_in_no_group() -> None:
    assert membership(answer([held(1, "propose", the_run=None)]), "task-0001") == []


# Stuck reasons


def test_a_failed_run_is_stuck_and_waiting_on_me() -> None:
    body = answer([held(1, "propose", the_run=run("task-0001", "failed"))])
    assert membership(body, "task-0001") == ["waiting-on-me", "stuck"]
    assert entry_of(body, "stuck", "task-0001")["reasons"] == ["run-failed"]


def test_a_failed_run_is_stuck_at_once() -> None:
    body = answer([held(1, "propose", the_run=run("task-0001", "failed", ended=AT))])
    assert entry_of(body, "stuck", "task-0001")["reasons"] == ["run-failed"]


def test_eta_status_stuck_adds_run_stalled() -> None:
    cards = [
        held(
            1,
            "implement",
            the_run=run("task-0001", "running", lane="implement"),
            eta_status="stuck",
            eta_note="No activity for 6m",
        ),
        held(
            2,
            "implement",
            the_run=run("task-0002", "running", lane="implement"),
            eta_status="on-track",
        ),
        held(3, "implement", eta_status="delayed"),
        held(4, "implement", eta_status="queued"),
    ]
    body = answer(cards)
    assert ids(body, "stuck") == ["task-0001"]
    assert entry_of(body, "stuck", "task-0001")["reasons"] == ["run-stalled"]
    assert membership(body, "task-0001") == ["agents-working", "stuck"]
    assert entry_of(body, "agents-working", "task-0001")["reasons"] == ["run-stalled"]
    assert entry_of(body, "agents-working", "task-0002")["reasons"] == []


def test_run_stalled_orders_between_run_failed_and_run_aged() -> None:
    workflow = with_aging({"propose": {"stuck_after": "1d", "run_stuck_after": "4h"}})
    failed_and_stalled = held(
        1,
        "propose",
        workflow=workflow,
        entered=ago(days=2),
        the_run=run("task-0001", "failed", claimed=ago(hours=5)),
        eta_status="stuck",
    )
    open_aged_and_stalled = held(
        2,
        "propose",
        workflow=workflow,
        entered=ago(days=2),
        the_run=run("task-0002", "running", claimed=ago(hours=5)),
        eta_status="stuck",
    )
    body = answer([failed_and_stalled, open_aged_and_stalled])
    assert entry_of(body, "stuck", "task-0001")["reasons"] == [
        "run-failed",
        "run-stalled",
        "lane-aged",
    ]
    assert entry_of(body, "stuck", "task-0002")["reasons"] == [
        "run-stalled",
        "run-aged",
        "lane-aged",
    ]


@pytest.mark.parametrize("state", ["done", "needs-input"])
def test_an_outcome_not_moved_after_60_seconds(state: str) -> None:
    young = run("task-0001", state, ended=ago(seconds=59))
    expected_young = ["waiting-on-me"] if state == "needs-input" else []
    assert membership(answer([held(1, "propose", the_run=young)]), "task-0001") == (
        expected_young
    )
    old = run("task-0001", state, ended=ago(seconds=60))
    body = answer([held(1, "propose", the_run=old)])
    expected_old = (
        ["waiting-on-me", "stuck"] if state == "needs-input" else ["stuck"]
    )
    assert membership(body, "task-0001") == expected_old
    assert entry_of(body, "stuck", "task-0001")["reasons"] == ["outcome-not-moved"]


def test_in_place_null_outcome_surfaces_in_waiting_without_stuck() -> None:
    old_needs_input = run(
        "task-0001", "needs-input", ended=ago(hours=2), board="amy", lane="process"
    )
    body = answer([held(1, "process", AMY, AMY_WF, the_run=old_needs_input)])
    assert membership(body, "task-0001") == ["waiting-on-me"]
    assert entry_of(body, "waiting-on-me", "task-0001")["reasons"] == []


def test_open_questions_surface_non_done_cards_in_waiting_on_me() -> None:
    cards = [
        held(1, "inbox", has_open_questions=True),
        held(2, "propose", has_open_questions=True),
        held(3, "open-for-comment", DOCS, REVIEW, has_open_questions=True),
        held(4, "archive", has_open_questions=True),
        held(5, "done", AMY, AMY_WF, the_run=run("task-0005", "failed", board="amy")),
    ]
    body = answer(cards)
    assert membership(body, "task-0001") == ["waiting-on-me"]
    assert membership(body, "task-0002") == ["waiting-on-me"]
    assert membership(body, "task-0003") == ["waiting-on-me", "waiting-outside"]
    assert membership(body, "task-0004") == ["recently-done"]
    # Done lane cards never surface in waiting-on-me even with a failed run.
    assert membership(body, "task-0005") == ["stuck", "recently-done"]


def test_an_outcome_together_with_a_lane_limit() -> None:
    workflow = with_aging({"propose": {"stuck_after": "1d"}})
    card = held(
        1,
        "propose",
        workflow=workflow,
        entered=ago(days=2),
        the_run=run("task-0001", "needs-input", ended=ago(hours=1)),
    )
    reasons = entry_of(answer([card]), "stuck", "task-0001")["reasons"]
    assert reasons == ["outcome-not-moved", "lane-aged"]


def test_a_run_open_too_long() -> None:
    workflow = with_aging({"propose": {"run_stuck_after": "4h"}})
    old = held(
        1, "propose", workflow=workflow, the_run=run("task-0001", claimed=ago(hours=5))
    )
    young = held(
        2, "propose", workflow=workflow, the_run=run("task-0002", claimed=ago(hours=3))
    )
    exact = held(
        3,
        "propose",
        workflow=workflow,
        the_run=run("task-0003", "running", claimed=ago(hours=4)),
    )
    body = answer([old, young, exact])
    assert ids(body, "stuck") == ["task-0001", "task-0003"]
    assert ids(body, "agents-working") == ["task-0001", "task-0003", "task-0002"]
    assert entry_of(body, "agents-working", "task-0001")["reasons"] == ["run-aged"]
    assert entry_of(body, "agents-working", "task-0002")["reasons"] == []


def test_both_limits_at_once_in_order() -> None:
    workflow = with_aging({"propose": {"stuck_after": "1d", "run_stuck_after": "4h"}})
    card = held(
        1,
        "propose",
        workflow=workflow,
        entered=ago(days=2),
        the_run=run("task-0001", claimed=ago(hours=5)),
    )
    body = answer([card])
    assert entry_of(body, "stuck", "task-0001")["reasons"] == ["run-aged", "lane-aged"]
    assert membership(body, "task-0001") == ["agents-working", "stuck"]


def test_a_failed_run_with_a_lane_limit() -> None:
    workflow = with_aging({"propose": {"stuck_after": "1d", "run_stuck_after": "1h"}})
    card = held(
        1,
        "propose",
        workflow=workflow,
        entered=ago(days=2),
        the_run=run("task-0001", "failed", claimed=ago(hours=5)),
    )
    reasons = entry_of(answer([card]), "stuck", "task-0001")["reasons"]
    assert reasons == ["run-failed", "lane-aged"]


def test_waiting_on_me_and_stuck_at_once() -> None:
    workflow = with_aging({"approve": {"stuck_after": "2d"}})
    body = answer([held(1, "approve", workflow=workflow, entered=ago(days=3))])
    assert membership(body, "task-0001") == ["waiting-on-me", "stuck"]
    assert group(body, "waiting-on-me")["count"] == 1
    assert group(body, "stuck")["count"] == 1
    for name in ("waiting-on-me", "stuck"):
        assert entry_of(body, name, "task-0001")["reasons"] == ["lane-aged"]


def test_the_lane_limit_boundary() -> None:
    workflow = with_aging({"approve": {"stuck_after": "2d"}})
    exact = held(1, "approve", workflow=workflow, entered=ago(days=2))
    short = held(2, "approve", workflow=workflow, entered=ago(days=2, seconds=-1))
    assert ids(answer([exact, short]), "stuck") == ["task-0001"]


def test_a_limit_on_another_lane_does_not_apply() -> None:
    workflow = with_aging({"verify": {"stuck_after": "1d"}})
    body = answer([held(1, "approve", workflow=workflow, entered=ago(days=3))])
    assert ids(body, "stuck") == []


def test_a_queue_lane_with_and_without_a_limit() -> None:
    aged = with_aging({"inbox": {"stuck_after": "7d"}})
    body = answer(
        [
            held(1, "inbox", workflow=aged, entered=ago(days=8)),
            held(2, "inbox", entered=ago(days=80)),
        ]
    )
    assert membership(body, "task-0001") == ["stuck"]
    assert membership(body, "task-0002") == []


def test_a_lane_entry_in_the_future_is_no_time_passed() -> None:
    workflow = with_aging({"approve": {"stuck_after": "1m"}})
    body = answer([held(1, "approve", workflow=workflow, entered=later(days=1))])
    assert membership(body, "task-0001") == ["waiting-on-me"]
    assert entry_of(body, "waiting-on-me", "task-0001")["lane_entered"] == later(days=1)


def test_a_run_claimed_in_the_future_is_not_aged() -> None:
    workflow = with_aging({"propose": {"run_stuck_after": "1m"}})
    the_run = run("task-0001", claimed=later(hours=1))
    body = answer([held(1, "propose", workflow=workflow, the_run=the_run)])
    assert ids(body, "stuck") == []


# Recently done


def test_the_seven_day_boundary_of_recently_done() -> None:
    cards = [
        held(1, "archive", entered=ago(seconds=604_800)),
        held(2, "archive", entered=ago(seconds=604_801)),
        held(3, "archive", entered=later(days=1)),
        held(4, "decided", DOCS, REVIEW, entered=ago(days=1)),
    ]
    body = answer(cards)
    assert ids(body, "recently-done") == ["task-0003", "task-0004", "task-0001"]
    assert membership(body, "task-0002") == []


# Order


def test_longest_waiting_first() -> None:
    cards = [
        held(1, "approve", entered=ago(days=1)),
        held(2, "verify", entered=ago(days=3)),
        held(3, "awaiting-decision", DOCS, REVIEW, entered=ago(days=2)),
    ]
    assert ids(answer(cards), "waiting-on-me") == [
        "task-0002",
        "task-0003",
        "task-0001",
    ]


def test_same_time_by_board_key_then_card_number() -> None:
    stamp = ago(days=1)
    cards = [
        held(2, "awaiting-decision", DOCS, REVIEW, entered=stamp),
        held(10, "awaiting-decision", DOCS, REVIEW, entered=stamp),
        held(3, "approve", entered=stamp),
        held(1, "approve", ALPHA, DEFAULT_WORKFLOW, entered=stamp),
    ]
    assert ids(answer(cards), "waiting-on-me") == [
        "task-0001",
        "task-0003",
        "task-0002",
        "task-0010",
    ]


def test_oldest_run_first() -> None:
    cards = [
        held(1, "propose", the_run=run("task-0001", claimed=ago(hours=1))),
        held(2, "implement", the_run=run("task-0002", claimed=ago(hours=2))),
        held(3, "implement", the_run=run("task-0003", claimed=ago(hours=1))),
    ]
    assert ids(answer(cards), "agents-working") == [
        "task-0002",
        "task-0001",
        "task-0003",
    ]


def test_newest_done_first_with_ties_ascending() -> None:
    stamp = ago(days=1)
    cards = [
        held(1, "archive", entered=ago(days=2)),
        held(3, "archive", entered=stamp),
        held(2, "archive", entered=stamp),
    ]
    assert ids(answer(cards), "recently-done") == [
        "task-0002",
        "task-0003",
        "task-0001",
    ]


def test_stuck_and_waiting_outside_order_by_lane_entry() -> None:
    aged = with_aging(
        {"approve": {"stuck_after": "1m"}, "inbox": {"stuck_after": "1m"}}
    )
    cards = [
        held(1, "approve", workflow=aged, entered=ago(days=1)),
        held(2, "inbox", workflow=aged, entered=ago(days=2)),
        held(3, "open-for-comment", DOCS, REVIEW, entered=ago(days=1)),
        held(4, "open-for-comment", DOCS, REVIEW, entered=ago(days=3)),
    ]
    body = answer(cards)
    assert ids(body, "stuck") == ["task-0002", "task-0001"]
    assert ids(body, "waiting-outside") == ["task-0004", "task-0003"]


# Limit and group


def test_limits_cap_entries_and_keep_the_count() -> None:
    cards = [
        held(number, "approve", entered=ago(minutes=number)) for number in range(1, 104)
    ]
    body = answer(cards)
    assert group(body, "waiting-on-me")["count"] == 103
    assert len(group(body, "waiting-on-me")["entries"]) == 100
    two = answer(cards, limit=2)
    assert group(two, "waiting-on-me")["count"] == 103
    assert ids(two, "waiting-on-me") == ids(body, "waiting-on-me")[:2]
    zero = answer(cards, limit=0)
    assert all(g["entries"] == [] for g in zero["groups"])
    assert group(zero, "waiting-on-me")["count"] == 103
    assert len(group(answer(cards, limit=500), "waiting-on-me")["entries"]) == 103


def test_one_group_alone() -> None:
    cards = [held(1, "approve"), held(2, "archive")]
    body = answer(cards, group="recently-done")
    assert [g["group"] for g in body["groups"]] == ["recently-done"]
    assert ids(body, "recently-done") == ["task-0002"]
    counts = answer(cards, group="waiting-on-me", limit=0)
    assert counts["groups"] == [{"group": "waiting-on-me", "count": 1, "entries": []}]


def test_bad_group_or_limit_is_a_programming_error() -> None:
    with pytest.raises(ValueError):
        answer([], group="waiting")
    with pytest.raises(ValueError):
        answer([], limit=501)


def test_the_same_answer_twice() -> None:
    cards = [held(1, "approve"), held(2, "archive")]
    assert answer(cards) == answer(cards)


def test_seconds_reads_utc() -> None:
    assert seconds("1970-01-01T00:01:00Z") == 60
    assert seconds(AT) == int(NOW.timestamp())


# Entries are built only for what the answer returns


def counted(cards: list[HeldCard]) -> tuple[list[HeldCard], list[str]]:
    """The cards, each counting in `built` when its entry is built."""
    built: list[str] = []

    def wrap(item: HeldCard) -> HeldCard:
        inner = item.entry

        def entry() -> dict[str, Any]:
            built.append(item.card.id)
            return inner()

        return HeldCard(
            board=item.board,
            workflow=item.workflow,
            card=item.card,
            entry=entry,
            run=item.run,
            has_open_questions=item.has_open_questions,
        )

    return [wrap(item) for item in cards], built


def test_a_counts_only_read_builds_no_entry() -> None:
    cards, built = counted(
        [held(n, "approve") for n in range(1, 21)] + [held(21, "archive")]
    )
    body = answer(cards, limit=0)
    assert group(body, "waiting-on-me")["count"] == 20
    assert built == []
    answer(cards, group="waiting-on-me", limit=0)
    assert built == []


def test_one_group_and_a_limit_build_only_what_is_returned() -> None:
    cards, built = counted(
        [held(n, "approve", entered=ago(minutes=n)) for n in range(1, 21)]
        + [held(21, "archive")]
    )
    body = answer(cards, group="waiting-on-me", limit=3)
    assert len(built) == 3 and built == ids(body, "waiting-on-me")
    built.clear()
    answer(cards, group="recently-done")
    assert built == ["task-0021"]


def test_overdue_and_due_soon_metadata() -> None:
    # NOW is 2026-11-28.
    cards = [
        held(1, "approve", due_date="2026-11-27"),  # overdue (1 day late)
        held(2, "inbox", due_date="2026-11-26"),  # overdue in queue lane
        held(3, "approve", due_date="2026-11-28"),  # due today -> due_soon
        held(4, "approve", due_date="2026-12-01"),  # 3 days out -> due_soon
        held(5, "approve", due_date="2026-12-02"),  # 4 days out -> normal
        held(6, "archive", due_date="2026-11-20"),  # done lane -> never overdue
    ]
    body = answer(cards)
    # Only non-done overdue cards appear in top-level overdue, earliest due_date first.
    assert [e["card"]["id"] for e in body["overdue"]] == ["task-0002", "task-0001"]
    assert body["overdue"][0]["overdue"] is True
    assert "due_soon" not in body["overdue"][0]

    assert entry_of(body, "waiting-on-me", "task-0001")["overdue"] is True
    assert entry_of(body, "waiting-on-me", "task-0003")["due_soon"] is True
    assert entry_of(body, "waiting-on-me", "task-0004")["due_soon"] is True
    normal = entry_of(body, "waiting-on-me", "task-0005")
    assert "overdue" not in normal and "due_soon" not in normal
    done = entry_of(body, "recently-done", "task-0006")
    assert "overdue" not in done and "due_soon" not in done

    # Single-group reads omit top-level overdue; limit=0 builds no entries.
    single = answer(cards, group="waiting-on-me")
    assert "overdue" not in single
    counted_cards, built = counted(cards)
    zero = answer(counted_cards, limit=0)
    assert built == []
    assert zero["overdue"] == []
