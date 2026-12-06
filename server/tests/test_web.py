from pathlib import Path

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from starlette.types import Receive, Scope, Send

from kaban.api import _add_error_handlers
from kaban.config import ConfigError
from kaban.web import (
    CONTENT_SECURITY_POLICY,
    CONTENT_TYPES,
    WebApp,
    check_web_dir,
    content_type_of,
    find_file,
    is_malformed,
)
from tests.helpers import assert_error, build_app
from tests.web_helpers import INDEX, make_web_dir

# --- check_web_dir ---------------------------------------------------------


def _site(path: Path) -> Path:
    path.mkdir(parents=True)
    (path / "index.html").write_text("x")
    return path


def test_check_accepts_siblings_and_leaves_no_trace(tmp_path: Path) -> None:
    web = _site(tmp_path / "web")
    before = sorted(tmp_path.rglob("*"))
    check_web_dir(web, tmp_path / "data")
    assert sorted(tmp_path.rglob("*")) == before


def test_check_accepts_inside_link_and_linked_folder(tmp_path: Path) -> None:
    web = tmp_path / "release"
    web.mkdir()
    (web / "real.html").write_text("x")
    (web / "index.html").symlink_to("real.html")
    (tmp_path / "current").symlink_to(web, target_is_directory=True)
    check_web_dir(tmp_path / "current", tmp_path / "data")


def test_check_refuses_missing_and_file(tmp_path: Path) -> None:
    with pytest.raises(ConfigError):
        check_web_dir(tmp_path / "nothing", tmp_path / "data")
    assert not (tmp_path / "nothing").exists()
    (tmp_path / "f").write_text("x")
    with pytest.raises(ConfigError):
        check_web_dir(tmp_path / "f", tmp_path / "data")


def test_check_refuses_bad_index(tmp_path: Path) -> None:
    empty = tmp_path / "empty"
    empty.mkdir()
    with pytest.raises(ConfigError):
        check_web_dir(empty, tmp_path / "data")
    folder = tmp_path / "folder"
    (folder / "index.html").mkdir(parents=True)
    with pytest.raises(ConfigError):
        check_web_dir(folder, tmp_path / "data")
    outside = tmp_path / "outside.html"
    outside.write_text("x")
    linked = tmp_path / "linked"
    linked.mkdir()
    (linked / "index.html").symlink_to(outside)
    with pytest.raises(ConfigError):
        check_web_dir(linked, tmp_path / "data")


def test_check_refuses_overlap(tmp_path: Path) -> None:
    web = _site(tmp_path / "web")
    with pytest.raises(ConfigError):
        check_web_dir(web, web)
    with pytest.raises(ConfigError):
        check_web_dir(web, web / "data")  # does not exist yet
    with pytest.raises(ConfigError):
        check_web_dir(web, tmp_path)  # web inside data


# --- content types, malformed paths, lookup --------------------------------

TABLE = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".mjs": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".json": "application/json",
    ".map": "application/json",
    ".webmanifest": "application/manifest+json",
    ".txt": "text/plain; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
    ".avif": "image/avif",
    ".ico": "image/x-icon",
    ".woff2": "font/woff2",
    ".woff": "font/woff",
    ".ttf": "font/ttf",
    ".otf": "font/otf",
    ".wasm": "application/wasm",
}


def test_content_type_table() -> None:
    assert CONTENT_TYPES == TABLE
    for extension, expected in TABLE.items():
        assert content_type_of(f"a-1{extension}") == expected
    assert content_type_of("APP-1A2B.JS") == TABLE[".js"]
    assert content_type_of("data.xyz") == "application/octet-stream"
    assert content_type_of("LICENSE") == "application/octet-stream"


@pytest.mark.parametrize(
    "raw",
    [
        b"/../index.html",
        b"/assets/../index.html",
        b"/./index.html",
        b"/boards/..",
        b"/%2e%2e/index.html",
        b"/assets/%2E%2E/index.html",
        b"/.%2e/index.html",
        b"/assets%2Fapp.js",
        b"/assets%2fapp.js",
        b"/assets%5Capp.js",
        b"/assets\\app.js",
        b"//index.html",
        b"/assets//app.js",
        b"/index.html%00.js",
        b"/boards/%0Afactory",
        b"/%FF%FE.txt",
        b"/a%C2%85b",
    ],
)
def test_malformed_paths(raw: bytes) -> None:
    assert is_malformed(raw)


