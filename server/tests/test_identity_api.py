"""Identity on writes, through the app (tasks 2.2, 2.3, 2.5 and 2.6).

Each test names the `actor-identity`, `request-safety` or `board-workflows`
scenario it checks. Tokens are made up at run time.
"""

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from kaban.access import UNAUTHORIZED_MESSAGE
from kaban.identity import ActorClaim, ActorMismatchError
from kaban.models import InvalidValue
from tests.helpers import build_app_and_hub, snapshot
from tests.identity_helpers import (
    Identity,
    add_token,
    bearer,
    drain,
    identity_app,
    near_miss,
    unknown_token,
)
from tests.workflow_helpers import document_review, factory

CARDS = "/api/v1/boards/alpha/cards"
CHALLENGE = 'Bearer realm="kaban"'


@pytest.fixture
def ident(tmp_path: Path) -> Iterator[Identity]:
    with identity_app(tmp_path) as running:
        yield running


def assert_unauthorized(response: Any) -> None:
    assert response.status_code == 401, response.text
    assert response.headers["www-authenticate"] == CHALLENGE
    assert response.json() == {"error": UNAUTHORIZED_MESSAGE}


# Identity off changes nothing


def test_identity_off_ignores_any_authorization_header(tmp_path: Path) -> None:
    app, hub = build_app_and_hub(tmp_path / "data")
    with TestClient(app, base_url="http://localhost") as client:
        assert (
            client.post(
                "/api/v1/boards", json={"key": "alpha", "name": "A", "actor": "owner"}
            ).status_code
            == 201
        )
        subscriber = hub.subscribe(None)
        for header in ("Bearer nonsense", f"Bearer {unknown_token()}", "Basic eDp4"):
            response = client.post(
                CARDS,
                json={"title": "A", "actor": "agent:x"},
                headers={"Authorization": header},
            )
            assert response.status_code == 201
        events = drain(subscriber)
        assert [event.actor for event in events] == ["agent:x"] * 3
        # A body without an actor is still refused with identity off.
        response = client.post(
            CARDS, json={"title": "A"}, headers=bearer(unknown_token())
        )
        assert response.status_code == 400
        assert response.json() == {"error": "actor is required"}


# Writes need a valid token


def test_create_without_a_token(ident: Identity) -> None:
    subscriber = ident.subscribe()
    before = ident.cards()
    response = ident.client.post(CARDS, json={"title": "A", "actor": "owner"})
    assert_unauthorized(response)
    assert ident.cards() == before
    assert drain(subscriber) == []


def test_move_with_an_unknown_token(ident: Identity) -> None:
    card = ident.card()
    before = snapshot(ident.data_dir)
    subscriber = ident.subscribe()
    response = ident.client.post(
        f"{CARDS}/{card['id']}/move",
        json={"lane": "propose", "actor": "owner"},
        headers=bearer(unknown_token()),
    )
    assert_unauthorized(response)
    assert snapshot(ident.data_dir) == before
    assert drain(subscriber) == []


def test_another_scheme_is_not_a_token(ident: Identity) -> None:
    response = ident.client.post(
        "/api/v1/boards",
        json={"key": "other", "name": "Other", "actor": "owner"},
        headers={"Authorization": "Basic b3duZXI6b3duZXI="},
    )
    assert_unauthorized(response)
    keys = [b["key"] for b in ident.client.get("/api/v1/boards").json()["boards"]]
    assert "other" not in keys


def test_a_token_in_the_address_is_not_accepted(ident: Identity) -> None:
    before = ident.cards()
    response = ident.client.post(
        f"{CARDS}?access_token={ident.owner}", json={"title": "A", "actor": "owner"}
    )
    assert_unauthorized(response)
    assert ident.owner not in response.text
    assert ident.cards() == before


def test_edits_and_workflow_replacements_need_a_token(ident: Identity) -> None:
    card = ident.card()
    before = snapshot(ident.data_dir)
    workflow_before = ident.client.get("/api/v1/boards/alpha/workflow").json()
    subscriber = ident.subscribe()
    edit = ident.client.patch(
        f"{CARDS}/{card['id']}", json={"revision": 1, "actor": "owner", "title": "X"}
    )
    replace = ident.client.put(
        "/api/v1/boards/alpha/workflow", json={"actor": "owner", "workflow": factory()}
    )
    assert_unauthorized(edit)
    assert_unauthorized(replace)
    assert snapshot(ident.data_dir) == before
    assert ident.client.get("/api/v1/boards/alpha/workflow").json() == workflow_before
    assert drain(subscriber) == []


