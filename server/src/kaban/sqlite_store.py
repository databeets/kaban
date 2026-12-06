"""The SQLite WAL-mode storage backend: one `kaban.db` file in `data_dir`."""

import contextlib
import errno
import json
import os
import sqlite3
import stat
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Self, cast

from kaban.comments import (
    EMPTY_THREAD,
    Comment,
    CommentsFull,
    CommentThread,
    QuestionAnswered,
    comment_number,
)
from kaban.events import AnyEvent, StoredEvent
from kaban.models import (
    Board,
    Card,
    InvalidValue,
    StoreError,
    card_number,
    check_board_name,
    check_timestamp,
    format_card_id,
)
from kaban.models import (
    BoardNotFoundError as BoardNotFoundError,
)
from kaban.runs import (
    EMPTY_HISTORY,
    END_REASONS,
    MAX_RUNS,
    RUN_STATES,
    EndReason,
    Run,
    RunHistory,
    RunState,
    run_number,
)
from kaban.workflow import DEFAULT_WORKFLOW, Workflow, parse_workflow, workflow_data

DB_FILE = "kaban.db"
SCHEMA_VERSION = "4"
_V1_SCHEMA_VERSION = "1"
_V2_SCHEMA_VERSION = "2"
_V3_SCHEMA_VERSION = "3"
_ETA_COLUMNS: tuple[str, ...] = ("eta", "eta_status", "eta_note", "eta_updated")
_SCHEDULE_COLUMNS: tuple[str, ...] = ("start_date", "due_date", "parent_id")
MAX_RETAINED_EVENTS = 10_000
SQLITE_HEADER = b"SQLite format 3\x00"
_V1_REQUIRED_TABLES = frozenset(
    {"meta", "boards", "cards", "card_dependencies", "comments", "runs"}
)
REQUIRED_TABLES = _V1_REQUIRED_TABLES | {"events"}

_EVENTS_TABLE_SQL = """
    CREATE TABLE IF NOT EXISTS events (
        seq INTEGER PRIMARY KEY AUTOINCREMENT,
        event_id TEXT NOT NULL UNIQUE,
        kind TEXT NOT NULL,
        payload_json TEXT NOT NULL,
        created_at TEXT NOT NULL
    )
    """

_SCHEMA_STATEMENTS: tuple[str, ...] = (
    """
    CREATE TABLE meta (
        key TEXT PRIMARY KEY,
        value TEXT NOT NULL
    ) WITHOUT ROWID
    """,
    """
    CREATE TABLE boards (
        key TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        created TEXT NOT NULL,
        workflow_json TEXT,
        deleted_at TEXT
    )
    """,
    """
    CREATE TABLE cards (
        board_key TEXT NOT NULL REFERENCES boards(key) ON DELETE CASCADE,
        id TEXT NOT NULL,
        seq INTEGER NOT NULL,
        title TEXT NOT NULL,
        lane TEXT NOT NULL,
        revision INTEGER NOT NULL,
        lane_revision INTEGER NOT NULL,
        previous_lane TEXT,
        created TEXT NOT NULL,
        updated TEXT NOT NULL,
        lane_entered TEXT NOT NULL,
        body TEXT NOT NULL,
        type TEXT,
        goal TEXT,
        impact INTEGER,
        urgency INTEGER,
        source TEXT,
        repo TEXT,
        change TEXT,
        ai_budget_usd,
        external_ref TEXT,
        eta TEXT,
        eta_status TEXT,
        eta_note TEXT,
        eta_updated TEXT,
        start_date TEXT,
        due_date TEXT,
        parent_id TEXT,
        PRIMARY KEY (board_key, id)
    )
    """,
    "CREATE INDEX idx_cards_board_seq ON cards (board_key, seq)",
    "CREATE INDEX idx_cards_board_lane_seq ON cards (board_key, lane, seq)",
    "CREATE INDEX idx_cards_board_parent ON cards (board_key, parent_id)",
    """
    CREATE TABLE card_dependencies (
        board_key TEXT NOT NULL,
        card_id TEXT NOT NULL,
        position INTEGER NOT NULL,
        depends_on_id TEXT NOT NULL,
        PRIMARY KEY (board_key, card_id, position),
        UNIQUE (board_key, card_id, depends_on_id),
        FOREIGN KEY (board_key, card_id)
            REFERENCES cards(board_key, id) ON DELETE CASCADE
    ) WITHOUT ROWID
    """,
    """
    CREATE TABLE comments (
        board_key TEXT NOT NULL,
        card_id TEXT NOT NULL,
        seq INTEGER NOT NULL,
        id TEXT NOT NULL,
        kind TEXT NOT NULL,
        answers TEXT,
        author TEXT NOT NULL,
        created TEXT NOT NULL,
        text TEXT NOT NULL,
        PRIMARY KEY (board_key, card_id, seq),
        UNIQUE (board_key, card_id, id),
        FOREIGN KEY (board_key, card_id)
            REFERENCES cards(board_key, id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE runs (
        board_key TEXT NOT NULL,
        card_id TEXT NOT NULL,
        seq INTEGER NOT NULL,
        id TEXT NOT NULL,
        lane TEXT NOT NULL,
        lane_revision INTEGER NOT NULL,
        state TEXT NOT NULL,
        skill TEXT,
        runner TEXT,
        claimed_by TEXT NOT NULL,
        reporter TEXT,
        claimed TEXT NOT NULL,
        started TEXT,
        ended TEXT,
        end_reason TEXT,
        ended_by TEXT,
        cost_usd,
        question TEXT,
        note TEXT,
        PRIMARY KEY (board_key, card_id, seq),
        UNIQUE (board_key, card_id, id),
        UNIQUE (board_key, card_id, lane_revision),
        FOREIGN KEY (board_key, card_id)
            REFERENCES cards(board_key, id) ON DELETE CASCADE
    )
    """,
    _EVENTS_TABLE_SQL,
)

