"""The events (`card.moved`, `card.updated`, `card.eta`, `workflow.replaced`,
`card.commented`, `run.changed`, `board.deleted`, `board.renamed`), their ids,
and the fan-out."""

import asyncio
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, ClassVar


@dataclass(frozen=True)
class Event:
    id: str
    at: str
    board: str
    card: str
    lane: str
    from_lane: str | None
    revision: int
    actor: str

    kind: ClassVar[str] = "card.moved"

    @property
    def key(self) -> str:
        return f"{self.card}:{self.lane}:{self.revision}"

    def to_json(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "at": self.at,
            "source": "board",
            "kind": self.kind,
            "board": self.board,
            "card": self.card,
            "lane": self.lane,
            "from": self.from_lane,
            "revision": self.revision,
            "key": self.key,
            "actor": self.actor,
        }


@dataclass(frozen=True)
class UpdatedEvent:
    """An edit that changed at least one value. It names the fields, not their values.

    A listener that needs the values reads the card; this keeps card bodies, which
    can be large, off the stream.
    """

    id: str
    at: str
    board: str
    card: str
    lane: str
    revision: int
    fields: tuple[str, ...]  # the names of the changed fields, alphabetical
    actor: str

    kind: ClassVar[str] = "card.updated"

    @property
    def key(self) -> str:
        # No lane is called `updated`, so this cannot collide with a move's key.
        return f"{self.card}:updated:{self.revision}"

    def to_json(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "at": self.at,
            "source": "board",
            "kind": self.kind,
            "board": self.board,
            "card": self.card,
            "lane": self.lane,
            "revision": self.revision,
            "fields": list(self.fields),
            "key": self.key,
            "actor": self.actor,
        }


@dataclass(frozen=True)
class WorkflowReplaced:
    """A board's workflow was replaced by a different one.

    It does not carry the definition, which can be large: a listener that draws
    the board's lanes reads the workflow again.
    """

    id: str
    at: str
    board: str
    actor: str

    kind: ClassVar[str] = "workflow.replaced"

    def to_json(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "at": self.at,
            "source": "board",
            "kind": self.kind,
            "board": self.board,
            "actor": self.actor,
        }


@dataclass(frozen=True)
class CommentedEvent:
    """A comment, question or answer was added to a card. It carries no text.

    It names the new comment and the card's comment count and open questions
    after it, which is what a board needs to show a marker; a listener that
    needs the text reads the card's comments.
    """

    id: str
    at: str
    board: str
    card: str
    lane: str
    comment: str
    comment_kind: str
    answers: str | None
    comment_count: int
    open_questions: tuple[str, ...]
    actor: str

    kind: ClassVar[str] = "card.commented"

    @property
    def key(self) -> str:
        # A comment id starts with `c`, so this cannot equal a move's key (whose
        # last part is a number) or an edit's (whose middle part is `updated`).
        return f"{self.card}:comment:{self.comment}"

    def to_json(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "at": self.at,
            "source": "board",
            "kind": self.kind,
            "board": self.board,
            "card": self.card,
            "lane": self.lane,
            "comment": self.comment,
            "comment_kind": self.comment_kind,
            "answers": self.answers,
            "comment_count": self.comment_count,
            "open_questions": list(self.open_questions),
            "key": self.key,
            "actor": self.actor,
        }


@dataclass(frozen=True)
class RunChanged:
    """A run was claimed, started or ended (by a report or by a move).

    It carries the run's public values after the change, never its note, and
    not the run's own times: `at` is the time of the change.
    """

    id: str
    at: str
    board: str
    card: str
    run: str
    lane: str  # the run's lane, also when a move took the card out of it
    lane_revision: int
    state: str
    skill: str | None
    runner: str | None
    claimed_by: str
    reporter: str | None
    end_reason: str | None
    cost_usd: float | None
    question: str | None
    actor: str

    kind: ClassVar[str] = "run.changed"

    @property
    def key(self) -> str:
        # Four segments: never equal to a move's, an edit's or a comment's key.
        return f"{self.card}:run:{self.run}:{self.state}"

    def to_json(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "at": self.at,
            "source": "board",
            "kind": self.kind,
            "board": self.board,
            "card": self.card,
            "run": self.run,
            "lane": self.lane,
            "lane_revision": self.lane_revision,
            "state": self.state,
            "skill": self.skill,
            "runner": self.runner,
            "claimed_by": self.claimed_by,
            "reporter": self.reporter,
            "end_reason": self.end_reason,
            "cost_usd": self.cost_usd,
            "question": self.question,
            "key": self.key,
            "actor": self.actor,
        }


@dataclass(frozen=True)
class CardEtaUpdated:
    """A card's ETA fields were updated or cleared without bumping its revision."""

    id: str
    at: str
    board: str
    card: str
    lane: str
    eta: str | None
    eta_status: str | None
    eta_note: str | None
    eta_updated: str | None
    actor: str

    kind: ClassVar[str] = "card.eta"

    @property
    def key(self) -> str:
        return f"{self.card}:eta:{self.at}"

    def to_json(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "at": self.at,
            "source": "board",
            "kind": self.kind,
            "board": self.board,
            "card": self.card,
            "lane": self.lane,
            "eta": self.eta,
            "eta_status": self.eta_status,
            "eta_note": self.eta_note,
            "eta_updated": self.eta_updated,
            "key": self.key,
            "actor": self.actor,
        }


