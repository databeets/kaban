"""The three ways a call to the Kaban API can fail.

Each carries a message that is ready to show to a person, and `status`, the
HTTP status when there was an answer (the command line prints it with `--json`).
"""

from typing import Any


class ClientError(Exception):
    """Base class, so a caller can catch every failure of the client at once."""

    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.status = status


class ApiRefused(ClientError):
    """The server answered with a 4xx status and its own `error` text.

    `message` is that text, unchanged. `card` is the card as the server holds
    it now, for a 409 that sent one (a stale revision), else `None`. `lanes` is
    the list of lanes that still hold cards, for a 409 that sent one (a
    workflow replacement), else `None`. `run` is the run of the card's current
    visit, for a 409 that sent one (a claim refused with `run-exists`), else
    `None`. `reason` is the body's `reason` text, for a 409 that sent one (a
    runs file changed by hand: `file-changed`), else `None`.
    """

    def __init__(
        self,
        status: int,
        message: str,
        card: dict[str, Any] | None = None,
        lanes: list[str] | None = None,
        run: dict[str, Any] | None = None,
        reason: str | None = None,
    ) -> None:
        super().__init__(message, status)
        self.card = card
        self.lanes = lanes
        self.run = run
        self.reason = reason


class Unreachable(ClientError):
    """No HTTP answer arrived: nothing listens, the name did not resolve, the
    server stayed silent too long, or an event stream broke off.

    `sent` is `False` only when the request provably never left: no
    connection could be made, or no time was left to make one. Otherwise the
    server may have received it, and a write may have been made."""

    def __init__(self, address: str, reason: str, sent: bool = True) -> None:
        super().__init__(f"cannot reach {address}: {reason}")
        self.address = address
        self.reason = reason
        self.sent = sent


class UnexpectedAnswer(ClientError):
    """Something answered, but not as the Kaban API does: a 3xx or 5xx status,
    a body that is not JSON, or JSON of the wrong shape. Often a wrong `--url`."""
