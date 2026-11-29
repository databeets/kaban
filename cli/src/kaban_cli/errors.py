"""Failures that come from the command line itself, not from the server.

The server-side ones are in `kaban_client.errors`.
"""

from kaban_client.errors import ApiRefused, ClientError


class UsageError(Exception):
    """The command was used wrongly. Always found before any request is sent."""


class NoCommand(UsageError):
    """No command was given. Its message lists the commands, on several lines."""


class TimedOut(Exception):
    """`card wait` ran out of time."""


class VisitRefused(ApiRefused):
    """A move given `--lane-revision` refused with 409 and the card as it is now:
    its text line also names the card's lane revision."""

    def __init__(self, refusal: ApiRefused) -> None:
        super().__init__(refusal.status or 409, refusal.message, refusal.card)


class TokenRefused(ApiRefused):
    """A write refused with 401. `hint` says, for text output only, which token
    setting to look at; the JSON error object stays as for any refusal."""

    def __init__(self, refusal: ApiRefused, hint: str) -> None:
        super().__init__(refusal.status or 401, refusal.message)
        self.hint = hint


class BoardGone(ClientError):
    """The board a `watch` follows, or a `card wait` waits on, was deleted (its
    `board.deleted` event arrived), or is gone after a reconnect. Exit code 4,
    as for anything not found; `status` is that of the HTTP answer that said
    so, None when the event said it."""

    def __init__(self, board: str, status: int | None = None) -> None:
        super().__init__(f"board {board} was deleted", status)
        self.board = board
