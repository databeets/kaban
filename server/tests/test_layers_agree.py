"""The request models and the domain keep the same value rules in two places.

These tests send the same values through both and fail if they ever disagree, so
a later edit to one rule cannot split them silently.
"""

import unicodedata
from typing import Any

import pytest
from pydantic import BaseModel, ValidationError

from kaban.models import Board, Card, InvalidValue, check_actor
from kaban.requests import BoardCreate, BoardRename, CardCreate, CardMove

STAMP = "2026-11-27T18:02:11Z"


def characters() -> list[str]:
    """Every code point where rules could differ, plus a spread over all planes."""
    chosen = set(range(0x0, 0x3000))  # controls, Latin, punctuation, spaces
    chosen |= set(range(0x2000, 0x2070))  # general punctuation, separators
    chosen |= {0x180E, 0x1680, 0x3000, 0xFEFF, 0xFFFE, 0xFFFF, 0x200B, 0x200D}
    chosen |= set(range(0xD7F0, 0xE010))  # around the surrogates
    chosen |= set(range(0xFFF0, 0x10010))
    chosen |= set(range(0x1F300, 0x1F320))  # emoji
    chosen |= set(range(0x20000, 0x110000, 997))
    chosen |= {0x10FFFF}
    return [chr(code) for code in sorted(chosen)]


def request_ok(model: type[BaseModel], data: dict[str, Any]) -> bool:
    try:
        model.model_validate(data)
    except ValidationError:
        return False
    return True


PLAIN: dict[str, Any] = {
    "id": "task-0001",
    "board": "alpha",
    "title": "A",
    "lane": "inbox",
    "revision": 1,
    "created": STAMP,
    "updated": STAMP,
    "lane_revision": 1,
}


def card_ok(**fields: Any) -> bool:
    try:
        Card(**{**PLAIN, **fields})
    except InvalidValue:
        return False
    return True


def title_ok(text: str) -> bool:
    try:
        Card(**{**PLAIN, "title": text})
    except InvalidValue:
        return False
    return True


def name_ok(text: str) -> bool:
    try:
        Board("alpha", text, STAMP)
    except InvalidValue:
        return False
    return True


def actor_ok(text: str) -> bool:
    try:
        check_actor(text)
    except InvalidValue:
        return False
    return True


CARD = {"title": "A", "actor": "o"}


def pairs(text: str) -> dict[str, tuple[bool, bool]]:
    """For one string used in every text field: (request accepts, domain accepts)."""
    return {
        "title": (request_ok(CardCreate, {**CARD, "title": text}), title_ok(text)),
        "name": (
            request_ok(BoardCreate, {"key": "alpha", "name": text, "actor": "o"}),
            name_ok(text),
        ),
        "rename": (
            request_ok(BoardRename, {"name": text, "actor": "o"}),
            name_ok(text),
        ),
        "actor": (
            request_ok(CardMove, {"lane": "inbox", "actor": text}),
            actor_ok(text),
        ),
        "goal": (request_ok(CardCreate, {**CARD, "goal": text}), card_ok(goal=text)),
        "body": (request_ok(CardCreate, {**CARD, "body": text}), card_ok(body=text)),
        "type": (
            request_ok(CardCreate, {**CARD, "type": "duty:" + text}),
            card_ok(type="duty:" + text),
        ),
    }


def test_text_rules_agree_for_every_sample_character() -> None:
    disagreements: list[str] = []
    for char in characters():
        for text in ("A" + char + "B", char, char + "x", "x" + char):
            for field, (request, domain) in pairs(text).items():
                if request != domain:
                    disagreements.append(
                        f"{field} {text!r} ({unicodedata.category(char)}): "
                        f"request {request}, domain {domain}"
                    )
    assert disagreements == []


@pytest.mark.parametrize(
    "text",
    [
        "duty:triage", "duty:morning", "slack-amy", "inbox:email", "pr-review",
        "duty:", "duty: x", "duty:a b", "duty:a\u00a0b", "duty:\u3000",
        "duty:a\u2003", "duty:\x1f", "duty:a\x1cb", "duty:\u0085", "change", "note",
        "Change", "bug", "duty", "duty:é", "duty:a/b", "", "-bad", ":bad", ".bad",
        "_bad", "1abc", "a" * 64, "a" * 65,
    ],
)  # fmt: skip
def test_type_rule_agrees(text: str) -> None:
    assert request_ok(CardCreate, {**CARD, "type": text}) == card_ok(type=text)


@pytest.mark.parametrize("value", [0, 1, 2, 3, 4, -1, True, False, 2.0, 2.5, "2", None])
@pytest.mark.parametrize("field", ["impact", "urgency"])
def test_score_rules_agree(field: str, value: Any) -> None:
    request = request_ok(CardCreate, {**CARD, field: value})
    assert request == card_ok(**{field: value})


@pytest.mark.parametrize(
    "value",
    [0, 1, 2.5, -1, -0.0, 1e308, 10**400, float("inf"), float("nan"), True, "1", None],
)
def test_budget_rules_agree(value: Any) -> None:
    request = request_ok(CardCreate, {**CARD, "ai_budget_usd": value})
    assert request == card_ok(ai_budget_usd=value)


@pytest.mark.parametrize(
    "key",
    ["alpha", "a", "ab", "a" * 20, "a" * 21, "Alpha", "1ab", "al-pha", "", "ab\n", "é"],
)
def test_board_key_rules_agree(key: str) -> None:
    request = request_ok(BoardCreate, {"key": key, "name": "N", "actor": "o"})
    try:
        Board(key, "N", STAMP)
        domain = True
    except InvalidValue:
        domain = False
    assert request == domain


@pytest.mark.parametrize("ids", [[], ["task-0001"], ["task-0001", "task-0001"]])
def test_dependency_repeat_rule_agrees(ids: list[str]) -> None:
    request = request_ok(CardCreate, {**CARD, "depends_on": ids})
    assert request == card_ok(depends_on=tuple(ids))


@pytest.mark.parametrize(
    "value",
    [
        "2026-12-01",
        "2026-02-29",
        "2024-02-29",
        "2026-02-30",
        "20261201",
        "2026-12-01T00:00:00Z",
        "2026-1-1",
        " 2026-12-01",
        None,
    ],
)
@pytest.mark.parametrize("field", ["start_date", "due_date"])
def test_date_rules_agree(field: str, value: Any) -> None:
    request = request_ok(CardCreate, {**CARD, field: value})
    assert request == card_ok(**{field: value})


@pytest.mark.parametrize(
    ("start", "due"),
    [
        ("2026-12-01", "2026-12-01"),
        ("2026-12-01", "2026-12-02"),
        ("2026-12-05", "2026-12-01"),
    ],
)
def test_schedule_order_agrees(start: str, due: str) -> None:
    request = request_ok(CardCreate, {**CARD, "start_date": start, "due_date": due})
    assert request == card_ok(start_date=start, due_date=due)


@pytest.mark.parametrize(
    "parent", ["task-0002", "task-0001", "task-1", "bad-0001", None]
)
def test_parent_id_format_rule_agrees(parent: Any) -> None:
    request = request_ok(CardCreate, {**CARD, "parent_id": parent})
    # CardCreate has no card id yet; domain/service enforce parent_id != id.
    if parent == "task-0001":
        assert request is True and not card_ok(parent_id=parent)
    else:
        assert request == card_ok(parent_id=parent)
