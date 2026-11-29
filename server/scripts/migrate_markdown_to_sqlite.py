#!/usr/bin/env python3
"""Migrate a legacy Markdown Kaban data directory to SQLite (`kaban.db`).

Reads `<source>/boards/<key>/{board.md,workflow.yaml,cards/*.md,
cards/*.comments.jsonl,cards/*.runs.jsonl}` and writes `<dest>/kaban.db`
through `SqliteStore`, preserving exact card IDs, `next_card_seq`, revisions,
lane history, comments, runs, and workflows.

Usage:
    python scripts/migrate_markdown_to_sqlite.py <source_dir> <dest_dir>
    python scripts/migrate_markdown_to_sqlite.py <source_dir> <dest_dir> --dry-run
    python scripts/migrate_markdown_to_sqlite.py <source_dir> <dest_dir> --force
"""

from __future__ import annotations

import argparse
import contextlib
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from kaban.comments import (
    EMPTY_THREAD,
    CommentsFull,
    CommentThread,
    QuestionAnswered,
    parse_comment,
)
from kaban.models import (
    CARD_ID_PATTERN,
    Board,
    Card,
    InvalidValue,
    StoreError,
    card_number,
    check_timestamp,
)
from kaban.runs import MAX_RUNS, Run, RunHistory, parse_run, run_number
from kaban.sqlite_store import DB_FILE, SqliteStore
from kaban.workflow import DEFAULT_WORKFLOW, Workflow, parse_workflow

WORKFLOW_FILE = "workflow.yaml"
COMMENTS_SUFFIX = ".comments.jsonl"
RUNS_SUFFIX = ".runs.jsonl"
MAX_FRONTMATTER_BYTES = 2_097_152
MAX_FRONTMATTER_LINES = 100_000
MAX_FRONTMATTER_DEPTH = 8
MAX_WORKFLOW_FILE_BYTES = 262_144
MAX_COMMENTS_FILE_BYTES = 33_554_432


class MigrationError(Exception):
    """Raised when the source Markdown data or destination DB cannot be migrated."""


@dataclass(frozen=True)
class MigrationSummary:
    boards: int
    workflows: int
    cards: int
    comments: int
    runs: int
    next_card_seq: int
    dry_run: bool


@dataclass(frozen=True)
class _LoadedBoard:
    board: Board
    workflow: Workflow | None
    cards: tuple[Card, ...]
    comments: dict[str, CommentThread]
    runs: dict[str, RunHistory]


class _RepeatedKey(ValueError):
    pass


def _no_repeated_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    if len({key for key, _ in pairs}) != len(pairs):
        raise _RepeatedKey("repeated JSON key")
    return dict(pairs)


def _refuse_constant(name: str) -> object:
    raise ValueError(f"{name} is not a JSON number")


def _hidden(path: Path) -> bool:
    return path.name.startswith(".")


def _check_yaml_safety(text: str, label: str) -> None:
    depth = 0
    documents = 0
    try:
        for event in yaml.parse(text, Loader=yaml.SafeLoader):
            if isinstance(event, yaml.DocumentStartEvent):
                documents += 1
                if documents > 1:
                    raise MigrationError(f"{label}: must hold one YAML document")
            elif isinstance(event, yaml.AliasEvent):
                raise MigrationError(f"{label}: must not contain YAML aliases")
            elif isinstance(event, yaml.NodeEvent) and event.anchor is not None:
                raise MigrationError(f"{label}: must not contain YAML anchors")
            elif isinstance(event, yaml.CollectionStartEvent):
                depth += 1
                if depth > MAX_FRONTMATTER_DEPTH:
                    raise MigrationError(
                        f"{label}: nested more than {MAX_FRONTMATTER_DEPTH} levels deep"
                    )
            elif isinstance(event, yaml.CollectionEndEvent):
                depth -= 1
    except yaml.YAMLError as error:
        raise MigrationError(f"{label}: invalid YAML: {error}") from error


