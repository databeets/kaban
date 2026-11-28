"""The files backend: one file per board and per card, held in memory too."""

from collections.abc import Callable
from pathlib import Path

from kaban.frontmatter import (
    FileFormatError,
    board_from_text,
    board_to_text,
    card_from_text,
    card_to_text,
)
from kaban.models import Board, Card, StoreError, card_number, format_card_id


class MarkdownStore:
    """Loads every file at start, serves reads from memory, writes files on save."""

    def __init__(self, data_dir: Path) -> None:
        self._boards_dir = data_dir / "boards"
        self._boards: dict[str, Board] = {}
        self._cards: dict[str, dict[str, Card]] = {}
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
        return format_card_id(self._last_number + 1)

    def save_card(self, card: Card) -> None:
        path = self._boards_dir / card.board / "cards" / f"{card.id}.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(card_to_text(card), encoding="utf-8", newline="")
        self._cards.setdefault(card.board, {})[card.id] = card
        self._last_number = max(self._last_number, card_number(card.id))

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
        for card_path in sorted((board_dir / "cards").glob("*.md")):
            if _hidden(card_path):
                continue
            card = _read(card_path, card_from_text)
            if card.board != board.key or card.id != card_path.stem:
                raise FileFormatError(f"{card_path}: board or id does not match")
            self._cards[board.key][card.id] = card
            self._last_number = max(self._last_number, card_number(card.id))


def _hidden(path: Path) -> bool:
    """Names starting with a dot (Obsidian, Finder, editors) are never ours."""
    return path.name.startswith(".")


def _read[T](path: Path, parse: Callable[[str], T]) -> T:
    """Read and parse one file; any problem names the file."""
    try:
        return parse(path.read_text(encoding="utf-8", newline=""))
    except (OSError, UnicodeDecodeError) as error:
        raise FileFormatError(f"{path}: cannot read: {error}") from error
    except FileFormatError as error:
        raise FileFormatError(f"{path}: {error}") from error
