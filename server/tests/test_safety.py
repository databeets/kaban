import asyncio
import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from starlette.types import Message, Receive, Scope, Send

from kaban.safety import DRAIN_MAX_BYTES, MAX_BODY_BYTES, RequestGuard
from tests.helpers import build_app, snapshot

JSON = {"Content-Type": "application/json"}
ALPHA = {"key": "alpha", "name": "A", "actor": "o"}


def error_of(response: Any, status: int) -> str:
    assert response.status_code == status, response.text
    body = response.json()
    assert set(body) == {"error"}
    message: str = body["error"]
    assert message
    return message


@pytest.fixture
def api(client: TestClient) -> TestClient:
    assert client.post("/api/v1/boards", json=ALPHA).status_code == 201
    return client


@pytest.mark.parametrize(
    "host",
    [
        "evil.example",
        "localhost.evil.example",
        "127.0.0.2",
        "[::1]",
        "x:1:2",
        "localhost:0",
        "localhost:99999",
        "127.0.0.1:65536",
    ],
)
def test_other_hosts_are_421_on_every_method_and_path(
    client: TestClient, host: str
) -> None:
    for method, path in (
        ("GET", "/api/v1/boards"),
        ("GET", "/api/v1/events/stream"),
        ("GET", "/nowhere"),
        ("POST", "/api/v1/boards"),
    ):
        response = client.request(method, path, headers={"Host": host, **JSON})
        error_of(response, 421)


@pytest.mark.parametrize(
    "host", ["localhost", "127.0.0.1", "LOCALHOST:4100", "127.0.0.1:1"]
)
def test_loopback_hosts_are_accepted(client: TestClient, host: str) -> None:
    assert client.get("/api/v1/boards", headers={"Host": host}).status_code == 200


@pytest.mark.parametrize(
    "origin",
    [
        "http://evil.example",
        "https://evil.example",
        "null",
        "http://localhost.evil.com",
        "http://127.0.0.1.evil.com:3000",
        "http://localhost:3000/x",
        "https://localhost/path",
        "http://[::1]",
        "https://[::1]:5173",
        "http://localhost:99999",
        "https://localhost:65536",
        "http://localhost:0",
        "http://localhost:080",
        "http://user@localhost:3000",
        "https://user:pass@127.0.0.1",
        "ftp://localhost:3000",
    ],
)
def test_foreign_origin_on_post_is_403_and_changes_nothing(
    client: TestClient, tmp_path: Path, origin: str
) -> None:
    before = snapshot(tmp_path)
    response = client.post("/api/v1/boards", json=ALPHA, headers={"Origin": origin})
    error_of(response, 403)
    assert snapshot(tmp_path) == before


@pytest.mark.parametrize(
    "origin",
    [
        "http://localhost:3000",
        "http://127.0.0.1",
        "http://127.0.0.1:4100",
        "https://localhost",
        "https://localhost:5173",
        "https://127.0.0.1",
        "https://127.0.0.1:65535",
    ],
)
def test_loopback_origin_and_no_origin_are_fine(
    client: TestClient, origin: str
) -> None:
    response = client.post("/api/v1/boards", json=ALPHA, headers={"Origin": origin})
    assert response.status_code == 201


def test_origin_is_only_checked_on_posts(client: TestClient) -> None:
    response = client.get("/api/v1/boards", headers={"Origin": "http://evil.example"})
    assert response.status_code == 200


def test_order_of_refusals(api: TestClient) -> None:
    bad = {
        "Host": "evil.example",
        "Origin": "http://evil.example",
        "Content-Type": "text/plain",
    }
    huge = b"x" * (MAX_BODY_BYTES + 1)
    # Host beats Origin beats content type beats size.
    error_of(api.post("/api/v1/boards", content=huge, headers=bad), 421)
    del bad["Host"]
    error_of(api.post("/api/v1/boards", content=huge, headers=bad), 403)
    del bad["Origin"]
    error_of(api.post("/api/v1/boards", content=huge, headers=bad), 415)
    # Size beats unknown board.
    error_of(api.post("/api/v1/boards/nosuch/cards", content=huge, headers=JSON), 413)
    # Unknown board and unknown card beat an invalid body.
    error_of(api.post("/api/v1/boards/nosuch/cards", json={"x": 1}), 404)
    error_of(api.post("/api/v1/boards/nosuch/cards/task-0001/move", json={}), 404)
    error_of(api.post("/api/v1/boards/alpha/cards/task-0001/move", json={}), 404)
    # Then validation.
    error_of(api.post("/api/v1/boards/alpha/cards", json={"x": 1}), 400)


def padded_card(size: int) -> bytes:
    """A valid create body whose length is exactly `size` bytes."""
    head = '{"title": "T", "actor": "o", "body": "'
    tail = '"}'
    return (head + "x" * (size - len(head) - len(tail)) + tail).encode()


