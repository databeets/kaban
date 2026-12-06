"""The client's YAML workflow reader and the server's HTTP workflow validator.

Every YAML workflow accepted by the client's reader (`definition_from_bytes`)
is sent to the real server via `POST /api/v1/boards` and must be accepted.
Malformed or unsafe YAML files in the table must be rejected by the client's
reader before reaching the server.
"""

import json
import os
import shutil
import socket
import subprocess
import time
import urllib.error
import urllib.request
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest

from kaban_client.workflow_file import (
    MAX_FILE_BYTES,
    WorkflowFileError,
    definition_from_bytes,
)

SERVER_PROJECT = Path(__file__).parent.parent.parent / "server"
EXAMPLES = Path(__file__).parent.parent / "src" / "kaban_client" / "examples"
REVIEW = (EXAMPLES / "document-review.yaml").read_text(encoding="utf-8")
FACTORY = (EXAMPLES / "factory.yaml").read_text(encoding="utf-8")
AMY = (EXAMPLES / "amy.yaml").read_text(encoding="utf-8")
REVIEWS = (EXAMPLES / "reviews.yaml").read_text(encoding="utf-8")
WRITING = (EXAMPLES / "writing.yaml").read_text(encoding="utf-8")
INCIDENTS = (EXAMPLES / "incidents.yaml").read_text(encoding="utf-8")
PROJECTS = (EXAMPLES / "projects.yaml").read_text(encoding="utf-8")
PERSONAL = (EXAMPLES / "personal.yaml").read_text(encoding="utf-8")
DASH = "    name: Drafted"  # line 4 of REVIEW

pytestmark = pytest.mark.skipif(
    shutil.which("uv") is None,
    reason="uv is not on the PATH, so the server cannot start",
)


def change(old: str, new: str, text: str = REVIEW) -> bytes:
    assert text.count(old) >= 1, old
    return text.replace(old, new, 1).encode("utf-8")


def padded(text: str, size: int) -> bytes:
    raw = text.encode("utf-8")
    return raw + b"#" * (size - len(raw) - 1) + b"\n"


# Accepted YAML workflow files: must parse in the client and be accepted by the server.
ACCEPTED_CASES: dict[str, bytes] = {
    "the document-review example": REVIEW.encode(),
    "the factory example": FACTORY.encode(),
    "the amy example": AMY.encode(),
    "the reviews example": REVIEWS.encode(),
    "the writing example": WRITING.encode(),
    "the incidents example": INCIDENTS.encode(),
    "the projects example": PROJECTS.encode(),
    "the personal example": PERSONAL.encode(),
    "comments everywhere": change("kind: queue", "kind: queue  # a comment")
    + b"# end\n",
    "a document start and end": b"---\n" + REVIEW.encode() + b"...\n",
    "a byte order mark": b"\xef\xbb\xbf" + REVIEW.encode(),
    "windows line ends": REVIEW.replace("\n", "\r\n").encode(),
    "double quoted name": change(DASH, '    name: "Drafted"'),
    "single quoted name": change(DASH, "    name: 'It''s drafted'"),
    "escapes in a double quoted name": change(DASH, '    name: "Caf\\u00e9 \\x41"'),
    "a quoted key": change(DASH, '    "name": Drafted'),
    "a name folded over two lines": change(DASH, "    name: First\n      draft"),
    "a quoted name over two lines": change(DASH, '    name: "First\n      draft"'),
    "digits, hyphens, underscores and dots": change(DASH, "    name: a-b_c.d 2"),
    "an accented name": change(DASH, "    name: \u00c9t\u00e9 \u65e5\u672c"),
    "quoted words that look like booleans": change(DASH, '    name: "off"'),
    "a quoted number": change(DASH, '    name: "12"'),
    "a name 40 letters long": change(DASH, "    name: " + "n" * 40),
    "flow style transitions": change(
        "  - {from: drafted, to: open-for-comment, by: [owner]}",
        "  - {from: drafted, to: open-for-comment, by: [owner]}\n"
        "  - {from: decided, to: drafted, by: [owner, dispatcher]}",
    ),
    "a flow sequence over several lines": change(
        "by: [owner, dispatcher]}", "by: [owner,\n dispatcher]}"
    ),
    "the file at the size limit": padded(REVIEW, MAX_FILE_BYTES),
    "a star": change(DASH, "    name: '*'"),
    "a hash in a plain name": change(DASH, "    name: Drafted #1"),
}