def test_a_valid_token_is_accepted(ident: Identity) -> None:
    response = ident.client.post(
        CARDS, json={"title": "A", "actor": "owner"}, headers=ident.o
    )
    assert response.status_code == 201


# One answer for every refused token


def test_a_near_miss_looks_like_no_token(ident: Identity) -> None:
    unknown, miss = unknown_token(), near_miss(ident.owner)
    answers = [
        ident.client.post(CARDS, json={"title": "A", "actor": "owner"}, headers=h)
        for h in (
            {},
            {"Authorization": "Bearer"},
            bearer(unknown),
            bearer(miss),
        )
    ]
    for answer in answers:
        assert_unauthorized(answer)
        for token in (unknown, miss, ident.owner):
            assert token not in answer.text
            assert token.removeprefix("kaban_") not in answer.text
    assert len({answer.content for answer in answers}) == 1
    assert len({answer.headers["www-authenticate"] for answer in answers}) == 1


# How a token is sent


def test_scheme_in_lowercase(ident: Identity) -> None:
    response = ident.client.post(
        CARDS,
        json={"title": "A", "actor": "owner"},
        headers={"Authorization": f"bearer {ident.owner}"},
    )
    assert response.status_code == 201


def test_several_spaces_after_the_scheme(ident: Identity) -> None:
    response = ident.client.post(
        CARDS,
        json={"title": "A", "actor": "owner"},
        headers={"Authorization": f"BEARER    {ident.owner}"},
    )
    assert response.status_code == 201


@pytest.mark.parametrize(
    "value",
    [
        "Bearer {token} extra",
        "Bearer\t{token}",
        "Bearer{token}",
        "Token {token}",
        "{token}",
        "Bearer {upper}",
    ],
)
def test_malformed_headers(ident: Identity, value: str) -> None:
    before = ident.cards()
    header = value.format(token=ident.owner, upper=ident.owner.upper())
    response = ident.client.post(
        CARDS, json={"title": "A", "actor": "owner"}, headers={"Authorization": header}
    )
    assert_unauthorized(response)
    assert ident.cards() == before


def test_two_authorization_headers(ident: Identity) -> None:
    before = ident.cards()
    response = ident.client.post(
        CARDS,
        json={"title": "A", "actor": "owner"},
        headers=[
            ("Authorization", f"Bearer {ident.owner}"),
            ("Authorization", f"Bearer {ident.dispatcher}"),
        ],
    )
    assert_unauthorized(response)
    assert ident.cards() == before


# Writes outside the API are unchanged


def test_post_to_a_web_app_path_without_a_token(ident: Identity) -> None:
    response = ident.client.post(
        "/boards", json={"key": "other", "name": "Other", "actor": "owner"}
    )
    assert response.status_code == 404
    assert set(response.json()) == {"error"}
    keys = [b["key"] for b in ident.client.get("/api/v1/boards").json()["boards"]]
    assert "other" not in keys


# Reads stay open


def test_reads_without_a_token(ident: Identity) -> None:
    card = ident.card()
    for path in (
        "/api/v1/boards",
        CARDS,
        f"{CARDS}/{card['id']}",
        "/api/v1/boards/alpha/workflow",
        "/api/openapi.json",
    ):
        assert ident.client.get(path).status_code == 200, path


def test_reads_ignore_an_unknown_or_odd_token(ident: Identity) -> None:
    for header in (bearer(unknown_token()), {"Authorization": "nonsense"}):
        assert ident.client.get("/api/v1/boards", headers=header).status_code == 200
        assert ident.client.head("/api/v1/boards", headers=header).status_code in (
            200,
            405,
        )


# The write is made as the token's actor


def test_create_without_an_actor(ident: Identity) -> None:
    subscriber = ident.subscribe()
    response = ident.client.post(CARDS, json={"title": "A"}, headers=ident.d)
    assert response.status_code == 201
    [event] = drain(subscriber)
    assert event.to_json()["kind"] == "card.moved"
    assert event.actor == "dispatcher"