def _split_frontmatter(path: Path) -> tuple[dict[str, Any], str]:
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        raise MigrationError(f"{path}: cannot read: {error}") from error

    lines = text.split("\n", MAX_FRONTMATTER_LINES + 2)
    if not lines or lines[0] != "---":
        raise MigrationError(f"{path}: file does not start with ---")
    try:
        end = lines.index("---", 1)
    except ValueError:
        raise MigrationError(f"{path}: frontmatter has no closing ---") from None
    if end - 1 > MAX_FRONTMATTER_LINES:
        raise MigrationError(
            f"{path}: frontmatter exceeds {MAX_FRONTMATTER_LINES} lines"
        )
    frontmatter = "\n".join(lines[1:end])
    if len(frontmatter.encode("utf-8", errors="surrogatepass")) > MAX_FRONTMATTER_BYTES:
        raise MigrationError(
            f"{path}: frontmatter exceeds {MAX_FRONTMATTER_BYTES} bytes"
        )
    _check_yaml_safety(frontmatter, str(path))
    try:
        data = yaml.safe_load(frontmatter)
    except (yaml.YAMLError, ValueError) as error:
        raise MigrationError(f"{path}: invalid YAML: {error}") from error
    if not isinstance(data, dict):
        raise MigrationError(f"{path}: frontmatter is not a mapping")
    body = "\n".join(lines[end + 1 :])
    body = body.removeprefix("\n").removesuffix("\n")
    return data, body


def _required_str(data: dict[str, Any], key: str, path: Path) -> str:
    value = data.pop(key, None)
    if not isinstance(value, str):
        raise MigrationError(f"{path}: {key} must be a string")
    return value


def _optional_str(data: dict[str, Any], key: str, path: Path) -> str | None:
    if key not in data:
        return None
    return _required_str(data, key, path)


def _required_int(data: dict[str, Any], key: str, path: Path) -> int:
    value = data.pop(key, None)
    if isinstance(value, bool) or not isinstance(value, int):
        raise MigrationError(f"{path}: {key} must be an integer")
    return value


def _optional_int(data: dict[str, Any], key: str, path: Path) -> int | None:
    if key not in data:
        return None
    return _required_int(data, key, path)


def _optional_number(data: dict[str, Any], key: str, path: Path) -> float | None:
    if key not in data:
        return None
    value = data.pop(key)
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise MigrationError(f"{path}: {key} must be a number")
    try:
        return float(value)
    except OverflowError:
        raise MigrationError(f"{path}: {key} is too large") from None


def _refuse_leftovers(data: dict[str, Any], path: Path) -> None:
    if data:
        unknown = ", ".join(sorted(map(str, data)))
        raise MigrationError(f"{path}: unknown keys: {unknown}")


def _read_board(path: Path) -> Board:
    data, _ = _split_frontmatter(path)
    try:
        board = Board(
            key=_required_str(data, "key", path),
            name=_required_str(data, "name", path),
            created=_required_str(data, "created", path),
        )
    except InvalidValue as error:
        raise MigrationError(f"{path}: {error}") from error
    _refuse_leftovers(data, path)
    return board


def _read_workflow(path: Path) -> Workflow:
    try:
        raw = path.read_bytes()
    except OSError as error:
        raise MigrationError(f"{path}: cannot read: {error}") from error
    if len(raw) > MAX_WORKFLOW_FILE_BYTES:
        raise MigrationError(f"{path}: exceeds {MAX_WORKFLOW_FILE_BYTES} bytes")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as error:
        raise MigrationError(f"{path}: not valid UTF-8: {error}") from error
    _check_yaml_safety(text, str(path))
    try:
        data = yaml.safe_load(text)
    except (yaml.YAMLError, ValueError) as error:
        raise MigrationError(f"{path}: invalid YAML: {error}") from error
    try:
        return parse_workflow(data)
    except InvalidValue as error:
        raise MigrationError(f"{path}: {error}") from error


