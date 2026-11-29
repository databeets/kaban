"""`card wait`: return once a card is in a lane.

A move must not slip through between "look" and "listen", so the stream is
opened first and the card list is read after. The stream has no replay, so
after a lost connection the same two steps run again: the list then shows any
move made in the gap.
"""

import time

from kaban_cli.errors import BoardGone, TimedOut
from kaban_client.client import REQUEST_TIMEOUT, STREAM_TIMEOUT, Client
from kaban_client.errors import ApiRefused, Unreachable
from kaban_client.shapes import BOARD_DELETED, MOVED, JsonObject

RETRY_SECONDS = 1.0
SLACK = 0.05


class _Deadline:
    """The time left for the whole wait. No `timeout` means no limit."""

    def __init__(self, timeout: float | None) -> None:
        self._end = None if timeout is None else time.monotonic() + timeout

    def remaining(self) -> float | None:
        return None if self._end is None else self._end - time.monotonic()

    def expired(self) -> bool:
        left = self.remaining()
        # A call bounded by the deadline gives up a hair before it, so allow
        # for that when asking whether the time is up.
        return left is not None and left <= SLACK

    def limit(self, normal: float) -> float:
        """`normal`, or less when the deadline is nearer: no call may run past it."""
        left = self.remaining()
        return normal if left is None else max(min(normal, left), 0.001)


def _find(cards: JsonObject, card_id: str) -> JsonObject | None:
    for card in cards["cards"]:
        if card.get("id") == card_id:
            found: JsonObject = card
            return found
    return None


def _locate(
    client: Client, board: str, card_id: str, lane: str
) -> tuple[JsonObject, bool]:
    """The card as the API lists it, and whether it is in `lane`.

    A card that is not on the board at all is a 404, as for any other command.
    A board that is not found here was there when the stream opened: it has
    been deleted since (`BoardGone`).
    """
    try:
        in_lane = _find(client.list_cards(board, lane), card_id)
        if in_lane is not None:
            return in_lane, True
        anywhere = _find(client.list_cards(board), card_id)
    except ApiRefused as error:
        if error.status == 404:
            raise BoardGone(board, 404) from None
        raise
    if anywhere is None:
        raise ApiRefused(404, f"no card {card_id} on board {board}")
    return anywhere, False


class _Progress:
    """Whether the server has answered yet. Until it has, an address that
    cannot be reached is an error; after, a lost connection is retried."""

    heard = False


def _attempt(
    address: str,
    board: str,
    card_id: str,
    lane: str,
    deadline: _Deadline,
    progress: _Progress,
) -> JsonObject:
    """One connection's worth of waiting. Raises `Unreachable` when it breaks."""

    def bounded_client() -> Client:
        return Client(address, timeout=deadline.limit(REQUEST_TIMEOUT))

    # Only moves and board deletes are asked for, so an edit event is never
    # even checked.
    reconnecting = progress.heard
    try:
        stream = bounded_client().open_stream(board, (MOVED, BOARD_DELETED))
    except ApiRefused as error:
        if reconnecting and error.status == 404:
            # The board went while the connection was down.
            raise BoardGone(board, 404) from None
        raise
    with stream:
        progress.heard = True
        remaining = deadline.remaining()
        if remaining is not None:
            # The time limit is on the whole call, however slowly bytes arrive.
            stream.shut_down_after(remaining)
        card, arrived = _locate(bounded_client(), board, card_id, lane)
        while not arrived:
            event = stream.next_event(timeout=deadline.limit(STREAM_TIMEOUT))
            if deadline.expired():
                # Checked after every event, whatever it is about; the caller
                # sees the time is up and gives up.
                raise Unreachable(address, "the time limit is reached")
            if event.get("kind") == BOARD_DELETED and event["board"] == board:
                raise BoardGone(board)
            # Only a move can put a card in a lane. An edit event that names
            # the lane (the card is already there) is not what is waited for.
            # A move without `kind` is a move, as the stream's check allows.
            moved = event.get("kind", MOVED) == MOVED
            if moved and event["card"] == card_id and event["lane"] == lane:
                # The card was in the lane, whatever has happened since: print
                # it as the list shows it now.
                card, _ = _locate(bounded_client(), board, card_id, lane)
                arrived = True
        return card


def wait_for_lane(
    address: str,
    board: str,
    card_id: str,
    lane: str,
    timeout: float | None,
    retry_delay: float = RETRY_SECONDS,
) -> JsonObject:
    """Block until the card is in `lane` and return it as the API lists it.

    Raises `TimedOut` when `timeout` seconds pass first. A server that cannot
    be reached at the start is `Unreachable`; once it has answered, a lost
    connection is retried every `retry_delay` seconds until the time is up.
    """
    deadline = _Deadline(timeout)
    progress = _Progress()
    while True:
        if deadline.expired():
            raise TimedOut(f"{card_id} is not in {lane} after {timeout} seconds")
        try:
            return _attempt(address, board, card_id, lane, deadline, progress)
        except Unreachable:
            if not progress.heard:
                # A server that is silent from the start: a time limit that is
                # shorter than the request limit is what ran out.
                if deadline.expired():
                    raise TimedOut(
                        f"{card_id} is not in {lane} after {timeout} seconds"
                    ) from None
                raise
            time.sleep(deadline.limit(retry_delay))
