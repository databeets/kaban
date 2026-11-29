"""The run domain: values, the consistency table, the history and the reporter rule."""

from dataclasses import replace
from typing import Any

import pytest

from kaban.models import InvalidValue
from kaban.runs import (
    MAX_RUNS,
    RUN_EXISTS,
    RUN_KEYS,
    RUNS_FULL,
    SUMMARY_KEYS,
    Claim,
    Run,
    RunHistory,
    RunRefusal,
    check_cost,
    check_note,
    check_reporter,
    may_report,
    parse_run,
    run_json,
    run_summary,
)

T1 = "2026-11-28T10:00:00Z"
T2 = "2026-11-28T10:00:03Z"
T3 = "2026-11-28T10:21:40Z"

CLAIMED: dict[str, Any] = {
    "id": "r1",
    "board": "alpha",
    "card": "task-0001",
    "lane": "propose",
    "lane_revision": 2,
    "state": "claimed",
    "skill": None,
    "runner": None,
    "claimed_by": "dispatcher",
    "reporter": None,
    "claimed": T1,
    "started": None,
    "ended": None,
    "end_reason": None,
    "ended_by": None,
    "cost_usd": None,
    "question": None,
    "note": None,
}
RUNNING = {**CLAIMED, "state": "running", "started": T2}
ENDED = {"ended": T3, "end_reason": "reported", "ended_by": "dispatcher"}
DONE = {**RUNNING, **ENDED, "state": "done", "cost_usd": 1.84, "note": "Written."}
NEEDS_INPUT = {**CLAIMED, **ENDED, "state": "needs-input", "question": "c1"}
FAILED_BY_MOVE = {
    **CLAIMED,
    **ENDED,
    "state": "failed",
    "end_reason": "card-moved",
    "ended_by": "owner",
}


def refused(data: dict[str, Any]) -> bool:
    try:
        parse_run(data)
    except InvalidValue:
        return True
    return False


# 2.1 values


@pytest.mark.parametrize(
    "data", [CLAIMED, RUNNING, DONE, NEEDS_INPUT, FAILED_BY_MOVE], ids=str
)
def test_valid_runs_parse_and_render_in_contract_order(data: dict[str, Any]) -> None:
    run = parse_run(data)
    assert run_json(run) == data
    assert list(run_json(run)) == list(RUN_KEYS)
    assert list(run_summary(run)) == list(SUMMARY_KEYS)


def test_keys_must_be_exactly_the_eighteen() -> None:
    assert refused({key: value for key, value in CLAIMED.items() if key != "note"})
    assert refused({**CLAIMED, "extra": None})
    assert refused([CLAIMED])  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("id", "r0"), ("id", "r01"), ("id", "1"), ("id", "R1"), ("id", 1),
        ("board", "Alpha"), ("card", "task-1"), ("lane", "Propose"),
        ("lane_revision", 0), ("lane_revision", True), ("lane_revision", "2"),
        ("lane_revision", 2.0), ("state", "finished"), ("state", None),
        ("skill", ""), ("skill", "a\nb"), ("skill", "s" * 101), ("runner", 3),
        ("claimed_by", " "), ("claimed_by", None), ("claimed_by", "a\tb"),
        ("reporter", "r" * 101), ("reporter", "a\nb"), ("reporter", ""),
        ("claimed", "2026-11-28 10:00:00"), ("claimed", "2026-13-28T10:00:00Z"),
        ("claimed", None),
    ],
)  # fmt: skip
def test_invalid_values_are_refused(key: str, value: Any) -> None:
    assert refused({**CLAIMED, key: value})


def test_reporter_of_100_code_points_is_accepted() -> None:
    assert check_reporter("\U0001f600" * 100) == "\U0001f600" * 100
    with pytest.raises(InvalidValue):
        check_reporter("a" * 101)


def test_note_limits() -> None:
    assert check_note("\U0001f600" * 4000) == "\U0001f600" * 4000
    with pytest.raises(InvalidValue):
        check_note("a" * 4001)
    for blank in (" ", " \n", "\t\r\n", ""):
        with pytest.raises(InvalidValue):
            check_note(blank)


def test_note_characters() -> None:
    kept = "one\ttwo\r\nthree\u2028four\u2029five"
    assert check_note(kept) == kept
    for bad in ("a\u0007b", "Red\u001b[31m", "a\u0085b", "a\x00", "a\ud800"):
        with pytest.raises(InvalidValue):
            check_note(bad)


@pytest.mark.parametrize("value", [True, False, "1", "0.5", None, [1], -0.01, -1])
def test_cost_refused(value: Any) -> None:
    with pytest.raises(InvalidValue):
        check_cost(value)


