"""Failures that come from the command line itself, not from the server.

The server-side ones are in `kaban_client.errors`.
"""


class UsageError(Exception):
    """The command was used wrongly. Always found before any request is sent."""


class NoCommand(UsageError):
    """No command was given. Its message lists the commands, on several lines."""


class TimedOut(Exception):
    """`card wait` ran out of time."""