def test_body_at_the_limit_is_accepted_and_over_it_is_413(
    api: TestClient, tmp_path: Path
) -> None:
    ok = api.post(
        "/api/v1/boards/alpha/cards", content=padded_card(MAX_BODY_BYTES), headers=JSON
    )
    assert ok.status_code == 201
    before = snapshot(tmp_path)
    over = api.post(
        "/api/v1/boards/alpha/cards",
        content=padded_card(MAX_BODY_BYTES + 1),
        headers=JSON,
    )
    error_of(over, 413)
    assert snapshot(tmp_path) == before


def test_chunked_body_over_the_limit_is_413(api: TestClient) -> None:
    def chunks() -> Any:
        for _ in range(MAX_BODY_BYTES // 65536 + 2):
            yield b"x" * 65536

    response = api.post("/api/v1/boards/alpha/cards", content=chunks(), headers=JSON)
    error_of(response, 413)


def test_guard_stops_reading_an_endless_body() -> None:
    reads = 0
    chunk = b"x" * 65536
    sent: list[Message] = []

    async def receive() -> Message:
        nonlocal reads
        reads += 1
        return {"type": "http.request", "body": chunk, "more_body": True}

    async def send(message: Message) -> None:
        sent.append(message)

    async def app(scope: Scope, receive: Receive, send: Send) -> None:
        raise AssertionError("the app must not run")

    scope: Scope = {
        "type": "http",
        "method": "POST",
        "headers": [(b"host", b"localhost"), (b"content-type", b"application/json")],
    }
    asyncio.run(RequestGuard(app)(scope, receive, send))
    assert sent[0]["status"] == 413
    assert json.loads(sent[1]["body"])["error"]
    # Reading stops at the size limit, then the drain is bounded too.
    assert reads * len(chunk) <= MAX_BODY_BYTES + DRAIN_MAX_BYTES + 2 * len(chunk)
    # The drain gave up, so the client is told the connection will close.
    assert (b"connection", b"close") in sent[0]["headers"]


def test_guard_passes_lifespan_through() -> None:
    seen: list[str] = []

    async def app(scope: Scope, receive: Receive, send: Send) -> None:
        seen.append(scope["type"])

    async def receive() -> Message:
        return {"type": "lifespan.startup"}

    async def send(message: Message) -> None:
        pass

    asyncio.run(RequestGuard(app)({"type": "lifespan"}, receive, send))
    assert seen == ["lifespan"]


def test_a_fresh_app_is_guarded_in_the_same_way(tmp_path: Path) -> None:
    with TestClient(build_app(tmp_path), base_url="http://localhost") as fresh:
        error_of(fresh.get("/api/v1/boards", headers={"Host": "x.example"}), 421)


def test_charset_and_localhost_origin_from_a_dev_server_is_accepted(
    api: TestClient,
) -> None:
    response = api.post(
        "/api/v1/boards/alpha/cards",
        content='{"title": "A", "actor": "owner"}',
        headers={
            "Content-Type": "application/json; charset=utf-8",
            "Origin": "http://localhost:5173",
        },
    )
    assert response.status_code == 201


@pytest.mark.parametrize(
    "media", ["Application/JSON", "application/json;charset=UTF-8"]
)
def test_media_type_is_case_insensitive(client: TestClient, media: str) -> None:
    response = client.post(
        "/api/v1/boards", content=json.dumps(ALPHA), headers={"Content-Type": media}
    )
    assert response.status_code == 201


@pytest.mark.parametrize(
    "origin",
    ["HTTP://EVIL.example", "HTTPS://EVIL.example", "https://localhost:99999"],
)
def test_non_loopback_and_invalid_port_origins_are_403(
    client: TestClient, origin: str
) -> None:
    response = client.post("/api/v1/boards", json=ALPHA, headers={"Origin": origin})
    error_of(response, 403)


@pytest.mark.parametrize(
    "origin", ["HTTP://LOCALHOST:5173", "HTTPS://LOCALHOST:5173", "HTTPS://127.0.0.1"]
)
def test_origin_case_is_ignored_for_loopback(client: TestClient, origin: str) -> None:
    response = client.post("/api/v1/boards", json=ALPHA, headers={"Origin": origin})
    assert response.status_code == 201


def test_move_without_content_type_and_text_plain_create_change_nothing(
    api: TestClient, tmp_path: Path
) -> None:
    card = api.post(
        "/api/v1/boards/alpha/cards", json={"title": "A", "actor": "o"}
    ).json()
    before = snapshot(tmp_path)
    body = '{"lane": "propose", "actor": "owner"}'
    error_of(
        api.post(f"/api/v1/boards/alpha/cards/{card['id']}/move", content=body), 415
    )
    form = {"Content-Type": "application/x-www-form-urlencoded"}
    error_of(
        api.post(
            "/api/v1/boards", content="key=other&name=Other&actor=owner", headers=form
        ),
        415,
    )
    assert snapshot(tmp_path) == before


def test_invalid_utf8_body_is_400(api: TestClient, tmp_path: Path) -> None:
    before = snapshot(tmp_path)
    raw = b'{"title": "A\xff", "actor": "o"}'
    error_of(api.post("/api/v1/boards/alpha/cards", content=raw, headers=JSON), 400)
    surrogate = b'{"title": "A\xed\xa0\x80", "actor": "o"}'
    error_of(
        api.post("/api/v1/boards/alpha/cards", content=surrogate, headers=JSON), 400
    )
    assert snapshot(tmp_path) == before


def test_no_redirect_for_a_trailing_slash(client: TestClient) -> None:
    response = client.get("/api/v1/boards/", follow_redirects=False)
    error_of(response, 404)
    assert "location" not in response.headers


def test_openapi_keeps_the_request_bodies(client: TestClient) -> None:
    paths = client.get("/api/openapi.json").json()["paths"]
    for path in ("/api/v1/boards", "/api/v1/boards/{board}/cards"):
        schema = paths[path]["post"]["requestBody"]["content"]["application/json"]
        assert schema["schema"]["properties"]
    move = paths["/api/v1/boards/{board}/cards/{card_id}/move"]["post"]
    assert (
        "lane"
        in move["requestBody"]["content"]["application/json"]["schema"]["properties"]
    )


def test_deeply_nested_json_is_400_not_500(api: TestClient) -> None:
    error_of(
        api.post("/api/v1/boards/alpha/cards", content="[" * 100000, headers=JSON), 400
    )


@pytest.mark.parametrize("kind", ["host", "origin", "type", "length", "chunked"])
def test_refusals_read_the_rest_of_the_body_before_answering(kind: str) -> None:
    headers = [(b"host", b"localhost"), (b"content-type", b"application/json")]
    status = 413
    if kind == "host":
        headers[0] = (b"host", b"evil.example")
        status = 421
    if kind == "origin":
        headers.append((b"origin", b"http://evil.example"))
        status = 403
    if kind == "type":
        headers[1] = (b"content-type", b"text/plain")
        status = 415
    if kind == "length":
        headers.append((b"content-length", str(MAX_BODY_BYTES + 1).encode()))
    parts = 30
    pending = [
        {"type": "http.request", "body": b"x" * 65536, "more_body": n < parts - 1}
        for n in range(parts)
    ]
    sent: list[Message] = []

    async def receive() -> Message:
        return pending.pop(0)

    async def send(message: Message) -> None:
        if message["type"] == "http.response.start":
            assert not pending, "answered before the body was read"
        sent.append(message)

    async def app(scope: Scope, receive: Receive, send: Send) -> None:
        raise AssertionError("the app must not run")

    scope: Scope = {"type": "http", "method": "POST", "headers": headers}
    asyncio.run(RequestGuard(app, max_body_bytes=1000)(scope, receive, send))
    assert sent[0]["status"] == status
    assert (b"connection", b"close") not in sent[0]["headers"]


def test_guard_returns_408_when_body_read_stalls() -> None:
    sent: list[Message] = []

    async def receive() -> Message:
        await asyncio.sleep(5)
        return {"type": "http.request", "body": b"{}", "more_body": False}

    async def send(message: Message) -> None:
        sent.append(message)

    async def app(scope: Scope, receive: Receive, send: Send) -> None:
        raise AssertionError("the app must not run")

    scope: Scope = {
        "type": "http",
        "method": "POST",
        "path": "/api/v1/boards",
        "headers": [(b"host", b"localhost"), (b"content-type", b"application/json")],
    }
    asyncio.run(RequestGuard(app, read_body_seconds=0.05)(scope, receive, send))
    assert sent[0]["status"] == 408
    assert (b"connection", b"close") in sent[0]["headers"]
    body = json.loads(sent[1]["body"])
    assert set(body) == {"error"} and body["error"]


def test_guard_returns_408_on_slow_drip_body() -> None:
    sent: list[Message] = []

    async def receive() -> Message:
        await asyncio.sleep(0.03)
        return {"type": "http.request", "body": b" ", "more_body": True}

    async def send(message: Message) -> None:
        sent.append(message)

    async def app(scope: Scope, receive: Receive, send: Send) -> None:
        raise AssertionError("the app must not run")

    scope: Scope = {
        "type": "http",
        "method": "POST",
        "path": "/api/v1/boards",
        "headers": [(b"host", b"localhost"), (b"content-type", b"application/json")],
    }
    asyncio.run(RequestGuard(app, read_body_seconds=0.08)(scope, receive, send))
    assert sent[0]["status"] == 408
    assert (b"connection", b"close") in sent[0]["headers"]
    assert set(json.loads(sent[1]["body"])) == {"error"}
