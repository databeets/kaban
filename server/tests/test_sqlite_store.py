"""Tests for `SqliteStore` and the Markdown-to-SQLite migration script."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

import pytest
import yaml
from scripts.migrate_markdown_to_sqlite import MigrationError, main, migrate

from kaban.comments import (
    MAX_COMMENTS,
    Comment,
    CommentsFull,
    QuestionAnswered,
    UnknownQuestion,
)
from kaban.events import BoardDeleted, Event, UpdatedEvent
from kaban.models import Board, Card, StoreError
from kaban.runs import Claim, RunHistory, run_json
from kaban.sqlite_store import DB_FILE, SCHEMA_VERSION, SqliteStore
from kaban.workflow import DEFAULT_WORKFLOW, parse_workflow
from tests.workflow_helpers import document_review, factory

T0 = "2026-11-27T18:00:00Z"
T1 = "2026-11-27T19:00:00Z"
T2 = "2026-11-27T20:00:00Z"


def make_card(
    card_id: str = "task-0001",
    board: str = "alpha",
    lane: str = "inbox",
    **fields: Any,
) -> Card:
    base: dict[str, Any] = {
        "id": card_id,
        "board": board,
        "title": "A card",
        "lane": lane,
        "revision": 1,
        "lane_revision": 1,
        "created": T0,
        "updated": T0,
        "lane_entered": T0,
    }
    return Card(**{**base, **fields})


def make_comment(
    comment_id: str = "c1",
    *,
    kind: str = "comment",
    answers: str | None = None,
    author: str = "owner",
    created: str = T0,
    text: str = "hello",
) -> Comment:
    return Comment(
        id=comment_id,
        kind=kind,
        answers=answers,
        author=author,
        created=created,
        text=text,
    )


def make_claim(
    card_id: str,
    *,
    board: str = "alpha",
    lane: str = "propose",
    lane_revision: int = 2,
) -> Claim:
    return Claim(
        board=board,
        card=card_id,
        lane=lane,
        lane_revision=lane_revision,
        skill="propose",
        runner="planner",
        claimed_by="dispatcher",
        reporter="agent:planner",
        claimed=T1,
    )


# Pragmas, schema, lifecycle


def test_pragmas_and_initial_state(tmp_path: Path) -> None:
    with SqliteStore(tmp_path) as store:
        assert store.db_path == tmp_path / DB_FILE
        assert store.db_path.is_file()
        assert store.list_boards() == []
        assert store.next_card_id() == "task-0001"
        conn = store._require_conn()
        assert conn.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"
        assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        assert conn.execute("PRAGMA synchronous").fetchone()[0] == 2  # FULL
        assert conn.execute("PRAGMA busy_timeout").fetchone()[0] == 5000
        meta = dict(conn.execute("SELECT key, value FROM meta").fetchall())
        assert meta == {"schema_version": SCHEMA_VERSION, "next_card_seq": "1"}

    # Closed store refuses subsequent operations cleanly.
    with pytest.raises(StoreError, match="closed"):
        store.list_boards()
    # Second close is a safe no-op.
    store.close()


# CRUD & reload persistence


def test_boards_workflows_cards_comments_and_runs_round_trip(tmp_path: Path) -> None:
    custom = parse_workflow(factory())
    review = parse_workflow(document_review())

    with SqliteStore(tmp_path) as store:
        alpha = Board("alpha", "Alpha", T0)
        build = Board("build", "Build", T1)
        store.save_board(alpha)
        store.save_board(build, workflow=custom)

        # Updating board metadata with workflow=None preserves custom workflow.
        store.save_board(Board("build", "Build v2", T1))
        assert store.get_workflow("build") == custom
        assert store.get_workflow("alpha") is DEFAULT_WORKFLOW

        c1 = make_card("task-0001", "alpha", "inbox", body="Line 1\nLine 2\t✓")
        c5 = make_card(
            "task-0005",
            "build",
            "propose",
            title="Rich card",
            revision=4,
            lane_revision=3,
            previous_lane="inbox",
            created=T0,
            updated=T2,
            lane_entered=T1,
            body="Detailed body\r\nwith unicode Café",
            type="duty:triage",
            goal="ship",
            impact=3,
            urgency=2,
            source="cli",
            repo="org/repo",
            change="ch-1",
            depends_on=("task-0001",),
            ai_budget_usd=12.5,
            external_ref="EXT-9",
        )
        store.save_card(c1)
        store.save_card(c5)
        assert store.next_card_id() == "task-0006"

        q1 = make_comment("c1", kind="question", author="agent:x", text="Which DB?")
        a2 = make_comment(
            "c2", kind="answer", answers="c1", author="owner", created=T1, text="SQLite"
        )
        store.add_comment("build", "task-0005", q1)
        thread = store.add_comment("build", "task-0005", a2)
        assert thread.count == 2 and thread.open_questions == ()

        hist, r1 = RunHistory().claim(make_claim("task-0005", board="build"))
        hist, _, _ = hist.report(r1.id, "running", actor="agent:planner", at=T1)
        hist, r1_done, _ = hist.report(
            r1.id,
            "done",
            actor="agent:planner",
            at=T2,
            note="Finished\nAll good",
            cost_usd=2,
        )
        store.save_runs("build", "task-0005", hist)

        # Replace workflow on a board whose lanes still cover its cards.
        store.save_board(Board("docs", "Docs", T0))
        store.save_workflow("docs", review)

    # Reopen from scratch and confirm full fidelity.
    with SqliteStore(tmp_path) as reloaded:
        assert [b.key for b in reloaded.list_boards()] == ["alpha", "build", "docs"]
        reloaded_build = reloaded.get_board("build")
        assert reloaded_build == Board("build", "Build v2", T1)
        assert reloaded.get_workflow("build") == custom
        assert reloaded.get_workflow("alpha") is DEFAULT_WORKFLOW
        assert reloaded.get_workflow("docs") == review
        assert reloaded.get_card("alpha", "task-0001") == c1
        assert reloaded.get_card("build", "task-0005") == c5
        assert reloaded.list_cards("build", lane="propose") == [c5]
        assert reloaded.list_cards("build", lane="inbox") == []
        assert reloaded.next_card_id() == "task-0006"

        reloaded_thread = reloaded.comment_thread("build", "task-0005")
        assert reloaded_thread.comments == (q1, a2)
        assert reloaded_thread.open_questions == ()

        reloaded_runs = reloaded.get_runs("build", "task-0005")
        assert reloaded_runs.runs == (r1_done,)
        assert reloaded_runs.runs[0].cost_usd == 2
        assert isinstance(reloaded_runs.runs[0].cost_usd, int)


def test_save_workflow_missing_board_raises(tmp_path: Path) -> None:
    with SqliteStore(tmp_path) as store, pytest.raises(StoreError, match="not found"):
        store.save_workflow("nosuch", DEFAULT_WORKFLOW)


def test_save_runs_validation_errors(tmp_path: Path) -> None:
    with SqliteStore(tmp_path) as store:
        store.save_board(Board("alpha", "Alpha", T0))
        store.save_card(
            make_card("task-0001", "alpha", "propose", revision=2, lane_revision=2)
        )
        hist, _ = RunHistory().claim(make_claim("task-0001", board="alpha"))
        # Mismatched card id
        with pytest.raises(StoreError, match="belongs to"):
            store.save_runs("alpha", "task-0002", hist)
        # Missing card row
        hist2, _ = RunHistory().claim(make_claim("task-0002", board="alpha"))
        with pytest.raises(StoreError, match="card not found"):
            store.save_runs("alpha", "task-0002", hist2)


# Comments limits & ordering


def test_comments_rules_and_limits(tmp_path: Path) -> None:
    with SqliteStore(tmp_path) as store:
        store.save_board(Board("alpha", "Alpha", T0))
        store.save_card(make_card("task-0001", "alpha"))

        store.add_comment("alpha", "task-0001", make_comment("c1", kind="question"))
        with pytest.raises(UnknownQuestion):
            store.add_comment(
                "alpha",
                "task-0001",
                make_comment("c2", kind="answer", answers="c9"),
            )
        store.add_comment(
            "alpha", "task-0001", make_comment("c2", kind="answer", answers="c1")
        )
        with pytest.raises(QuestionAnswered):
            store.add_comment(
                "alpha", "task-0001", make_comment("c3", kind="answer", answers="c1")
            )
        for index in range(3, MAX_COMMENTS + 1):
            store.add_comment("alpha", "task-0001", make_comment(f"c{index}"))
        with pytest.raises(CommentsFull):
            store.add_comment(
                "alpha", "task-0001", make_comment(f"c{MAX_COMMENTS + 1}")
            )
        thread = store.comment_thread("alpha", "task-0001")
        assert thread.count == MAX_COMMENTS
        assert thread.comments[0].id == "c1"
        assert thread.comments[-1].id == f"c{MAX_COMMENTS}"


# Atomicity & rollback


def test_atomic_save_board_rolls_back_on_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with SqliteStore(tmp_path) as store:
        store.save_board(Board("alpha", "Alpha", T0))

        def boom() -> None:
            raise RuntimeError("mid-transaction failure")

        with pytest.raises(RuntimeError), store.transaction():
            store.save_board(
                Board("beta", "Beta", T0), workflow=parse_workflow(factory())
            )
            boom()
        assert store.get_board("beta") is None

    with SqliteStore(tmp_path) as reloaded:
        assert [b.key for b in reloaded.list_boards()] == ["alpha"]


def test_atomic_save_move_with_runs_rolls_back_on_error(tmp_path: Path) -> None:
    class FailingCardStore(SqliteStore):
        fail_save_card = False

        def save_card(self, card: Card) -> None:
            if self.fail_save_card:
                self.fail_save_card = False
                raise StoreError("injected card write error")
            super().save_card(card)

    with FailingCardStore(tmp_path) as store:
        store.save_board(Board("alpha", "Alpha", T0))
        original = make_card(
            "task-0001", "alpha", "propose", revision=2, lane_revision=2
        )
        store.save_card(original)
        history, _ = RunHistory().claim(make_claim("task-0001"))
        store.save_runs("alpha", "task-0001", history)

        ended_pair = history.end_for_move("owner", T2)
        assert ended_pair is not None
        ended_history, _ = ended_pair
        moved = make_card(
            "task-0001",
            "alpha",
            "inbox",
            revision=3,
            lane_revision=3,
            previous_lane="propose",
            updated=T2,
            lane_entered=T2,
        )

        store.fail_save_card = True
        with pytest.raises(StoreError, match="injected"):
            store.save_move_with_runs(moved, ended_history)

        assert store.get_card("alpha", "task-0001") == original
        assert store.get_runs("alpha", "task-0001") == history

    with SqliteStore(tmp_path) as reloaded:
        assert reloaded.get_card("alpha", "task-0001") == original
        assert reloaded.get_runs("alpha", "task-0001") == history


# Corrupt DB refusal at startup


def test_corrupt_db_files_are_refused(tmp_path: Path) -> None:
    # 0-byte file
    empty_dir = tmp_path / "empty"
    empty_dir.mkdir()
    (empty_dir / DB_FILE).write_bytes(b"")
    with pytest.raises(StoreError, match="empty"):
        SqliteStore(empty_dir)

    # Non-SQLite bytes
    garbage_dir = tmp_path / "garbage"
    garbage_dir.mkdir()
    (garbage_dir / DB_FILE).write_bytes(b"not sqlite at all")
    with pytest.raises(StoreError, match="not a SQLite database"):
        SqliteStore(garbage_dir)

    # Directory where kaban.db should be
    dir_db = tmp_path / "dir_db"
    (dir_db / DB_FILE).mkdir(parents=True)
    with pytest.raises(StoreError):
        SqliteStore(dir_db)

    # Valid SQLite header with corrupt body
    corrupt_dir = tmp_path / "corrupt"
    corrupt_dir.mkdir()
    (corrupt_dir / DB_FILE).write_bytes(b"SQLite format 3\x00" + b"\xff" * 4096)
    with pytest.raises(StoreError):
        SqliteStore(corrupt_dir)


def test_schema_and_invariant_violations_refused_on_open(tmp_path: Path) -> None:
    def fresh_db(name: str) -> Path:
        folder = tmp_path / name
        with SqliteStore(folder) as store:
            store.save_board(Board("alpha", "Alpha", T0))
            store.save_card(
                make_card("task-0001", "alpha", "propose", revision=2, lane_revision=2)
            )
            hist, _ = RunHistory().claim(make_claim("task-0001"))
            store.save_runs("alpha", "task-0001", hist)
        return folder

    # Missing table
    d1 = fresh_db("missing_table")
    with sqlite3.connect(d1 / DB_FILE) as conn:
        conn.execute("DROP TABLE runs")
    with pytest.raises(StoreError, match="missing required tables"):
        SqliteStore(d1)

    # Unsupported schema_version
    d2 = fresh_db("bad_version")
    with sqlite3.connect(d2 / DB_FILE) as conn:
        conn.execute("UPDATE meta SET value = '999' WHERE key = 'schema_version'")
    with pytest.raises(StoreError, match="schema_version"):
        SqliteStore(d2)

    # next_card_seq <= max_card_seq
    d3 = fresh_db("bad_seq")
    with sqlite3.connect(d3 / DB_FILE) as conn:
        conn.execute("UPDATE meta SET value = '1' WHERE key = 'next_card_seq'")
    with pytest.raises(StoreError, match="next_card_seq"):
        SqliteStore(d3)

    # Card in lane unknown to board workflow
    d4 = fresh_db("bad_lane")
    with sqlite3.connect(d4 / DB_FILE) as conn:
        conn.execute("UPDATE cards SET lane = 'unknown-lane'")
    with pytest.raises(StoreError, match="not a lane"):
        SqliteStore(d4)

    # Open run at stale lane_revision
    d5 = fresh_db("stale_open_run")
    with sqlite3.connect(d5 / DB_FILE) as conn:
        conn.execute("UPDATE cards SET lane = 'inbox', revision = 3, lane_revision = 3")
    with pytest.raises(StoreError):
        SqliteStore(d5)


# Markdown -> SQLite migration script


def _write_frontmatter(path: Path, data: dict[str, Any], body: str = "") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fm = yaml.safe_dump(data, sort_keys=False, allow_unicode=True)
    path.write_text(f"---\n{fm}---\n\n{body}\n", encoding="utf-8")


def _build_legacy_markdown_dir(root: Path) -> None:
    # Board 1: default workflow, task-0001 (legacy file omitting lane_revision)
    _write_frontmatter(
        root / "boards/alpha/board.md",
        {"key": "alpha", "name": "Alpha", "created": T0},
    )
    _write_frontmatter(
        root / "boards/alpha/cards/task-0001.md",
        {
            "id": "task-0001",
            "board": "alpha",
            "title": "Legacy card",
            "lane": "inbox",
            "revision": 2,
            "created": T0,
            "updated": T1,
        },
        body="Legacy body\nsecond line",
    )

    # Board 2: custom factory workflow, cards task-0005 and task-0012, comments + runs
    _write_frontmatter(
        root / "boards/build/board.md",
        {"key": "build", "name": "Build", "created": T0},
    )
    wf = factory()
    wf["aging"] = {"approve": {"stuck_after": "2d"}}
    (root / "boards/build/workflow.yaml").write_text(
        yaml.safe_dump(wf, sort_keys=False), encoding="utf-8"
    )
    _write_frontmatter(
        root / "boards/build/cards/task-0005.md",
        {
            "id": "task-0005",
            "board": "build",
            "title": "Blocker",
            "lane": "archive",
            "revision": 2,
            "lane_revision": 2,
            "previous_lane": "inbox",
            "created": T0,
            "updated": T1,
        },
        body="",
    )
    _write_frontmatter(
        root / "boards/build/cards/task-0012.md",
        {
            "id": "task-0012",
            "board": "build",
            "title": "Feature work",
            "lane": "propose",
            "type": "change",
            "goal": "sqlite",
            "impact": 3,
            "urgency": 2,
            "source": "owner",
            "repo": "databeets/kaban",
            "change": "sqlite-store",
            "depends_on": ["task-0005"],
            "ai_budget_usd": 5.5,
            "external_ref": "ISSUE-42",
            "revision": 4,
            "lane_revision": 3,
            "previous_lane": "inbox",
            "created": T0,
            "updated": T2,
            "lane_entered": T1,
        },
        body="Spec details\n\tindented",
    )
    comments = [
        {
            "id": "c1",
            "kind": "question",
            "answers": None,
            "author": "agent:planner",
            "created": T1,
            "text": "Use WAL?",
        },
        {
            "id": "c2",
            "kind": "answer",
            "answers": "c1",
            "author": "owner",
            "created": T2,
            "text": "Yes, WAL + FULL.",
        },
    ]
    (root / "boards/build/cards/task-0012.comments.jsonl").write_text(
        "".join(json.dumps(c) + "\n" for c in comments), encoding="utf-8"
    )
    hist, r1 = RunHistory().claim(
        make_claim("task-0012", board="build", lane="propose", lane_revision=2)
    )
    hist, _, _ = hist.report(
        r1.id,
        "failed",
        actor="dispatcher",
        at=T1,
        note="Retry needed",
        cost_usd=1.25,
    )
    hist, r2 = hist.claim(
        make_claim("task-0012", board="build", lane="propose", lane_revision=3)
    )
    hist, _, _ = hist.report(r2.id, "running", actor="agent:planner", at=T2)
    (root / "boards/build/cards/task-0012.runs.jsonl").write_text(
        "".join(json.dumps(run_json(r)) + "\n" for r in hist.runs), encoding="utf-8"
    )

    # Hidden files should be ignored cleanly.
    (root / "boards/.DS_Store").write_bytes(b"\x00\x01")
    (root / "boards/build/cards/.hidden.md").write_text("ignore me", encoding="utf-8")


def test_migration_dry_run_real_run_and_overwrite_guards(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    src = tmp_path / "legacy"
    dest = tmp_path / "sqlite_data"
    _build_legacy_markdown_dir(src)

    # --dry-run validates and reports without writing kaban.db.
    assert main([str(src), str(dest), "--dry-run"]) == 0
    dry_out = capsys.readouterr().out
    assert (
        "Dry run: 2 board(s) (1 custom workflow(s)), "
        "3 card(s), 2 comment(s), 2 run(s)" in dry_out
    )
    assert "next_card_seq=13" in dry_out
    assert not (dest / DB_FILE).exists()

    # Real migration writes kaban.db with full fidelity.
    assert main([str(src), str(dest)]) == 0
    out = capsys.readouterr().out
    assert (
        "Migrated: 2 board(s) (1 custom workflow(s)), "
        "3 card(s), 2 comment(s), 2 run(s)" in out
    )
    assert (dest / DB_FILE).is_file()

    with SqliteStore(dest) as store:
        assert [b.key for b in store.list_boards()] == ["alpha", "build"]
        assert store.get_workflow("alpha") is DEFAULT_WORKFLOW
        build_wf = store.get_workflow("build")
        approve_aging = build_wf.aging_for("approve")
        assert approve_aging is not None
        assert approve_aging.stuck_after == "2d"

        # Legacy card defaults lane_revision=revision and lane_entered=updated.
        legacy_card = store.get_card("alpha", "task-0001")
        assert legacy_card is not None
        assert (
            legacy_card.revision,
            legacy_card.lane_revision,
            legacy_card.lane_entered,
            legacy_card.previous_lane,
        ) == (2, 2, T1, None)
        assert legacy_card.body == "Legacy body\nsecond line"

        # Full card preserves every field.
        rich = store.get_card("build", "task-0012")
        assert rich is not None
        assert (
            rich.revision,
            rich.lane_revision,
            rich.lane_entered,
            rich.previous_lane,
            rich.depends_on,
            rich.ai_budget_usd,
            rich.external_ref,
        ) == (4, 3, T1, "inbox", ("task-0005",), 5.5, "ISSUE-42")
        assert rich.body == "Spec details\n\tindented"

        assert store.next_card_id() == "task-0013"

        thread = store.comment_thread("build", "task-0012")
        assert [c.id for c in thread.comments] == ["c1", "c2"]
        assert thread.open_questions == ()

        runs = store.get_runs("build", "task-0012")
        assert [(r.id, r.state, r.lane_revision) for r in runs.runs] == [
            ("r1", "failed", 2),
            ("r2", "running", 3),
        ]
        assert runs.runs[0].cost_usd == 1.25

    # Refuses to overwrite existing non-empty DB without --force.
    assert main([str(src), str(dest)]) == 1
    err = capsys.readouterr().err
    assert "--force" in err

    # --force overwrites cleanly.
    assert main([str(src), str(dest), "--force"]) == 0
    assert "Migrated:" in capsys.readouterr().out

    # In-place migration (source == dest) works without modifying boards/.
    summary = migrate(src, src)
    assert summary.boards == 2 and summary.cards == 3 and summary.next_card_seq == 13
    assert (src / DB_FILE).is_file()
    assert (src / "boards/build/cards/task-0012.md").is_file()

    # Missing source directory fails cleanly.
    with pytest.raises(MigrationError, match="does not exist"):
        migrate(tmp_path / "missing", tmp_path / "out")


# Schema v1 -> v2 auto-upgrade and durable events table


def test_v1_database_auto_upgrades_to_v2_with_events_table(tmp_path: Path) -> None:
    db_dir = tmp_path / "v1_live"
    with SqliteStore(db_dir) as store:
        store.save_board(Board("alpha", "Alpha", T0))
        store.save_card(make_card("task-0001", "alpha", "inbox"))
        store.add_comment("alpha", "task-0001", make_comment("c1", text="persisted"))

    # Simulate an existing v1 kaban.db (no events, deleted_at, ETA, or schedule cols).
    with sqlite3.connect(db_dir / DB_FILE) as conn:
        conn.execute("DROP TABLE events")
        conn.execute("DROP INDEX idx_cards_board_parent")
        conn.execute("ALTER TABLE boards DROP COLUMN deleted_at")
        for col in (
            "eta",
            "eta_status",
            "eta_note",
            "eta_updated",
            "start_date",
            "due_date",
            "parent_id",
        ):
            conn.execute(f"ALTER TABLE cards DROP COLUMN {col}")
        conn.execute("UPDATE meta SET value = '1' WHERE key = 'schema_version'")

    with SqliteStore(db_dir) as upgraded:
        conn = upgraded._require_conn()
        version = conn.execute(
            "SELECT value FROM meta WHERE key = 'schema_version'"
        ).fetchone()[0]
        assert version == SCHEMA_VERSION == "4"
        tables = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).fetchall()
        }
        assert "events" in tables
        card_cols = {
            row[1] for row in conn.execute("PRAGMA table_info(cards)").fetchall()
        }
        assert {
            "eta",
            "eta_status",
            "eta_note",
            "eta_updated",
            "start_date",
            "due_date",
            "parent_id",
        } <= card_cols
        board_cols = {
            row[1] for row in conn.execute("PRAGMA table_info(boards)").fetchall()
        }
        assert "deleted_at" in board_cols
        # Existing data is preserved intact.
        assert upgraded.get_board("alpha") == Board("alpha", "Alpha", T0)
        card = upgraded.get_card("alpha", "task-0001")
        assert card is not None and card.title == "A card"
        assert upgraded.comment_thread("alpha", "task-0001").count == 1
        assert upgraded.latest_event_id() is None

        # New events can be recorded and replayed immediately.
        ev1 = Event(
            "0000000001000-000000", T0, "alpha", "task-0001", "inbox", None, 1, "owner"
        )
        ev2 = UpdatedEvent(
            "0000000001000-000001",
            T1,
            "alpha",
            "task-0001",
            "inbox",
            2,
            ("title",),
            "owner",
        )
        upgraded.record_event(ev1)
        upgraded.record_event(ev2)
        assert upgraded.latest_event_id() == ev2.id
        replayed = upgraded.list_events_after(ev1.id)
        assert [item.event_id for item in replayed] == [ev2.id]
        assert replayed[0].kind == "card.updated"


def test_corrupt_v1_database_is_refused_without_migrating(tmp_path: Path) -> None:
    db_dir = tmp_path / "bad_v1"
    with SqliteStore(db_dir) as store:
        store.save_board(Board("alpha", "Alpha", T0))
        store.save_card(make_card("task-0001", "alpha", "inbox"))

    with sqlite3.connect(db_dir / DB_FILE) as conn:
        conn.execute("DROP TABLE events")
        conn.execute("DROP INDEX idx_cards_board_parent")
        conn.execute("ALTER TABLE boards DROP COLUMN deleted_at")
        for col in (
            "eta",
            "eta_status",
            "eta_note",
            "eta_updated",
            "start_date",
            "due_date",
            "parent_id",
        ):
            conn.execute(f"ALTER TABLE cards DROP COLUMN {col}")
        conn.execute("UPDATE meta SET value = '1' WHERE key = 'schema_version'")
        conn.execute("UPDATE meta SET value = '1' WHERE key = 'next_card_seq'")

    with pytest.raises(StoreError, match="next_card_seq"):
        SqliteStore(db_dir)

    with sqlite3.connect(db_dir / DB_FILE) as conn:
        version = conn.execute(
            "SELECT value FROM meta WHERE key = 'schema_version'"
        ).fetchone()[0]
        assert version == "1"
        has_events = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'events'"
        ).fetchone()
        assert has_events is None
        board_cols = {
            row[1] for row in conn.execute("PRAGMA table_info(boards)").fetchall()
        }
        assert "deleted_at" not in board_cols


def test_events_table_prunes_oldest_rows_past_retention_and_filters_by_board(
    tmp_path: Path,
) -> None:
    with SqliteStore(tmp_path, max_retained_events=5) as store:
        for index in range(1, 9):
            board = "alpha" if index % 2 else "beta"
            store.record_event(
                Event(
                    id=f"{index:013d}-000000",
                    at=T0,
                    board=board,
                    card=f"task-{index:04d}",
                    lane="inbox",
                    from_lane=None,
                    revision=1,
                    actor="owner",
                )
            )

        conn = store._require_conn()
        stored_ids = [
            row[0]
            for row in conn.execute(
                "SELECT event_id FROM events ORDER BY seq ASC"
            ).fetchall()
        ]
        # Only the 5 newest events (4..8) remain.
        assert stored_ids == [f"{n:013d}-000000" for n in range(4, 9)]
        assert store.latest_event_id() == "0000000000008-000000"

        # Pruned and unknown ids return empty cleanly.
        assert store.list_events_after("0000000000001-000000") == []
        assert store.list_events_after("nonexistent") == []

        # Retained anchor replays strictly later events, optionally board-filtered.
        all_after_4 = store.list_events_after("0000000000004-000000")
        assert [e.event_id for e in all_after_4] == [
            f"{n:013d}-000000" for n in range(5, 9)
        ]
        alpha_after_4 = store.list_events_after("0000000000004-000000", board="alpha")
        assert [e.event_id for e in alpha_after_4] == [
            "0000000000005-000000",
            "0000000000007-000000",
        ]


# Schema v2 -> v3 auto-upgrade, save_card_eta, and board soft-delete


def test_v2_database_auto_upgrades_to_v3_idempotently(tmp_path: Path) -> None:
    db_dir = tmp_path / "v2_live"
    with SqliteStore(db_dir) as store:
        store.save_board(Board("alpha", "Alpha", T0))
        store.save_card(make_card("task-0001", "alpha", "inbox"))
        store.add_comment("alpha", "task-0001", make_comment("c1", text="kept"))
        store.record_event(
            Event(
                "0000000001000-000000",
                T0,
                "alpha",
                "task-0001",
                "inbox",
                None,
                1,
                "owner",
            )
        )

    # Simulate an existing v2 kaban.db (events table, no deleted_at/ETA/schedule cols).
    with sqlite3.connect(db_dir / DB_FILE) as conn:
        conn.execute("DROP INDEX idx_cards_board_parent")
        conn.execute("ALTER TABLE boards DROP COLUMN deleted_at")
        for col in (
            "eta",
            "eta_status",
            "eta_note",
            "eta_updated",
            "start_date",
            "due_date",
            "parent_id",
        ):
            conn.execute(f"ALTER TABLE cards DROP COLUMN {col}")
        conn.execute("UPDATE meta SET value = '2' WHERE key = 'schema_version'")

    with SqliteStore(db_dir) as upgraded:
        conn = upgraded._require_conn()
        version = conn.execute(
            "SELECT value FROM meta WHERE key = 'schema_version'"
        ).fetchone()[0]
        assert version == SCHEMA_VERSION == "4"
        board_cols = {
            row[1] for row in conn.execute("PRAGMA table_info(boards)").fetchall()
        }
        assert "deleted_at" in board_cols
        assert upgraded.get_board("alpha") == Board("alpha", "Alpha", T0)
        assert upgraded.comment_thread("alpha", "task-0001").count == 1
        assert upgraded.latest_event_id() == "0000000001000-000000"
        card = upgraded.get_card("alpha", "task-0001")
        assert card is not None
        assert (card.eta, card.eta_status, card.eta_note, card.eta_updated) == (
            None,
            None,
            None,
            None,
        )
        # Migration helper itself is idempotent even when some/all columns exist.
        SqliteStore._migrate_v2_to_v3(conn)
        updated = upgraded.save_card_eta(
            "alpha",
            "task-0001",
            eta=T2,
            eta_status="on-track",
            eta_note="running tests",
            eta_updated=T1,
        )
        assert (updated.revision, updated.updated) == (1, T0)
        assert (
            updated.eta,
            updated.eta_status,
            updated.eta_note,
            updated.eta_updated,
        ) == (T2, "on-track", "running tests", T1)

    # Partial v2 DB (some ETA and schedule columns already exist) upgrades cleanly too.
    with sqlite3.connect(db_dir / DB_FILE) as conn:
        conn.execute("DROP INDEX idx_cards_board_parent")
        conn.execute("ALTER TABLE cards DROP COLUMN eta_note")
        conn.execute("ALTER TABLE cards DROP COLUMN eta_updated")
        conn.execute("ALTER TABLE cards DROP COLUMN due_date")
        conn.execute("UPDATE meta SET value = '2' WHERE key = 'schema_version'")

    with SqliteStore(db_dir) as partial_upgraded:
        card2 = partial_upgraded.get_card("alpha", "task-0001")
        assert card2 is not None
        assert (card2.eta, card2.eta_status, card2.eta_note, card2.eta_updated) == (
            T2,
            "on-track",
            None,
            None,
        )


def test_save_card_eta_missing_card_raises_and_preserves_revision(
    tmp_path: Path,
) -> None:
    with SqliteStore(tmp_path) as store:
        store.save_board(Board("alpha", "Alpha", T0))
        store.save_card(make_card("task-0001", "alpha", "inbox"))

        with pytest.raises(StoreError, match="card not found"):
            store.save_card_eta(
                "alpha",
                "task-9999",
                eta=T2,
                eta_status="delayed",
                eta_note="waiting",
                eta_updated=T1,
            )

        updated = store.save_card_eta(
            "alpha",
            "task-0001",
            eta=T2,
            eta_status="delayed",
            eta_note="waiting",
            eta_updated=T1,
        )
        assert (updated.revision, updated.updated, updated.lane_revision) == (1, T0, 1)
        assert (
            updated.eta,
            updated.eta_status,
            updated.eta_note,
            updated.eta_updated,
        ) == (T2, "delayed", "waiting", T1)

        # Persisted across reopen.
    with SqliteStore(tmp_path) as reopened:
        card = reopened.get_card("alpha", "task-0001")
        assert card is not None
        assert (card.revision, card.updated) == (1, T0)
        assert (card.eta, card.eta_status, card.eta_note, card.eta_updated) == (
            T2,
            "delayed",
            "waiting",
            T1,
        )


def test_corrupt_v2_database_is_refused_without_migrating(tmp_path: Path) -> None:
    db_dir = tmp_path / "bad_v2"
    with SqliteStore(db_dir) as store:
        store.save_board(Board("alpha", "Alpha", T0))
        store.save_card(make_card("task-0001", "alpha", "inbox"))

    with sqlite3.connect(db_dir / DB_FILE) as conn:
        conn.execute("DROP INDEX idx_cards_board_parent")
        conn.execute("ALTER TABLE boards DROP COLUMN deleted_at")
        for col in (
            "eta",
            "eta_status",
            "eta_note",
            "eta_updated",
            "start_date",
            "due_date",
            "parent_id",
        ):
            conn.execute(f"ALTER TABLE cards DROP COLUMN {col}")
        conn.execute("UPDATE meta SET value = '2' WHERE key = 'schema_version'")
        conn.execute("UPDATE meta SET value = '1' WHERE key = 'next_card_seq'")

    with pytest.raises(StoreError, match="next_card_seq"):
        SqliteStore(db_dir)

    with sqlite3.connect(db_dir / DB_FILE) as conn:
        version = conn.execute(
            "SELECT value FROM meta WHERE key = 'schema_version'"
        ).fetchone()[0]
        assert version == "2"
        board_cols = {
            row[1] for row in conn.execute("PRAGMA table_info(boards)").fetchall()
        }
        assert "deleted_at" not in board_cols


def test_v3_validation_refuses_missing_or_invalid_deleted_at(tmp_path: Path) -> None:
    db_dir = tmp_path / "bad_v3_col"
    with SqliteStore(db_dir) as store:
        store.save_board(Board("alpha", "Alpha", T0))

    with sqlite3.connect(db_dir / DB_FILE) as conn:
        conn.execute("ALTER TABLE boards DROP COLUMN deleted_at")

    with pytest.raises(StoreError, match="deleted_at"):
        SqliteStore(db_dir)

    db_dir2 = tmp_path / "bad_v3_ts"
    with SqliteStore(db_dir2) as store:
        store.save_board(Board("alpha", "Alpha", T0))

    with sqlite3.connect(db_dir2 / DB_FILE) as conn:
        conn.execute("UPDATE boards SET deleted_at = 'not-a-timestamp'")

    with pytest.raises(StoreError, match="deleted_at"):
        SqliteStore(db_dir2)


def test_soft_delete_preserves_rows_hides_reads_and_allows_key_reuse(
    tmp_path: Path,
) -> None:
    custom = parse_workflow(document_review())
    with SqliteStore(tmp_path) as store:
        store.save_board(Board("alpha", "Alpha One", T0), workflow=custom)
        store.save_board(Board("beta", "Beta", T0))
        c1 = make_card("task-0001", "alpha", "drafted")
        c2 = make_card("task-0002", "alpha", "drafted", depends_on=("task-0001",))
        c3 = make_card("task-0003", "beta", "inbox")
        store.save_card(c1)
        store.save_card(c2)
        store.save_card(c3)
        store.add_comment("alpha", "task-0001", make_comment("c1", text="keep me"))
        hist, r1 = RunHistory().claim(
            make_claim("task-0001", board="alpha", lane="revising", lane_revision=1)
        )
        hist, _, _ = hist.report(r1.id, "done", actor="agent:planner", at=T1)
        store.save_card(make_card("task-0001", "alpha", "revising"))
        store.save_runs("alpha", "task-0001", hist)

        store.delete_board("alpha", T1)

        # Hidden from every active read and refused on active writes.
        assert [b.key for b in store.list_boards()] == ["beta"]
        assert store.get_board("alpha") is None
        assert store.get_workflow("alpha") is DEFAULT_WORKFLOW
        assert store.list_cards("alpha") == []
        assert store.get_card("alpha", "task-0001") is None
        assert store.get_runs("alpha", "task-0001").runs == ()
        assert store.comment_thread("alpha", "task-0001").count == 0
        assert store.next_card_id() == "task-0004"
        with pytest.raises(StoreError, match="board not found"):
            store.save_workflow("alpha", custom)
        with pytest.raises(StoreError, match="board not found"):
            store.save_card(make_card("task-0004", "alpha", "inbox"))
        with pytest.raises(StoreError, match="board not found"):
            store.add_comment("alpha", "task-0001", make_comment("c2"))
        with pytest.raises(StoreError, match="board not found"):
            store.delete_board("alpha", T2)

        # All rows remain intact inside kaban.db.
        conn = store._require_conn()
        row = conn.execute(
            "SELECT key, name, deleted_at FROM boards WHERE key = 'alpha'"
        ).fetchone()
        assert row is not None and row["deleted_at"] == T1
        assert (
            conn.execute(
                "SELECT COUNT(*) FROM cards WHERE board_key = 'alpha'"
            ).fetchone()[0]
            == 2
        )
        assert (
            conn.execute(
                "SELECT COUNT(*) FROM card_dependencies WHERE board_key = 'alpha'"
            ).fetchone()[0]
            == 1
        )
        assert (
            conn.execute(
                "SELECT COUNT(*) FROM comments WHERE board_key = 'alpha'"
            ).fetchone()[0]
            == 1
        )
        assert (
            conn.execute(
                "SELECT COUNT(*) FROM runs WHERE board_key = 'alpha'"
            ).fetchone()[0]
            == 1
        )

    # Survives restart; next_card_seq still exceeds deleted cards.
    with SqliteStore(tmp_path) as reloaded:
        assert [b.key for b in reloaded.list_boards()] == ["beta"]
        assert reloaded.get_board("alpha") is None
        assert reloaded.next_card_id() == "task-0004"

        # Recreating the same key archives the old deleted board + children cleanly.
        reloaded.save_board(Board("alpha", "Alpha Two", T2))
        assert reloaded.get_board("alpha") == Board("alpha", "Alpha Two", T2)
        assert reloaded.get_workflow("alpha") is DEFAULT_WORKFLOW
        assert reloaded.list_cards("alpha") == []
        reloaded.save_card(make_card("task-0004", "alpha", "inbox", title="Fresh"))
        assert [c.id for c in reloaded.list_cards("alpha")] == ["task-0004"]

        # Delete recreated board at the same timestamp T1 to test suffix -2 on reuse.
        reloaded.delete_board("alpha", T1)
        reloaded.save_board(Board("alpha", "Alpha Three", T2))
        conn = reloaded._require_conn()
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        archived = conn.execute(
            "SELECT key, name, deleted_at FROM boards "
            "WHERE deleted_at IS NOT NULL ORDER BY key"
        ).fetchall()
        assert [(r["key"], r["name"], r["deleted_at"]) for r in archived] == [
            ("alpha-20261127T190000Z", "Alpha One", T1),
            ("alpha-20261127T190000Z-2", "Alpha Two", T1),
        ]
        assert (
            conn.execute(
                "SELECT COUNT(*) FROM cards WHERE board_key = 'alpha-20261127T190000Z'"
            ).fetchone()[0]
            == 2
        )
        assert (
            conn.execute(
                "SELECT COUNT(*) FROM comments "
                "WHERE board_key = 'alpha-20261127T190000Z'"
            ).fetchone()[0]
            == 1
        )
        assert (
            conn.execute(
                "SELECT COUNT(*) FROM runs WHERE board_key = 'alpha-20261127T190000Z'"
            ).fetchone()[0]
            == 1
        )
        assert (
            conn.execute(
                "SELECT COUNT(*) FROM cards "
                "WHERE board_key = 'alpha-20261127T190000Z-2'"
            ).fetchone()[0]
            == 1
        )

    # Full DB reload validates both archived soft-deleted boards and active boards.
    with SqliteStore(tmp_path) as final:
        assert [b.key for b in final.list_boards()] == ["beta", "alpha"]
        assert final.list_cards("alpha") == []
        assert final.next_card_id() == "task-0005"


def test_events_replay_trims_board_filtered_events_past_board_deleted(
    tmp_path: Path,
) -> None:
    with SqliteStore(tmp_path) as store:
        e1 = Event(
            "0000000000001-000000", T0, "alpha", "task-0001", "inbox", None, 1, "owner"
        )
        e2 = Event(
            "0000000000002-000000", T0, "alpha", "task-0002", "inbox", None, 1, "owner"
        )
        e3 = BoardDeleted("0000000000003-000000", T1, "alpha", "owner")
        e4 = Event(
            "0000000000004-000000", T2, "alpha", "task-0003", "inbox", None, 1, "owner"
        )
        for ev in (e1, e2, e3, e4):
            store.record_event(ev)

        # Unfiltered stream replays everything including board.deleted.
        assert [e.event_id for e in store.list_events_after(e1.id)] == [
            e2.id,
            e3.id,
            e4.id,
        ]
        # Board-filtered stream only sees events of the new board after board.deleted.
        assert [e.event_id for e in store.list_events_after(e1.id, board="alpha")] == [
            e4.id
        ]


def test_v3_database_auto_upgrades_to_v4_idempotently(tmp_path: Path) -> None:
    db_dir = tmp_path / "v3_live"
    with SqliteStore(db_dir) as store:
        store.save_board(Board("alpha", "Alpha", T0))
        store.save_card(make_card("task-0001", "alpha", "inbox"))

    # Simulate an existing v3 kaban.db (has deleted_at & ETA, lacks schedule cols).
    with sqlite3.connect(db_dir / DB_FILE) as conn:
        conn.execute("DROP INDEX idx_cards_board_parent")
        for col in ("start_date", "due_date", "parent_id"):
            conn.execute(f"ALTER TABLE cards DROP COLUMN {col}")
        conn.execute("UPDATE meta SET value = '3' WHERE key = 'schema_version'")

    with SqliteStore(db_dir) as upgraded:
        conn = upgraded._require_conn()
        version = conn.execute(
            "SELECT value FROM meta WHERE key = 'schema_version'"
        ).fetchone()[0]
        assert version == SCHEMA_VERSION == "4"
        card_cols = {
            row[1] for row in conn.execute("PRAGMA table_info(cards)").fetchall()
        }
        assert {"start_date", "due_date", "parent_id"} <= card_cols
        indexes = {
            row[1]
            for row in conn.execute("PRAGMA index_list(cards)").fetchall()
        }
        assert "idx_cards_board_parent" in indexes
        # Idempotent migration helper when all columns & index already exist.
        SqliteStore._migrate_v3_to_v4(conn)

        parent = make_card(
            "task-0001",
            "alpha",
            "inbox",
            start_date="2026-12-01",
            due_date="2026-12-10",
        )
        child = make_card(
            "task-0002",
            "alpha",
            "inbox",
            due_date="2026-12-05",
            parent_id="task-0001",
        )
        upgraded.save_card(parent)
        upgraded.save_card(child)

    # Partial v3 DB upgrades cleanly without losing existing schedule values.
    with sqlite3.connect(db_dir / DB_FILE) as conn:
        conn.execute("DROP INDEX idx_cards_board_parent")
        conn.execute("ALTER TABLE cards DROP COLUMN due_date")
        conn.execute("UPDATE meta SET value = '3' WHERE key = 'schema_version'")

    with SqliteStore(db_dir) as partial_upgraded:
        reloaded_parent = partial_upgraded.get_card("alpha", "task-0001")
        reloaded_child = partial_upgraded.get_card("alpha", "task-0002")
        assert (
            reloaded_parent is not None
            and reloaded_parent.start_date == "2026-12-01"
        )
        assert reloaded_parent.due_date is None
        assert reloaded_child is not None and reloaded_child.parent_id == "task-0001"


def test_v4_validation_refuses_missing_schedule_column(tmp_path: Path) -> None:
    db_dir = tmp_path / "bad_v4"
    with SqliteStore(db_dir) as store:
        store.save_board(Board("alpha", "Alpha", T0))

    with sqlite3.connect(db_dir / DB_FILE) as conn:
        conn.execute("DROP INDEX idx_cards_board_parent")
        conn.execute("ALTER TABLE cards DROP COLUMN parent_id")

    with pytest.raises(StoreError, match="parent_id"):
        SqliteStore(db_dir)