def test_null_actor_on_a_move(ident: Identity) -> None:
    card = ident.card()
    subscriber = ident.subscribe()
    response = ident.client.post(
        f"{CARDS}/{card['id']}/move",
        json={"lane": "propose", "actor": None},
        headers=ident.o,
    )
    assert response.status_code == 200
    [event] = drain(subscriber)
    assert event.actor == "owner"


def test_null_actor_on_an_edit_and_a_board(ident: Identity) -> None:
    card = ident.card()
    subscriber = ident.subscribe()
    response = ident.client.patch(
        f"{CARDS}/{card['id']}",
        json={"revision": 1, "actor": None, "title": "X"},
        headers=ident.d,
    )
    assert response.status_code == 200
    [event] = drain(subscriber)
    assert event.to_json()["kind"] == "card.updated"
    assert event.actor == "dispatcher"
    response = ident.client.post(
        "/api/v1/boards",
        json={"key": "beta", "name": "Beta", "actor": None},
        headers=ident.o,
    )
    assert response.status_code == 201


def test_board_create_without_an_actor(ident: Identity) -> None:
    response = ident.client.post(
        "/api/v1/boards", json={"key": "other", "name": "Other"}, headers=ident.o
    )
    assert response.status_code == 201
    keys = [b["key"] for b in ident.client.get("/api/v1/boards").json()["boards"]]
    assert "other" in keys


def test_workflow_replacement_event_names_the_tokens_actor(ident: Identity) -> None:
    subscriber = ident.subscribe()
    response = ident.client.put(
        "/api/v1/boards/alpha/workflow", json={"workflow": factory()}, headers=ident.o
    )
    assert response.status_code == 200
    [event] = drain(subscriber)
    assert event.to_json()["kind"] == "workflow.replaced"
    assert event.actor == "owner"


# A named actor must be the token's actor


def test_dispatcher_claims_to_be_the_owner(ident: Identity) -> None:
    subscriber = ident.subscribe()
    before = ident.cards()
    response = ident.client.post(
        CARDS, json={"title": "A", "actor": "owner"}, headers=ident.d
    )
    assert response.status_code == 403
    assert set(response.json()) == {"error"}
    assert "dispatcher" in response.json()["error"]
    assert ident.cards() == before
    assert drain(subscriber) == []


def test_letter_case_counts(ident: Identity) -> None:
    before = ident.cards()
    response = ident.client.post(
        CARDS, json={"title": "A", "actor": "Owner"}, headers=ident.o
    )
    assert response.status_code == 403
    assert ident.cards() == before


def test_the_tokens_own_name(ident: Identity) -> None:
    response = ident.client.post(
        CARDS, json={"title": "A", "actor": "dispatcher"}, headers=ident.d
    )
    assert response.status_code == 201


def test_a_mismatch_on_every_write_changes_nothing(ident: Identity) -> None:
    card = ident.card()
    before = snapshot(ident.data_dir)
    subscriber = ident.subscribe()
    claim = {"actor": "owner"}
    answers = [
        ident.client.post(
            "/api/v1/boards",
            json={"key": "beta", "name": "B", **claim},
            headers=ident.d,
        ),
        ident.client.post(
            f"{CARDS}/{card['id']}/move",
            json={"lane": "inbox", **claim},  # a no-op move is checked too
            headers=ident.d,
        ),
        ident.client.patch(
            f"{CARDS}/{card['id']}",
            json={"revision": 1, "title": card["title"], **claim},  # a no-op edit
            headers=ident.d,
        ),
        ident.client.put(
            "/api/v1/boards/alpha/workflow",
            json={"workflow": factory(), **claim},
            headers=ident.d,
        ),
    ]
    assert [answer.status_code for answer in answers] == [403] * 4
    assert snapshot(ident.data_dir) == before
    assert drain(subscriber) == []


def test_the_mismatch_message_escapes_both_names(ident: Identity) -> None:
    rlo = chr(0x202E)
    response = ident.client.post(
        CARDS, json={"title": "A", "actor": f"x{rlo}y"}, headers=ident.d
    )
    assert response.status_code == 403
    message = response.json()["error"]
    assert rlo not in message and '"dispatcher"' in message


