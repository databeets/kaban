"""The storage interface, and the table that picks a backend by name."""

from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, Protocol

from kaban.markdown_store import MarkdownStore
from kaban.models import Board, Card

if TYPE_CHECKING:  # config imports this module, so import it for types only
    from kaban.config import Settings


class Store(Protocol):
    """Everything the service needs from storage. Methods are synchronous."""

    def list_boards(self) -> list[Board]: ...

    def get_board(self, key: str) -> Board | None: ...

    def save_board(self, board: Board) -> None: ...

    def list_cards(self, board: str, lane: str | None = None) -> list[Card]:
        """The board's cards in ascending card number, optionally in one lane."""
        ...

    def get_card(self, board: str, card_id: str) -> Card | None: ...

    def next_card_id(self) -> str:
        """The id the next saved card must have. Call under the writer lock.

        An id whose file already exists on the disk (made by hand) is skipped.
        """
        ...

    def check_card_file(self, board: str, card_id: str) -> None:
        """Raise `CardFileChanged` if the card's file is not as the store left it.

        The service calls this before it decides whether a request changes
        anything, so a hand-edited card is refused even by an edit that would
        have changed nothing. A store with nothing outside itself that can change
        does nothing.
        """
        ...

    def save_card(self, card: Card) -> None:
        """Write the card. Raises `CardFileChanged` rather than overwrite a file
        that was changed from outside, and `CardIdTaken` rather than overwrite a
        file that exists for a new card's id; nothing is written then."""
        ...


BACKENDS: dict[str, Callable[[Path], Store]] = {"markdown": MarkdownStore}
"""The only list of accepted storage names: `KABAN_STORAGE` is checked against it."""


def make_store(settings: Settings) -> Store:
    """Build the backend named by `settings.storage`."""
    return BACKENDS[settings.storage](settings.data_dir)
