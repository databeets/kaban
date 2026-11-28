"""The events (`card.moved`, `card.updated`, `workflow.replaced`), ids, fan-out."""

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


AnyEvent = Event | UpdatedEvent | WorkflowReplaced
"""Every kind of event the hub carries; all share one id sequence."""


def _clock_ms() -> int:
    return time.time_ns() // 1_000_000


class EventIdGenerator:
    """Ids `<13-digit ms>-<6-digit sequence>` that sort in emission order."""

    def __init__(self, clock_ms: Callable[[], int] = _clock_ms) -> None:
        self._clock_ms = clock_ms
        self._last_ms = -1
        self._sequence = 0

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
    """

    queue: asyncio.Queue[AnyEvent]
    board: str | None
    dropped: asyncio.Event = field(default_factory=asyncio.Event)


class EventHub:
    """One queue per subscriber; publish puts the event on each matching queue."""

    def __init__(self, max_queued: int = MAX_QUEUED_EVENTS) -> None:
        self._max_queued = max_queued
        self._subscriptions: list[Subscription] = []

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
        """
        for subscription in list(self._subscriptions):
            if subscription.board is not None and subscription.board != event.board:
                continue
            try:
                subscription.queue.put_nowait(event)
            except asyncio.QueueFull:
                self.unsubscribe(subscription)
                subscription.dropped.set()
