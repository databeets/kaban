"""The storage interface, and the table that picks a backend by name."""

from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, Protocol

from kaban.comments import Comment, CommentThread
from kaban.markdown_store import MarkdownStore
from kaban.models import Board, Card
from kaban.runs import RunHistory
from kaban.workflow import Workflow

if TYPE_CHECKING:  # config imports this module, so import it for types only
    from kaban.config import Settings


class Store(Protocol):
    """Everything the service needs from storage. Methods are synchronous."""

    def list_boards(self) -> list[Board]: ...

    def get_board(self, key: str) -> Board | None: ...

    def save_board(self, board: Board, workflow: Workflow | None = None) -> None:
        """Write a new board, with its own workflow if given (else the default).

        The workflow is written first: a crash between the two leaves a board
        folder without its board file, which refuses the next start, rather
        than a board that silently runs with the default workflow.
        """
        ...

    def get_workflow(self, board: str) -> Workflow:
        """The board's workflow: its own, or the default if it was given none."""
        ...

    def check_workflow_file(self, board: str) -> None:
        """Raise `WorkflowFileChanged` if the board's workflow file is not as the
        store left it, including one that appeared or disappeared. A store with
        nothing outside itself that can change does nothing."""
        ...

    def save_workflow(self, board: str, workflow: Workflow) -> None:
        """Replace the board's workflow. Raises `WorkflowFileChanged` rather than
        overwrite a file changed from outside; nothing is written then."""
        ...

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

    # Runs (`runs.py`): a card's runs, beside the card and never in its file.

    def get_runs(self, board: str, card_id: str) -> RunHistory:
        """The card's runs; an empty history for a card never claimed."""
        ...

    def check_runs_file(self, board: str, card_id: str) -> None:
        """Raise `RunsFileChanged` if the card's runs file is not as the store
        left it, including one that was deleted or appeared. A store with nothing
        outside itself that can change does nothing."""
        ...

    def save_runs(self, board: str, card_id: str, history: RunHistory) -> None:
        """Replace the card's runs with `history`. Raises `RunsFileChanged`
        rather than overwrite a file changed from outside; nothing is written
        then. The card's own file is never touched."""
        ...

    # Comments: a card's thread is kept apart from the card, and adding to it
    # never changes the card or its file.

    def comment_thread(self, board: str, card_id: str) -> CommentThread:
        """The card's comments, oldest first; an empty thread when it has none."""
        ...

    def add_comment(self, board: str, card_id: str, comment: Comment) -> CommentThread:
        """Add a comment to an existing card and return the new thread.

        Applies the thread's rules (`UnknownQuestion`, `QuestionAnswered`,
        `CommentsFull`), and raises `CommentsFileChanged` rather than overwrite
        a comments file changed from outside; nothing is written then.
        """
        ...


BACKENDS: dict[str, Callable[[Path], Store]] = {"markdown": MarkdownStore}
"""The only list of accepted storage names: `KABAN_STORAGE` is checked against it."""


def make_store(settings: Settings) -> Store:
    """Build the backend named by `settings.storage`."""
    return BACKENDS[settings.storage](settings.data_dir)
