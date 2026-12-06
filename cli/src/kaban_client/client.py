"""The Kaban HTTP API as typed methods that return the parsed JSON.

Only the standard library is used, on purpose. `http.client` is used rather
than `urllib.request` because it never follows a redirect and never reads proxy
settings, and both are wanted here: the client must reach exactly the address
it was given, and a 3xx is not an answer of the API.
"""

import copy
import json
import re
import secrets
import socket
import time
from collections.abc import Callable
from dataclasses import dataclass
from http.client import HTTPConnection, HTTPException, HTTPResponse, HTTPSConnection
from importlib.metadata import PackageNotFoundError, version
from typing import NoReturn
from urllib.parse import quote, urlencode, urlsplit

from kaban_client.errors import ApiRefused, ClientError, UnexpectedAnswer, Unreachable
from kaban_client.shapes import (
    JsonObject,
    check_board,
    check_boards,
    check_card,
    check_card_with_body,
    check_cards,
    check_comment,
    check_comments,
    check_deleted,
    check_overview,
    check_run,
    check_runs,
    check_whoami,
    check_workflow,
    parse_json,
)
from kaban_client.stream import EVENT_TYPES, EventStream
from kaban_client.watchdog import Watchdog

API = "/api/v1"
REQUEST_TIMEOUT = 10.0
# The server sends a ping every 5 seconds and the timeout restarts on every
# byte, so this allows several missed pings. The period is not part of the API
# spec, so this is the client's own choice.
STREAM_TIMEOUT = 45.0
# The methods that change something; only they carry the access token.
WRITE_METHODS = frozenset({"POST", "PATCH", "PUT"})


def _user_agent() -> str:
    try:
        return f"kaban-cli/{version('kaban-cli')}"
    except PackageNotFoundError:
        return "kaban-cli"


def _segment(value: str) -> str:
    """One URL path segment, so a board key or card id cannot change the path."""
    return quote(value, safe="")


