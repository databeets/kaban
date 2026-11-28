from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tests.helpers import build_app


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    with TestClient(
        build_app(tmp_path / "data"), base_url="http://localhost"
    ) as test_client:
        yield test_client
