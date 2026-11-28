"""Who makes a write: the name a token proves, and the name a body declares."""

import json
from dataclasses import dataclass

from kaban.models import InvalidValue, check_actor


class ActorMismatchError(Exception):
    """The body names an actor other than the token's. A 403.

    The message names both: the declared name is the caller's own, and the
    token's name tells its holder nothing they could not learn by leaving
    `actor` out.
    """

    def __init__(self, declared: str, proven: str) -> None:
        super().__init__(
            f"actor {json.dumps(declared)} does not match the access token, "
            f"which belongs to {json.dumps(proven)}"
        )


@dataclass(frozen=True)
class ActorClaim:
    """The actor of one write.

    `proven` is the token's actor when identity is on, and None when it is off.
    `declared` is the body's `actor`, None when it was left out or null.
    """

    proven: str | None
    declared: str | None

    def resolve(self) -> str:
        """The name the write is made as.

        Identity off: the declared name, which is required. Identity on: the
        token's name; a declared name must equal it exactly.
        """
        if self.proven is None:
            if self.declared is None:
                raise InvalidValue("actor is required")
            check_actor(self.declared)
            return self.declared
        if self.declared is not None and self.declared != self.proven:
            raise ActorMismatchError(self.declared, self.proven)
        return self.proven


def as_claim(actor: ActorClaim | str) -> ActorClaim:
    """A plain name is a claim without proof, as from a server without identity."""
    if isinstance(actor, ActorClaim):
        return actor
    return ActorClaim(proven=None, declared=actor)