_V2_CARD_COLUMNS = (
    "board_key, id, seq, title, lane, revision, lane_revision, previous_lane, "
    "created, updated, lane_entered, body, type, goal, impact, urgency, source, "
    "repo, change, ai_budget_usd, external_ref"
)
_V3_CARD_COLUMNS = f"{_V2_CARD_COLUMNS}, eta, eta_status, eta_note, eta_updated"
_CARD_COLUMNS = f"{_V3_CARD_COLUMNS}, start_date, due_date, parent_id"

_RUN_COLUMNS = (
    "board_key, card_id, seq, id, lane, lane_revision, state, skill, runner, "
    "claimed_by, reporter, claimed, started, ended, end_reason, ended_by, "
    "cost_usd, question, note"
)


class _RepeatedJsonKey(ValueError):
    pass


def _no_repeated_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    if len({key for key, _ in pairs}) != len(pairs):
        raise _RepeatedJsonKey("JSON object has a repeated key")
    return dict(pairs)


def _refuse_constant(name: str) -> object:
    raise ValueError(f"{name} is not a valid JSON number")


def _parse_positive_int(value: object, label: str) -> int:
    if isinstance(value, int) and not isinstance(value, bool) and value >= 1:
        return value
    if (
        isinstance(value, str)
        and value.isascii()
        and value.isdigit()
        and int(value) >= 1
    ):
        return int(value)
    raise ValueError(f"{label} must be a positive integer")


def _encode_workflow(workflow: Workflow | None) -> str | None:
    if workflow is None:
        return None
    return json.dumps(
        workflow_data(workflow),
        ensure_ascii=False,
        allow_nan=False,
        separators=(",", ":"),
    )


def _decode_workflow(raw: object, board_key: str) -> Workflow:
    if raw is None:
        return DEFAULT_WORKFLOW
    if not isinstance(raw, str):
        raise ValueError(f"workflow of board {board_key} must be JSON text")
    data = json.loads(
        raw,
        object_pairs_hook=_no_repeated_keys,
        parse_constant=_refuse_constant,
    )
    return parse_workflow(data)


def _check_existing_db_file(path: Path) -> bool:
    """Return True if `path` exists as a non-empty SQLite file; False if missing.

    Opens with `O_NONBLOCK` so pipes/sockets fail without blocking and verifies
    the SQLite magic header before `sqlite3.connect` touches any sidecars.
    """
    try:
        os.lstat(path)
    except FileNotFoundError:
        return False
    except OSError as error:
        raise StoreError(f"{path}: {error.strerror or error}") from error

    try:
        descriptor = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
    except OSError as error:
        raise StoreError(f"{path}: {error.strerror or error}") from error
    try:
        info = os.fstat(descriptor)
        if not stat.S_ISREG(info.st_mode):
            raise OSError(errno.EINVAL, "not a regular file")
        if info.st_size == 0:
            raise StoreError(f"{path}: database file is empty")
        header = os.read(descriptor, len(SQLITE_HEADER))
    except StoreError:
        raise
    except OSError as error:
        raise StoreError(f"{path}: {error.strerror or error}") from error
    finally:
        os.close(descriptor)

    if header != SQLITE_HEADER:
        raise StoreError(f"{path}: not a SQLite database")
    return True


def _row_to_board(row: sqlite3.Row, *, key_override: str | None = None) -> Board:
    return Board(
        key=row["key"] if key_override is None else key_override,
        name=row["name"],
        created=row["created"],
    )


def _row_to_card(
    row: sqlite3.Row,
    depends_on: tuple[str, ...],
    *,
    board_override: str | None = None,
) -> Card:
    lane_entered = row["lane_entered"]
    if not isinstance(lane_entered, str) or lane_entered == "":
        raise InvalidValue("lane_entered must be YYYY-MM-DDTHH:MM:SSZ")
    keys = set(row.keys())
    card = Card(
        id=row["id"],
        board=row["board_key"] if board_override is None else board_override,
        title=row["title"],
        lane=row["lane"],
        revision=row["revision"],
        lane_revision=row["lane_revision"],
        previous_lane=row["previous_lane"],
        created=row["created"],
        updated=row["updated"],
        lane_entered=lane_entered,
        body=row["body"],
        type=row["type"],
        goal=row["goal"],
        impact=row["impact"],
        urgency=row["urgency"],
        source=row["source"],
        repo=row["repo"],
        change=row["change"],
        depends_on=depends_on,
        ai_budget_usd=row["ai_budget_usd"],
        external_ref=row["external_ref"],
        eta=row["eta"] if "eta" in keys else None,
        eta_status=row["eta_status"] if "eta_status" in keys else None,
        eta_note=row["eta_note"] if "eta_note" in keys else None,
        eta_updated=row["eta_updated"] if "eta_updated" in keys else None,
        start_date=row["start_date"] if "start_date" in keys else None,
        due_date=row["due_date"] if "due_date" in keys else None,
        parent_id=row["parent_id"] if "parent_id" in keys else None,
    )
    if row["seq"] != card_number(card.id):
        raise InvalidValue(f"seq of {card.id} does not match its card number")
    return card


def _row_to_comment(row: sqlite3.Row) -> Comment:
    comment = Comment(
        id=row["id"],
        kind=row["kind"],
        answers=row["answers"],
        author=row["author"],
        created=row["created"],
        text=row["text"],
    )
    if row["seq"] != comment_number(comment.id):
        raise InvalidValue(f"seq of comment {comment.id} does not match its id")
    return comment


