"""The files backend: one file per board and per card, held in memory too."""

import errno
import hashlib
import os
import stat
from collections.abc import Callable
from pathlib import Path

from kaban.frontmatter import (
    FileFormatError,
    board_from_text,
    board_to_text,
    card_from_text,
    card_to_text,
)
from kaban.models import (
    Board,
    Card,
    CardFileChanged,
    CardIdTaken,
    StoreError,
    card_number,
    format_card_id,
)

# What the store remembers of a card file's bytes: their length and SHA-256. Any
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
        self._last_number = 0
        try:
            data_dir.mkdir(parents=True, exist_ok=True)
            self._load()
        except OSError as error:
            raise StoreError(f"{data_dir}: {error.strerror or error}") from error

    def list_boards(self) -> list[Board]:
        return list(self._boards.values())

    def get_board(self, key: str) -> Board | None:
        return self._boards.get(key)

    def save_board(self, board: Board) -> None:
        path = self._boards_dir / board.key / "board.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(board_to_text(board), encoding="utf-8", newline="")
        self._boards[board.key] = board
        self._cards.setdefault(board.key, {})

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

    def _card_path(self, board: str, card_id: str) -> Path:
        return self._boards_dir / board / "cards" / f"{card_id}.md"

    def _load(self) -> None:
        if not self._boards_dir.is_dir():
            return
        for board_dir in sorted(self._boards_dir.iterdir()):
            if board_dir.is_dir() and not _hidden(board_dir):
                self._load_board(board_dir)

    def _load_board(self, board_dir: Path) -> None:
        board_path = board_dir / "board.md"
        board = _read(board_path, board_from_text)
        if board.key != board_dir.name:
            raise FileFormatError(f"{board_path}: key is not the folder name")
        self._boards[board.key] = board
        self._cards[board.key] = {}
        # Temporary names left by a crash in the middle of a write.
        for leftover in (board_dir / "cards").glob(".task-*.md.tmp"):
            leftover.unlink(missing_ok=True)
        for card_path in sorted((board_dir / "cards").glob("*.md")):
            if _hidden(card_path):
                continue
            card, fingerprint = _read_card(card_path)
            if card.board != board.key or card.id != card_path.stem:
                raise FileFormatError(f"{card_path}: board or id does not match")
            self._fingerprints[board.key, card.id] = fingerprint
            self._cards[board.key][card.id] = card
            self._last_number = max(self._last_number, card_number(card.id))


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


def _read_regular_file(path: Path) -> bytes:
    """Read a file's bytes, never blocking: a pipe or a directory is refused.

    Opening a named pipe for reading would wait for a writer, and the server holds
    its writer lock while it reads. `O_NONBLOCK` returns at once, and the type is
    checked on the open file, so a swap between check and read cannot slip by.
    """
    descriptor = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
    try:
        if not stat.S_ISREG(os.fstat(descriptor).st_mode):
            raise OSError(errno.EINVAL, "not a regular file")
        with os.fdopen(descriptor, "rb", closefd=False) as handle:
            return handle.read()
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


def _read_bytes[T](path: Path, parse: Callable[[bytes], T]) -> T:
    try:
        return parse(_read_regular_file(path))
    except (OSError, UnicodeDecodeError) as error:
        raise FileFormatError(f"{path}: cannot read: {error}") from error
    except FileFormatError as error:
        raise FileFormatError(f"{path}: {error}") from error
