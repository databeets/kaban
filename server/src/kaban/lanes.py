"""The seven lanes of a board, in board order."""

from typing import Literal, get_args

Lane = Literal[
    "inbox",
    "propose",
    "approve",
    "implement",
    "verify",
    "needs-input",
    "archive",
]

LANES: tuple[str, ...] = get_args(Lane)
