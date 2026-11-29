"""Card ETA: domain rules, service logic, HTTP API, SSE event and replay."""

import asyncio
import json
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from kaban.board_service import BoardService, InvalidError, NotFoundError
from kaban.events import CardEtaUpdated, EventHub, EventIdGenerator
from kaban.identity import ActorClaim
from kaban.models import ETA_STATUSES, Card, InvalidValue, NewCard, card_json
from kaban.sqlite_store import SqliteStore
from tests.helpers import OWNER, assert_error, build_app, make_board, make_card, move
from tests.identity_helpers import identity_app
from tests.test_board_service import FakeClock, MemoryStore

T0 = "2026-11-27T18:00:00Z"
T1 = "2026-11-27T19:00:00Z"
T2 = "2026-11-27T20:00:00Z"


def a_card(**fields: Any) -> Card:
    base: dict[str, Any] = {
        "id": "task-0001",
        "board": "alpha",
        "title": "A card",
        "lane": "inbox",
        "revision": 1,
        "lane_revision": 1,
        "created": T0,
        "updated": T0,
        "lane_entered": T0,
    }
    return Card(**{**base, **fields})


# --- Domain model -------------------------------------------------------------


def test_card_eta_defaults_to_none_and_accepts_valid_values() -> None:
    empty = a_card()
    assert (empty.eta, empty.eta_status, empty.eta_note, empty.eta_updated) == (
        None,
        None,
        None,
        None,
    )
    for status in ETA_STATUSES:
        card = a_card(
            eta=T2,
            eta_status=status,
            eta_note="x" * 200,
            eta_updated=T1,
        )
        data = card_json(card, with_body=False)
        assert data["eta"] == T2
        assert data["eta_status"] == status
        assert data["eta_note"] == "x" * 200
        assert data["eta_updated"] == T1


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("eta", "2026-11-27 18:00:00"),
        ("eta", "not-a-date"),
        ("eta", "2026-02-30T00:00:00Z"),
        ("eta_updated", "2026-11-27T18:00:00+00:00"),
        ("eta_status", "unknown"),
        ("eta_status", "ON-TRACK"),
        ("eta_status", ""),
        ("eta_note", ""),
        ("eta_note", "   \t  "),
        ("eta_note", "line1\nline2"),
        ("eta_note", "line1\rline2"),
        ("eta_note", "line1\u2028line2"),
        ("eta_note", "bad\x00char"),
        ("eta_note", "a" * 201),
    ],
)
def test_card_rejects_invalid_eta_values(field: str, value: Any) -> None:
    with pytest.raises(InvalidValue, match=f"^{field}"):
        a_card(**{field: value})


def test_card_eta_updated_event_json_shape() -> None:
    ev = CardEtaUpdated(
        id="0000000001000-000000",
        at=T1,
        board="alpha",
        card="task-0001",
        lane="implement",
        eta=T2,
        eta_status="on-track",
        eta_note="running CI",
        eta_updated=T1,
        actor="agent:coder",
    )
    data = ev.to_json()
    assert set(data) == {
        "id",
        "at",
        "source",
        "kind",
        "board",
        "card",
        "lane",
        "eta",
        "eta_status",
        "eta_note",
        "eta_updated",
        "key",
        "actor",
    }
    assert data["source"] == "board"
    assert data["kind"] == "card.eta"
    assert data["key"] == f"task-0001:eta:{T1}"


# --- Service ------------------------------------------------------------------


def make_service() -> tuple[BoardService, MemoryStore, EventHub, FakeClock]:
    store = MemoryStore()
    hub = EventHub()
    clock = FakeClock()
    service = BoardService(store, hub, EventIdGenerator(lambda: 1000), clock)
    return service, store, hub, clock