@pytest.mark.parametrize(
    "raw",
    [b"/", b"/boards/factory/", b"/assets/my%20file.txt", b"/assets/caf%C3%A9.txt"],
)
def test_wellformed_paths(raw: bytes) -> None:
    assert not is_malformed(raw)


def test_find_file(tmp_path: Path) -> None:
    web = make_web_dir(tmp_path)
    assert find_file(web, ["favicon.ico"]) == (web / "favicon.ico").resolve()
    assert find_file(web, ["assets", "fonts", "body-9f8e.woff2"]) is not None
    assert (
        find_file(web, ["assets", "app.js"])
        == (web / "assets" / "app-1a2b3c.js").resolve()
    )
    for none in (
        [],
        ["docs"],
        [".env"],
        [".git", "config"],
        ["assets", ".DS_Store"],
        ["leak.txt"],
        ["out", "secret.txt"],
        ["nothing"],
    ):
        assert find_file(web, none) is None
    (web / "new.txt").write_text("x")
    assert find_file(web, ["new.txt"]) is not None
    (web / "new.txt").unlink()
    assert find_file(web, ["new.txt"]) is None


# --- WebApp over a minimal app ---------------------------------------------


@pytest.fixture
def web(tmp_path: Path) -> Path:
    return make_web_dir(tmp_path)


@pytest.fixture
def minimal(web: Path) -> TestClient:
    async def not_found(scope: Scope, receive: Receive, send: Send) -> None:
        raise HTTPException(404)

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    _add_error_handlers(app)
    app.router.default = WebApp(web, not_found)
    return TestClient(app, base_url="http://localhost")


PAGE_PATHS = [
    "/",
    "/index.html",
    "/boards/factory",
    "/boards/factory/",
    "/apix",
    "/robots.txt",
    "/docs",
    "/docs/",
    "/assets",
    "/.env",
    "/leak.txt",
    "/out/secret.txt",
    "/.git/config",
]
NOT_FOUND_PATHS = [
    "/assets/missing.js",
    "/assets/",
    "/assets/fonts",
    "/assets/.DS_Store",
    "/assets/leak.txt",
    "/api",
    "/api/",
    "/api/x.js",
    "/%61pi/v1/x",
]
MALFORMED_PATHS = [
    "/%2e%2e/index.html",
    "/assets%2Fapp-1a2b3c.js",
    "/%FF%FE.txt",
    "/index.html%00.js",
]


def test_files(minimal: TestClient) -> None:
    js = minimal.get("/assets/app-1a2b3c.js?v=2")
    assert js.status_code == 200
    assert js.content == b"console.log(1)\n"
    assert js.headers["content-type"] == "text/javascript; charset=utf-8"
    assert js.headers["cache-control"] == "public, max-age=31536000, immutable"
    assert js.headers["content-security-policy"] == CONTENT_SECURITY_POLICY
    assert js.headers["x-content-type-options"] == "nosniff"
    assert minimal.get("/assets/logo-77aa.png").content == bytes(range(256))
    assert minimal.get("/assets/my%20file.txt").content == b"spaced"
    assert minimal.get("/assets/caf%C3%A9.txt").content == b"cafe"
    assert minimal.get("/assets/app.js").content == b"console.log(1)\n"
    assert minimal.get("/favicon.ico").headers["cache-control"] == "no-cache"


@pytest.mark.parametrize("path", PAGE_PATHS)
def test_page_addresses(minimal: TestClient, path: str) -> None:
    page = minimal.get(path)
    assert page.status_code == 200
    assert page.content == INDEX
    assert page.headers["content-type"] == "text/html; charset=utf-8"
    assert page.headers["cache-control"] == "no-cache"
    assert page.headers["content-security-policy"] == CONTENT_SECURITY_POLICY
    assert page.headers["x-content-type-options"] == "nosniff"
    assert not any(name.startswith("access-control-") for name in page.headers)
    assert "location" not in page.headers


@pytest.mark.parametrize("path", NOT_FOUND_PATHS + MALFORMED_PATHS)
def test_json_404(minimal: TestClient, path: str) -> None:
    response = minimal.get(path)
    assert_error(response, 404)
    assert "content-security-policy" not in response.headers


@pytest.mark.parametrize("method", ["POST", "PUT", "DELETE", "PATCH", "OPTIONS"])
def test_other_methods_are_405(minimal: TestClient, method: str) -> None:
    response = minimal.request(method, "/boards/factory")
    assert_error(response, 405)
    assert response.headers["allow"] == "GET, HEAD"


