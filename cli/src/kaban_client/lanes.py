"""Forgiving lane names."""


def normalise_lane(value: str) -> str:
    """Lowercase the value and turn each `_` and space into `-`.

    That is all. The client does not know the lanes, so a board that later has
    lanes of its own needs no client change; the server judges the result.
    """
    return value.lower().replace("_", "-").replace(" ", "-")
