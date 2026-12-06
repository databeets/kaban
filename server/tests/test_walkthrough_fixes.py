"""Tests for the fixes that followed the guided read of the code."""

import asyncio
import sqlite3
import subprocess
import sys
from pathlib import Path
from types import TracebackType
from typing import Any

import pytest
from fastapi.testclient import TestClient

from kaban import __main__ as entry
from kaban import store as store_module
from kaban.board_service import BoardService, InvalidError
from kaban.config import ConfigError, load_settings
from kaban.events import EventHub, EventIdGenerator
from kaban.identity import ActorClaim
from kaban.models import Board, Card, InvalidValue, NewCard, StoreError
from kaban.sqlite_store import DB_FILE, SqliteStore
from tests.helpers import (
    assert_error,
    build_app,
    make_board,
    make_card,
    move,
    snapshot,
)

BASE = "http://localhost"
JSON = {"Content-Type": "application/json"}


def raw_post(client: TestClient, path: str, text: str) -> Any:
    return client.post(path, content=text, headers=JSON)


# 9.1 unknown keys sent as null


def test_unknown_null_key_on_board_create(client: TestClient, tmp_path: Path) -> None:
    before = snapshot(tmp_path)
    body = '{"key": "beta", "name": "B", "actor": "o", "lanes": null}'
    assert_error(raw_post(client, "/api/v1/boards", body), 400)
    assert client.get("/api/v1/boards").json() == {"boards": []}
    assert snapshot(tmp_path) == before


def test_unknown_null_keys_on_card_create(client: TestClient, tmp_path: Path) -> None:
    make_board(client)
    before = snapshot(tmp_path)
    for extra in ('"lane": null', '"id": null', '"revision": null', '"foo": null'):
        body = '{"title": "A", "actor": "o", ' + extra + "}"
        assert_error(raw_post(client, "/api/v1/boards/alpha/cards", body), 400)
    assert snapshot(tmp_path) == before


def test_unknown_null_key_on_move(client: TestClient, tmp_path: Path) -> None:
    make_board(client)
    card = make_card(client)
    before = snapshot(tmp_path)
    body = '{"lane": "propose", "actor": "o", "foo": null}'
    path = f"/api/v1/boards/alpha/cards/{card['id']}/move"
    assert_error(raw_post(client, path, body), 400)
    assert snapshot(tmp_path) == before


# 9.2 hidden entries


def plain_card(**changes: Any) -> Card:
    stamp = "2026-11-27T18:02:11Z"
    fields: dict[str, Any] = {
        "id": "task-0001",
        "board": "alpha",
        "title": "T",
        "lane": "inbox",
        "revision": 1,
        "created": stamp,
        "updated": stamp,
        "lane_revision": 1,
    }
    return Card(**{**fields, **changes})


def populated(tmp_path: Path) -> Path:
    with SqliteStore(tmp_path) as store:
        store.save_board(Board("alpha", "Alpha", "2026-11-27T18:02:11Z"))
        store.save_card(plain_card(title="One"))
    return tmp_path


@pytest.mark.parametrize(
    "hidden",
    [
        "boards/.obsidian/app.json",
        "boards/alpha/.obsidian/app.json",
        "boards/alpha/.DS_Store",
        "boards/alpha/cards/.trash/old.md",
        "boards/alpha/cards/.hidden.md",
        "boards/.DS_Store",
    ],
)
def test_hidden_entries_are_ignored_and_left_alone(tmp_path: Path, hidden: str) -> None:
    populated(tmp_path)
    path = tmp_path / hidden
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("not a card: [", encoding="utf-8")
    dotted_before = sorted(str(p.relative_to(tmp_path)) for p in tmp_path.rglob(".*"))
    with TestClient(build_app(tmp_path), base_url=BASE) as client:
        assert [b["key"] for b in client.get("/api/v1/boards").json()["boards"]] == [
            "alpha"
        ]
        cards = client.get("/api/v1/boards/alpha/cards").json()["cards"]
        assert [c["id"] for c in cards] == ["task-0001"]
        move(client, make_card(client), "propose")
    assert path.read_text(encoding="utf-8") == "not a card: ["
    dotted_after = sorted(str(p.relative_to(tmp_path)) for p in tmp_path.rglob(".*"))
    assert dotted_after == dotted_before