@pytest.mark.parametrize("path", ["/assets/app-1a2b3c.js", "/boards/factory"])
def test_head_matches_get(minimal: TestClient, path: str) -> None:
    got = minimal.get(path)
    head = minimal.head(path)
    assert head.status_code == 200
    assert head.content == b""
    for name in (
        "content-type",
        "cache-control",
        "content-security-policy",
        "x-content-type-options",
    ):
        assert head.headers[name] == got.headers[name]


def test_head_of_missing_asset(minimal: TestClient) -> None:
    head = minimal.head("/assets/missing.js")
    assert head.status_code == 404
    assert head.content == b""


def test_fresh_reads_and_index_removed(minimal: TestClient, web: Path) -> None:
    (web / "index.html").write_bytes(b"new")
    (web / "assets" / "app-4d5e6f.js").write_bytes(b"new js")
    (web / "assets" / "app-1a2b3c.js").unlink()
    assert minimal.get("/").content == b"new"
    assert minimal.get("/assets/app-4d5e6f.js").content == b"new js"
    assert_error(minimal.get("/assets/app-1a2b3c.js"), 404)
    (web / "index.html").unlink()
    assert_error(minimal.get("/"), 404)
    assert minimal.get("/assets/app-4d5e6f.js").status_code == 200
    (web / "index.html").write_bytes(b"newer")
    assert minimal.get("/").content == b"newer"


# --- wired into create_app -------------------------------------------------


def _client(tmp_path: Path, web: Path | None) -> TestClient:
    return TestClient(
        build_app(tmp_path / "data", web_dir=web), base_url="http://localhost"
    )


def test_create_app_with_web_dir(tmp_path: Path) -> None:
    web = make_web_dir(tmp_path)
    (web / "api" / "v1").mkdir(parents=True)
    (web / "api" / "v1" / "boards").write_bytes(b"not json")
    (web / "api" / "x.js").write_bytes(b"x")
    with _client(tmp_path, web) as client:
        assert client.get("/").content == INDEX
        boards = client.get("/api/v1/boards")
        assert boards.json() == {"boards": []}
        assert "content-security-policy" not in boards.headers
        for path in (
            "/api",
            "/api/",
            "/api/v1/nosuch",
            "/%61pi/v1/nosuch",
            "/api/x.js",
        ):
            assert_error(client.get(path), 404)
        assert_error(client.post("/api/nosuch", json={"actor": "owner"}), 404)
        assert_error(client.delete("/api/v1/boards"), 405)
        created = client.post(
            "/api/v1/boards", json={"key": "alpha", "name": "A", "actor": "owner"}
        )
        assert created.status_code == 201


def test_create_app_without_web_dir(tmp_path: Path) -> None:
    (tmp_path / "index.html").write_text("x")
    with _client(tmp_path, None) as client:
        for path in ("/", "/index.html", "/boards"):
            assert_error(client.get(path), 404)
        assert_error(client.post("/boards", json={"actor": "owner"}), 404)


def test_safety_runs_before_the_web_app(tmp_path: Path) -> None:
    web = make_web_dir(tmp_path)
    json_type = {"Content-Type": "application/json"}
    evil = {"Origin": "https://evil.example"}
    body = {"key": "other", "name": "Other", "actor": "owner"}
    with _client(tmp_path, web) as client:
        for path in ("/", "/boards/factory", "/assets/app-1a2b3c.js"):
            assert_error(client.get(path, headers={"Host": "rebind.example"}), 421)
        for host in ("localhost:4180", "127.0.0.1:4180"):
            assert client.get("/", headers={"Host": host}).content == INDEX
        assert_error(client.post("/boards", json=body, headers=evil), 403)
        text = {"Content-Type": "text/plain"}
        assert_error(client.post("/boards", content=b"{}", headers=text), 415)
        big = b'{"a": "' + b"x" * 1_048_568 + b'"}'
        assert len(big) == 1_048_577
        assert_error(client.post("/boards", content=big, headers=json_type), 413)
        post = client.post("/boards", json=body)
        assert_error(post, 405)
        assert post.headers["allow"] == "GET, HEAD"
        assert client.get("/api/v1/boards").json() == {"boards": []}
        preflight = {**evil, "Access-Control-Request-Method": "GET"}
        for response in (
            client.get("/", headers=evil),
            client.get("/assets/app-1a2b3c.js", headers=evil),
            client.options("/boards/factory", headers=preflight),
        ):
            assert not any(n.startswith("access-control-") for n in response.headers)
        assert client.get("/", headers=evil).status_code == 200
