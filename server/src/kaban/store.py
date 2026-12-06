"""The storage interface, and the table that picks a backend by name."""

from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, Protocol

from kaban.comments import Comment, CommentThread
from kaban.events import AnyEvent, StoredEvent
from kaban.models import Board, Card
from kaban.models import BoardNotFoundError as BoardNotFoundError
from kaban.runs import RunHistory
from kaban.sqlite_store import SqliteStore
from kaban.workflow import Workflow

if TYPE_CHECKING:  # config imports this module, so import it for types only
    from kaban.config import Settings


class Store(Protocol):
    """Everything the service needs from storage. Methods are synchronous."""

    def close(self) -> None: ...

    def list_boards(self) -> list[Board]: ...

    def get_board(self, key: str) -> Board | None: ...

    def save_board(self, board: Board, workflow: Workflow | None = None) -> None:
        """Write a board, with its own workflow if given (else the default)."""
        ...

    def delete_board(self, key: str, deleted_at: str) -> None:
        """Soft-delete an active board at `deleted_at` without erasing its rows."""
        ...

    def rename_board(self, key: str, name: str) -> Board:
        """Rename an active board in place and return the updated board."""
        ...

    def get_workflow(self, board: str) -> Workflow:
        """The board's workflow: its own, or the default if it was given none."""
        ...

    def save_workflow(self, board: str, workflow: Workflow) -> None:
        """Replace the board's workflow."""
        ...

    def list_cards(self, board: str, lane: str | None = None) -> list[Card]:
        """The board's cards in ascending card number, optionally in one lane."""
        ...

    def get_card(self, board: str, card_id: str) -> Card | None: ...

    def next_card_id(self) -> str:
        """The id the next saved card must have. Call under the writer lock."""
        ...

    def save_card(self, card: Card) -> None:
        """Persist a created or updated card."""
        ...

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
        """Update only a card's ETA fields without changing revision or updated."""
        ...

    # Runs (`runs.py`): a card's runs, persisted apart from the card.

    def get_runs(self, board: str, card_id: str) -> RunHistory:
        """The card's runs; an empty history for a card never claimed."""
        ...

    def save_runs(self, board: str, card_id: str, history: RunHistory) -> None:
        """Replace the card's runs with `history`."""
        ...

    def save_move_with_runs(self, card: Card, history: RunHistory) -> None:
        """Persist a card move and its updated runs atomically."""
        ...

    # Comments: a card's thread is kept apart from the card, and adding to it
    # never changes the card.

    def comment_thread(self, board: str, card_id: str) -> CommentThread:
        """The card's comments, oldest first; an empty thread when it has none."""
        ...

    def add_comment(self, board: str, card_id: str, comment: Comment) -> CommentThread:
        """Add a comment to an existing card and return the new thread.

        Applies the thread's rules (`UnknownQuestion`, `QuestionAnswered`,
        `CommentsFull`).
        """
        ...

    # Events: persisted domain events for SSE Last-Event-ID replay.

    def record_event(self, event: AnyEvent) -> None:
        """Persist a domain event and prune oldest rows beyond retention."""
        ...

    def list_events_after(
        self, last_event_id: str, board: str | None = None
    ) -> list[StoredEvent]:
        """Events persisted strictly after `last_event_id`, oldest first.

        Returns an empty list if `last_event_id` is unknown or pruned.
        """
        ...

    def latest_event_id(self) -> str | None:
        """The id of the most recently persisted event, or None."""
        ...


BACKENDS: dict[str, Callable[[Path], Store]] = {"sqlite": SqliteStore}
"""The only list of accepted storage names: `KABAN_STORAGE` is checked against it."""


def make_store(settings: Settings) -> Store:
    """Build the backend named by `settings.storage`."""
    return BACKENDS[settings.storage](settings.data_dir)