def test_empty_hidden_folder_does_not_stop_the_start(tmp_path: Path) -> None:
    populated(tmp_path)
    (tmp_path / "boards" / ".obsidian").mkdir(parents=True)
    with SqliteStore(tmp_path) as store:
        assert [b.key for b in store.list_boards()] == ["alpha"]


# 9.4 whitespace-only actor


def test_whitespace_only_actor_is_refused(client: TestClient, tmp_path: Path) -> None:
    make_board(client)
    card = make_card(client)
    before = snapshot(tmp_path)
    board = {"key": "other", "name": "Other", "actor": "   "}
    assert_error(client.post("/api/v1/boards", json=board), 400)
    create = {"title": "A", "actor": "   "}
    assert_error(client.post("/api/v1/boards/alpha/cards", json=create), 400)
    path = f"/api/v1/boards/alpha/cards/{card['id']}/move"
    assert_error(client.post(path, json={"lane": "propose", "actor": " \t"}), 400)
    assert snapshot(tmp_path) == before


# 9.5 duty names


@pytest.mark.parametrize(
    ("value", "accepted"),
    [
        ("duty:triage", True),
        ("duty:morning", True),
        ("slack-amy", True),
        ("inbox:email", True),
        ("pr-review", True),
        ("a" * 64, True),
        ("a" * 65, False),
        ("", False),
        (":duty", False),
        ("-duty", False),
        ("Change", False),
        ("duty:weekly review", False),
        ("duty: triage", False),
        ("duty:a\u00a0b", False),
        ("duty:\u3000", False),
        ("duty:a-b_c.d", True),
        ("change", True),
        ("note", True),
    ],
)
def test_duty_name_rule(client: TestClient, value: str, accepted: bool) -> None:
    make_board(client)
    body = {"title": "A", "actor": "o", "type": value}
    status = client.post("/api/v1/boards/alpha/cards", json=body).status_code
    assert status == (201 if accepted else 400)


# 9.6 repeated keys


def test_repeated_keys_are_refused(client: TestClient, tmp_path: Path) -> None:
    make_board(client)
    card = make_card(client)
    before = snapshot(tmp_path)
    cards = "/api/v1/boards/alpha/cards"
    for text in (
        '{"title": "A", "title": "B", "actor": "o"}',
        '{"title": "A", "actor": "o", "goal": {"x": 1, "x": 2}}',
        '{"title": "A", "actor": "o", "depends_on": [{"y": 1, "y": 1}]}',
    ):
        assert_error(raw_post(client, cards, text), 400)
    move_path = f"{cards}/{card['id']}/move"
    text = '{"lane": "propose", "lane": "verify", "actor": "o"}'
    assert_error(raw_post(client, move_path, text), 400)
    text = '{"key": "other", "key": "third", "name": "N", "actor": "o"}'
    assert_error(raw_post(client, "/api/v1/boards", text), 400)
    assert snapshot(tmp_path) == before


# 9.7 the domain refuses what the loader refuses


def make_service(data_dir: Path) -> BoardService:
    return BoardService(SqliteStore(data_dir), EventHub(), EventIdGenerator())


