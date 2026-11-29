"""The files backend: one file per board and per card, held in memory too."""

import contextlib
import errno
import hashlib
import os
import stat
from collections.abc import Callable
from functools import partial
from pathlib import Path

from kaban.comments import EMPTY_THREAD, Comment, CommentsFileChanged, CommentThread
from kaban.comments_file import (
    COMMENTS_SUFFIX,
    MAX_COMMENTS_FILE_BYTES,
    CommentsFileError,
    comment_line,
    thread_from_bytes,
)
from kaban.frontmatter import (
    FileFormatError,
    board_from_text,
    board_to_text,
    card_from_text,
    card_to_text,
)
from kaban.models import (
    CARD_ID_PATTERN,
    Board,
    BoardFolderNotEmpty,
    Card,
    CardFileChanged,
    CardIdTaken,
    StoreError,
    WorkflowFileChanged,
    card_number,
    format_card_id,
)
from kaban.runs import EMPTY_HISTORY, RunHistory, RunsFileChanged
from kaban.runs_file import RUNS_SUFFIX, runs_from_bytes, runs_to_bytes
from kaban.workflow import DEFAULT_WORKFLOW, Workflow
from kaban.workflow_file import (
    MAX_WORKFLOW_FILE_BYTES,
    workflow_from_bytes,
    workflow_to_text,
)

WORKFLOW_FILE = "workflow.yaml"

# What the store remembers of a file's bytes: their length and SHA-256. Any
# method that notices a changed file would do; this one needs no clock or inode.
type Fingerprint = tuple[int, str]


def _fingerprint(data: bytes) -> Fingerprint:
    return len(data), hashlib.sha256(data).hexdigest()