def _read_card(path: Path) -> Card:
    data, body = _split_frontmatter(path)
    depends_on = data.pop("depends_on", [])
    if not isinstance(depends_on, list) or not all(
        isinstance(item, str) for item in depends_on
    ):
        raise MigrationError(f"{path}: depends_on must be a list of strings")

    revision = _required_int(data, "revision", path)
    stored_lane_rev = _optional_int(data, "lane_revision", path)
    lane_revision = revision if stored_lane_rev is None else stored_lane_rev
    lane_entered = _optional_str(data, "lane_entered", path)
    if lane_entered is not None:
        try:
            check_timestamp("lane_entered", lane_entered)
        except InvalidValue as error:
            raise MigrationError(f"{path}: {error}") from error
    try:
        card = Card(
            id=_required_str(data, "id", path),
            board=_required_str(data, "board", path),
            title=_required_str(data, "title", path),
            lane=_required_str(data, "lane", path),
            type=_optional_str(data, "type", path),
            goal=_optional_str(data, "goal", path),
            impact=_optional_int(data, "impact", path),
            urgency=_optional_int(data, "urgency", path),
            source=_optional_str(data, "source", path),
            repo=_optional_str(data, "repo", path),
            change=_optional_str(data, "change", path),
            depends_on=tuple(depends_on),
            ai_budget_usd=_optional_number(data, "ai_budget_usd", path),
            external_ref=_optional_str(data, "external_ref", path),
            revision=revision,
            lane_revision=lane_revision,
            previous_lane=_optional_str(data, "previous_lane", path),
            created=_required_str(data, "created", path),
            updated=_required_str(data, "updated", path),
            lane_entered=lane_entered or "",
            body=body,
        )
    except InvalidValue as error:
        raise MigrationError(f"{path}: {error}") from error
    _refuse_leftovers(data, path)
    return card


def _read_comments(path: Path) -> CommentThread:
    try:
        raw = path.read_bytes()
    except OSError as error:
        raise MigrationError(f"{path}: cannot read: {error}") from error
    if len(raw) > MAX_COMMENTS_FILE_BYTES:
        raise MigrationError(f"{path}: exceeds {MAX_COMMENTS_FILE_BYTES} bytes")
    if not raw:
        return EMPTY_THREAD
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as error:
        raise MigrationError(f"{path}: not valid UTF-8: {error}") from error
    if not text.endswith("\n"):
        raise MigrationError(f"{path}: last line does not end with a newline")

    thread = EMPTY_THREAD
    for line_no, line in enumerate(text[:-1].split("\n"), start=1):
        try:
            obj = json.loads(line, object_pairs_hook=_no_repeated_keys)
            comment = parse_comment(obj)
            thread = thread.added(comment)
        except (
            _RepeatedKey,
            ValueError,
            RecursionError,
            InvalidValue,
            QuestionAnswered,
            CommentsFull,
        ) as error:
            raise MigrationError(f"{path}:{line_no}: {error}") from error
    return thread


def _read_runs(path: Path, card: Card) -> RunHistory:
    try:
        raw = path.read_bytes()
    except OSError as error:
        raise MigrationError(f"{path}: cannot read: {error}") from error
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as error:
        raise MigrationError(f"{path}: not valid UTF-8: {error}") from error
    if text and not text.endswith("\n"):
        raise MigrationError(f"{path}: last line does not end with a newline")
    lines = text.split("\n")[:-1] if text else []
    if len(lines) > MAX_RUNS:
        raise MigrationError(f"{path}: holds more than {MAX_RUNS} runs")

    runs: list[Run] = []
    visits: dict[int, str] = {}
    for line_no, line in enumerate(lines, start=1):
        try:
            obj = json.loads(
                line,
                object_pairs_hook=_no_repeated_keys,
                parse_constant=_refuse_constant,
            )
            run = parse_run(obj)
        except (_RepeatedKey, ValueError, RecursionError, InvalidValue) as error:
            raise MigrationError(f"{path}:{line_no}: {error}") from error
        if (run.board, run.card) != (card.board, card.id):
            raise MigrationError(
                f"{path}:{line_no}: run belongs to {run.board}/{run.card}, "
                f"expected {card.board}/{card.id}"
            )
        if runs and run_number(run.id) <= run_number(runs[-1].id):
            raise MigrationError(
                f"{path}:{line_no}: run ids must increase ({run.id} after "
                f"{runs[-1].id})"
            )
        if run.lane_revision in visits:
            raise MigrationError(
                f"{path}:{line_no}: duplicate lane_revision {run.lane_revision}"
            )
        if run.lane_revision > card.lane_revision:
            raise MigrationError(
                f"{path}:{line_no}: run lane_revision {run.lane_revision} exceeds "
                f"card lane_revision {card.lane_revision}"
            )
        if run.lane_revision == card.lane_revision and run.lane != card.lane:
            raise MigrationError(
                f"{path}:{line_no}: run lane {run.lane} does not match card lane "
                f"{card.lane} at lane_revision {card.lane_revision}"
            )
        visits[run.lane_revision] = run.id
        runs.append(run)

    try:
        history = RunHistory.of(tuple(runs))
        history.check_against_card(card.lane, card.lane_revision)
    except InvalidValue as error:
        raise MigrationError(f"{path}: {error}") from error
    return history


