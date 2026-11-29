"""The access token check for a write, from its headers alone.

It never reads a body, and no value it returns or logs holds the header's value:
only the actor of a matching token, or the kind of refusal.
"""

import logging
from dataclasses import dataclass
from enum import StrEnum

from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.types import Scope

from kaban.tokens import (
    TokensFileError,
    TokensPath,
    find_actor,
    is_token,
    read_tokens_file,
)

UNAUTHORIZED_STATUS = 401
UNAVAILABLE_STATUS = 503
# For `GET /api/v1/whoami`, the one read that needs a token: it changes nothing.
WHOAMI_UNAUTHORIZED_MESSAGE = (
    "a valid access token is needed to ask who it is: send Authorization: Bearer "
    "<token>"
)
UNAUTHORIZED_MESSAGE = (
    "a valid access token is needed for changes: send Authorization: Bearer <token>"
)
UNAVAILABLE_MESSAGE = "the server cannot use its tokens file; see the server's log"
CHALLENGE = 'Bearer realm="kaban"'
# Where the safety layer puts the token's actor for the routes to read.
ACTOR_STATE_KEY = "kaban_actor"

logger = logging.getLogger("kaban")


class Refusal(StrEnum):
    """Why a write has no valid token. For the server's own log only."""

    MISSING = "missing"
    MALFORMED = "malformed"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class Verdict:
    """The outcome of the check: exactly one of the three fields is set."""

    actor: str | None = None
    refusal: Refusal | None = None
    unusable: str | None = None  # why the tokens file cannot be used


def bearer_token(headers: Headers) -> str | Refusal:
    """The token of the single `Authorization: Bearer <token>` header.

    The scheme may be in any letter case and is followed by one or more spaces,
    then the token and nothing else.
    """
    values = headers.getlist("authorization")
    if not values or values == [""]:
        return Refusal.MISSING
    if len(values) != 1:
        return Refusal.MALFORMED
    scheme, _, rest = values[0].partition(" ")
    if not scheme.isascii() or scheme.lower() != "bearer":
        return Refusal.MALFORMED
    token = rest.lstrip(" ")
    if not is_token(token):
        return Refusal.MALFORMED
    return token


def check_access(headers: Headers, tokens_file: TokensPath) -> Verdict:
    """Check a write's token against the tokens file, read again now.

    The file is read first: while it cannot be used, every write is refused
    with 503, whatever token it carries.
    """
    try:
        entries = read_tokens_file(tokens_file)
    except TokensFileError as error:
        return Verdict(unusable=str(error))
    token = bearer_token(headers)
    if isinstance(token, Refusal):
        return Verdict(refusal=token)
    actor = find_actor(entries, token)
    if actor is None:
        return Verdict(refusal=Refusal.UNKNOWN)
    return Verdict(actor=actor)


def refusal_response(
    scope: Scope,
    verdict: Verdict,
    what: str = "write",
    unauthorized: str = UNAUTHORIZED_MESSAGE,
) -> JSONResponse | None:
    """The answer for a refused write, logged in one line; None for a valid one."""
    if verdict.unusable is not None:
        logger.warning("kaban: %s refused with 503: %s", what, verdict.unusable)
        return JSONResponse(
            {"error": UNAVAILABLE_MESSAGE}, status_code=UNAVAILABLE_STATUS
        )
    if verdict.refusal is not None:
        # The path as sent, without the query and not percent-decoded; the log
        # filter hides any token in it and escapes control characters.
        logger.info(
            "kaban: %s refused: no valid access token (%s) %s %s",
            what,
            verdict.refusal.value,
            scope["method"],
            sent_path(scope),
        )
        return JSONResponse(
            {"error": unauthorized},
            status_code=UNAUTHORIZED_STATUS,
            headers={"WWW-Authenticate": CHALLENGE},
        )
    return None


def sent_path(scope: Scope) -> str:
    """The request's path as the client sent it, percent-encoding kept."""
    raw = scope.get("raw_path")
    if isinstance(raw, bytes) and raw:
        return raw.decode("latin-1").split("?", 1)[0]
    path: str = scope["path"]
    return path


def set_actor(scope: Scope, actor: str) -> None:
    scope.setdefault("state", {})[ACTOR_STATE_KEY] = actor


def proven_actor(scope: Scope) -> str | None:
    """The token's actor the safety layer found for this request, if any."""
    state = scope.get("state")
    actor = state.get(ACTOR_STATE_KEY) if isinstance(state, dict) else None
    return actor if isinstance(actor, str) else None
