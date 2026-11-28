"""Running `kaban` in-process, the way the tests of every command do."""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

import pytest

from kaban_cli.__main__ import main

BOARD_ALPHA = {
    "key": "alpha",
    "name": "Alpha project",
    "created": "2026-01-02T03:04:05Z",
}


def card(
    card_id: str = "task-0001", lane: str = "inbox", title: str = "A", revision: int = 1
) -> dict[str, Any]:
    return {
        "id": card_id,
        "board": "alpha",
        "lane": lane,
        "title": title,
        "revision": revision,
        "body": "",
    }


@dataclass
class Run:
    code: int
    out: str
    err: str


def run(
    capsys: pytest.CaptureFixture[str],
    *argv: str,
    url: str | None = None,
    env: Mapping[str, str] | None = None,
) -> Run:
    """Run `kaban` with the given arguments. The environment is only what is
    passed, plus `KABAN_URL` when `url` is given, so nothing leaks in."""
    environment = dict(env or {})
    if url is not None:
        environment["KABAN_URL"] = url
    code = main(list(argv), environment)
    captured = capsys.readouterr()
    return Run(code, captured.out, captured.err)
