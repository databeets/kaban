"""The client's reader and the server's, judging the same files.

Each file in the table is read by the client's reader and also placed as a
board's `workflow.yaml` in a data folder for the real server, which either
starts or refuses to. The two must agree. Every file is the `document-review`
workflow or a small change to it, so the server has no reason to refuse it but
the form of the file. A file that starts with `{` is left out on purpose: the
client reads that as JSON only (a rule of its own, which the server does not
have).
"""

import json
import os
import shutil
import socket
import subprocess
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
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


# What the client's reader accepts and refuses is the point of each file; the
# label says what it is about.
CASES: dict[str, bytes] = {
    "the document-review example": REVIEW.encode(),
    "the factory example": FACTORY.encode(),
    "comments everywhere": change("kind: queue", "kind: queue  # a comment")
    + b"# end\n",
    "a document start and end": b"---\n" + REVIEW.encode() + b"...\n",
    "a byte order mark": b"\xef\xbb\xbf" + REVIEW.encode(),
    "windows line ends": REVIEW.replace("\n", "\r\n").encode(),
    "a sequence not indented": change(
        "lanes:\n  - slug: drafted\n    name: Drafted\n    kind: queue",
        "lanes:\n- slug: drafted\n  name: Drafted\n  kind: queue",
    ),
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
    "a star": change(DASH, "    name: '*'"),
    "an unquoted star": change("to: open-for-comment, by", "to: *, by"),
    "an unquoted at sign": change("to: open-for-comment, by", "to: @previous, by"),
    "an empty value": change(DASH, "    name:"),
    "a fraction sign in a plain name": change(DASH, "    name: Half \u00bd"),
    "a colon in a plain name": change(DASH, "    name: Drafted: yes"),
    "a hash in a plain name": change(DASH, "    name: Drafted #1"),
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


def server_accepts(folder: Path, content: bytes) -> bool:
    """Start the real server on a data folder holding the file as the
    `workflow.yaml` of one board: True if it comes up, False if it refuses."""
    board = folder / "boards" / "xx"
    (board / "cards").mkdir(parents=True)
    (board / "board.md").write_text(
        "---\nkey: xx\nname: X\ncreated: '2026-01-01T00:00:00Z'\n---\n"
    )
    (board / "workflow.yaml").write_bytes(content)
    port = free_port()
    env = {
        **{k: v for k, v in os.environ.items() if not k.startswith("KABAN_")},
        "KABAN_DATA_DIR": str(folder),
        "KABAN_PORT": str(port),
    }
    process = subprocess.Popen(
        ["uv", "run", "--project", str(SERVER_PROJECT), "kaban-server"],
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            if process.poll() is not None:
                return False
            try:
                url = f"http://127.0.0.1:{port}/api/v1/boards/xx/workflow"
                with urllib.request.urlopen(url, timeout=2) as answer:
                    json.load(answer)
                return True
            except urllib.error.URLError, OSError, ValueError:
                time.sleep(0.2)
        raise AssertionError("the server neither started nor refused in 60 seconds")
    finally:
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=10)


def client_accepts(content: bytes) -> bool:
    try:
        definition_from_bytes(content)
    except WorkflowFileError:
        return False
    return True


def test_the_clients_reader_and_the_servers_agree(tmp_path: Path) -> None:
    assert all(not content.lstrip().startswith(b"{") for content in CASES.values())
    folders: dict[str, Path] = {}
    for index, label in enumerate(CASES):
        folders[label] = tmp_path / f"case{index}"

    def judge(label: str) -> tuple[str, bool]:
        return label, server_accepts(folders[label], CASES[label])

    with ThreadPoolExecutor(max_workers=8) as pool:
        server = dict(pool.map(judge, CASES))
    client = {label: client_accepts(content) for label, content in CASES.items()}
    disagree = {
        label: (client[label], server[label])
        for label in CASES
        if client[label] != server[label]
    }
    assert disagree == {}, "label: (client accepts, server accepts)"
    # The table is worth something only if it holds both kinds.
    assert sum(client.values()) >= 15 and not all(client.values())