class Client:
    """The API's calls. With `token`, every POST, PATCH and PUT carries
    `Authorization: Bearer <token>`; reads and the event stream never do."""

    def __init__(
        self,
        base_url: str,
        timeout: float = REQUEST_TIMEOUT,
        stream_timeout: float = STREAM_TIMEOUT,
        token: str | None = None,
        max_answer: int | None = None,
    ) -> None:
        """`max_answer` bounds the bytes of an answer that are read: a longer
        one is `UnexpectedAnswer`. `None` reads every answer whole."""
        self.address = base_url.rstrip("/")
        self._timeout = timeout
        self._stream_timeout = stream_timeout
        self._token = token
        self._max_answer = max_answer
        # The monotonic time by which every request of this client must have
        # its whole answer, or `None` for `timeout` per request.
        self._deadline: float | None = None

    def with_deadline(self, seconds: float) -> Client:
        """A client like this one whose requests, all together, must have
        their answers within `seconds` from now."""
        bounded = copy.copy(self)
        bounded._deadline = time.monotonic() + seconds
        return bounded

    def _limit(self) -> float:
        """The time the next request may take: `timeout`, or less when the
        deadline is nearer. Out of time is `Unreachable`, before any request."""
        if self._deadline is None:
            return self._timeout
        left = min(self._timeout, self._deadline - time.monotonic())
        if left <= 0:
            raise Unreachable(
                self.address,
                f"no complete answer within {self._timeout:g} seconds",
                sent=False,
            )
        return left

    def __repr__(self) -> str:
        return f"Client({self.address!r})"  # never the token

    # Boards and cards

    def list_boards(self) -> JsonObject:
        return self._call("GET", "/boards", None, check_boards)

    def create_board(
        self,
        key: str,
        name: str,
        actor: str | None,
        workflow: JsonObject | None = None,
    ) -> JsonObject:
        """`actor` None leaves it out, for a server that takes the token's.
        `workflow` is sent as it is, and left out when `None`."""
        body: JsonObject = {"key": key, "name": name, **_actor(actor)}
        if workflow is not None:
            body["workflow"] = workflow
        return self._call("POST", "/boards", body, check_board)

    def delete_board(self, key: str, confirm: str, actor: str | None) -> JsonObject:
        """Delete a board; `confirm` is sent as it is (the server compares it
        with the key exactly). `actor` None leaves it out, for a server that
        takes the token's. The answer: `board`, `cards` and `deleted_at`."""
        body: JsonObject = {**_actor(actor), "confirm": confirm}
        return self._call(
            "POST", f"/boards/{_segment(key)}/delete", body, check_deleted
        )

    def rename_board(
        self, key: str, name: str, actor: str | None = None
    ) -> JsonObject:
        """Rename a board in place. `actor` None leaves it out, for a server
        that takes the token's."""
        body: JsonObject = {"name": name, **_actor(actor)}
        return self._call("PATCH", f"/boards/{_segment(key)}", body, check_board)

    def get_workflow(self, board: str) -> JsonObject:
        """The board's workflow, every key as the server answers it."""
        return self._call("GET", self._workflow_path(board), None, check_workflow)

    def replace_workflow(
        self, board: str, workflow: JsonObject, actor: str | None
    ) -> JsonObject:
        """Replace the board's workflow with a definition, sent as it is: the
        server judges it."""
        body: JsonObject = {**_actor(actor), "workflow": workflow}
        return self._call("PUT", self._workflow_path(board), body, check_workflow)

    def list_cards(self, board: str, lane: str | None = None) -> JsonObject:
        return self._call("GET", self._cards_path(board, lane), None, check_cards)

    def create_card(self, board: str, fields: JsonObject) -> JsonObject:
        """`fields` is sent as it is: the caller leaves out what is not set."""
        return self._call("POST", self._cards_path(board), fields, check_card)

    def get_card(self, board: str, card_id: str) -> JsonObject:
        """One card, with its body."""
        return self._call(
            "GET", self._card_path(board, card_id), None, check_card_with_body
        )

    def edit_card(
        self,
        board: str,
        card_id: str,
        revision: int,
        changes: JsonObject,
        actor: str | None,
    ) -> JsonObject:
        """Change some fields of a card that is still at `revision`.

        `changes` holds only what is to change; `None` clears an optional
        field (sent as JSON `null`). The server refuses the edit with a 409 if
        the card has moved on from `revision`.
        """
        body: JsonObject = {"revision": revision, **_actor(actor), **changes}
        return self._call("PATCH", self._card_path(board, card_id), body, check_card)

    def set_card_eta(
        self,
        board: str,
        card_id: str,
        actor: str | None,
        *,
        eta: str | None = None,
        eta_status: str | None = None,
        eta_note: str | None = None,
    ) -> JsonObject:
        """Set or clear a card's ETA fields without bumping its revision."""
        path = f"{self._card_path(board, card_id)}/eta"
        body: JsonObject = {
            **_actor(actor),
            "eta": eta,
            "eta_status": eta_status,
            "eta_note": eta_note,
        }
        return self._call("PUT", path, body, check_card)

    def move_card(
        self,
        board: str,
        card_id: str,
        lane: str,
        actor: str | None,
        revision: int | None = None,
        lane_revision: int | None = None,
    ) -> JsonObject:
        """Move a card. `revision` and `lane_revision` are sent only when given,
        so a move without them is exactly the move of before."""
        path = f"{self._card_path(board, card_id)}/move"
        body: JsonObject = {"lane": lane, **_actor(actor)}
        if revision is not None:
            body["revision"] = revision
        if lane_revision is not None:
            body["lane_revision"] = lane_revision
        return self._call("POST", path, body, check_card)

    # Comments

    def list_comments(self, board: str, card_id: str) -> JsonObject:
        """A card's comments, oldest first."""
        path = f"{self._card_path(board, card_id)}/comments"
        return self._call("GET", path, None, check_comments)

    def add_comment(
        self,
        board: str,
        card_id: str,
        actor: str | None,
        text: str,
        kind: str | None = None,
        answers: str | None = None,
    ) -> JsonObject:
        """Add a comment; `kind` and `answers` are sent only when given, so a
        plain comment is exactly `actor` and `text`."""
        body: JsonObject = {**_actor(actor)}
        if kind is not None:
            body["kind"] = kind
        if answers is not None:
            body["answers"] = answers
        body["text"] = text
        path = f"{self._card_path(board, card_id)}/comments"
        return self._call("POST", path, body, check_comment)

    # Runs

    def claim_run(
        self,
        board: str,
        card_id: str,
        lane_revision: int,
        actor: str | None,
        reporter: str | None = None,
    ) -> JsonObject:
        """Claim the card's current visit to its agent lane. `reporter` is sent
        only when given."""
        body: JsonObject = {**_actor(actor), "lane_revision": lane_revision}
        if reporter is not None:
            body["reporter"] = reporter
        return self._call("POST", self._runs_path(board, card_id), body, check_run)

    def report_run(
        self,
        board: str,
        card_id: str,
        run_id: str,
        actor: str | None,
        state: str,
        note: str | None = None,
        cost_usd: JsonNumber | int | float | None = None,
        question: str | None = None,
    ) -> JsonObject:
        """Mark a run running or report its outcome. Each optional key is sent
        only when given; a `JsonNumber` cost goes out as the number it was written
        as, an `int` or `float` as JSON writes it."""
        body: JsonObject = {**_actor(actor), "state": state}
        if note is not None:
            body["note"] = note
        if cost_usd is not None:
            body["cost_usd"] = cost_usd
        if question is not None:
            body["question"] = question
        path = f"{self._runs_path(board, card_id)}/{_segment(run_id)}/report"
        return self._call("POST", path, body, check_run)

    def list_runs(self, board: str, card_id: str) -> JsonObject:
        return self._call("GET", self._runs_path(board, card_id), None, check_runs)

    def get_run(self, board: str, card_id: str, run_id: str) -> JsonObject:
        path = f"{self._runs_path(board, card_id)}/{_segment(run_id)}"
        return self._call("GET", path, None, check_run)

    def open_runs(self, board: str) -> JsonObject:
        path = f"/boards/{_segment(board)}/open-runs"
        return self._call("GET", path, None, check_runs)

    def whoami(self) -> JsonObject:
        """Which actor the token acts as. The one read that carries the token."""
        return self._call("GET", "/whoami", None, check_whoami, with_token=True)

    # The overview

    def overview(
        self, group: str | None = None, limit: int | None = None
    ) -> JsonObject:
        """The overview across all boards; `group` and `limit` are sent only
        when given."""
        query: dict[str, str] = {}
        if group is not None:
            query["group"] = group
        if limit is not None:
            query["limit"] = str(limit)
        path = "/overview" + ("?" + urlencode(query) if query else "")
        return self._call("GET", path, None, check_overview)

    # Events

    def open_stream(
        self, board: str | None = None, types: tuple[str, ...] = EVENT_TYPES
    ) -> EventStream:
        """Open the event stream, for one board or for all.

        Returns once the response headers are in. The API counts a subscriber
        as connected from that moment, so no event after it can be missed.
        """
        path = "/events/stream"
        if board is not None:
            path += "?" + urlencode({"board": board})
        exchange = self._open("GET", path, None, "text/event-stream")
        try:
            response = exchange.response
            if response.status != 200:
                raw = response.read()
                self._raise_if_expired(exchange)
                raise _answer_error(self.address, response.status, raw)
            self._raise_if_expired(exchange)
            if not response.getheader("Content-Type", "").startswith(
                "text/event-stream"
            ):
                raise UnexpectedAnswer(
                    "the event stream has the wrong content type", 200
                )
        except (OSError, HTTPException) as error:
            exchange.connection.close()
            self._fail(error, exchange.watchdog)
        except BaseException:
            exchange.connection.close()
            raise
        finally:
            exchange.watchdog.cancel()  # the stream may now stay open
        return EventStream(
            self.address,
            exchange.sock,
            exchange.response,
            self._stream_timeout,
            types,
        )

    # The HTTP layer

    def _cards_path(self, board: str, lane: str | None = None) -> str:
        path = f"/boards/{_segment(board)}/cards"
        if lane is not None:
            path += "?" + urlencode({"lane": lane})
        return path

    def _workflow_path(self, board: str) -> str:
        return f"/boards/{_segment(board)}/workflow"

    def _card_path(self, board: str, card_id: str) -> str:
        return f"{self._cards_path(board)}/{_segment(card_id)}"

    def _runs_path(self, board: str, card_id: str) -> str:
        return f"{self._card_path(board, card_id)}/runs"

    def _connection(self, timeout: float) -> HTTPConnection:
        parts = urlsplit(self.address)
        if parts.scheme == "https":
            return HTTPSConnection(parts.hostname or "", parts.port, timeout=timeout)
        return HTTPConnection(self._connect_host(), parts.port, timeout=timeout)

    def _connect_host(self) -> str:
        """Where a plain-http request goes. With a token, `localhost` means
        127.0.0.1 and nothing else: the name may resolve to `::1` first, where
        the server does not listen and any local program could."""
        host = urlsplit(self.address).hostname or ""
        if self._token is not None and host == "localhost":
            return "127.0.0.1"
        return host

    def _raise_if_expired(self, exchange: _Exchange) -> None:
        """Headers or body cut off by the clock can look like a complete, odd
        answer (a 200 with no content type); the clock says it was not."""
        if exchange.watchdog.expired:
            raise TimeoutError

    def _fail(self, error: Exception, watchdog: Watchdog) -> NoReturn:
        """Turn a broken exchange into the client's error."""
        expired = watchdog.expired
        watchdog.cancel()
        if expired:
            raise Unreachable(
                self.address, f"no complete answer within {self._timeout:g} seconds"
            ) from None
        if isinstance(error, OSError):
            raise Unreachable(
                self.address, str(error) or type(error).__name__
            ) from None
        raise UnexpectedAnswer("the answer is not valid HTTP") from None

    def _open(
        self,
        method: str,
        path: str,
        body: JsonObject | None,
        accept: str,
        with_token: bool = False,
    ) -> _Exchange:
        """Connect, send the request and read the response headers, all within
        the request time. There is no `Origin` header, and the JSON comes from
        a dict so no key can repeat. The token goes on writes, and on a read
        only `with_token`."""
        limit = self._limit()
        connection = self._connection(limit)
        started = time.monotonic()
        watchdog: Watchdog | None = None
        try:
            connection.connect()
            sock = (
                connection.sock
            )  # kept: the connection drops it on a close-delimited answer
            watchdog = Watchdog(sock, limit - (time.monotonic() - started))
            headers = {
                "Accept": accept,
                "User-Agent": _user_agent(),
                "Connection": "close",
            }
            if self._token is not None and (method in WRITE_METHODS or with_token):
                headers["Authorization"] = f"Bearer {self._token}"
            if connection.host != urlsplit(self.address).hostname:
                # Connected to 127.0.0.1 for `localhost`: the Host stays as written.
                headers["Host"] = urlsplit(self.address).netloc
            payload = None
            if body is not None:
                payload = _json_body(body).encode("utf-8")
                headers["Content-Type"] = "application/json"
            connection.request(method, API + path, body=payload, headers=headers)
            response = connection.getresponse()
        except (OSError, HTTPException) as error:
            connection.close()
            if watchdog is None:  # the connection itself failed: nothing was sent
                raise Unreachable(
                    self.address, str(error) or type(error).__name__, sent=False
                ) from None
            self._fail(error, watchdog)
        return _Exchange(connection, response, sock, watchdog)

    def _read(self, response: HTTPResponse) -> bytes:
        if self._max_answer is None:
            return response.read()
        raw = response.read(self._max_answer + 1)
        if len(raw) > self._max_answer:
            raise UnexpectedAnswer("the server's answer is too large", response.status)
        return raw

    def _call(
        self,
        method: str,
        path: str,
        body: JsonObject | None,
        check: Callable[[JsonObject], JsonObject],
        with_token: bool = False,
    ) -> JsonObject:
        """One request, one parsed JSON object back, or one of the errors."""
        exchange = self._open(method, path, body, "application/json", with_token)
        try:
            status: int = exchange.response.status
            raw: bytes = self._read(exchange.response)
            # An answer without a length ends when the connection does, so a
            # cut-off answer looks complete.
            self._raise_if_expired(exchange)
        except (OSError, HTTPException) as error:
            self._fail(error, exchange.watchdog)
        finally:
            exchange.watchdog.cancel()
            exchange.connection.close()
        if not 200 <= status < 300:
            raise _answer_error(self.address, status, raw)
        parsed = _parse_object(raw)
        if parsed is None:
            raise UnexpectedAnswer(
                f"{self.address} answered with something that is not JSON", status
            )
        try:
            return check(parsed)
        except UnexpectedAnswer as error:
            error.status = status  # there was an HTTP answer, of the wrong shape
            raise


