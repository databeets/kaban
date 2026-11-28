"""Answering requests outside the API with a built web app from a folder.

`WebApp` is installed as the router's default handler, so it only sees requests
that no API route matched, after the request-safety checks have passed.
"""

import unicodedata
from pathlib import Path
from urllib.parse import unquote_to_bytes

from starlette.exceptions import HTTPException
from starlette.responses import FileResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from kaban.config import ConfigError

API_PATH = "/api"
ASSETS_PREFIX = "/assets/"
INDEX_NAME = "index.html"
ALLOWED_METHODS = ("GET", "HEAD")
ALLOW_HEADER = ", ".join(ALLOWED_METHODS)

CACHE_NO_CACHE = "no-cache"
CACHE_IMMUTABLE = "public, max-age=31536000, immutable"
CONTENT_SECURITY_POLICY = (
    "default-src 'self'; img-src 'self' data:; font-src 'self' data:; "
    "object-src 'none'; base-uri 'none'; form-action 'none'; "
    "frame-ancestors 'none'"
)

DEFAULT_CONTENT_TYPE = "application/octet-stream"
HTML_CONTENT_TYPE = "text/html; charset=utf-8"
CONTENT_TYPES: dict[str, str] = {
    ".html": HTML_CONTENT_TYPE,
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


def content_type_of(name: str) -> str:
    """The content type for a file name, from the fixed table."""
    dot = name.rfind(".")
    extension = name[dot:].lower() if dot > 0 else ""
    return CONTENT_TYPES.get(extension, DEFAULT_CONTENT_TYPE)


def is_malformed(raw_path: bytes) -> bool:
    """True for a path that must answer 404 outright (see the spec).

    `raw_path` is the path as sent, still percent-encoded, without the query.
    """
    lowered = raw_path.lower()
    if b"%2f" in lowered or b"%5c" in lowered:
        return True
    try:
        decoded = unquote_to_bytes(raw_path).decode("utf-8")
    except UnicodeDecodeError:
        return True
    if "\\" in decoded or "//" in decoded:
        return True
    if any(unicodedata.category(char) == "Cc" for char in decoded):
        return True
    return any(segment in (".", "..") for segment in decoded.split("/"))


def _segments(path: str) -> list[str]:
    parts = path.split("/")
    if parts and parts[0] == "":
        parts = parts[1:]
    if parts and parts[-1] == "":
        parts = parts[:-1]
    return parts


def find_file(web_dir: Path, segments: list[str]) -> Path | None:
    """The regular file inside `web_dir` that the segments name, or None.

    The root and the candidate are resolved on each call, and the candidate must
    lie inside the root after following every link, so nothing outside the
    folder can be opened whatever the segments are.
    """
    if any(segment.startswith(".") for segment in segments):
        return None
    try:
        root = web_dir.resolve()
        candidate = root.joinpath(*segments).resolve()
        if candidate == root or not candidate.is_relative_to(root):
            return None
        return candidate if candidate.is_file() else None
    except OSError, ValueError, RuntimeError:
        return None


def check_web_dir(web_dir: Path, data_dir: Path) -> None:
    """Raise `ConfigError` if the web app folder cannot be served. Creates nothing."""
    if not web_dir.is_dir():
        raise ConfigError(f"KABAN_WEB_DIR {web_dir} is not a folder")
    if find_file(web_dir, [INDEX_NAME]) is None:
        raise ConfigError(f"KABAN_WEB_DIR {web_dir} has no {INDEX_NAME} file")
    web = web_dir.resolve()
    data = data_dir.resolve()
    if web.is_relative_to(data) or data.is_relative_to(web):
        raise ConfigError(
            f"KABAN_WEB_DIR {web_dir} and KABAN_DATA_DIR {data_dir} overlap"
        )


class WebApp:
    """ASGI callable that serves files from a folder, or `index.html`."""

    def __init__(self, web_dir: Path, fallback: ASGIApp) -> None:
        self._web_dir = web_dir
        self._fallback = fallback

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._fallback(scope, receive, send)
            return
        path: str = scope["path"]
        if path == API_PATH or path.startswith(API_PATH + "/"):
            raise HTTPException(404)
        if scope["method"] not in ALLOWED_METHODS:
            raise HTTPException(405, headers={"Allow": ALLOW_HEADER})
        raw_path: bytes = scope.get("raw_path") or path.encode("utf-8")
        if is_malformed(raw_path.split(b"?", 1)[0]):
            raise HTTPException(404)
        found = find_file(self._web_dir, _segments(path))
        if found is not None:
            name = _segments(path)[-1]
            response = _file_response(
                found, path.startswith(ASSETS_PREFIX), content_type_of(name)
            )
        elif path.startswith(ASSETS_PREFIX):
            raise HTTPException(404)
        else:
            index = find_file(self._web_dir, [INDEX_NAME])
            if index is None:
                raise HTTPException(404)
            response = _file_response(index, False, HTML_CONTENT_TYPE)
        await response(scope, receive, send)


def _file_response(file: Path, immutable: bool, content_type: str) -> FileResponse:
    headers = {
        "Cache-Control": CACHE_IMMUTABLE if immutable else CACHE_NO_CACHE,
        "Content-Security-Policy": CONTENT_SECURITY_POLICY,
        "X-Content-Type-Options": "nosniff",
    }
    return FileResponse(
        file,
        headers=headers,
        media_type=content_type,
    )