@pytest.mark.parametrize(
    "value", [100_000.5, 100_001, float("inf"), float("nan"), 10**400]
)
def test_cost_out_of_range(value: Any) -> None:
    with pytest.raises(InvalidValue):
        check_cost(value)


@pytest.mark.parametrize("value", [0, 0.0, 0.42, 1, 100_000, 100_000.0])
def test_cost_accepted_and_kept_as_given(value: Any) -> None:
    result = check_cost(value)
    assert result == value and type(result) is type(value)


def test_question_form() -> None:
    assert not refused({**NEEDS_INPUT, "question": "c12"})
    for value in ("c0", "q1", "c", 1, "c1 "):
        assert refused({**NEEDS_INPUT, "question": value})


# The consistency table: each row valid, and one broken case for each.


@pytest.mark.parametrize(
    "data",
    [
        {**CLAIMED, "started": T2},
        {**CLAIMED, "ended": T3},
        {**CLAIMED, "end_reason": "reported"},
        {**CLAIMED, "ended_by": "dispatcher"},
        {**CLAIMED, "note": "x"},
        {**CLAIMED, "cost_usd": 1},
        {**CLAIMED, "question": "c1"},
        {**RUNNING, "started": None},
        {**RUNNING, "ended": T3},
        {**RUNNING, "note": "x"},
        {**RUNNING, "question": "c1"},
        {**DONE, "ended": None},
        {**DONE, "end_reason": None},
        {**DONE, "ended_by": None},
        {**DONE, "question": "c1"},
        {**DONE, "end_reason": "card-moved"},
        {**NEEDS_INPUT, "ended_by": None},
        {**NEEDS_INPUT, "end_reason": "card-moved"},
        {**FAILED_BY_MOVE, "question": "c1"},
        {**FAILED_BY_MOVE, "end_reason": "timeout"},
    ],
)
def test_consistency_table_breaks(data: dict[str, Any]) -> None:
    assert refused(data)


@pytest.mark.parametrize(
    "data",
    [
        {**DONE, "started": None, "note": None, "cost_usd": None},
        {**NEEDS_INPUT, "started": T2, "question": None, "note": "Why?"},
        {**FAILED_BY_MOVE, "started": T2},
        {**CLAIMED, **ENDED, "state": "failed", "cost_usd": 0},
    ],
)
def test_consistency_table_rows(data: dict[str, Any]) -> None:
    assert not refused(data)


# 2.2 the history


def claim_of(lane_revision: int = 2, **fields: Any) -> Claim:
    values: dict[str, Any] = {
        "board": "alpha",
        "card": "task-0001",
        "lane": "propose",
        "lane_revision": lane_revision,
        "skill": None,
        "runner": None,
        "claimed_by": "dispatcher",
        "reporter": None,
        "claimed": T1,
        **fields,
    }
    return Claim(**values)


def claimed_history() -> tuple[RunHistory, Run]:
    return RunHistory().claim(claim_of())


def test_claim_makes_r1_and_leaves_the_old_history_alone() -> None:
    empty = RunHistory()
    history, run = empty.claim(claim_of(reporter="agent:planner"))
    assert empty.runs == () and empty.next_id == "r1"
    assert run_json(run) == {**CLAIMED, "reporter": "agent:planner"}
    assert history.runs == (run,) and history.next_id == "r2"
    assert history.open_run == run and history.run_for(2) == run
    assert history.run_for(4) is None and history.get("r1") == run


def test_running_from_claimed_then_no_op() -> None:
    history, _ = claimed_history()
    started, run, changed = history.report("r1", "running", actor="d", at=T2)
    assert changed and run.state == "running" and run.started == T2
    assert history.get("r1") is not None and history.get("r1").state == "claimed"  # type: ignore[union-attr]
    again, same, changed_again = started.report("r1", "running", actor="d", at=T3)
    assert not changed_again and same == run and again is started


@pytest.mark.parametrize("outcome", ["done", "needs-input", "failed"])
@pytest.mark.parametrize("start", [False, True])
def test_outcomes_from_either_open_state(outcome: str, start: bool) -> None:
    history, _ = claimed_history()
    if start:
        history = history.report("r1", "running", actor="d", at=T2)[0]
    after, run, changed = history.report(
        "r1", outcome, actor="agent:x", at=T3, note="n", cost_usd=0.5
    )
    assert changed and run.state == outcome and run.ended == T3
    assert (run.end_reason, run.ended_by) == ("reported", "agent:x")
    assert (run.note, run.cost_usd) == ("n", 0.5)
    assert run.started == (T2 if start else None)
    assert after.open_run is None