def _load_markdown_source(source_dir: Path) -> tuple[list[_LoadedBoard], int]:
    if not source_dir.is_dir():
        raise MigrationError(f"source directory does not exist: {source_dir}")
    boards_dir = source_dir / "boards"
    if not boards_dir.is_dir():
        return [], 1

    loaded: list[_LoadedBoard] = []
    max_card_seq = 0
    for board_dir in sorted(boards_dir.iterdir()):
        if not board_dir.is_dir() or _hidden(board_dir):
            continue
        board_path = board_dir / "board.md"
        board = _read_board(board_path)
        if board.key != board_dir.name:
            raise MigrationError(
                f"{board_path}: key {board.key!r} does not match folder "
                f"{board_dir.name!r}"
            )

        workflow_path = board_dir / WORKFLOW_FILE
        workflow: Workflow | None = None
        if workflow_path.exists() or workflow_path.is_symlink():
            workflow = _read_workflow(workflow_path)
        active_workflow = workflow or DEFAULT_WORKFLOW

        cards_dir = board_dir / "cards"
        cards_by_id: dict[str, Card] = {}
        if cards_dir.is_dir():
            for card_path in sorted(cards_dir.glob("*.md")):
                if _hidden(card_path):
                    continue
                card = _read_card(card_path)
                if card.board != board.key or card.id != card_path.stem:
                    raise MigrationError(
                        f"{card_path}: board/id ({card.board}/{card.id}) does not "
                        f"match {board.key}/{card_path.stem}"
                    )
                if not active_workflow.has_lane(card.lane):
                    raise MigrationError(
                        f"{card_path}: lane {card.lane!r} is not in workflow of "
                        f"board {board.key!r}"
                    )
                cards_by_id[card.id] = card
                max_card_seq = max(max_card_seq, card_number(card.id))

        comments_by_card: dict[str, CommentThread] = {}
        runs_by_card: dict[str, RunHistory] = {}
        if cards_dir.is_dir():
            for path in sorted(cards_dir.glob(f"*{COMMENTS_SUFFIX}")):
                if _hidden(path):
                    continue
                card_id = path.name.removesuffix(COMMENTS_SUFFIX)
                if CARD_ID_PATTERN.fullmatch(card_id) is None:
                    raise MigrationError(
                        f"{path}: comments file name does not start with a card id"
                    )
                if card_id not in cards_by_id:
                    raise MigrationError(
                        f"{path}: comments file for missing card {card_id}"
                    )
                comments_by_card[card_id] = _read_comments(path)

            for path in sorted(cards_dir.glob(f"*{RUNS_SUFFIX}")):
                if _hidden(path):
                    continue
                card_id = path.name.removesuffix(RUNS_SUFFIX)
                if CARD_ID_PATTERN.fullmatch(card_id) is None:
                    continue
                card_obj = cards_by_id.get(card_id)
                if card_obj is None:
                    raise MigrationError(
                        f"{path}: runs file for missing card {card_id}"
                    )
                runs_by_card[card_id] = _read_runs(path, card_obj)

        ordered_cards = tuple(
            sorted(cards_by_id.values(), key=lambda c: card_number(c.id))
        )
        loaded.append(
            _LoadedBoard(
                board=board,
                workflow=workflow,
                cards=ordered_cards,
                comments=comments_by_card,
                runs=runs_by_card,
            )
        )

    return loaded, max_card_seq + 1


