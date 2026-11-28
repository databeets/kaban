"""Failures that come from the command line itself, not from the server.

The server-side ones are in `kaban_client.errors`.
"""

from kaban_client.errors import ApiRefused


class UsageError(Exception):
    """The command was used wrongly. Always found before any request is sent."""


class NoCommand(UsageError):
    """No command was given. Its message lists the commands, on several lines."""


class TimedOut(Exception):
    """`card wait` ran out of time."""


class TokenRefused(ApiRefused):
    """A write refused with 401. `hint` says, for text output only, which token
    setting to look at; the JSON error object stays as for any refusal."""

    def __init__(self, refusal: ApiRefused, hint: str) -> None:
        super().__init__(refusal.status or 401, refusal.message)
        self.hint = hint