# The order of checks (request-safety)


def test_origin_before_the_access_token(ident: Identity) -> None:
    response = ident.client.post(
        "/api/v1/boards",
        json={"key": "other", "name": "Other", "actor": "owner"},
        headers={"Origin": "https://evil.example"},
    )
    assert response.status_code == 403


def test_access_token_before_content_type(ident: Identity) -> None:
    response = ident.client.post(
        "/api/v1/boards",
        content=b"x" * 1_048_577,
        headers={"Content-Type": "text/plain"},
    )
    assert_unauthorized(response)


def test_access_token_before_unknown_board(ident: Identity) -> None:
    response = ident.client.post("/api/v1/boards/nosuch/cards", json={"title": "A"})
    assert_unauthorized(response)


def test_body_validation_before_the_actor_check(ident: Identity) -> None:
    response = ident.client.post(CARDS, json={"actor": "owner"}, headers=ident.d)
    assert response.status_code == 400


def test_service_400_before_the_actor_check(ident: Identity) -> None:
    card = ident.card()
    move = ident.client.post(
        f"{CARDS}/{card['id']}/move",
        json={"lane": "nosuch", "actor": "owner"},
        headers=ident.d,
    )
    create = ident.client.post(
        CARDS,
        json={"title": "A", "actor": "owner", "depends_on": ["task-9999"]},
        headers=ident.d,
    )
    assert (move.status_code, create.status_code) == (400, 400)


def test_404_before_the_actor_check(ident: Identity) -> None:
    response = ident.client.post(
        f"{CARDS}/task-999999/move",
        json={"lane": "propose", "actor": "owner"},
        headers=ident.d,
    )
    assert response.status_code == 404


def test_actor_check_before_a_stale_revision(ident: Identity) -> None:
    card = ident.card()
    response = ident.client.patch(
        f"{CARDS}/{card['id']}",
        json={"revision": 7, "actor": "owner", "title": "X"},
        headers=ident.d,
    )
    assert response.status_code == 403


# The workflow judges the token's actor


def docs_card_in(ident: Identity, lane: str) -> dict[str, Any]:
    """A card on board `docs` (document-review) walked into `lane`."""
    created = ident.client.post(
        "/api/v1/boards",
        json={"key": "docs", "name": "Docs", "workflow": document_review()},
        headers=ident.o,
    )
    assert created.status_code == 201, created.text
    card = ident.card(board="docs")
    walk = {
        "drafted": [],
        "awaiting-decision": [
            ("open-for-comment", ident.o),
            ("revising", ident.o),
            ("awaiting-decision", ident.d),
        ],
    }[lane]
    for target, headers in walk:
        response = ident.client.post(
            f"/api/v1/boards/docs/cards/{card['id']}/move",
            json={"lane": target},
            headers=headers,
        )
        assert response.status_code == 200, response.text
        card = response.json()
    return card


def test_actor_check_before_the_workflows_rules(ident: Identity) -> None:
    card = docs_card_in(ident, "drafted")
    response = ident.client.post(
        f"/api/v1/boards/docs/cards/{card['id']}/move",
        json={"lane": "decided", "actor": "owner"},
        headers=ident.d,
    )
    assert response.status_code == 403


def test_the_dispatchers_token_cannot_make_the_owners_decision(
    ident: Identity,
) -> None:
    card = docs_card_in(ident, "awaiting-decision")
    before = snapshot(ident.data_dir)
    subscriber = ident.subscribe()
    for body in ({"lane": "decided", "actor": "owner"}, {"lane": "decided"}):
        response = ident.client.post(
            f"/api/v1/boards/docs/cards/{card['id']}/move", json=body, headers=ident.d
        )
        assert response.status_code == 403
    now = ident.client.get(f"/api/v1/boards/docs/cards/{card['id']}").json()
    assert (now["lane"], now["revision"]) == ("awaiting-decision", card["revision"])
    assert snapshot(ident.data_dir) == before
    assert drain(subscriber) == []
    # The owner's token makes the decision.
    response = ident.client.post(
        f"/api/v1/boards/docs/cards/{card['id']}/move",
        json={"lane": "decided"},
        headers=ident.o,
    )
    assert response.status_code == 200
    assert response.json()["lane"] == "decided"