def _row_to_run(row: sqlite3.Row, *, board_override: str | None = None) -> Run:
    state = row["state"]
    if not isinstance(state, str) or state not in RUN_STATES:
        raise InvalidValue(f"state must be one of {', '.join(RUN_STATES)}")
    end_reason = row["end_reason"]
    if end_reason is not None and (
        not isinstance(end_reason, str) or end_reason not in END_REASONS
    ):
        raise InvalidValue(f"end_reason must be one of {', '.join(END_REASONS)}")
    run = Run(
        id=row["id"],
        board=row["board_key"] if board_override is None else board_override,
        card=row["card_id"],
        lane=row["lane"],
        lane_revision=row["lane_revision"],
        state=cast(RunState, state),
        skill=row["skill"],
        runner=row["runner"],
        claimed_by=row["claimed_by"],
        reporter=row["reporter"],
        claimed=row["claimed"],
        started=row["started"],
        ended=row["ended"],
        end_reason=cast(EndReason | None, end_reason),
        ended_by=row["ended_by"],
        cost_usd=row["cost_usd"],
        question=row["question"],
        note=row["note"],
    )
    if row["seq"] != run_number(run.id):
        raise InvalidValue(f"seq of run {run.id} does not match its id")
    return run


class SqliteStore:
    """SQLite WAL-mode store holding all boards, workflows, cards, comments, runs."""

    def __init__(
        self, data_dir: Path, max_retained_events: int = MAX_RETAINED_EVENTS
    ) -> None:
        if max_retained_events < 1:
            raise ValueError("max_retained_events must be at least 1")
        self._data_dir = data_dir
        self._db_path = data_dir / DB_FILE
        self._lock = threading.RLock()
        self._conn: sqlite3.Connection | None = None
        self._tx_depth = 0
        self._max_retained_events = max_retained_events
        self._event_count: int | None = None
        try:
            data_dir.mkdir(parents=True, exist_ok=True)
        except OSError as error:
            raise StoreError(f"{data_dir}: {error.strerror or error}") from error

        existed = _check_existing_db_file(self._db_path)
        conn: sqlite3.Connection | None = None
        try:
            conn = sqlite3.connect(
                self._db_path, isolation_level=None, check_same_thread=False
            )
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA busy_timeout = 5000")
            conn.execute("PRAGMA foreign_keys = ON")
            if not existed:
                conn.execute("PRAGMA journal_mode = WAL")
                conn.execute("PRAGMA synchronous = FULL")
                conn.execute("BEGIN IMMEDIATE")
                try:
                    for statement in _SCHEMA_STATEMENTS:
                        conn.execute(statement)
                    conn.execute(
                        "INSERT INTO meta (key, value) VALUES ('schema_version', ?)",
                        (SCHEMA_VERSION,),
                    )
                    conn.execute(
                        "INSERT INTO meta (key, value) VALUES ('next_card_seq', '1')"
                    )
                    conn.execute("COMMIT")
                except BaseException:
                    with contextlib.suppress(sqlite3.Error):
                        conn.execute("ROLLBACK")
                    raise
            else:
                version = self._validate_existing_db(conn)
                conn.execute("PRAGMA journal_mode = WAL")
                conn.execute("PRAGMA synchronous = FULL")
                if version == _V1_SCHEMA_VERSION:
                    self._migrate_v1_to_v2(conn)
                    version = _V2_SCHEMA_VERSION
                if version == _V2_SCHEMA_VERSION:
                    self._migrate_v2_to_v3(conn)
                    version = _V3_SCHEMA_VERSION
                if version == _V3_SCHEMA_VERSION:
                    self._migrate_v3_to_v4(conn)
            self._conn = conn
        except StoreError:
            if conn is not None:
                with contextlib.suppress(sqlite3.Error):
                    conn.close()
            if not existed:
                self._cleanup_new_db_files()
            raise
        except (OSError, sqlite3.Error, ValueError, TypeError) as error:
            if conn is not None:
                with contextlib.suppress(sqlite3.Error):
                    conn.close()
            if not existed:
                self._cleanup_new_db_files()
            raise StoreError(f"{self._db_path}: {error}") from error

    @property
    def db_path(self) -> Path:
        return self._db_path

    def close(self) -> None:
        with self._lock:
            if self._conn is not None:
                self._conn.close()
                self._conn = None

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    @contextmanager
    def transaction(self) -> Iterator[None]:
        """Run a block inside a single `BEGIN IMMEDIATE` transaction."""
        with self._lock:
            conn = self._require_conn()
            if self._tx_depth == 0:
                try:
                    conn.execute("BEGIN IMMEDIATE")
                except sqlite3.Error as error:
                    raise StoreError(f"{self._db_path}: {error}") from error
            self._tx_depth += 1
            try:
                yield
            except BaseException:
                self._tx_depth -= 1
                if self._tx_depth == 0:
                    self._event_count = None
                    with contextlib.suppress(sqlite3.Error):
                        conn.execute("ROLLBACK")
                raise
            else:
                self._tx_depth -= 1
                if self._tx_depth == 0:
                    try:
                        conn.execute("COMMIT")
                    except sqlite3.Error as error:
                        self._event_count = None
                        with contextlib.suppress(sqlite3.Error):
                            conn.execute("ROLLBACK")
                        raise StoreError(f"{self._db_path}: {error}") from error

    def list_boards(self) -> list[Board]:
        with self._lock:
            rows = (
                self._require_conn()
                .execute(
                    "SELECT key, name, created FROM boards "
                    "WHERE deleted_at IS NULL ORDER BY rowid"
                )
                .fetchall()
            )
            return [_row_to_board(row) for row in rows]

    def get_board(self, key: str) -> Board | None:
        with self._lock:
            row = (
                self._require_conn()
                .execute(
                    "SELECT key, name, created FROM boards "
                    "WHERE key = ? AND deleted_at IS NULL",
                    (key,),
                )
                .fetchone()
            )
            return None if row is None else _row_to_board(row)

    def save_board(self, board: Board, workflow: Workflow | None = None) -> None:
        workflow_json = _encode_workflow(workflow)
        with self.transaction():
            conn = self._require_conn()
            try:
                existing = conn.execute(
                    "SELECT deleted_at FROM boards WHERE key = ?",
                    (board.key,),
                ).fetchone()
                if existing is not None and existing["deleted_at"] is not None:
                    self._archive_deleted_board(
                        conn, board.key, str(existing["deleted_at"])
                    )
                conn.execute(
                    """
                    INSERT INTO boards (key, name, created, workflow_json, deleted_at)
                    VALUES (?, ?, ?, ?, NULL)
                    ON CONFLICT(key) DO UPDATE SET
                        name = excluded.name,
                        created = excluded.created,
                        workflow_json = COALESCE(
                            excluded.workflow_json, boards.workflow_json
                        ),
                        deleted_at = NULL
                    """,
                    (board.key, board.name, board.created, workflow_json),
                )
            except sqlite3.Error as error:
                raise StoreError(f"{self._db_path}: {error}") from error

    def delete_board(self, key: str, deleted_at: str) -> None:
        check_timestamp("deleted_at", deleted_at)
        with self.transaction():
            conn = self._require_conn()
            try:
                cursor = conn.execute(
                    "UPDATE boards SET deleted_at = ? "
                    "WHERE key = ? AND deleted_at IS NULL",
                    (deleted_at, key),
                )
            except sqlite3.Error as error:
                raise StoreError(f"{self._db_path}: {error}") from error
            if cursor.rowcount != 1:
                raise StoreError(f"board not found: {key}")

    def rename_board(self, key: str, name: str) -> Board:
        check_board_name(name)
        with self.transaction():
            conn = self._require_conn()
            try:
                cursor = conn.execute(
                    "UPDATE boards SET name = ? "
                    "WHERE key = ? AND deleted_at IS NULL",
                    (name, key),
                )
                if cursor.rowcount != 1:
                    raise BoardNotFoundError(f"board not found: {key}")
                row = conn.execute(
                    "SELECT key, name, created FROM boards "
                    "WHERE key = ? AND deleted_at IS NULL",
                    (key,),
                ).fetchone()
            except sqlite3.Error as error:
                raise StoreError(f"{self._db_path}: {error}") from error
            if row is None:
                raise BoardNotFoundError(f"board not found: {key}")
            return _row_to_board(row)

    def get_workflow(self, board: str) -> Workflow:
        with self._lock:
            row = (
                self._require_conn()
                .execute(
                    "SELECT workflow_json FROM boards "
                    "WHERE key = ? AND deleted_at IS NULL",
                    (board,),
                )
                .fetchone()
            )
            if row is None or row["workflow_json"] is None:
                return DEFAULT_WORKFLOW
            try:
                return _decode_workflow(row["workflow_json"], board)
            except (ValueError, TypeError) as error:
                raise StoreError(f"{self._db_path}: {error}") from error

    def save_workflow(self, board: str, workflow: Workflow) -> None:
        workflow_json = _encode_workflow(workflow)
        with self.transaction():
            try:
                cursor = self._require_conn().execute(
                    "UPDATE boards SET workflow_json = ? "
                    "WHERE key = ? AND deleted_at IS NULL",
                    (workflow_json, board),
                )
            except sqlite3.Error as error:
                raise StoreError(f"{self._db_path}: {error}") from error
            if cursor.rowcount != 1:
                raise StoreError(f"board not found: {board}")

    def list_cards(self, board: str, lane: str | None = None) -> list[Card]:
        with self._lock:
            conn = self._require_conn()
            if not self._is_active_board(conn, board):
                return []
            if lane is None:
                rows = conn.execute(
                    f"SELECT {_CARD_COLUMNS} FROM cards "
                    "WHERE board_key = ? ORDER BY seq",
                    (board,),
                ).fetchall()
            else:
                rows = conn.execute(
                    f"SELECT {_CARD_COLUMNS} FROM cards "
                    "WHERE board_key = ? AND lane = ? ORDER BY seq",
                    (board, lane),
                ).fetchall()
            if not rows:
                return []
            deps = self._board_dependencies(conn, board)
            return [_row_to_card(row, deps.get(row["id"], ())) for row in rows]

    def get_card(self, board: str, card_id: str) -> Card | None:
        with self._lock:
            conn = self._require_conn()
            if not self._is_active_board(conn, board):
                return None
            row = conn.execute(
                f"SELECT {_CARD_COLUMNS} FROM cards WHERE board_key = ? AND id = ?",
                (board, card_id),
            ).fetchone()
            if row is None:
                return None
            dep_rows = conn.execute(
                "SELECT depends_on_id FROM card_dependencies "
                "WHERE board_key = ? AND card_id = ? ORDER BY position",
                (board, card_id),
            ).fetchall()
            deps = tuple(dep["depends_on_id"] for dep in dep_rows)
            return _row_to_card(row, deps)

    def next_card_id(self) -> str:
        with self._lock:
            row = (
                self._require_conn()
                .execute("SELECT value FROM meta WHERE key = 'next_card_seq'")
                .fetchone()
            )
            if row is None:
                raise StoreError(f"{self._db_path}: missing next_card_seq in meta")
            return format_card_id(_parse_positive_int(row["value"], "next_card_seq"))

    def save_card(self, card: Card) -> None:
        seq = card_number(card.id)
        with self.transaction():
            conn = self._require_conn()
            if not self._is_active_board(conn, card.board):
                raise StoreError(f"board not found: {card.board}")
            try:
                conn.execute(
                    f"""
                    INSERT INTO cards ({_CARD_COLUMNS})
                    VALUES (
                        ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                        ?, ?, ?, ?, ?, ?, ?
                    )
                    ON CONFLICT(board_key, id) DO UPDATE SET
                        seq = excluded.seq,
                        title = excluded.title,
                        lane = excluded.lane,
                        revision = excluded.revision,
                        lane_revision = excluded.lane_revision,
                        previous_lane = excluded.previous_lane,
                        created = excluded.created,
                        updated = excluded.updated,
                        lane_entered = excluded.lane_entered,
                        body = excluded.body,
                        type = excluded.type,
                        goal = excluded.goal,
                        impact = excluded.impact,
                        urgency = excluded.urgency,
                        source = excluded.source,
                        repo = excluded.repo,
                        change = excluded.change,
                        ai_budget_usd = excluded.ai_budget_usd,
                        external_ref = excluded.external_ref,
                        eta = excluded.eta,
                        eta_status = excluded.eta_status,
                        eta_note = excluded.eta_note,
                        eta_updated = excluded.eta_updated,
                        start_date = excluded.start_date,
                        due_date = excluded.due_date,
                        parent_id = excluded.parent_id
                    """,
                    (
                        card.board,
                        card.id,
                        seq,
                        card.title,
                        card.lane,
                        card.revision,
                        card.lane_revision,
                        card.previous_lane,
                        card.created,
                        card.updated,
                        card.lane_entered,
                        card.body,
                        card.type,
                        card.goal,
                        card.impact,
                        card.urgency,
                        card.source,
                        card.repo,
                        card.change,
                        card.ai_budget_usd,
                        card.external_ref,
                        card.eta,
                        card.eta_status,
                        card.eta_note,
                        card.eta_updated,
                        card.start_date,
                        card.due_date,
                        card.parent_id,
                    ),
                )
            except sqlite3.Error as error:
                raise StoreError(f"{self._db_path}: {error}") from error
            try:
                conn.execute(
                    "DELETE FROM card_dependencies WHERE board_key = ? AND card_id = ?",
                    (card.board, card.id),
                )
                if card.depends_on:
                    conn.executemany(
                        "INSERT INTO card_dependencies "
                        "(board_key, card_id, position, depends_on_id) "
                        "VALUES (?, ?, ?, ?)",
                        [
                            (card.board, card.id, pos, dep)
                            for pos, dep in enumerate(card.depends_on)
                        ],
                    )
                row = conn.execute(
                    "SELECT value FROM meta WHERE key = 'next_card_seq'"
                ).fetchone()
                current_seq = (
                    0
                    if row is None
                    else _parse_positive_int(row["value"], "next_card_seq")
                )
                if seq + 1 > current_seq:
                    conn.execute(
                        "INSERT INTO meta (key, value) VALUES ('next_card_seq', ?) "
                        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                        (str(seq + 1),),
                    )
            except sqlite3.Error as error:
                raise StoreError(f"{self._db_path}: {error}") from error

    def save_card_eta(
        self,
        board: str,
        card_id: str,
        *,
        eta: str | None,
        eta_status: str | None,
        eta_note: str | None,
        eta_updated: str | None,
    ) -> Card:
        with self.transaction():
            conn = self._require_conn()
            if not self._is_active_board(conn, board):
                raise StoreError(f"card not found: {board}/{card_id}")
            try:
                cursor = conn.execute(
                    "UPDATE cards SET eta = ?, eta_status = ?, eta_note = ?, "
                    "eta_updated = ? WHERE board_key = ? AND id = ?",
                    (eta, eta_status, eta_note, eta_updated, board, card_id),
                )
            except sqlite3.Error as error:
                raise StoreError(f"{self._db_path}: {error}") from error
            if cursor.rowcount != 1:
                raise StoreError(f"card not found: {board}/{card_id}")
            updated = self.get_card(board, card_id)
            if updated is None:
                raise StoreError(f"card not found: {board}/{card_id}")
            return updated

    def get_runs(self, board: str, card_id: str) -> RunHistory:
        with self._lock:
            conn = self._require_conn()
            if not self._is_active_board(conn, board):
                return EMPTY_HISTORY
            rows = conn.execute(
                f"SELECT {_RUN_COLUMNS} FROM runs "
                "WHERE board_key = ? AND card_id = ? ORDER BY seq",
                (board, card_id),
            ).fetchall()
            if not rows:
                return EMPTY_HISTORY
            return RunHistory.of(tuple(_row_to_run(row) for row in rows))

    def save_runs(self, board: str, card_id: str, history: RunHistory) -> None:
        for run in history.runs:
            if (run.board, run.card) != (board, card_id):
                raise StoreError(
                    f"run {run.id} belongs to {run.board}/{run.card}, "
                    f"not {board}/{card_id}"
                )
        with self.transaction():
            conn = self._require_conn()
            if not self._is_active_board(conn, board):
                raise StoreError(f"board not found: {board}")
            try:
                if (
                    conn.execute(
                        "SELECT 1 FROM cards WHERE board_key = ? AND id = ?",
                        (board, card_id),
                    ).fetchone()
                    is None
                ):
                    raise StoreError(f"card not found: {board}/{card_id}")
                conn.execute(
                    "DELETE FROM runs WHERE board_key = ? AND card_id = ?",
                    (board, card_id),
                )
                if history.runs:
                    conn.executemany(
                        f"INSERT INTO runs ({_RUN_COLUMNS}) VALUES "
                        "(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        [
                            (
                                board,
                                card_id,
                                run_number(run.id),
                                run.id,
                                run.lane,
                                run.lane_revision,
                                run.state,
                                run.skill,
                                run.runner,
                                run.claimed_by,
                                run.reporter,
                                run.claimed,
                                run.started,
                                run.ended,
                                run.end_reason,
                                run.ended_by,
                                run.cost_usd,
                                run.question,
                                run.note,
                            )
                            for run in history.runs
                        ],
                    )
            except sqlite3.Error as error:
                raise StoreError(f"{self._db_path}: {error}") from error

    def save_move_with_runs(self, card: Card, history: RunHistory) -> None:
        """Persist a card move and its ended run atomically in one transaction."""
        with self.transaction():
            self.save_runs(card.board, card.id, history)
            self.save_card(card)

    def comment_thread(self, board: str, card_id: str) -> CommentThread:
        with self._lock:
            conn = self._require_conn()
            if not self._is_active_board(conn, board):
                return EMPTY_THREAD
            rows = conn.execute(
                "SELECT seq, id, kind, answers, author, created, text "
                "FROM comments WHERE board_key = ? AND card_id = ? ORDER BY seq",
                (board, card_id),
            ).fetchall()
            thread = EMPTY_THREAD
            for row in rows:
                thread = thread.added(_row_to_comment(row))
            return thread

    def add_comment(self, board: str, card_id: str, comment: Comment) -> CommentThread:
        with self.transaction():
            conn = self._require_conn()
            if not self._is_active_board(conn, board):
                raise StoreError(f"board not found: {board}")
            thread = self.comment_thread(board, card_id).added(comment)
            try:
                conn.execute(
                    "INSERT INTO comments "
                    "(board_key, card_id, seq, id, kind, answers, author, created, "
                    "text) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        board,
                        card_id,
                        comment_number(comment.id),
                        comment.id,
                        comment.kind,
                        comment.answers,
                        comment.author,
                        comment.created,
                        comment.text,
                    ),
                )
            except sqlite3.Error as error:
                raise StoreError(f"{self._db_path}: {error}") from error
            return thread

    def record_event(self, event: AnyEvent) -> None:
        payload_json = json.dumps(
            event.to_json(), allow_nan=False, separators=(",", ":")
        )
        with self.transaction():
            conn = self._require_conn()
            try:
                conn.execute(
                    "INSERT INTO events (event_id, kind, payload_json, created_at) "
                    "VALUES (?, ?, ?, ?)",
                    (event.id, event.kind, payload_json, event.at),
                )
                if self._event_count is None:
                    row = conn.execute("SELECT COUNT(*) FROM events").fetchone()
                    self._event_count = int(row[0]) if row is not None else 0
                else:
                    self._event_count += 1
                if self._event_count > self._max_retained_events:
                    excess = self._event_count - self._max_retained_events
                    cursor = conn.execute(
                        "DELETE FROM events WHERE seq IN ("
                        "SELECT seq FROM events ORDER BY seq ASC LIMIT ?"
                        ")",
                        (excess,),
                    )
                    self._event_count -= cursor.rowcount
            except sqlite3.Error as error:
                raise StoreError(f"{self._db_path}: {error}") from error

    def list_events_after(
        self, last_event_id: str, board: str | None = None
    ) -> list[StoredEvent]:
        with self._lock:
            conn = self._require_conn()
            anchor = conn.execute(
                "SELECT seq FROM events WHERE event_id = ?",
                (last_event_id,),
            ).fetchone()
            if anchor is None:
                return []
            rows = conn.execute(
                "SELECT event_id, kind, payload_json, created_at "
                "FROM events WHERE seq > ? ORDER BY seq ASC",
                (anchor["seq"],),
            ).fetchall()
            events: list[StoredEvent] = []
            for row in rows:
                payload_json: str = row["payload_json"]
                if board is not None:
                    try:
                        payload = json.loads(payload_json)
                    except ValueError:
                        continue
                    if not isinstance(payload, dict) or payload.get("board") != board:
                        continue
                events.append(
                    StoredEvent(
                        event_id=row["event_id"],
                        kind=row["kind"],
                        payload_json=payload_json,
                        created_at=row["created_at"],
                    )
                )
            if board is not None:
                # A board-filtered stream only reaches replay for an active board.
                # If a previous board with the same key was deleted, never replay
                # events from before or at that deletion onto the new board.
                last_deleted = -1
                for idx, event in enumerate(events):
                    if event.kind == "board.deleted":
                        last_deleted = idx
                if last_deleted >= 0:
                    events = events[last_deleted + 1 :]
            return events

    def latest_event_id(self) -> str | None:
        with self._lock:
            row = (
                self._require_conn()
                .execute("SELECT event_id FROM events ORDER BY seq DESC LIMIT 1")
                .fetchone()
            )
            return None if row is None else str(row["event_id"])

    def _require_conn(self) -> sqlite3.Connection:
        if self._conn is None:
            raise StoreError("store is closed")
        return self._conn

    def _cleanup_new_db_files(self) -> None:
        for suffix in ("", "-wal", "-shm"):
            with contextlib.suppress(OSError):
                Path(f"{self._db_path}{suffix}").unlink(missing_ok=True)

    @staticmethod
    def _is_active_board(conn: sqlite3.Connection, board: str) -> bool:
        return (
            conn.execute(
                "SELECT 1 FROM boards WHERE key = ? AND deleted_at IS NULL",
                (board,),
            ).fetchone()
            is not None
        )

    @staticmethod
    def _archive_deleted_board(
        conn: sqlite3.Connection, key: str, deleted_at: str
    ) -> str:
        """Move a soft-deleted board row and its children under a unique archived key
        so `key` can be reused by a new active board while keeping every deleted row."""
        compact = deleted_at.replace("-", "").replace(":", "")
        base = f"{key}-{compact}"
        archived_key = base
        suffix = 2
        while (
            conn.execute(
                "SELECT 1 FROM boards WHERE key = ?", (archived_key,)
            ).fetchone()
            is not None
        ):
            archived_key = f"{base}-{suffix}"
            suffix += 1
        conn.execute(
            "INSERT INTO boards (key, name, created, workflow_json, deleted_at) "
            "SELECT ?, name, created, workflow_json, deleted_at "
            "FROM boards WHERE key = ?",
            (archived_key, key),
        )
        card_cols_without_board = _CARD_COLUMNS.removeprefix("board_key, ")
        conn.execute(
            f"INSERT INTO cards ({_CARD_COLUMNS}) "
            f"SELECT ?, {card_cols_without_board} FROM cards WHERE board_key = ?",
            (archived_key, key),
        )
        conn.execute(
            "UPDATE card_dependencies SET board_key = ? WHERE board_key = ?",
            (archived_key, key),
        )
        conn.execute(
            "UPDATE comments SET board_key = ? WHERE board_key = ?",
            (archived_key, key),
        )
        conn.execute(
            "UPDATE runs SET board_key = ? WHERE board_key = ?",
            (archived_key, key),
        )
        conn.execute("DELETE FROM boards WHERE key = ?", (key,))
        return archived_key

    @staticmethod
    def _board_dependencies(
        conn: sqlite3.Connection, board: str
    ) -> dict[str, tuple[str, ...]]:
        rows = conn.execute(
            "SELECT card_id, depends_on_id FROM card_dependencies "
            "WHERE board_key = ? ORDER BY card_id, position",
            (board,),
        ).fetchall()
        grouped: dict[str, list[str]] = {}
        for row in rows:
            grouped.setdefault(row["card_id"], []).append(row["depends_on_id"])
        return {card_id: tuple(deps) for card_id, deps in grouped.items()}

    @staticmethod
    def _migrate_v1_to_v2(conn: sqlite3.Connection) -> None:
        conn.execute("BEGIN IMMEDIATE")
        try:
            conn.execute(_EVENTS_TABLE_SQL)
            conn.execute(
                "UPDATE meta SET value = ? WHERE key = 'schema_version'",
                (_V2_SCHEMA_VERSION,),
            )
            conn.execute("COMMIT")
        except BaseException:
            with contextlib.suppress(sqlite3.Error):
                conn.execute("ROLLBACK")
            raise

    @staticmethod
    def _migrate_v2_to_v3(conn: sqlite3.Connection) -> None:
        conn.execute("BEGIN IMMEDIATE")
        try:
            board_columns = {
                row["name"]
                for row in conn.execute("PRAGMA table_info(boards)").fetchall()
            }
            if "deleted_at" not in board_columns:
                conn.execute("ALTER TABLE boards ADD COLUMN deleted_at TEXT")
            card_columns = {
                row["name"]
                for row in conn.execute("PRAGMA table_info(cards)").fetchall()
            }
            for column in _ETA_COLUMNS:
                if column not in card_columns:
                    conn.execute(f"ALTER TABLE cards ADD COLUMN {column} TEXT")
            conn.execute(
                "UPDATE meta SET value = ? WHERE key = 'schema_version'",
                (_V3_SCHEMA_VERSION,),
            )
            conn.execute("COMMIT")
        except BaseException:
            with contextlib.suppress(sqlite3.Error):
                conn.execute("ROLLBACK")
            raise

    @staticmethod
    def _migrate_v3_to_v4(conn: sqlite3.Connection) -> None:
        conn.execute("BEGIN IMMEDIATE")
        try:
            card_columns = {
                row["name"]
                for row in conn.execute("PRAGMA table_info(cards)").fetchall()
            }
            for column in _SCHEDULE_COLUMNS:
                if column not in card_columns:
                    conn.execute(f"ALTER TABLE cards ADD COLUMN {column} TEXT")
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_cards_board_parent "
                "ON cards (board_key, parent_id)"
            )
            conn.execute(
                "UPDATE meta SET value = ? WHERE key = 'schema_version'",
                (SCHEMA_VERSION,),
            )
            conn.execute("COMMIT")
        except BaseException:
            with contextlib.suppress(sqlite3.Error):
                conn.execute("ROLLBACK")
            raise

    def _validate_existing_db(self, conn: sqlite3.Connection) -> str:
        check = conn.execute("PRAGMA quick_check").fetchall()
        if [tuple(row) for row in check] != [("ok",)]:
            raise StoreError(f"{self._db_path}: database failed quick_check")
        tables = {
            row["name"]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).fetchall()
        }
        missing_v1 = sorted(_V1_REQUIRED_TABLES - tables)
        if missing_v1:
            raise StoreError(
                f"{self._db_path}: missing required tables: {', '.join(missing_v1)}"
            )
        meta = {
            row["key"]: row["value"]
            for row in conn.execute("SELECT key, value FROM meta").fetchall()
        }
        version = meta.get("schema_version")
        if version not in (
            _V1_SCHEMA_VERSION,
            _V2_SCHEMA_VERSION,
            _V3_SCHEMA_VERSION,
            SCHEMA_VERSION,
        ):
            raise StoreError(f"{self._db_path}: unsupported schema_version {version!r}")
        assert isinstance(version, str)
        if version in (_V2_SCHEMA_VERSION, _V3_SCHEMA_VERSION, SCHEMA_VERSION):
            missing_v2 = sorted(REQUIRED_TABLES - tables)
            if missing_v2:
                raise StoreError(
                    f"{self._db_path}: missing required tables: {', '.join(missing_v2)}"
                )
        if version in (_V3_SCHEMA_VERSION, SCHEMA_VERSION):
            board_columns = {
                row["name"]
                for row in conn.execute("PRAGMA table_info(boards)").fetchall()
            }
            if "deleted_at" not in board_columns:
                raise StoreError(
                    f"{self._db_path}: boards table missing deleted_at column"
                )
            card_cols = {
                row["name"]
                for row in conn.execute("PRAGMA table_info(cards)").fetchall()
            }
            required_card_cols = set(_ETA_COLUMNS)
            if version == SCHEMA_VERSION:
                required_card_cols |= set(_SCHEDULE_COLUMNS)
            missing_cols = sorted(required_card_cols - card_cols)
            if missing_cols:
                raise StoreError(
                    f"{self._db_path}: missing required card columns: "
                    f"{', '.join(missing_cols)}"
                )
        if version == SCHEMA_VERSION:
            card_columns = _CARD_COLUMNS
        elif version == _V3_SCHEMA_VERSION:
            card_columns = _V3_CARD_COLUMNS
        else:
            card_columns = _V2_CARD_COLUMNS
        fk_violations = conn.execute("PRAGMA foreign_key_check").fetchall()
        if fk_violations:
            raise StoreError(f"{self._db_path}: foreign key integrity check failed")
        next_seq = _parse_positive_int(meta.get("next_card_seq"), "next_card_seq")

        board_query = (
            "SELECT key, name, created, workflow_json, deleted_at "
            "FROM boards ORDER BY rowid"
            if version in (_V3_SCHEMA_VERSION, SCHEMA_VERSION)
            else "SELECT key, name, created, workflow_json, NULL AS deleted_at "
            "FROM boards ORDER BY rowid"
        )
        board_rows = conn.execute(board_query).fetchall()

        max_card_seq = 0
        for brow in board_rows:
            raw_key = str(brow["key"])
            deleted_at = brow["deleted_at"]
            if deleted_at is not None:
                check_timestamp("deleted_at", deleted_at)
                logical_key, sep, suffix = raw_key.partition("-")
                if sep and not suffix:
                    raise InvalidValue(
                        f"archived board key {raw_key!r} has empty suffix"
                    )
            else:
                logical_key = raw_key
            board = _row_to_board(brow, key_override=logical_key)
            workflow = _decode_workflow(brow["workflow_json"], raw_key)
            deps = self._board_dependencies(conn, raw_key)
            dep_rows = conn.execute(
                "SELECT card_id, position FROM card_dependencies "
                "WHERE board_key = ? ORDER BY card_id, position",
                (raw_key,),
            ).fetchall()
            expected_pos: dict[str, int] = {}
            for dep_row in dep_rows:
                cid = dep_row["card_id"]
                pos = dep_row["position"]
                want = expected_pos.get(cid, 0)
                if pos != want:
                    raise InvalidValue(
                        f"card_dependencies of {raw_key}/{cid} has non-contiguous "
                        f"position {pos}"
                    )
                expected_pos[cid] = want + 1

            card_rows = conn.execute(
                f"SELECT {card_columns} FROM cards WHERE board_key = ? ORDER BY seq",
                (raw_key,),
            ).fetchall()
            for crow in card_rows:
                card = _row_to_card(
                    crow, deps.get(crow["id"], ()), board_override=board.key
                )
                if not workflow.has_lane(card.lane):
                    raise InvalidValue(
                        f"card {card.id} is in lane {card.lane}, which is not a lane "
                        f"of board {raw_key}"
                    )
                max_card_seq = max(max_card_seq, card_number(card.id))
                self._validate_card_comments(conn, raw_key, card.id)
                self._validate_card_runs(conn, raw_key, card)

        if next_seq <= max_card_seq:
            raise StoreError(
                f"{self._db_path}: next_card_seq ({next_seq}) must exceed highest "
                f"card number ({max_card_seq})"
            )
        return version

    @staticmethod
    def _validate_card_comments(
        conn: sqlite3.Connection, board: str, card_id: str
    ) -> None:
        rows = conn.execute(
            "SELECT seq, id, kind, answers, author, created, text "
            "FROM comments WHERE board_key = ? AND card_id = ? ORDER BY seq",
            (board, card_id),
        ).fetchall()
        thread = EMPTY_THREAD
        for row in rows:
            try:
                thread = thread.added(_row_to_comment(row))
            except (QuestionAnswered, CommentsFull) as error:
                raise InvalidValue(str(error)) from None

    @staticmethod
    def _validate_card_runs(
        conn: sqlite3.Connection, raw_board_key: str, card: Card
    ) -> None:
        rows = conn.execute(
            f"SELECT {_RUN_COLUMNS} FROM runs "
            "WHERE board_key = ? AND card_id = ? ORDER BY seq",
            (raw_board_key, card.id),
        ).fetchall()
        if len(rows) > MAX_RUNS:
            raise InvalidValue(f"{card.id} holds more than {MAX_RUNS} runs")
        runs: list[Run] = []
        for row in rows:
            run = _row_to_run(row, board_override=card.board)
            if run.lane_revision > card.lane_revision:
                raise InvalidValue(
                    f"run {run.id} has lane_revision {run.lane_revision}, later than "
                    f"{card.id}'s {card.lane_revision}"
                )
            if run.lane_revision == card.lane_revision and run.lane != card.lane:
                raise InvalidValue(
                    f"run {run.id} is in {run.lane} at {card.id}'s lane_revision "
                    f"{card.lane_revision}, but the card is in {card.lane}"
                )
            runs.append(run)
        history = RunHistory.of(tuple(runs))
        history.check_against_card(card.lane, card.lane_revision)