def test_set_update_noop_clear_and_move_clear_eta() -> None:
    async def scenario() -> None:
        service, store, hub, clock = make_service()
        owner = ActorClaim.unproven("owner")
        await service.create_board("alpha", "Alpha", actor=owner)
        card = await service.create_card("alpha", NewCard(title="Build"), owner)
        sub = hub.subscribe("alpha")
        saves_before = store.saves

        # Set ETA: strips note, sets eta_updated, leaves revision and updated intact.
        clock.moment += timedelta(minutes=10)
        first = await service.set_card_eta(
            "alpha",
            card.id,
            actor=owner,
            eta=T2,
            eta_status="on-track",
            eta_note="  compiling  ",
        )
        assert (first.revision, first.updated) == (1, card.updated)
        assert first.eta == T2
        assert first.eta_status == "on-track"
        assert first.eta_note == "compiling"
        assert first.eta_updated == "2026-11-27T18:10:00Z"
        assert store.saves == saves_before + 1

        ev1 = sub.queue.get_nowait()
        assert isinstance(ev1, CardEtaUpdated)
        assert ev1.to_json()["kind"] == "card.eta"
        assert ev1.eta_note == "compiling"
        assert ev1.eta_updated == "2026-11-27T18:10:00Z"

        # No-op suppression: identical values (even with surrounding spaces on note)
        # do not save or emit an event or touch eta_updated.
        clock.moment += timedelta(minutes=5)
        same = await service.set_card_eta(
            "alpha",
            card.id,
            actor=owner,
            eta=T2,
            eta_status="on-track",
            eta_note="compiling",
        )
        assert same == first
        assert store.saves == saves_before + 1
        assert sub.queue.empty()

        # Clearing ETA sets eta_updated=None and emits one event.
        clock.moment += timedelta(minutes=5)
        cleared = await service.set_card_eta(
            "alpha",
            card.id,
            actor=owner,
            eta=None,
            eta_status=None,
            eta_note=None,
        )
        assert (cleared.revision, cleared.updated) == (1, card.updated)
        assert (
            cleared.eta,
            cleared.eta_status,
            cleared.eta_note,
            cleared.eta_updated,
        ) == (None, None, None, None)
        ev2 = sub.queue.get_nowait()
        assert isinstance(ev2, CardEtaUpdated)
        assert ev2.at == "2026-11-27T18:20:00Z"
        assert ev2.eta_updated is None

        # Clearing again is a no-op (no event).
        again = await service.set_card_eta("alpha", card.id, actor=owner)
        assert again == cleared
        assert sub.queue.empty()

        # Set ETA again, then verify same-lane move keeps ETA, edit keeps ETA,
        # and cross-lane move clears ETA.
        clock.moment += timedelta(minutes=5)
        with_eta = await service.set_card_eta(
            "alpha",
            card.id,
            actor=owner,
            eta=T2,
            eta_status="delayed",
            eta_note="waiting on review",
        )
        assert with_eta.eta_status == "delayed"
        sub.queue.get_nowait()

        same_lane = await service.move_card("alpha", card.id, "inbox", owner)
        assert same_lane.eta_status == "delayed"

        edited = await service.edit_card(
            "alpha", card.id, {"title": "Build v2"}, 1, owner
        )
        assert edited.revision == 2
        assert (edited.eta, edited.eta_status, edited.eta_note) == (
            T2,
            "delayed",
            "waiting on review",
        )
        sub.queue.get_nowait()

        moved = await service.move_card("alpha", card.id, "propose", owner)
        assert moved.lane == "propose"
        assert (moved.eta, moved.eta_status, moved.eta_note, moved.eta_updated) == (
            None,
            None,
            None,
            None,
        )

    asyncio.run(scenario())


def test_set_card_eta_service_errors() -> None:
    async def scenario() -> None:
        service, _, _, _ = make_service()
        owner = ActorClaim.unproven("owner")
        await service.create_board("alpha", "Alpha", actor=owner)
        card = await service.create_card("alpha", NewCard(title="Build"), owner)

        with pytest.raises(NotFoundError, match="board not found"):
            await service.set_card_eta("missing", card.id, actor=owner)
        with pytest.raises(NotFoundError, match="card not found"):
            await service.set_card_eta("alpha", "task-9999", actor=owner)
        with pytest.raises(InvalidError, match="eta"):
            await service.set_card_eta("alpha", card.id, actor=owner, eta="bad")
        with pytest.raises(InvalidError, match="eta_status"):
            await service.set_card_eta("alpha", card.id, actor=owner, eta_status="bad")
        with pytest.raises(InvalidError, match="eta_note"):
            await service.set_card_eta("alpha", card.id, actor=owner, eta_note="a\nb")
        with pytest.raises(InvalidError, match="eta_note"):
            await service.set_card_eta("alpha", card.id, actor=owner, eta_note=" ")
        with pytest.raises(InvalidError, match="eta_note"):
            await service.set_card_eta(
                "alpha", card.id, actor=owner, eta_note="x" * 201
            )

    asyncio.run(scenario())


# --- HTTP API & SSE replay ----------------------------------------------------