def test_only_an_owners_token_replaces_a_workflow(ident: Identity) -> None:
    docs_card_in(ident, "drafted")
    open_workflow = document_review()
    for transition in open_workflow["transitions"]:
        transition["by"] = ["owner", "dispatcher", "agent"]
    before = (
        ident.client.get("/api/v1/boards/docs/workflow").json(),
        snapshot(ident.data_dir),
    )
    response = ident.client.put(
        "/api/v1/boards/docs/workflow",
        json={"workflow": open_workflow},
        headers=ident.d,
    )
    assert response.status_code == 403
    after = (
        ident.client.get("/api/v1/boards/docs/workflow").json(),
        snapshot(ident.data_dir),
    )
    assert after == before


def test_the_tokens_name_decides_the_kind(ident: Identity) -> None:
    desk, _ = add_token(ident.tokens_file, "desk")
    workflow = document_review()
    workflow["actors"]["owner"] = ["owner", "desk"]
    created = ident.client.post(
        "/api/v1/boards",
        json={"key": "docs", "name": "Docs", "workflow": workflow},
        headers=ident.o,
    )
    assert created.status_code == 201
    card = ident.card(board="docs")
    response = ident.client.post(
        f"/api/v1/boards/docs/cards/{card['id']}/move",
        json={"lane": "open-for-comment"},
        headers=bearer(desk),
    )
    assert response.status_code == 200
    assert response.json()["lane"] == "open-for-comment"


def test_events_carry_the_tokens_actor_when_the_body_has_none(
    ident: Identity,
) -> None:
    subscriber = ident.subscribe()
    card = ident.card()
    ident.client.patch(
        f"{CARDS}/{card['id']}", json={"revision": 1, "goal": "g"}, headers=ident.d
    )
    ident.client.post(
        f"{CARDS}/{card['id']}/move", json={"lane": "propose"}, headers=ident.d
    )
    ident.client.put(
        "/api/v1/boards/alpha/workflow", json={"workflow": factory()}, headers=ident.o
    )
    kinds = [(e.to_json()["kind"], e.actor) for e in drain(subscriber)]
    assert kinds == [
        ("card.moved", "owner"),
        ("card.updated", "dispatcher"),
        ("card.moved", "dispatcher"),
        ("workflow.replaced", "owner"),
    ]


# Tokens file unusable while running


def test_file_removed_while_running(ident: Identity, tmp_path: Path) -> None:
    before = ident.cards()
    subscriber = ident.subscribe()
    away = tmp_path / "away.json"
    ident.tokens_file.rename(away)
    response = ident.client.post(CARDS, json={"title": "A"}, headers=ident.o)
    assert response.status_code == 503
    assert set(response.json()) == {"error"}
    assert ident.client.get("/api/v1/boards").status_code == 200
    assert ident.cards() == before
    assert drain(subscriber) == []
    # Whatever token the write carries, none or unknown included.
    for headers in ({}, bearer(unknown_token()), {"Authorization": "x"}):
        response = ident.client.post(CARDS, json={"title": "A"}, headers=headers)
        assert response.status_code == 503
    # File restored: the next write is checked against it.
    away.rename(ident.tokens_file)
    response = ident.client.post(CARDS, json={"title": "A"}, headers=ident.o)
    assert response.status_code == 201


@pytest.mark.parametrize("mode", [0o604, 0o640, 0o000])
def test_file_opened_or_closed_while_running(ident: Identity, mode: int) -> None:
    before = ident.cards()
    ident.tokens_file.chmod(mode)
    try:
        response = ident.client.post(CARDS, json={"title": "A"}, headers=ident.o)
        assert response.status_code == 503
        assert ident.cards() == before
    finally:
        ident.tokens_file.chmod(0o600)
    response = ident.client.post(CARDS, json={"title": "A"}, headers=ident.o)
    assert response.status_code == 201


def test_file_made_invalid_while_running(ident: Identity) -> None:
    good = ident.tokens_file.read_bytes()
    ident.tokens_file.write_text(json.dumps({"version": 2, "tokens": []}))
    response = ident.client.post(CARDS, json={"title": "A"}, headers=ident.o)
    assert response.status_code == 503
    ident.tokens_file.write_bytes(good)
    response = ident.client.post(CARDS, json={"title": "A"}, headers=ident.o)
    assert response.status_code == 201