BAD_NEW_CARDS: list[dict[str, Any]] = [
    {"title": ""},
    {"title": "   "},
    {"title": "two\nlines"},
    {"title": "a b"},
    {"title": "a\x00b"},
    {"title": "bad \ud800"},
    {"title": "A", "body": "nul\x00"},
    {"title": "A", "body": "next\x85line"},
    {"title": "A", "type": "BadType"},
    {"title": "A", "type": ""},
    {"title": "A", "type": "duty:a b"},
    {"title": "A", "type": "a" * 65},
    {"title": "A", "goal": "line\nbreak"},
    {"title": "A", "source": "\t"},
    {"title": "A", "impact": 0},
    {"title": "A", "impact": 4},
    {"title": "A", "urgency": True},
    {"title": "A", "ai_budget_usd": -1},
    {"title": "A", "ai_budget_usd": float("nan")},
    {"title": "A", "ai_budget_usd": float("inf")},
    {"title": "A", "depends_on": ("not-an-id",)},
    {"title": "A", "depends_on": ("task-0001", "task-0001")},
    {"title": "A", "depends_on": ("task-9999",)},
]


@pytest.mark.parametrize("fields", BAD_NEW_CARDS)
def test_service_refuses_bad_cards_and_nothing_is_written(
    tmp_path: Path, fields: dict[str, Any]
) -> None:
    service = make_service(tmp_path)
    asyncio.run(
        service.create_board("alpha", "Alpha", actor=ActorClaim.unproven("owner"))
    )
    asyncio.run(
        service.create_card("alpha", NewCard(title="First"), ActorClaim.unproven("me"))
    )
    before = snapshot(tmp_path)
    with pytest.raises(InvalidError):
        asyncio.run(
            service.create_card("alpha", NewCard(**fields), ActorClaim.unproven("me"))
        )
    assert snapshot(tmp_path) == before
    with SqliteStore(tmp_path) as reloaded:
        assert [c.id for c in reloaded.list_cards("alpha")] == ["task-0001"]


@pytest.mark.parametrize("actor", ["", "   ", "a\nb", "a\x00", "a b"])
def test_service_refuses_bad_actors(tmp_path: Path, actor: str) -> None:
    service = make_service(tmp_path)
    asyncio.run(
        service.create_board("alpha", "Alpha", actor=ActorClaim.unproven("owner"))
    )
    card = asyncio.run(
        service.create_card("alpha", NewCard(title="T"), ActorClaim.unproven("me"))
    )
    before = snapshot(tmp_path)
    with pytest.raises(InvalidError):
        asyncio.run(
            service.create_card("alpha", NewCard(title="T"), ActorClaim.unproven(actor))
        )
    with pytest.raises(InvalidError):
        asyncio.run(
            service.move_card("alpha", card.id, "propose", ActorClaim.unproven(actor))
        )
    assert snapshot(tmp_path) == before


@pytest.mark.parametrize("lane", ["done", "Propose", "", "needs_input", "archive "])
def test_service_refuses_bad_lanes_and_the_data_directory_still_loads(
    tmp_path: Path, lane: str
) -> None:
    service = make_service(tmp_path)
    asyncio.run(
        service.create_board("alpha", "Alpha", actor=ActorClaim.unproven("owner"))
    )
    card = asyncio.run(
        service.create_card("alpha", NewCard(title="T"), ActorClaim.unproven("me"))
    )
    before = snapshot(tmp_path)
    with pytest.raises(InvalidError):
        asyncio.run(
            service.move_card("alpha", card.id, lane, ActorClaim.unproven("me"))
        )
    assert snapshot(tmp_path) == before
    with SqliteStore(tmp_path) as reloaded:
        assert reloaded.get_card("alpha", card.id) == card


@pytest.mark.parametrize("key", ["", "a", "Alpha", "1abc", "al-pha", "a" * 21])
def test_service_refuses_bad_board_keys(tmp_path: Path, key: str) -> None:
    service = make_service(tmp_path)
    before = snapshot(tmp_path)
    with pytest.raises(InvalidError):
        asyncio.run(
            service.create_board(key, "Name", actor=ActorClaim.unproven("owner"))
        )
    for name in ("", "  ", "a\nb", "\x00"):
        with pytest.raises(InvalidError):
            asyncio.run(
                service.create_board("alpha", name, actor=ActorClaim.unproven("owner"))
            )
    assert snapshot(tmp_path) == before


