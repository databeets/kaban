"""Traversal attempts sent over a raw socket, so no client normalises them."""

import socket
from pathlib import Path

from tests.test_stream import running_server
from tests.web_helpers import SECRET, make_web_dir


def raw_get(url: str, target: str) -> bytes:
    host, port = url.removeprefix("http://").split(":")
    request = (
        f"GET {target} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nConnection: close\r\n\r\n"
    )
    with socket.create_connection((host, int(port)), timeout=5) as sock:
        sock.sendall(request.encode())
        chunks = []
        while chunk := sock.recv(65536):
            chunks.append(chunk)
    return b"".join(chunks)


def test_traversal_over_raw_requests(tmp_path: Path) -> None:
    web = make_web_dir(tmp_path)
    absolute = str(tmp_path.resolve() / "secret.txt")
    targets = [
        "/../secret.txt",
        "/assets/../../secret.txt",
        "/%2e%2e/secret.txt",
        "//index.html",
        "/assets//app-1a2b3c.js",
        "/..%2Fsecret.txt",
        "/..%5Csecret.txt",
        f"/{absolute}",
        f"/%2F{absolute.lstrip('/')}",
    ]
    with running_server(tmp_path / "data", web_dir=web) as server:
        for target in targets:
            answer = raw_get(server.url, target)
            assert answer.startswith(b"HTTP/1.1 404"), (target, answer[:60])
            assert SECRET not in answer