def test_unusable_file_logs_one_line_without_values(
    ident: Identity, caplog: pytest.LogCaptureFixture
) -> None:
    ident.tokens_file.chmod(0o644)
    try:
        with caplog.at_level("INFO", logger="kaban"):
            ident.client.post(CARDS, json={"title": "A"}, headers=ident.o)
    finally:
        ident.tokens_file.chmod(0o600)
    [record] = [r for r in caplog.records if r.name == "kaban"]
    assert str(ident.tokens_file) in record.getMessage()
    assert ident.owner not in record.getMessage()


def test_refused_token_logs_the_reason_and_the_path_only(
    ident: Identity, caplog: pytest.LogCaptureFixture
) -> None:
    token = unknown_token()
    with caplog.at_level("INFO", logger="kaban"):
        ident.client.post(f"{CARDS}?t=x", json={"title": "A"})
        ident.client.post(CARDS, json={"title": "A"}, headers={"Authorization": "y"})
        ident.client.post(CARDS, json={"title": "A"}, headers=bearer(token))
    lines = [r.getMessage() for r in caplog.records if r.name == "kaban"]
    assert lines == [
        f"kaban: write refused: no valid access token ({reason}) POST {CARDS}"
        for reason in ("missing", "malformed", "unknown")
    ]


# ActorClaim.resolve, row by row (design decision 4)


def test_claim_identity_off_with_a_name() -> None:
    assert ActorClaim(proven=None, declared="me").resolve() == "me"


def test_claim_identity_off_without_a_name() -> None:
    with pytest.raises(InvalidValue, match="actor is required"):
        ActorClaim(proven=None, declared=None).resolve()


def test_claim_identity_off_with_a_bad_name() -> None:
    with pytest.raises(InvalidValue):
        ActorClaim(proven=None, declared=" ").resolve()


def test_claim_identity_on_without_a_name() -> None:
    assert ActorClaim(proven="owner", declared=None).resolve() == "owner"


def test_claim_identity_on_with_the_same_name() -> None:
    assert ActorClaim(proven="owner", declared="owner").resolve() == "owner"


def test_claim_identity_on_with_another_name() -> None:
    with pytest.raises(ActorMismatchError, match='belongs to "dispatcher"'):
        ActorClaim(proven="dispatcher", declared="owner").resolve()


# Board creation privilege boundary when identity is on


def test_agent_and_dispatcher_tokens_cannot_create_boards(ident: Identity) -> None:
    agent_token, _ = add_token(ident.tokens_file, "agent:planner")
    bot_token, _ = add_token(ident.tokens_file, "bot")
    before = snapshot(ident.data_dir)
    # Even if an agent supplies a custom workflow naming itself as owner,
    # board creation is refused with 403.
    escalated_workflow = document_review()
    escalated_workflow["actors"]["owner"] = ["agent:planner"]

    attempts = [
        (
            {"key": "hijack", "name": "Hijack"},
            bearer(agent_token),
        ),
        (
            {
                "key": "hijack",
                "name": "Hijack",
                "actor": "agent:planner",
                "workflow": escalated_workflow,
            },
            bearer(agent_token),
        ),
        (
            {"key": "botboard", "name": "Bot"},
            bearer(bot_token),
        ),
        (
            {"key": "dispboard", "name": "Disp"},
            ident.d,
        ),
    ]
    for body, headers in attempts:
        response = ident.client.post("/api/v1/boards", json=body, headers=headers)
        assert response.status_code == 403, response.text
        assert set(response.json()) == {"error"}
        assert "owner" in response.json()["error"]

    assert snapshot(ident.data_dir) == before
    keys = [b["key"] for b in ident.client.get("/api/v1/boards").json()["boards"]]
    assert keys == ["alpha"]


def test_identity_off_still_allows_agent_to_create_board(tmp_path: Path) -> None:
    app, _ = build_app_and_hub(tmp_path / "data")
    with TestClient(app, base_url="http://localhost") as client:
        response = client.post(
            "/api/v1/boards",
            json={"key": "alpha", "name": "Alpha", "actor": "agent:planner"},
        )
        assert response.status_code == 201
