import socket
from collections.abc import Callable, Iterator

import pytest

from tests.fakekaban import FakeKaban
from tests.standin import Handler, Reply, StandIn


@pytest.fixture
def stand_in() -> Iterator[Callable[[Handler | Reply], StandIn]]:
    """Make stand-ins; all are stopped at the end of the test."""
    made: list[StandIn] = []

    def make(handler: Handler | Reply) -> StandIn:
        server = StandIn(handler)
        made.append(server)
        return server

    yield make
    for server in made:
        server.close()


@pytest.fixture
def closed_port() -> int:
    """A port on which nothing listens."""
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port: int = sock.getsockname()[1]
    return port


@pytest.fixture
def fake_kaban() -> Iterator[FakeKaban]:
    fake = FakeKaban()
    yield fake
    fake.close()
