"""The service takes an actor claim only (review round 2, item 4)."""

import asyncio
from collections.abc import Callable, Coroutine
from pathlib import Path
from typing import Any

import pytest

from kaban.board_service import BoardService
from kaban.events import EventHub, EventIdGenerator
from kaban.identity import ActorClaim
from kaban.models import NewCard
from kaban.sqlite_store import SqliteStore
from kaban.workflow import parse_workflow
from tests.helpers import snapshot
from tests.workflow_helpers import factory


def test_every_write_refuses_a_plain_name(tmp_path: Path) -> None:
    hub = EventHub()
    with SqliteStore(tmp_path) as store:
        service = BoardService(store, hub, EventIdGenerator())
        owner = ActorClaim.unproven("owner")
        asyncio.run(service.create_board("alpha", "Alpha", actor=owner))
        card = asyncio.run(service.create_card("alpha", NewCard(title="T"), owner))
        before = snapshot(tmp_path)
        listener = hub.subscribe()
        plain: Any = "owner"  # what a careless entry point might pass
        writes: list[Callable[[], Coroutine[Any, Any, object]]] = [
            lambda: service.create_board("beta", "Beta", actor=plain),
            lambda: service.rename_board("alpha", "Renamed", plain),
            lambda: service.create_card("alpha", NewCard(title="U"), plain),
            lambda: service.edit_card("alpha", card.id, {"title": "X"}, 1, plain),
            lambda: service.set_card_eta(
                "alpha", card.id, actor=plain, eta_status="on-track"
            ),
            lambda: service.move_card("alpha", card.id, "propose", plain),
            lambda: service.replace_workflow("alpha", parse_workflow(factory()), plain),
        ]
        for write in writes:
            with pytest.raises(TypeError, match="ActorClaim"):
                asyncio.run(write())
        assert snapshot(tmp_path) == before
        assert listener.queue.empty()