def test_domain_objects_refuse_bad_values_on_construction() -> None:
    with pytest.raises(InvalidValue):
        Board("alpha", "ok", "2026-13-40T00:00:00Z")
    with pytest.raises(InvalidValue):
        plain_card(id="task-1")
    with pytest.raises(InvalidValue):
        plain_card(revision=0)
    with pytest.raises(InvalidValue):
        plain_card(revision=True)


def test_every_field_at_its_limits_survives_a_reload(tmp_path: Path) -> None:
    service = make_service(tmp_path)
    asyncio.run(
        service.create_board(
            "a" + "b" * 19, "N" * 500, actor=ActorClaim.unproven("owner")
        )
    )
    board = "a" + "b" * 19
    first = asyncio.run(
        service.create_card(board, NewCard(title="first"), ActorClaim.unproven("me"))
    )
    limits = [
        NewCard(title="T" * 1000, body="", impact=1, urgency=1, ai_budget_usd=0),
        NewCard(
            title="é 👩‍💻",
            body="a\tb\r\nc\n" * 1000,
            type="duty:" + "n" * (64 - len("duty:")),
            goal="g",
            impact=3,
            urgency=3,
            source="s" * 1000,
            repo="r",
            change="c",
            depends_on=(first.id,),
            ai_budget_usd=1e9,
            external_ref="ABC-1",
            start_date="2026-11-27",
            due_date="2026-12-05",
            parent_id=first.id,
        ),
        NewCard(title="x", type="change", goal=""),
        NewCard(title="y", type="note", ai_budget_usd=0.5),
    ]
    saved = [first]
    for new in limits:
        saved.append(
            asyncio.run(service.create_card(board, new, ActorClaim.unproven("me")))
        )
    for lane in ("propose", "approve", "implement", "verify", "needs-input", "archive"):
        saved[-1] = asyncio.run(
            service.move_card(board, saved[-1].id, lane, ActorClaim.unproven("me"))
        )
    with SqliteStore(tmp_path) as reloaded:
        assert reloaded.list_cards(board) == saved
        assert reloaded.get_board(board) == service.get_board(board)


# 9.8 imports without Pydantic


def test_domain_and_storage_import_without_pydantic() -> None:
    code = (
        "import sys, kaban.config, kaban.lanes, kaban.sqlite_store, "
        "kaban.board_service, kaban.store, kaban.models, kaban.text, "
        "kaban.events, kaban.runs, kaban.overview\n"
        "assert 'pydantic' not in sys.modules, 'pydantic was imported'\n"
        "assert 'fastapi' not in sys.modules, 'fastapi was imported'\n"
        "assert 'starlette' not in sys.modules, 'starlette was imported'\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True
    )
    assert result.returncode == 0, result.stderr


# 9.9 storage names in one place


def test_accepted_storage_names_are_the_backend_names() -> None:
    for name in store_module.BACKENDS:
        assert load_settings({"KABAN_STORAGE": name}).storage == name
    with pytest.raises(ConfigError):
        load_settings({"KABAN_STORAGE": "markdown"})


