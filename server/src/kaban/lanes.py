"""Lane slugs: their form, and the eight lanes of the default workflow.

Which lanes a board has comes from its workflow (see `workflow.py`). This module
only knows what a slug may look like, so that the domain can check a card's lane
without knowing its board.
"""

import re

LANES: tuple[str, ...] = (
    "backlog",
    "inbox",
    "propose",
    "approve",
    "implement",
    "verify",
    "needs-input",
    "archive",
)
"""The default workflow's lanes, in board order."""

# Lowercase words joined by single hyphens: what the command-line client makes of
# forgiving input such as `Needs_Input`, so every slug stays reachable from it.
LANE_SLUG_PATTERN = re.compile(r"^[a-z][a-z0-9]*(-[a-z0-9]+)*$")
LANE_SLUG_MIN = 2
LANE_SLUG_MAX = 30
# A move's event key is `<card>:<lane>:<revision>` and an edit's is
# `<card>:updated:<revision>`; a lane called `updated` would make them collide.
RESERVED_LANE_SLUGS = frozenset({"updated"})


def is_lane_slug(value: object) -> bool:
    """True if the value has the form of a lane slug (not whether a board has it)."""
    return (
        isinstance(value, str)
        and LANE_SLUG_MIN <= len(value) <= LANE_SLUG_MAX
        and LANE_SLUG_PATTERN.fullmatch(value) is not None
        and value not in RESERVED_LANE_SLUGS
    )