def test_http_put_eta_lifecycle_and_move_clearing(client: TestClient) -> None:
    make_board(client)
    card = make_card(client, body="hello")
    url = f"/api/v1/boards/alpha/cards/{card['id']}/eta"

    # Set ETA
    r1 = client.put(
        url,
        json={
            **OWNER,
            "eta": T2,
            "eta_status": "on-track",
            "eta_note": "  building  ",
        },
    )
    assert r1.status_code == 200
    body1 = r1.json()
    assert body1["body"] == "hello"
    assert body1["revision"] == 1
    assert body1["updated"] == card["updated"]
    assert body1["eta"] == T2
    assert body1["eta_status"] == "on-track"
    assert body1["eta_note"] == "building"
    assert body1["eta_updated"] is not None

    # Card list and single-card GET both return ETA fields.
    listed = client.get("/api/v1/boards/alpha/cards").json()["cards"][0]
    assert listed["eta"] == T2 and listed["eta_status"] == "on-track"
    assert listed["eta_note"] == "building"
    assert listed["eta_updated"] == body1["eta_updated"]
    fetched = client.get(f"/api/v1/boards/alpha/cards/{card['id']}").json()
    assert fetched == body1

    # Clear ETA via explicit nulls
    r2 = client.put(
        url,
        json={**OWNER, "eta": None, "eta_status": None, "eta_note": None},
    )
    assert r2.status_code == 200
    body2 = r2.json()
    assert (
        body2["eta"],
        body2["eta_status"],
        body2["eta_note"],
        body2["eta_updated"],
    ) == (None, None, None, None)
    assert body2["revision"] == 1

    # Set ETA, then move to another lane -> ETA auto-cleared.
    assert (
        client.put(
            url, json={**OWNER, "eta": T2, "eta_status": "stuck", "eta_note": "CI down"}
        ).status_code
        == 200
    )
    moved = move(client, card, "propose")
    assert moved.status_code == 200
    moved_body = moved.json()
    assert (
        moved_body["eta"],
        moved_body["eta_status"],
        moved_body["eta_note"],
        moved_body["eta_updated"],
    ) == (None, None, None, None)


@pytest.mark.parametrize(
    "payload",
    [
        {"eta": "2026-11-27"},
        {"eta_status": "invalid"},
        {"eta_note": ""},
        {"eta_note": "   "},
        {"eta_note": "a\nb"},
        {"eta_note": "x" * 201},
        {"eta": 123},
        {"extra": "nope"},
    ],
)
def test_http_put_eta_rejects_invalid_bodies(
    client: TestClient, payload: dict[str, Any]
) -> None:
    make_board(client)
    card = make_card(client)
    response = client.put(
        f"/api/v1/boards/alpha/cards/{card['id']}/eta",
        json={**OWNER, **payload},
    )
    assert_error(response, 400)


def test_http_put_eta_404_and_identity_mode(tmp_path: Path) -> None:
    with identity_app(tmp_path) as ident:
        card = ident.card()
        url = f"/api/v1/boards/alpha/cards/{card['id']}/eta"
        # Missing token -> 401
        assert ident.client.put(url, json={"eta_status": "queued"}).status_code == 401
        # Valid token, omitted actor -> 200
        ok = ident.client.put(
            url,
            json={"eta": T2, "eta_status": "queued", "eta_note": "in queue"},
            headers=ident.d,
        )
        assert ok.status_code == 200
        assert ok.json()["eta_status"] == "queued"
        # Unknown card -> 404
        missing = ident.client.put(
            "/api/v1/boards/alpha/cards/task-9999/eta",
            json={"eta_status": "queued"},
            headers=ident.d,
        )
        assert missing.status_code == 404


def test_eta_sse_event_is_persisted_and_replayed(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    with TestClient(build_app(data_dir), base_url="http://localhost") as client:
        make_board(client, "alpha")
        make_board(client, "beta")
        c1 = make_card(client, "alpha")
        c2 = make_card(client, "beta")

        with SqliteStore(data_dir) as inspect_store:
            anchor_id = inspect_store.latest_event_id()
            assert anchor_id is not None

        r = client.put(
            f"/api/v1/boards/alpha/cards/{c1['id']}/eta",
            json={**OWNER, "eta": T2, "eta_status": "on-track", "eta_note": "step 1"},
        )
        assert r.status_code == 200
        # No-op repeat must not record another event.
        r_noop = client.put(
            f"/api/v1/boards/alpha/cards/{c1['id']}/eta",
            json={**OWNER, "eta": T2, "eta_status": "on-track", "eta_note": "step 1"},
        )
        assert r_noop.status_code == 200

        # Beta card ETA should be filtered out for alpha board replay.
        assert (
            client.put(
                f"/api/v1/boards/beta/cards/{c2['id']}/eta",
                json={**OWNER, "eta_status": "queued"},
            ).status_code
            == 200
        )

        with SqliteStore(data_dir) as inspect_store:
            all_after = inspect_store.list_events_after(anchor_id)
            assert [e.kind for e in all_after] == ["card.eta", "card.eta"]
            alpha_after = inspect_store.list_events_after(anchor_id, board="alpha")
            assert len(alpha_after) == 1
            payload = json.loads(alpha_after[0].payload_json)
            assert payload["kind"] == "card.eta"
            assert payload["board"] == "alpha"
            assert payload["card"] == c1["id"]
            assert payload["eta"] == T2
            assert payload["eta_status"] == "on-track"
            assert payload["eta_note"] == "step 1"
            assert payload["eta_updated"] is not None
            assert payload["actor"] == "owner"