def test_a_backend_that_fails_to_build_exits_with_one_line(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def broken(data_dir: Path) -> Any:
        raise KeyError("nothing here")

    monkeypatch.setitem(store_module.BACKENDS, "broken", broken)
    monkeypatch.setenv("KABAN_STORAGE", "broken")
    monkeypatch.setenv("KABAN_DATA_DIR", str(tmp_path))
    with pytest.raises(SystemExit) as stop:
        entry.main()
    assert stop.value.code == 2
    err = capsys.readouterr().err
    assert len(err.strip().splitlines()) == 1 and "broken" in err


# 9.10 the writer lock


class NoLock:
    async def __aenter__(self) -> None:
        return None

    async def __aexit__(
        self,
        kind: type[BaseException] | None,
        error: BaseException | None,
        trace: TracebackType | None,
    ) -> None:
        return None


class YieldingService(BoardService):
    """A service whose save waits, as a database or a thread-offloaded write would."""

    async def _save_card(self, card: Card) -> None:
        await asyncio.sleep(0)
        await super()._save_card(card)


def create_twenty(data_dir: Path, *, locked: bool) -> list[str]:
    async def scenario() -> list[str]:
        hub = EventHub()
        with SqliteStore(data_dir) as store:
            service = YieldingService(store, hub, EventIdGenerator())
            if not locked:
                service._lock = NoLock()  # type: ignore[assignment]
            await service.create_board(
                "alpha", "Alpha", actor=ActorClaim.unproven("owner")
            )
            cards = await asyncio.gather(
                *(
                    service.create_card(
                        "alpha", NewCard(title=f"C{n}"), ActorClaim.unproven("me")
                    )
                    for n in range(20)
                )
            )
            return [card.id for card in cards]

    return asyncio.run(scenario())


def test_the_writer_lock_keeps_ids_consecutive_when_a_save_waits(
    tmp_path: Path,
) -> None:
    ids = create_twenty(tmp_path, locked=True)
    assert ids == [f"task-{n:04d}" for n in range(1, 21)]


def test_without_the_lock_the_same_scenario_breaks(tmp_path: Path) -> None:
    """Shows the test above is able to fail: no lock, repeated ids."""
    ids = create_twenty(tmp_path, locked=False)
    assert len(set(ids)) < 20


# huge budgets


def test_a_huge_integer_budget_is_a_domain_refusal(tmp_path: Path) -> None:
    with pytest.raises(InvalidValue):
        plain_card(ai_budget_usd=10**400)
    service = make_service(tmp_path)
    asyncio.run(
        service.create_board("alpha", "Alpha", actor=ActorClaim.unproven("owner"))
    )
    before = snapshot(tmp_path)
    with pytest.raises(InvalidError):
        asyncio.run(
            service.create_card(
                "alpha",
                NewCard(title="A", ai_budget_usd=10**400),
                ActorClaim.unproven("me"),
            )
        )
    assert snapshot(tmp_path) == before


def test_a_db_row_with_an_invalid_budget_is_refused_on_start(tmp_path: Path) -> None:
    populated(tmp_path)
    with sqlite3.connect(tmp_path / DB_FILE) as conn:
        conn.execute(
            "UPDATE cards SET ai_budget_usd = ? "
            "WHERE board_key = 'alpha' AND id = 'task-0001'",
            (float("inf"),),
        )
    with pytest.raises(StoreError, match=DB_FILE):
        SqliteStore(tmp_path)


def test_a_huge_budget_over_http_is_400(client: TestClient) -> None:
    make_board(client)
    body = '{"title": "A", "actor": "o", "ai_budget_usd": 1' + "0" * 400 + "}"
    assert_error(raw_post(client, "/api/v1/boards/alpha/cards", body), 400)


# the abort fallback is announced


def test_a_stream_without_a_working_abort_warns_once(
    caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    from kaban import api as api_module

    monkeypatch.setattr(api_module, "_warned_about_abort", False)

    async def serve_once() -> None:
        hub = EventHub()
        stream = api_module.EventStream(hub, hub.subscribe(), 0.1)

        async def receive() -> dict[str, str]:
            return {"type": "http.disconnect"}

        async def send(message: Any) -> None:
            return None

        await stream({"type": "http"}, receive, send)

    with caplog.at_level("WARNING", logger="uvicorn.error"):
        asyncio.run(serve_once())
        asyncio.run(serve_once())
    warnings = [r for r in caplog.records if "abort" in r.getMessage()]
    assert len(warnings) == 1