def _prepare_destination(dest_dir: Path, *, force: bool) -> None:
    db_path = dest_dir / DB_FILE
    if not db_path.exists() and not db_path.is_symlink():
        return
    if force:
        for suffix in ("", "-wal", "-shm"):
            with contextlib.suppress(OSError):
                Path(f"{db_path}{suffix}").unlink(missing_ok=True)
        return

    # Without --force, allow migrating only into an empty valid kaban.db.
    try:
        with SqliteStore(dest_dir) as existing:
            boards = existing.list_boards()
            if boards:
                raise MigrationError(
                    f"destination database already contains {len(boards)} board(s): "
                    f"{db_path} (pass --force to overwrite)"
                )
    except StoreError as error:
        raise MigrationError(
            f"destination database already exists and cannot be overwritten "
            f"without --force: {db_path} ({error})"
        ) from error


def migrate(
    source_dir: Path,
    dest_dir: Path,
    *,
    dry_run: bool = False,
    force: bool = False,
) -> MigrationSummary:
    """Migrate a Markdown data directory to SQLite and return counts."""
    loaded_boards, next_card_seq = _load_markdown_source(source_dir)

    board_count = len(loaded_boards)
    workflow_count = sum(1 for item in loaded_boards if item.workflow is not None)
    card_count = sum(len(item.cards) for item in loaded_boards)
    comment_count = sum(
        thread.count for item in loaded_boards for thread in item.comments.values()
    )
    run_count = sum(
        len(history.runs) for item in loaded_boards for history in item.runs.values()
    )

    if dry_run:
        return MigrationSummary(
            boards=board_count,
            workflows=workflow_count,
            cards=card_count,
            comments=comment_count,
            runs=run_count,
            next_card_seq=next_card_seq,
            dry_run=True,
        )

    _prepare_destination(dest_dir, force=force)
    try:
        with SqliteStore(dest_dir) as store, store.transaction():
            for item in loaded_boards:
                store.save_board(item.board, workflow=item.workflow)
                for card in item.cards:
                    store.save_card(card)
                for card_id, thread in item.comments.items():
                    for comment in thread.comments:
                        store.add_comment(item.board.key, card_id, comment)
                for card_id, history in item.runs.items():
                    if history.runs:
                        store.save_runs(item.board.key, card_id, history)
    except StoreError as error:
        raise MigrationError(str(error)) from error

    return MigrationSummary(
        boards=board_count,
        workflows=workflow_count,
        cards=card_count,
        comments=comment_count,
        runs=run_count,
        next_card_seq=next_card_seq,
        dry_run=False,
    )


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Migrate a legacy Markdown Kaban data directory to SQLite (kaban.db)."
        )
    )
    parser.add_argument(
        "source",
        type=Path,
        help="Legacy Markdown KABAN_DATA_DIR (containing boards/).",
    )
    parser.add_argument(
        "dest",
        type=Path,
        help="Destination directory where kaban.db will be written.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate source data and print counts without writing kaban.db.",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Overwrite an existing non-empty destination kaban.db.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    try:
        summary = migrate(
            args.source,
            args.dest,
            dry_run=args.dry_run,
            force=args.force,
        )
    except MigrationError as error:
        print(f"migration failed: {error}", file=sys.stderr)
        return 1

    prefix = "Dry run" if summary.dry_run else "Migrated"
    print(
        f"{prefix}: {summary.boards} board(s) "
        f"({summary.workflows} custom workflow(s)), "
        f"{summary.cards} card(s), {summary.comments} comment(s), "
        f"{summary.runs} run(s); next_card_seq={summary.next_card_seq}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