@dataclass(frozen=True)
class BoardDeleted:
    """A board was soft-deleted.

    It carries neither the card count nor storage details: a listener only needs
    to know that the board is gone. No event is published for its cards.
    """

    id: str
    at: str
    board: str
    actor: str

    kind: ClassVar[str] = "board.deleted"

    def to_json(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "at": self.at,
            "source": "board",
            "kind": self.kind,
            "board": self.board,
            "actor": self.actor,
        }


@dataclass(frozen=True)
class BoardRenamedEvent:
    """A board's display name was changed in place."""

    id: str
    at: str
    board: str
    name: str
    actor: str

    kind: ClassVar[str] = "board.renamed"

    def to_json(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "at": self.at,
            "source": "board",
            "kind": self.kind,
            "board": self.board,
            "name": self.name,
            "actor": self.actor,
        }


AnyEvent = (
    Event
    | UpdatedEvent
    | CardEtaUpdated
    | WorkflowReplaced
    | CommentedEvent
    | RunChanged
    | BoardDeleted
    | BoardRenamedEvent
)
"""Every kind of event the hub carries; all share one id sequence."""


@dataclass(frozen=True)
class StoredEvent:
    """One persisted domain event ready for SSE replay."""

    event_id: str
    kind: str
    payload_json: str
    created_at: str


def _clock_ms() -> int:
    return time.time_ns() // 1_000_000


class EventIdGenerator:
    """Ids `<13-digit ms>-<6-digit sequence>` that sort in emission order."""

    def __init__(self, clock_ms: Callable[[], int] = _clock_ms) -> None:
        self._clock_ms = clock_ms
        self._last_ms = -1
        self._sequence = 0

    def advance_past(self, event_id: str) -> None:
        """Advance state so future ids sort strictly after `event_id`."""
        ms_text, sep, seq_text = event_id.partition("-")
        if not sep or not (ms_text.isascii() and ms_text.isdigit()):
            return
        if not (seq_text.isascii() and seq_text.isdigit()):
            return
        ms, seq = int(ms_text), int(seq_text)
        if ms > self._last_ms or (ms == self._last_ms and seq > self._sequence):
            self._last_ms = ms
            self._sequence = seq

    def next_id(self) -> str:
        now = self._clock_ms()
        if now > self._last_ms:
            self._last_ms = now
            self._sequence = 0
        else:
            self._sequence += 1
        return f"{self._last_ms:013d}-{self._sequence:06d}"


MAX_QUEUED_EVENTS = 1000


@dataclass(eq=False)
class Subscription:
    """A subscriber's queue of events not yet written to its connection.

    `dropped` is set when the hub removes the subscriber for falling behind.
    `ending` is set when a board-filtered subscriber has received its board's
    `board.deleted` event and should close cleanly once its queue drains.
    """

    queue: asyncio.Queue[AnyEvent]
    board: str | None
    dropped: asyncio.Event = field(default_factory=asyncio.Event)
    ending: bool = False


class EventHub:
    """One queue per subscriber; publish puts the event on each matching queue."""

    def __init__(self, max_queued: int = MAX_QUEUED_EVENTS) -> None:
        self._max_queued = max_queued
        self._subscriptions: list[Subscription] = []
        self._last_id: str | None = None

    @property
    def last_id(self) -> str | None:
        """The id of the latest event published since the hub was made, or None.

        Set in `publish`, in the same synchronous step that queues the event, so
        a reader on the event loop sees it change together with the store."""
        return self._last_id

    def subscribe(self, board: str | None = None) -> Subscription:
        subscription = Subscription(
            queue=asyncio.Queue(maxsize=self._max_queued), board=board
        )
        self._subscriptions.append(subscription)
        return subscription

    def unsubscribe(self, subscription: Subscription) -> None:
        if subscription in self._subscriptions:
            self._subscriptions.remove(subscription)

    @property
    def subscriber_count(self) -> int:
        return len(self._subscriptions)

    def publish(self, event: AnyEvent) -> None:
        """Queue the event for each matching subscriber.

        A subscriber whose queue is full (events not yet written to its
        connection) is dropped: it is removed and its `dropped` signal is set, and
        its stream closes the connection. Publishing never waits.

        A `board.deleted` is the last event a subscriber filtered to that board
        gets: it is removed from the hub at once and marked `ending`, so no later
        event reaches it, not even one of a new board with the same key.
        """
        self._last_id = event.id
        for subscription in list(self._subscriptions):
            if subscription.board is not None and subscription.board != event.board:
                continue
            try:
                subscription.queue.put_nowait(event)
            except asyncio.QueueFull:
                self.unsubscribe(subscription)
                subscription.dropped.set()
                continue
            if isinstance(event, BoardDeleted) and subscription.board is not None:
                self.unsubscribe(subscription)
                subscription.ending = True