def test_question_only_with_needs_input() -> None:
    history, _ = claimed_history()
    run = history.report("r1", "needs-input", actor="d", at=T3, question="c1")[1]
    assert run.question == "c1"
    for state in ("done", "failed", "running"):
        with pytest.raises(InvalidValue):
            history.report("r1", state, actor="d", at=T3, question="c1")


def test_note_and_cost_not_with_running() -> None:
    history, _ = claimed_history()
    with pytest.raises(InvalidValue):
        history.report("r1", "running", actor="d", at=T2, note="x")
    with pytest.raises(InvalidValue):
        history.report("r1", "running", actor="d", at=T2, cost_usd=1)
    with pytest.raises(InvalidValue):
        history.report("r1", "claimed", actor="d", at=T2)


def test_report_on_an_ended_run_is_refused() -> None:
    history, _ = claimed_history()
    ended = history.report("r1", "failed", actor="d", at=T3)[0]
    for state in ("running", "done", "failed"):
        with pytest.raises(RunRefusal) as caught:
            ended.report("r1", state, actor="d", at=T3)
        assert caught.value.reason == "run-ended"


def test_end_for_move() -> None:
    history, _ = claimed_history()
    after = history.end_for_move("owner", T3)
    assert after is not None
    ended_history, run = after
    assert run_json(run) == FAILED_BY_MOVE
    assert ended_history.open_run is None
    assert ended_history.end_for_move("owner", T3) is None
    assert RunHistory().end_for_move("owner", T3) is None


def ended_in_every_way() -> list[RunHistory]:
    history, _ = claimed_history()
    running = history.report("r1", "running", actor="d", at=T2)[0]
    return [
        history,
        running,
        history.report("r1", "done", actor="d", at=T3)[0],
        history.report("r1", "needs-input", actor="d", at=T3)[0],
        history.report("r1", "failed", actor="d", at=T3)[0],
        history.end_for_move("owner", T3)[0],  # type: ignore[index]
    ]


@pytest.mark.parametrize("index", range(6))
def test_any_run_blocks_its_visit_and_no_other(index: int) -> None:
    history = ended_in_every_way()[index]
    with pytest.raises(RunRefusal) as caught:
        history.claim(claim_of(2))
    assert caught.value.reason == RUN_EXISTS
    assert caught.value.run == history.get("r1")
    if history.open_run is None:
        later, run = history.claim(claim_of(4))
        assert run.id == "r2" and later.run_for(4) == run


def test_the_201st_claim_is_refused() -> None:
    history = RunHistory()
    for visit in range(1, MAX_RUNS + 1):
        history, _ = history.claim(claim_of(visit))
        history = history.report(f"r{visit}", "failed", actor="d", at=T3)[0]
    assert len(history.runs) == MAX_RUNS
    with pytest.raises(RunRefusal) as caught:
        history.claim(claim_of(MAX_RUNS + 1))
    assert caught.value.reason == RUNS_FULL


def test_ids_continue_from_the_highest() -> None:
    old = parse_run({**FAILED_BY_MOVE, "id": "r7", "lane_revision": 3})
    history = RunHistory.of((old,))
    assert history.next_id == "r8"
    assert history.claim(claim_of(9))[1].id == "r8"


def test_history_refuses_what_a_file_must_not_hold() -> None:
    first = parse_run(FAILED_BY_MOVE)
    second = parse_run({**CLAIMED, "id": "r2"})
    with pytest.raises(InvalidValue):
        RunHistory.of((first, second))  # same lane_revision
    with pytest.raises(InvalidValue):
        RunHistory.of((replace(second, lane_revision=3), first))  # ids decrease
    history = RunHistory.of((first, replace(second, lane_revision=3)))
    history.check_against_card("propose", 3)
    with pytest.raises(InvalidValue):
        history.check_against_card("propose", 2)
    with pytest.raises(InvalidValue):
        history.check_against_card("inbox", 3)


# 2.3 the reporter rule


def test_reporter_rule() -> None:
    run = parse_run({**CLAIMED, "reporter": "agent:planner"})
    for state in ("running", "done", "needs-input", "failed"):
        assert may_report(run, "dispatcher", state, "dispatcher")
        assert may_report(run, "agent:planner", state, "agent")
        assert not may_report(run, "agent:builder", state, "agent")
        assert not may_report(run, "Dispatcher", state, "agent")
        assert not may_report(run, "Agent:planner", state, "agent")
    for kind in ("owner", "dispatcher"):
        assert may_report(run, "someone", "failed", kind)
        for state in ("running", "done", "needs-input"):
            assert not may_report(run, "someone", state, kind)


def test_reporter_rule_without_a_reporter() -> None:
    run = parse_run(CLAIMED)
    assert may_report(run, "dispatcher", "done", "dispatcher")
    assert not may_report(run, "agent:x", "done", "agent")