class MarkdownStore:
    """Loads every file at start, serves reads from memory, writes files on save."""

    def __init__(self, data_dir: Path) -> None:
        self._boards_dir = data_dir / "boards"
        self._boards: dict[str, Board] = {}
        self._cards: dict[str, dict[str, Card]] = {}
        # Per (board, card id): the card file as last read or written by us.
        self._fingerprints: dict[tuple[str, str], Fingerprint] = {}
        # Boards with a workflow file; every other board has the default workflow.
        self._workflows: dict[str, Workflow] = {}
        # Per board: its workflow file as last read or written by us, or None when
        # there was no file. "No file" is remembered too, so that a file a person
        # adds to a default board is not overwritten either.
        self._workflow_prints: dict[str, Fingerprint | None] = {}
        self._last_number = 0
        # Runs: per (board, card id), the card's runs, and its runs file as last
        # read or written by us. A card with neither has no runs and no file.
        self._runs: dict[tuple[str, str], RunHistory] = {}
        self._runs_prints: dict[tuple[str, str], Fingerprint] = {}

        # Comments, per (board, card id): the thread, and the comments file as
        # last read or written by us. A card without an entry has no comments and
        # had no file; a file that appears for it is not ours either.
        self._threads: dict[tuple[str, str], CommentThread] = {}
        self._comment_prints: dict[tuple[str, str], Fingerprint] = {}
        # Temporary files found at start, removed once the start has succeeded.
        self._leftovers: list[Path] = []
        try:
            data_dir.mkdir(parents=True, exist_ok=True)
            self._load()
        except OSError as error:
            raise StoreError(f"{data_dir}: {error.strerror or error}") from error

    def list_boards(self) -> list[Board]:
        return list(self._boards.values())

    def get_board(self, key: str) -> Board | None:
        return self._boards.get(key)

    def save_board(self, board: Board, workflow: Workflow | None = None) -> None:
        folder = self._boards_dir / board.key
        is_new = board.key not in self._boards
        if is_new:
            self._check_no_leftover_workflow(board.key)
        path = folder / "board.md"
        boards_dir_existed = self._boards_dir.exists()
        folder_existed = folder.exists()
        path.parent.mkdir(parents=True, exist_ok=True)
        # The workflow first: see `Store.save_board`.
        wrote_workflow = False
        try:
            if workflow is not None:
                self._write_workflow(board.key, workflow)
                wrote_workflow = True
            _replace_file(path, board_to_text(board).encode("utf-8"))
        except BaseException:
            if is_new and wrote_workflow:
                self._forget_new_workflow(board.key)
            if is_new and not folder_existed:
                _remove_empty_dir(folder)
                if not boards_dir_existed:
                    _remove_empty_dir(self._boards_dir)
            raise
        if not folder_existed:
            _sync_dir(self._boards_dir)
            if not boards_dir_existed:
                _sync_dir(self._boards_dir.parent)
        self._boards[board.key] = board
        self._cards.setdefault(board.key, {})
        self._workflow_prints.setdefault(board.key, None)

    def _check_no_leftover_workflow(self, key: str) -> None:
        """Refuse a new board whose folder already holds a `workflow.yaml`.

        That file is not ours. A board created over it would run with the
        default workflow (or its own) now, and with that file after a restart.
        """
        path = self._workflow_path(key)
        if path.exists() or path.is_symlink():
            raise BoardFolderNotEmpty(
                f"the folder of board {key} already holds a workflow.yaml the "
                "server did not write; remove it, or move it out of the way, first"
            )

    def _forget_new_workflow(self, board: str) -> None:
        """Undo `_write_workflow` for a board whose create failed after it.

        The file is ours (we just created it), so it goes too: memory and disk are
        then as they were before the create.
        """
        self._workflows.pop(board, None)
        self._workflow_prints.pop(board, None)
        self._workflow_path(board).unlink(missing_ok=True)

    def get_workflow(self, board: str) -> Workflow:
        return self._workflows.get(board, DEFAULT_WORKFLOW)

    def check_workflow_file(self, board: str) -> None:
        """Refuse if the workflow file differs from what we last read or wrote.

        As for card files, a hand edit is not picked up while the server runs, so
        writing over it would lose the person's change. A restart reads it.
        """
        path = self._workflow_path(board)
        known = self._workflow_prints.get(board)
        try:
            on_disk: Fingerprint | None = _fingerprint(_read_regular_file(path))
        except FileNotFoundError:
            on_disk = None
        except OSError as error:
            raise WorkflowFileChanged(
                f"the workflow file of board {board} cannot be read from the disk "
                f"({error.strerror or error}); it counts as changed and the server "
                "will not overwrite it"
            ) from None
        if on_disk != known:
            raise WorkflowFileChanged(
                f"the workflow file of board {board} was changed, added or removed "
                "on the disk and the server will not overwrite it; a restart picks "
                "the change up only if the file is still a valid workflow"
            )

    def save_workflow(self, board: str, workflow: Workflow) -> None:
        self.check_workflow_file(board)
        self._write_workflow(board, workflow)

    def _write_workflow(self, board: str, workflow: Workflow) -> None:
        """Write the file in one step, and remember it as ours."""
        path = self._workflow_path(board)
        data = workflow_to_text(workflow).encode("utf-8")
        if self._workflow_prints.get(board) is None:
            # No file of ours: never replace one that appeared in the meantime.
            try:
                _create_new_file(path, data)
            except FileExistsError:
                raise WorkflowFileChanged(
                    f"a workflow file for board {board} appeared on the disk and "
                    "the server will not overwrite it"
                ) from None
        else:
            _replace_file(path, data)
        self._workflow_prints[board] = _fingerprint(data)
        self._workflows[board] = workflow

    def list_cards(self, board: str, lane: str | None = None) -> list[Card]:
        cards = self._cards.get(board, {}).values()
        wanted = [card for card in cards if lane is None or card.lane == lane]
        return sorted(wanted, key=lambda card: card_number(card.id))

    def get_card(self, board: str, card_id: str) -> Card | None:
        return self._cards.get(board, {}).get(card_id)

    def next_card_id(self) -> str:
        # A file made by hand for the next id is not ours to read or replace until
        # the next start; ids only go up, so the id is skipped for good.
        while self._file_exists_for(self._last_number + 1):
            self._last_number += 1
        return format_card_id(self._last_number + 1)

    def check_card_file(self, board: str, card_id: str) -> None:
        """Refuse if the file differs from the bytes last read or written.

        A hand edit (in Obsidian, say) is not picked up while the server runs, so
        writing the in-memory card over it would lose the person's text silently.
        Only a restart reads the file again and clears the refusal.
        """
        known = self._fingerprints.get((board, card_id))
        if known is None:
            return  # a card not yet written: there is no file to protect
        try:
            on_disk = _fingerprint(_read_regular_file(self._card_path(board, card_id)))
        except FileNotFoundError:
            raise CardFileChanged(
                f"the file of {card_id} is gone from the disk and the server will "
                "not recreate it; a restart picks the change up only if the "
                "remaining files are valid card files"
            ) from None
        except OSError as error:
            # Unreadable, or not a regular file (a pipe, a directory): not what
            # we wrote either.
            raise CardFileChanged(
                f"the file of {card_id} cannot be read from the disk "
                f"({error.strerror or error}); it counts as changed and the server "
                "will not overwrite it"
            ) from None
        if on_disk != known:
            raise CardFileChanged(
                f"the file of {card_id} was changed on the disk and the server will "
                "not overwrite it; a restart picks the change up only if the file "
                "is still a valid card file"
            )

    def save_card(self, card: Card) -> None:
        self.check_card_file(card.board, card.id)
        path = self._card_path(card.board, card.id)
        path.parent.mkdir(parents=True, exist_ok=True)
        data = card_to_text(card).encode("utf-8")
        if (card.board, card.id) in self._fingerprints:
            _replace_file(path, data)
        else:
            self._create_file(path, data, card)
        self._fingerprints[card.board, card.id] = _fingerprint(data)
        self._cards.setdefault(card.board, {})[card.id] = card
        self._last_number = max(self._last_number, card_number(card.id))

    # --- Comments -------------------------------------------------------------

    def comment_thread(self, board: str, card_id: str) -> CommentThread:
        return self._threads.get((board, card_id), EMPTY_THREAD)

    def add_comment(self, board: str, card_id: str, comment: Comment) -> CommentThread:
        """Add one comment by writing the whole file anew, in one step.

        The thread's rules are applied first; then a comments file that differs
        from what we last read or wrote is refused (`CommentsFileChanged`), and
        nothing is written. The card's own file is never touched.
        """
        key = (board, card_id)
        thread = self.comment_thread(board, card_id).added(comment)
        # A card whose own file a person changed or removed gets no comments either: the
        # comments file would belong to no card at the next start.
        self.check_card_file(board, card_id)
        path = self._comments_path(board, card_id)
        old = self._check_comments_file(board, card_id)
        data = (old or b"") + comment_line(comment)
        if old is None:
            # No file of ours: never replace one that appeared in the meantime.
            try:
                _create_new_file(path, data)
            except FileExistsError:
                raise CommentsFileChanged(
                    f"a comments file for {card_id} appeared on the disk and the "
                    "server will not overwrite it"
                ) from None
        else:
            _replace_file(path, data)
        self._comment_prints[key] = _fingerprint(data)
        self._threads[key] = thread
        return thread

    def _check_comments_file(self, board: str, card_id: str) -> bytes | None:
        """The file's bytes if it is as we left it (None: no file, as we left it).

        Otherwise `CommentsFileChanged`: changed, deleted, not a regular file, or
        a file for a card we hold no comments file for.
        """
        known = self._comment_prints.get((board, card_id))
        try:
            data: bytes | None = _read_regular_file(self._comments_path(board, card_id))
        except FileNotFoundError:
            data = None
        except OSError as error:
            raise CommentsFileChanged(
                f"the comments file of {card_id} cannot be read from the disk "
                f"({error.strerror or error}); it counts as changed and the server "
                "will not overwrite it"
            ) from None
        if (None if data is None else _fingerprint(data)) != known:
            raise CommentsFileChanged(
                f"the comments file of {card_id} was changed, added or removed on "
                "the disk and the server will not overwrite it; a restart picks "
                "the change up only if the file is still a valid comments file"
            )
        return data

    def _comments_path(self, board: str, card_id: str) -> Path:
        return self._boards_dir / board / "cards" / f"{card_id}{COMMENTS_SUFFIX}"

    def _load_comments(self, board: str, cards_dir: Path) -> None:
        """Read every `<card-id>.comments.jsonl`; any fault names the file."""
        for path in sorted(cards_dir.glob(f"*{COMMENTS_SUFFIX}")):
            card_id = path.name.removesuffix(COMMENTS_SUFFIX)
            if _hidden(path):
                continue
            if CARD_ID_PATTERN.fullmatch(card_id) is None:
                raise FileFormatError(
                    f"{path}: a comments file whose name does not begin with a card "
                    "id, so it belongs to no card"
                )
            if card_id not in self._cards[board]:
                raise FileFormatError(
                    f"{path}: a comments file for {card_id}, which has no card file "
                    "in the same folder"
                )
            # At most one byte more than the limit is read: a huge file is refused
            # without being held in memory.
            thread, fingerprint = _read_bytes(
                path, _parse_comments, max_bytes=MAX_COMMENTS_FILE_BYTES
            )
            self._threads[board, card_id] = thread
            self._comment_prints[board, card_id] = fingerprint

    # --- Card files ------------------------------------------------------------

    def _create_file(self, path: Path, data: bytes, card: Card) -> None:
        """Write a new card's file, failing if one is already there."""
        try:
            _create_new_file(path, data)
        except FileExistsError:
            self._last_number = max(self._last_number, card_number(card.id))
            raise CardIdTaken(f"the file of {card.id} already exists") from None

    def _file_exists_for(self, number: int) -> bool:
        name = f"{format_card_id(number)}.md"
        return any(
            (self._boards_dir / board / "cards" / name).exists()
            for board in self._boards
        )

    # Runs

    def get_runs(self, board: str, card_id: str) -> RunHistory:
        return self._runs.get((board, card_id), EMPTY_HISTORY)

    def check_runs_file(self, board: str, card_id: str) -> None:
        """Refuse if the runs file differs from what we last read or wrote.

        "No file" is remembered too, so a file a person makes for a card that
        has no runs is not overwritten either.
        """
        known = self._runs_prints.get((board, card_id))
        try:
            on_disk: Fingerprint | None = _fingerprint(
                _read_regular_file(self._runs_path(board, card_id))
            )
        except FileNotFoundError:
            on_disk = None
        except OSError as error:
            raise RunsFileChanged(
                f"the runs file of {card_id} cannot be read from the disk "
                f"({error.strerror or error}); it counts as changed and the server "
                "will not overwrite it"
            ) from None
        if on_disk != known:
            raise RunsFileChanged(
                f"the runs file of {card_id} was changed, added or removed on the "
                "disk and the server will not overwrite it; a restart picks the "
                "change up only if the file is still a valid runs file"
            )

    def save_runs(self, board: str, card_id: str, history: RunHistory) -> None:
        """Replace the card's runs file in one step (create it on the first
        claim), never over a file changed from outside."""
        self.check_runs_file(board, card_id)
        path = self._runs_path(board, card_id)
        data = runs_to_bytes(history)
        if (board, card_id) in self._runs_prints:
            _replace_file(path, data)
        else:
            try:
                _create_new_file(path, data)
            except FileExistsError:
                raise RunsFileChanged(
                    f"a runs file for {card_id} appeared on the disk and the "
                    "server will not overwrite it"
                ) from None
        self._runs_prints[board, card_id] = _fingerprint(data)
        self._runs[board, card_id] = history

    def _runs_path(self, board: str, card_id: str) -> Path:
        return self._boards_dir / board / "cards" / f"{card_id}{RUNS_SUFFIX}"

    def _load_runs(self, board: str, cards_dir: Path) -> None:
        """Read every `<card-id>.runs.jsonl` of a board, after its cards."""
        self._leftovers.extend(cards_dir.glob(f".task-*{RUNS_SUFFIX}.tmp"))
        for path in sorted(cards_dir.glob(f"*{RUNS_SUFFIX}")):
            card_id = path.name.removesuffix(RUNS_SUFFIX)
            if _hidden(path) or CARD_ID_PATTERN.fullmatch(card_id) is None:
                continue
            card = self._cards[board].get(card_id)
            if card is None:
                raise FileFormatError(
                    f"{path}: there is no card {card_id} on board {board} for it"
                )
            history, fingerprint = _read_bytes(path, partial(_parse_runs, card))
            self._runs[board, card_id] = history
            self._runs_prints[board, card_id] = fingerprint

    def _workflow_path(self, board: str) -> Path:
        return self._boards_dir / board / WORKFLOW_FILE

    def _card_path(self, board: str, card_id: str) -> Path:
        return self._boards_dir / board / "cards" / f"{card_id}.md"

    def _load(self) -> None:
        if not self._boards_dir.is_dir():
            return
        for board_dir in sorted(self._boards_dir.iterdir()):
            if board_dir.is_dir() and not _hidden(board_dir):
                self._load_board(board_dir)
        # Every file loaded: only now is anything changed on the disk, so a start
        # refused for any reason leaves the data directory exactly as it was.
        for leftover in self._leftovers:
            leftover.unlink(missing_ok=True)

    def _load_board(self, board_dir: Path) -> None:
        board_path = board_dir / "board.md"
        board = _read(board_path, board_from_text)
        if board.key != board_dir.name:
            raise FileFormatError(f"{board_path}: key is not the folder name")
        workflow = self._load_workflow(board.key, board_dir / WORKFLOW_FILE)
        self._boards[board.key] = board
        self._cards[board.key] = {}
        # Temporary names left by a crash in the middle of a write. They are
        # removed only once the whole start succeeds (see `_load`).
        self._leftovers.extend((board_dir / "cards").glob(".task-*.md.tmp"))
        self._leftovers.extend(
            (board_dir / "cards").glob(f".task-*{COMMENTS_SUFFIX}.tmp")
        )
        self._leftovers.append(board_dir / f".{WORKFLOW_FILE}.tmp")
        self._leftovers.append(board_dir / ".board.md.tmp")
        for card_path in sorted((board_dir / "cards").glob("*.md")):
            if _hidden(card_path):
                continue
            card, fingerprint = _read_card(card_path)
            if card.board != board.key or card.id != card_path.stem:
                raise FileFormatError(f"{card_path}: board or id does not match")
            # Only the current lane: a previous lane may be one a replacement
            # removed (it was empty then), and the card still loads.
            if not workflow.has_lane(card.lane):
                raise FileFormatError(
                    f"{card_path}: lane {card.lane} is not a lane of the workflow "
                    f"of board {board.key}"
                )
            self._fingerprints[board.key, card.id] = fingerprint
            self._cards[board.key][card.id] = card
            self._last_number = max(self._last_number, card_number(card.id))
        self._load_comments(board.key, board_dir / "cards")
        self._load_runs(board.key, board_dir / "cards")

    def _load_workflow(self, board: str, path: Path) -> Workflow:
        """The board's workflow file if there is one, else the default.

        Anything at that path counts as a file: a dangling link or a folder
        there is an error, not "no workflow".
        """
        if not path.exists() and not path.is_symlink():
            self._workflow_prints[board] = None
            return DEFAULT_WORKFLOW
        workflow, fingerprint = _read_bytes(
            path,
            lambda data: (workflow_from_bytes(data), _fingerprint(data)),
            max_bytes=MAX_WORKFLOW_FILE_BYTES,
        )
        self._workflows[board] = workflow
        self._workflow_prints[board] = fingerprint
        return workflow