@dataclass(frozen=True)
class JsonNumber:
    """A JSON number written exactly as given (digits, one optional point, an
    optional `-`), never re-rounded through a float: `0.10` is sent as `0.10`.

    A leading zero, which JSON does not allow (`007`), is dropped."""

    text: str

    def __post_init__(self) -> None:
        if not _NUMBER.fullmatch(self.text):
            raise ValueError(f"{self.text!r} is not a decimal number")

    @property
    def json(self) -> str:
        sign, digits = (
            ("-", self.text[1:]) if self.text.startswith("-") else ("", self.text)
        )
        whole, point, fraction = digits.partition(".")
        return f"{sign}{whole.lstrip('0') or '0'}{point}{fraction}"


_NUMBER = re.compile(r"-?[0-9]+(\.[0-9]+)?")


def _json_body(body: JsonObject) -> str:
    """The body as JSON text, with each `JsonNumber` as its own digits.

    Each number is first written as a placeholder string made unique for this
    body, then the quoted placeholder is replaced: a JSON string can never
    hold it with its quotes unescaped.
    """
    marker = f"kaban-number-{secrets.token_hex(8)}-"
    numbers: list[JsonNumber] = []

    def placeholder(value: object) -> str:
        if not isinstance(value, JsonNumber):
            raise TypeError(f"cannot send {type(value).__name__} as JSON")
        numbers.append(value)
        return f"{marker}{len(numbers) - 1}"

    text = json.dumps(body, ensure_ascii=False, default=placeholder)
    for index, number in enumerate(numbers):
        text = text.replace(f'"{marker}{index}"', number.json, 1)
    return text


