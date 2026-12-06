"""Every write route has the token check (task 2.4) and the API description
says so with identity on (task 2.8)."""

from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any

import pytest
from fastapi import APIRouter
from fastapi.routing import APIRoute
from starlette.routing import BaseRoute

from tests.helpers import build_app
from tests.identity_helpers import Identity, identity_app
from tests.workflow_helpers import factory

WRITE_METHODS = {"POST", "PATCH", "PUT"}

# A body each write route accepts, so that only the actor check can refuse it.
# A write route missing here fails the walk, so a new one is looked at.
VALID_BODIES: dict[tuple[str, str], dict[str, Any]] = {
    ("POST", "/api/v1/boards"): {"key": "beta", "name": "Beta"},
    ("PATCH", "/api/v1/boards/{board}"): {"name": "Alpha Renamed"},
    ("POST", "/api/v1/boards/{board}/delete"): {"confirm": "alpha"},
    ("POST", "/api/v1/boards/{board}/cards"): {"title": "A"},
    ("POST", "/api/v1/boards/{board}/cards/{card_id}/move"): {"lane": "propose"},
    ("PATCH", "/api/v1/boards/{board}/cards/{card_id}"): {"revision": 1, "title": "X"},
    ("PUT", "/api/v1/boards/{board}/cards/{card_id}/eta"): {"eta_status": "on-track"},
    ("PUT", "/api/v1/boards/{board}/workflow"): {"workflow": factory()},
    # Runs (`add-runs`): the walk's card is in `propose` with the claimed run r1.
    ("POST", "/api/v1/boards/{board}/cards/{card_id}/runs"): {"lane_revision": 2},
    ("POST", "/api/v1/boards/{board}/cards/{card_id}/runs/{run_id}/report"): {
        "state": "running"
    },
    ("POST", "/api/v1/boards/{board}/cards/{card_id}/comments"): {"text": "x"},
}
# The one read that needs a token with identity on (`add-runs`).
WHOAMI = ("GET", "/api/v1/whoami")


@pytest.fixture
def ident(tmp_path: Path) -> Iterator[Identity]:
    with identity_app(tmp_path) as running:
        yield running


def api_routes(routes: Sequence[BaseRoute]) -> Iterator[APIRoute]:
    """Every API route, also inside included routers (FastAPI wraps those)."""
    for route in routes:
        if isinstance(route, APIRoute):
            yield route
        inner = getattr(route, "original_router", None)
        if isinstance(inner, APIRouter):
            yield from api_routes(inner.routes)


def write_routes(ident: Identity) -> list[tuple[str, str]]:
    found = []
    for route in api_routes(ident.app.routes):
        for method in sorted((route.methods or set()) & WRITE_METHODS):
            found.append((method, route.path))
    return found


def test_every_write_route_needs_the_token_and_the_tokens_actor(
    ident: Identity,
) -> None:
    card = ident.card()
    path = f"/api/v1/boards/alpha/cards/{card['id']}"
    moved = ident.client.post(f"{path}/move", json={"lane": "propose"}, headers=ident.o)
    assert moved.status_code == 200
    claim = {"lane_revision": 2}
    assert ident.client.post(f"{path}/runs", json=claim, headers=ident.d).is_success
    routes = write_routes(ident)
    assert set(routes) >= set(VALID_BODIES), "the walk must see every known route"
    for method, template in routes:
        path = template.format(board="alpha", card_id=card["id"], run_id="r1")
        assert (method, template) in VALID_BODIES, f"new write route {template}"
        body = {**VALID_BODIES[(method, template)], "actor": "owner"}
        without = ident.client.request(method, path, json=body)
        assert without.status_code == 401, (method, template)
        claimed = ident.client.request(method, path, json=body, headers=ident.d)
        assert claimed.status_code == 403, (method, template, claimed.text)
        assert "dispatcher" in claimed.json()["error"]
    assert len(routes) >= 5


# The API description (task 2.8)


def operations(schema: dict[str, Any]) -> dict[tuple[str, str], dict[str, Any]]:
    return {
        (method.upper(), path): operation
        for path, item in schema["paths"].items()
        for method, operation in item.items()
    }


def request_schema(schema: dict[str, Any], operation: dict[str, Any]) -> dict[str, Any]:
    body: dict[str, Any] = operation["requestBody"]["content"]["application/json"][
        "schema"
    ]
    return body


def test_identity_on_describes_the_token_and_the_optional_actor(
    ident: Identity,
) -> None:
    schema = ident.client.get("/api/openapi.json").json()
    assert schema["components"]["securitySchemes"]["bearer"] == {
        "type": "http",
        "scheme": "bearer",
        "description": schema["components"]["securitySchemes"]["bearer"]["description"],
    }
    found = operations(schema)
    for key in VALID_BODIES:
        operation = found[key]
        assert {"401", "403", "503"} <= set(operation["responses"]), key
        assert operation["security"] == [{"bearer": []}], key
        body = request_schema(schema, operation)
        assert "actor" in body["properties"], key
        assert "actor" not in body.get("required", []), key
    for key, operation in found.items():
        if key[0] in ("GET", "HEAD") and key != WHOAMI:
            assert "security" not in operation, key
            assert "401" not in operation["responses"], key
    assert found[WHOAMI]["security"] == [{"bearer": []}]
    assert {"401", "503"} <= set(found[WHOAMI]["responses"])


def test_identity_off_describes_the_api_as_before(tmp_path: Path) -> None:
    from fastapi.testclient import TestClient

    with TestClient(build_app(tmp_path / "data"), base_url="http://localhost") as c:
        schema = c.get("/api/openapi.json").json()
    assert "securitySchemes" not in schema["components"]
    for key in VALID_BODIES:
        operation = operations(schema)[key]
        assert (
            "401" not in operation["responses"] and "503" not in operation["responses"]
        )
        assert "security" not in operation
        assert "actor" in request_schema(schema, operation)["required"], key