def _write_temporary(path: Path) -> Path:
    """The hidden temporary name next to `path`, free of anything left behind.

    A leftover name (after a crash) is removed first and the new one is created
    exclusively: writing through an old name could be writing into the card's own
    file, if the leftover is a hard link of it.
    """
    temporary = path.with_name(f".{path.name}.tmp")
    temporary.unlink(missing_ok=True)
    return temporary


def _write_and_sync(temporary: Path, data: bytes) -> None:
    with temporary.open("xb") as handle:
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())


def _sync_dir(directory: Path) -> None:
    """Flush directory entries to disk, ignoring filesystems that refuse dir fsync."""
    try:
        descriptor = os.open(directory, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(descriptor)
    except OSError:
        pass
    finally:
        os.close(descriptor)


def _remove_empty_dir(directory: Path) -> None:
    """Remove an empty directory left by a failed create; ignore if non-empty."""
    with contextlib.suppress(OSError):
        directory.rmdir()


def _replace_file(path: Path, data: bytes) -> None:
    """Write a file so that a crash leaves the old one or the new one, never half.

    The bytes go to a hidden temporary file in the same folder (the loader skips
    hidden names), are flushed to the disk, and then replace the file in one step.
    """
    temporary = _write_temporary(path)
    try:
        _write_and_sync(temporary, data)
        os.replace(temporary, path)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise
    _sync_dir(path.parent)


def _create_new_file(path: Path, data: bytes) -> None:
    """Create a file with these bytes, never over a file that exists.

    The bytes go to a hidden temporary file first. A hard link then gives them the
    real name in one step and fails if that name exists, which `os.replace` would
    not (it would overwrite a file that appeared in the meantime). On a filesystem
    that cannot link, the real name is created exclusively and written directly:
    an existing file is still never overwritten, but a crash can leave it short.
    """
    temporary = _write_temporary(path)
    try:
        _write_and_sync(temporary, data)
        try:
            os.link(temporary, path)
        except FileExistsError:
            raise
        except OSError:  # links not supported or not permitted here
            with path.open("xb") as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
    finally:
        temporary.unlink(missing_ok=True)
    _sync_dir(path.parent)


def _read_regular_file(path: Path, max_bytes: int | None = None) -> bytes:
    """Read a file's bytes, never blocking: a pipe or a directory is refused.

    With `max_bytes`, at most one byte more than that is read, enough for the
    caller to see that the file is too large without reading all of it.

    Opening a named pipe for reading would wait for a writer, and the server holds
    its writer lock while it reads. `O_NONBLOCK` returns at once, and the type is
    checked on the open file, so a swap between check and read cannot slip by.
    """
    descriptor = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
    try:
        if not stat.S_ISREG(os.fstat(descriptor).st_mode):
            raise OSError(errno.EINVAL, "not a regular file")
        with os.fdopen(descriptor, "rb", closefd=False) as handle:
            return handle.read(-1 if max_bytes is None else max_bytes + 1)
    finally:
        os.close(descriptor)


def _hidden(path: Path) -> bool:
    """Names starting with a dot (Obsidian, Finder, editors) are never ours."""
    return path.name.startswith(".")


def _read[T](path: Path, parse: Callable[[str], T]) -> T:
    """Read and parse one file; any problem names the file."""
    return _read_bytes(path, lambda data: parse(data.decode("utf-8")))


def _read_card(path: Path) -> tuple[Card, Fingerprint]:
    """Read one card file, with the fingerprint of the bytes that were parsed."""
    return _read_bytes(
        path, lambda data: (card_from_text(data.decode("utf-8")), _fingerprint(data))
    )


def _parse_runs(card: Card, data: bytes) -> tuple[RunHistory, Fingerprint]:
    """A card's runs file, judged against the card it belongs to."""
    history = runs_from_bytes(
        data,
        board=card.board,
        card=card.id,
        lane=card.lane,
        lane_revision=card.lane_revision,
    )
    return history, _fingerprint(data)


def _parse_comments(data: bytes) -> tuple[CommentThread, Fingerprint]:
    if len(data) > MAX_COMMENTS_FILE_BYTES:
        raise FileFormatError(
            f"larger than {MAX_COMMENTS_FILE_BYTES} bytes, the most a comments file "
            "may be"
        )
    try:
        return thread_from_bytes(data), _fingerprint(data)
    except CommentsFileError as error:
        raise FileFormatError(str(error)) from None


def _read_bytes[T](
    path: Path, parse: Callable[[bytes], T], max_bytes: int | None = None
) -> T:
    try:
        return parse(_read_regular_file(path, max_bytes))
    except (OSError, UnicodeDecodeError) as error:
        raise FileFormatError(f"{path}: cannot read: {error}") from error
    except FileFormatError as error:
        raise FileFormatError(f"{path}: {error}") from error
