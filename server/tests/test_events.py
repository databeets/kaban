import asyncio

from kaban.events import AnyEvent, Event, EventHub, EventIdGenerator


def make_event(board: str = "alpha", number: int = 1) -> Event:
    return Event(
        id=f"{number:013d}-000000",
        at="2026-11-27T18:02:11Z",
        board=board,
        card="task-0001",
        lane="propose",
        from_lane="inbox",
        revision=2,
        actor="owner",
    )


def test_event_json_has_the_eleven_keys() -> None:
    data = make_event().to_json()
    assert set(data) == {
        "id",
        "at",
        "source",
        "kind",
        "board",
        "card",
        "lane",
        "from",
        "revision",
        "key",
        "actor",
    }
    assert data["key"] == "task-0001:propose:2"
    assert data["source"] == "board"
    assert data["kind"] == "card.moved"


def test_event_from_is_null_on_create() -> None:
    created = Event(**{**make_event().__dict__, "from_lane": None})
    assert created.to_json()["from"] is None


def ids_for(times: list[int]) -> list[str]:
    readings = iter(times)
    generator = EventIdGenerator(lambda: next(readings))
    return [generator.next_id() for _ in times]


def test_ids_with_clock_standing_still() -> None:
    ids = ids_for([1000, 1000, 1000])
    assert ids == [
        "0000000001000-000000",
        "0000000001000-000001",
        "0000000001000-000002",
    ]


def test_ids_with_clock_moving_forward() -> None:
    ids = ids_for([1000, 1000, 1005])
    assert ids[2] == "0000000001005-000000"
    assert ids == sorted(ids)


def test_ids_with_clock_moving_backward() -> None:
    ids = ids_for([1000, 900, 800, 1001])
    assert len(set(ids)) == 4
    assert ids == sorted(ids)


def test_advance_past_keeps_ids_strictly_increasing_across_restarts() -> None:
    gen = EventIdGenerator(lambda: 1000)
    gen.advance_past("0000000001000-000004")
    assert gen.next_id() == "0000000001000-000005"
    # Even if clock moved backward relative to persisted id.
    earlier = EventIdGenerator(lambda: 900)
    earlier.advance_past("0000000001000-000002")
    assert earlier.next_id() == "0000000001000-000003"


def test_two_subscribers_each_get_every_event_in_order() -> None:
    async def scenario() -> None:
        hub = EventHub()
        first, second = hub.subscribe(), hub.subscribe()
        events = [make_event(number=n) for n in (1, 2, 3)]
        for event in events:
            hub.publish(event)
        assert _drain(first.queue) == events
        assert _drain(second.queue) == events

    asyncio.run(scenario())


def test_filtered_subscriber_gets_only_its_board() -> None:
    async def scenario() -> None:
        hub = EventHub()
        alpha, everything = hub.subscribe("alpha"), hub.subscribe()
        hub.publish(make_event("beta"))
        hub.publish(make_event("alpha", 2))
        assert [e.board for e in _drain(alpha.queue)] == ["alpha"]
        assert [e.board for e in _drain(everything.queue)] == ["beta", "alpha"]

    asyncio.run(scenario())


def test_unsubscribed_queue_gets_nothing() -> None:
    async def scenario() -> None:
        hub = EventHub()
        subscription = hub.subscribe()
        hub.unsubscribe(subscription)
        hub.unsubscribe(subscription)
        hub.publish(make_event())
        assert subscription.queue.empty()

    asyncio.run(scenario())


def _drain(queue: asyncio.Queue[AnyEvent]) -> list[AnyEvent]:
    items: list[AnyEvent] = []
    while not queue.empty():
        items.append(queue.get_nowait())
    return items


def test_slow_subscriber_is_dropped_at_the_cap_and_others_are_not() -> None:
    async def scenario() -> None:
        hub = EventHub(max_queued=3)
        slow, fast = hub.subscribe(), hub.subscribe()
        received: list[AnyEvent] = []
        for number in range(1, 5):
            hub.publish(make_event(number=number))
            received += _drain(fast.queue)
        assert [e.id for e in received] == [
            make_event(number=n).id for n in range(1, 5)
        ]
        assert hub.subscriber_count == 1
        assert slow.dropped.is_set() and not fast.dropped.is_set()
        hub.publish(make_event(number=5))
        assert slow.queue.qsize() == 3  # nothing more is queued for it

    asyncio.run(scenario())
