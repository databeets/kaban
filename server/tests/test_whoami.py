"""`GET /api/v1/whoami`, and runs with identity on (the `actor-identity` delta)."""

from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest

from tests.helpers import snapshot
from tests.identity_helpers import (
    Identity,
    add_token,
    bearer,
    drain,
    identity_app,
    unknown_token,
)
from tests.process_helpers import base_env, running_server


@pytest.fixture
def ident(tmp_path: Path) -> Iterator[Identity]:
    with identity_app(tmp_path) as running:
        yield running


def test_the_dispatchers_token(ident: Identity) -> None:
    response = ident.client.get("/api/v1/whoami", headers=ident.d)
    assert response.status_code == 200
    assert response.json() == {"identity": True, "actor": "dispatcher"}
    assert set(response.json()) == {"identity", "actor"}


def test_asking_changes_nothing(ident: Identity) -> None:
    listener = ident.subscribe()
    before = snapshot(ident.data_dir)
    tokens = ident.tokens_file.read_bytes()
    response = ident.client.get("/api/v1/whoami", headers=ident.o)
    assert response.json() == {"identity": True, "actor": "owner"}
    assert drain(listener) == [] and snapshot(ident.data_dir) == before
    assert ident.tokens_file.read_bytes() == tokens


def test_no_token_is_refused_as_a_write_is(ident: Identity) -> None:
    write = ident.client.post("/api/v1/boards/alpha/cards", json={"title": "A"})
    assert write.status_code == 401
    for headers in ({}, bearer(unknown_token()), {"Authorization": "Bearer x"}):
        response = ident.client.get("/api/v1/whoami", headers=headers)
        assert response.status_code == 401
        assert response.content == write.content
        assert response.headers["www-authenticate"] == write.headers["www-authenticate"]


def test_tokens_file_gone(ident: Identity) -> None:
    ident.tokens_file.rename(ident.tokens_file.with_name("moved.json"))
    response = ident.client.get("/api/v1/whoami", headers=ident.o)
    assert response.status_code == 503 and set(response.json()) == {"error"}


def test_host_before_the_token(ident: Identity) -> None:
    response = ident.client.get("/api/v1/whoami", headers={"Host": "rebind.example"})
    assert response.status_code == 421


def test_other_reads_stay_open(ident: Identity) -> None:
    assert ident.client.get("/api/v1/boards").status_code == 200
    assert ident.client.get("/api/v1/boards/alpha/open-runs").status_code == 200


def test_an_agents_token_reports_only_its_own_runs(ident: Identity) -> None:
    agent, _ = add_token(ident.tokens_file, "agent:planner")
    first = ident.card()["id"]
    second = ident.card()["id"]
    for card, lane in ((first, "propose"), (second, "implement")):
        moved = ident.client.post(
            f"/api/v1/boards/alpha/cards/{card}/move",
            json={"lane": lane},
            headers=ident.o,
        )
        assert moved.status_code == 200
    claims: list[tuple[str, dict[str, str]]] = [
        (first, {"reporter": "agent:planner"}),
        (second, {}),
    ]
    for card, extra in claims:
        claimed = ident.client.post(
            f"/api/v1/boards/alpha/cards/{card}/runs",
            json={"lane_revision": 2, **extra},
            headers=ident.d,
        )
        assert claimed.status_code == 201, claimed.text
        assert claimed.json()["claimed_by"] == "dispatcher"
    # The agent's token cannot claim, even naming no actor.
    refused = ident.client.post(
        f"/api/v1/boards/alpha/cards/{first}/runs",
        json={"lane_revision": 2},
        headers=bearer(agent),
    )
    assert refused.status_code == 403
    statuses = []
    for card in (first, second):
        response = ident.client.post(
            f"/api/v1/boards/alpha/cards/{card}/runs/r1/report",
            json={"state": "done"},
            headers=bearer(agent),
        )
        statuses.append(response.status_code)
    assert statuses == [200, 403]
    run = ident.client.get(f"/api/v1/boards/alpha/cards/{second}/runs/r1").json()
    assert run["state"] == "claimed"
    done = ident.client.get(f"/api/v1/boards/alpha/cards/{first}/runs/r1").json()
    assert done["ended_by"] == "agent:planner"
    # A claim or report naming another actor than the token's is refused.
    mismatch = ident.client.post(
        f"/api/v1/boards/alpha/cards/{second}/runs/r1/report",
        json={"state": "failed", "actor": "owner"},
        headers=ident.d,
    )
    assert mismatch.status_code == 403
    no_token = ident.client.post(
        f"/api/v1/boards/alpha/cards/{second}/runs/r1/report",
        json={"state": "failed", "actor": "dispatcher"},
    )
    assert no_token.status_code == 401


def test_whoami_against_a_real_server(tmp_path: Path) -> None:
    folder = tmp_path / "keys"
    folder.mkdir(mode=0o700)
    tokens_file = folder / "tokens.json"
    dispatcher, _ = add_token(tokens_file, "dispatcher")
    data_dir = tmp_path / "data"
    env = base_env(KABAN_DATA_DIR=data_dir, KABAN_TOKENS_FILE=tokens_file)
    with running_server(tmp_path, env) as server:
        answer = httpx.get(f"{server.url}/api/v1/whoami", headers=bearer(dispatcher))
        assert answer.status_code == 200
        assert answer.json() == {"identity": True, "actor": "dispatcher"}
        refused = httpx.get(f"{server.url}/api/v1/whoami")
        write = httpx.post(
            f"{server.url}/api/v1/boards", json={"key": "alpha", "name": "A"}
        )
        assert refused.status_code == write.status_code == 401
        assert refused.content == write.content
    env = base_env(KABAN_DATA_DIR=data_dir)
    with running_server(tmp_path, env) as server:
        for headers in ({}, bearer(dispatcher)):
            answer = httpx.get(f"{server.url}/api/v1/whoami", headers=headers)
            assert answer.content == b'{"identity":false,"actor":null}'