def _actor(actor: str | None) -> JsonObject:
    """The `actor` key of a write body, or nothing when no actor is given."""
    return {} if actor is None else {"actor": actor}


@dataclass
class _Exchange:
    """An open request: its connection, response headers, socket and clock."""

    connection: HTTPConnection
    response: HTTPResponse
    sock: socket.socket
    watchdog: Watchdog


def _parse_object(raw: bytes) -> JsonObject | None:
    try:
        parsed = parse_json(raw)
    except ValueError:  # includes bad UTF-8, NaN and the infinities
        return None
    return parsed if isinstance(parsed, dict) else None


def _answer_error(address: str, status: int, raw: bytes) -> ClientError:
    """The error for an answer that is not a success.

    Only a 4xx with the API's `{"error": "..."}` body is a refusal. A 3xx or
    5xx, or a 4xx of any other form, is not the API speaking.
    """
    parsed = _parse_object(raw)
    if (
        parsed is not None
        and 400 <= status < 500
        and isinstance(parsed.get("error"), str)
    ):
        # A stale revision (409) carries the card as it is now, so the caller
        # can decide without another request; a claim refused because the
        # visit has a run carries that run. Anything else under `card` or
        # `run` is ignored: the refusal is judged by its `error` text alone.
        card = parsed.get("card")
        card = card if status == 409 and isinstance(card, dict) else None
        # Likewise the lanes that hold cards, when a workflow replacement
        # would drop them, and the visit's run, when a claim finds one.
        lanes = parsed.get("lanes")
        if not (
            status == 409
            and isinstance(lanes, list)
            and all(isinstance(lane, str) for lane in lanes)
        ):
            lanes = None
        run = parsed.get("run")
        if not (status == 409 and isinstance(run, dict)):
            run = None
        reason = parsed.get("reason")
        if not (status == 409 and isinstance(reason, str)):
            reason = None
        return ApiRefused(status, parsed["error"], card, lanes, run, reason)
    return UnexpectedAnswer(
        f"{address} answered {status}, which is not a Kaban API answer", status
    )
