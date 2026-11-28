"""The run request bodies and the move's `lane_revision`, as models (task 5.1)."""

from typing import Any

import pytest
from pydantic import BaseModel, ValidationError

from kaban.models import InvalidValue
from kaban.requests import CardMove, RunClaim, RunClaimWithToken, RunReport
from kaban.runs import check_note, check_reporter
from tests.test_layers_agree import characters


def accepted(model: type[BaseModel], data: Any) -> bool:
    try:
        model.model_validate(data, strict=True)
    except ValidationError:
        return False
    return True


CLAIM = {"actor": "dispatcher", "lane_revision": 2}
REPORT = {"actor": "dispatcher", "state": "failed"}


@pytest.mark.parametrize(
    "data",
    [
        {"actor": "dispatcher"},
        {**CLAIM, "lane_revision": "2"},
        {**CLAIM, "lane_revision": 0},
        {**CLAIM, "lane_revision": 1.5},
        {**CLAIM, "lane_revision": True},
        {**CLAIM, "lane_revision": None},
        {**CLAIM, "skill": "other"},
        {**CLAIM, "reporter": "r" * 101},
        {**CLAIM, "reporter": "agent:a\nb"},
        {**CLAIM, "reporter": ""},
        {"lane_revision": 2},
    ],
)
def test_claims_refused(data: dict[str, Any]) -> None:
    assert not accepted(RunClaim, data)


def test_claims_accepted() -> None:
    assert accepted(RunClaim, {**CLAIM, "reporter": None})
    assert accepted(RunClaim, {**CLAIM, "reporter": "r" * 100})
    assert accepted(RunClaimWithToken, {"lane_revision": 2})


@pytest.mark.parametrize(
    "data",
    [
        {**REPORT, "state": "claimed"},
        {**REPORT, "state": "finished"},
        {"actor": "dispatcher"},
        {**REPORT, "lane": "approve"},
        {**REPORT, "note": "Red\u001b[31m"},
        {**REPORT, "note": " \n"},
        {**REPORT, "note": "a" * 4001},
        {**REPORT, "cost_usd": "0.5"},
        {**REPORT, "cost_usd": True},
        {**REPORT, "cost_usd": -0.01},
        {**REPORT, "cost_usd": 100000.5},
        {**REPORT, "question": "x1"},
    ],
)
def test_reports_refused(data: dict[str, Any]) -> None:
    assert not accepted(RunReport, data)


def test_reports_accepted_with_line_breaks_in_the_note() -> None:
    assert accepted(RunReport, {**REPORT, "note": "Line one\r\n\tLine two\u2028"})
    assert accepted(RunReport, {**REPORT, "cost_usd": 0, "note": None})
    assert accepted(RunReport, {**REPORT, "state": "needs-input", "question": "c1"})


@pytest.mark.parametrize("value", [1.5, 0, "1", None, True, -1])
def test_move_lane_revision_refused(value: Any) -> None:
    assert not accepted(
        CardMove, {"lane": "propose", "actor": "o", "lane_revision": value}
    )


def test_move_lane_revision_accepted() -> None:
    assert accepted(CardMove, {"lane": "propose", "actor": "o", "lane_revision": 4})
    assert accepted(
        CardMove, {"lane": "propose", "actor": "o", "revision": 3, "lane_revision": 2}
    )


def domain_ok(check: Any, text: str) -> bool:
    try:
        check(text)
    except InvalidValue:
        return False
    return True


def test_note_and_reporter_rules_agree_with_the_domain() -> None:
    disagreements = []
    for char in characters():
        for text in ("A" + char + "B", char):
            note = accepted(RunReport, {**REPORT, "note": text})
            reporter = accepted(RunClaim, {**CLAIM, "reporter": text})
            if note != domain_ok(check_note, text):
                disagreements.append(("note", text))
            if reporter != domain_ok(check_reporter, text):
                disagreements.append(("reporter", text))
    assert disagreements == []