# Refused YAML workflow files: must be rejected by the client's strict reader.
REFUSED_CASES: dict[str, bytes] = {
    "a sequence not indented": change(
        "lanes:\n  - slug: drafted\n    name: Drafted\n    kind: queue",
        "lanes:\n- slug: drafted\n  name: Drafted\n  kind: queue",
    ),
    "the file one byte over the limit": padded(REVIEW, MAX_FILE_BYTES + 1),
    "an anchor": change(DASH, "    name: &n Drafted"),
    "an alias": change(DASH, "    name: *n"),
    "an anchor on a mapping": change("  - slug: drafted", "  - &m slug: drafted"),
    "a tag": change(DASH, "    name: !!str Drafted"),
    "a local tag": change(DASH, "    name: !x Drafted"),
    "a merge key": change(DASH, "    <<: {name: Drafted}"),
    "a literal block": change(DASH, "    name: |\n      Drafted"),
    "a folded block": change(DASH, "    name: >\n      Drafted"),
    "two documents": REVIEW.encode() + b"---\n" + FACTORY.encode(),
    "a key given twice": change(DASH, DASH + "\n    name: Again"),
    "a key given twice at the top": REVIEW.encode() + b"start: drafted\n",
    "a key that is a list": change(DASH, "    ? [a, b]\n    : c"),
    "a key that is a mapping": change(DASH, "    ? {a: b}\n    : c"),
    "the word off": change(DASH, "    name: off"),
    "the word No": change(DASH, "    name: No"),
    "the word y": change(DASH, "    name: y"),
    "the word NULL": change(DASH, "    name: NULL"),
    "the word true": change(DASH, "    name: True"),
    "a number": change(DASH, "    name: 12"),
    "a date": change(DASH, "    name: 2026-01-02"),
    "an unquoted star": change("to: open-for-comment, by", "to: *, by"),
    "an unquoted at sign": change("to: open-for-comment, by", "to: @previous, by"),
    "an empty value": change(DASH, "    name:"),
    "a fraction sign in a plain name": change(DASH, "    name: Half \u00bd"),
    "a colon in a plain name": change(DASH, "    name: Drafted: yes"),
    "a plain name starting with a digit": change(DASH, "    name: 2nd draft"),
    "a list at the top": b"- a\n- b\n",
    "a string at the top": b"todo\n",
    "an empty file": b"",
    "only a comment": b"# nothing\n",
    "bytes that are not UTF-8": change(DASH, "    name: Caf\u00e9").replace(
        "\u00e9".encode(), b"\xe9"
    ),
    "a control character in a comment": change(DASH, DASH + "  # \x01"),
    "an escape that is no character": change(DASH, '    name: "\\ud800"'),
    "a syntax error": change(DASH, "    name: [Drafted"),
    "nesting deeper than 16 levels": REVIEW.encode()
    + b"zz:\n"
    + b"".join(b"  " * i + b"k:\n" for i in range(1, 18))
    + b"  " * 18
    + b"v: v\n",
}


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port: int = sock.getsockname()[1]
        return port


@contextmanager
def running_server(data_dir: Path) -> Iterator[str]:
    port = free_port()
    env = {
        **{
            k: v
            for k, v in os.environ.items()
            if not k.startswith("KABAN_") and k != "DATABEETS_CONFIG"
        },
        "KABAN_NO_CONFIG": "1",
        "KABAN_DATA_DIR": str(data_dir),
        "KABAN_PORT": str(port),
    }
    process = subprocess.Popen(
        ["uv", "run", "--project", str(SERVER_PROJECT), "kaban-server"],
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    url = f"http://127.0.0.1:{port}"
    try:
        deadline = time.monotonic() + 60
        while True:
            try:
                urllib.request.urlopen(f"{url}/api/v1/boards", timeout=2).close()
                break
            except urllib.error.URLError, OSError:
                assert process.poll() is None, "the server exited"
                assert time.monotonic() < deadline, "the server did not start"
                time.sleep(0.2)
        yield url
    finally:
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=10)


def test_the_clients_reader_and_the_servers_agree(tmp_path: Path) -> None:
    for label, content in REFUSED_CASES.items():
        with pytest.raises(WorkflowFileError, match=r".+"):
            definition_from_bytes(content)
        assert label  # keep label visible in tracebacks

    with running_server(tmp_path / "data") as url:
        for index, (label, content) in enumerate(ACCEPTED_CASES.items()):
            definition = definition_from_bytes(content)
            body = json.dumps(
                {
                    "key": f"b{index}",
                    "name": f"Board {index}",
                    "actor": "owner",
                    "workflow": definition,
                }
            ).encode("utf-8")
            request = urllib.request.Request(
                f"{url}/api/v1/boards",
                data=body,
                headers={"Content-Type": "application/json"},
            )
            try:
                with urllib.request.urlopen(request, timeout=10) as response:
                    assert response.status == 201, label
            except urllib.error.HTTPError as error:
                pytest.fail(
                    f"server rejected accepted workflow {label!r}: "
                    f"{error.code} {error.read().decode()}"
                )
