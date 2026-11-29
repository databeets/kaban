"""The runs file: its lines, loading it at start, and never overwriting a hand edit."""

import json
import os
from pathlib import Path
from typing import Any

import pytest

from kaban.frontmatter import FileFormatError
from kaban.markdown_store import MarkdownStore
from kaban.models import Board, Card
from kaban.runs import (
    RUN_KEYS,
    Claim,
    RunHistory,
    RunsFileChanged,
    run_json,
)
from kaban.runs_file import runs_from_bytes, runs_to_bytes
from tests.helpers import snapshot
from tests.process_helpers import base_env, start_fails

STAMP = "2026-11-28T10:00:00Z"
LATER = "2026-11-28T10:05:00Z"


def claim(lane_revision: int = 2, **fields: Any) -> Claim:
    values: dict[str, Any] = {
        "board": "alpha",
        "card": "task-0001",
        "lane": "propose",
        "lane_revision": lane_revision,
        "skill": None,
        "runner": None,
        "claimed_by": "dispatcher",
        "reporter": None,
        "claimed": STAMP,
        **fields,
    }
    return Claim(**values)


def card_in_propose(lane_revision: int = 2) -> Card:
    return Card(
        id="task-0001",
        board="alpha",
        title="A card",
        lane="propose",
        revision=lane_revision,
        lane_revision=lane_revision,
        previous_lane="inbox",
        created=STAMP,
        updated=STAMP,
    )


def store_with_card(data_dir: Path, card: Card | None = None) -> MarkdownStore:
    store = MarkdownStore(data_dir)
    store.save_board(Board(key="alpha", name="Alpha", created=STAMP))
    store.save_card(card or card_in_propose())
    return store


def runs_path(data_dir: Path, card_id: str = "task-0001") -> Path:
    return data_dir / "boards/alpha/cards" / f"{card_id}.runs.jsonl"


def failed_then_claimed() -> RunHistory:
    """`r1` failed by a move in visit 2, `r2` claimed in visit 4."""
    history, _ = RunHistory().claim(claim(2))
    ended = history.end_for_move("owner", LATER)
    assert ended is not None
    return ended[0].claim(claim(4))[0]


# 4.1 serialising


def test_each_line_parses_back_to_its_run() -> None:
    history, _ = RunHistory().claim(claim(reporter="agent:planner"))
    noted = "one\ntwo\tthree\u2028four\u2029five\ré\U0001f600"
    history = history.report(
        "r1", "failed", actor="dispatcher", at=LATER, note=noted, cost_usd=0.42
    )[0]
    data = runs_to_bytes(history)
    lines = data.decode("utf-8").split("\n")
    assert lines[-1] == "" and len(lines) == 2
    parsed = json.loads(lines[0])
    assert parsed == run_json(history.runs[0]) and parsed["note"] == noted
    assert list(parsed) == list(RUN_KEYS)
    text = data.decode("utf-8")
    assert "\u2028" not in text and "\u2029" not in text
    assert all(ord(char) >= 0x20 or char == "\n" for char in text)
    assert "é\U0001f600" in text  # non-ASCII as it is


def test_bytes_hold_only_line_feeds_as_controls() -> None:
    history = failed_then_claimed()
    data = runs_to_bytes(history)
    assert data.count(b"\n") == 2 and data.endswith(b"\n")
    assert not any(byte < 0x20 and byte != 0x0A for byte in data)
    back = runs_from_bytes(
        data, board="alpha", card="task-0001", lane="propose", lane_revision=4
    )
    assert back == history and back.next_id == "r3"


# 4.2 loading


def line(**fields: Any) -> str:
    base = run_json(RunHistory().claim(claim())[1])
    return json.dumps({**base, **fields}) + "\n"


FAILED = {
    "state": "failed",
    "ended": LATER,
    "end_reason": "reported",
    "ended_by": "dispatcher",
}


REPEATED_KEY = line().replace('"note": null', '"note": null, "note": 1').encode()
TOO_MANY = "".join(
    line(id=f"r{n}", lane_revision=n, **FAILED) for n in range(1, 202)
).encode()


def start_with(tmp_path: Path, content: bytes, card: Card | None = None) -> str:
    data_dir = tmp_path / "data"
    store_with_card(data_dir, card)
    runs_path(data_dir).write_bytes(content)
    before = snapshot(data_dir)
    with pytest.raises(FileFormatError) as caught:
        MarkdownStore(data_dir)
    assert snapshot(data_dir) == before
    message = str(caught.value)
    assert "task-0001.runs.jsonl" in message
    return message


@pytest.mark.parametrize(
    ("content", "where"),
    [
        (b"\xff\xfe\n", "UTF-8"),
        (line().encode().removesuffix(b"\n"), "line feed"),
        (b"remember the milk\n", "line 1"),
        (line().encode() + b"remember the milk\n", "line 2"),
        (b"\n", "line 1"),
        (b"[]\n", "line 1"),
        (line(extra=1).encode(), "line 1"),
        (REPEATED_KEY, "line 1"),
        (line(board="beta").encode(), "line 1"),
        (line(card="task-0002").encode(), "line 1"),
        (line(cost_usd=float("nan"), **FAILED).encode(), "line 1"),
        (line(state="running").encode(), "line 1"),
        ((line(**FAILED) + line(id="r2")).encode(), "line 2"),
        ((line(id="r2", lane_revision=1, **FAILED) + line()).encode(), "line 2"),
        (line(lane="inbox").encode(), "r1"),
        (line(lane_revision=1).encode(), "r1"),
        (TOO_MANY, "200"),
    ],
)  # fmt: skip
def test_invalid_runs_files_stop_the_load(
    tmp_path: Path, content: bytes, where: str
) -> None:
    card = card_in_propose(300) if where == "200" else None
    assert where in start_with(tmp_path, content, card)


def test_wrong_key_set(tmp_path: Path) -> None:
    data = json.loads(line())
    del data["note"]
    assert "line 1" in start_with(tmp_path, (json.dumps(data) + "\n").encode())


def test_runs_file_for_a_missing_card(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    store_with_card(data_dir)
    (data_dir / "boards/alpha/cards/task-9999.runs.jsonl").write_text(
        line(card="task-9999")
    )
    with pytest.raises(FileFormatError) as caught:
        MarkdownStore(data_dir)
    assert "task-9999.runs.jsonl" in str(caught.value)


def test_runs_file_that_is_not_regular(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    store_with_card(data_dir)
    runs_path(data_dir).mkdir()
    with pytest.raises(FileFormatError) as caught:
        MarkdownStore(data_dir)
    assert "task-0001.runs.jsonl" in str(caught.value)


def test_an_open_run_for_a_card_that_moved(tmp_path: Path) -> None:
    moved = Card(**{**card_in_propose().__dict__, "lane": "inbox"})
    assert "r1" in start_with(tmp_path, line().encode(), moved)


def test_valid_files_load_and_nothing_is_written(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    store_with_card(data_dir, card_in_propose(9))
    content = line(id="r3", lane_revision=2, **FAILED) + line(id="r7", lane_revision=9)
    runs_path(data_dir).write_text(content)
    (data_dir / "boards/alpha/cards/.task-0001.runs.jsonl.tmp").write_text("x")
    before = snapshot(data_dir)
    mtime = os.stat(runs_path(data_dir)).st_mtime_ns
    store = MarkdownStore(data_dir)
    history = store.get_runs("alpha", "task-0001")
    assert [run.id for run in history.runs] == ["r3", "r7"]
    assert history.next_id == "r8"
    assert history.open_run is not None and history.open_run.id == "r7"
    assert os.stat(runs_path(data_dir)).st_mtime_ns == mtime
    after = snapshot(data_dir)
    # Only the leftover temporary file is removed, once the start succeeded.
    assert after == {k: v for k, v in before.items() if not k.endswith(".tmp")}


def test_empty_file_is_valid(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    store_with_card(data_dir)
    runs_path(data_dir).write_bytes(b"")
    store = MarkdownStore(data_dir)
    assert store.get_runs("alpha", "task-0001").runs == ()
    history = RunHistory().claim(claim())[0]
    store.save_runs("alpha", "task-0001", history)
    assert runs_path(data_dir).read_bytes() == runs_to_bytes(history)


# 4.3 writing and the fingerprint


def test_no_file_until_the_first_save_and_cards_untouched(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    store = store_with_card(data_dir)
    assert not runs_path(data_dir).exists()
    card_file = data_dir / "boards/alpha/cards/task-0001.md"
    card_bytes = card_file.read_bytes()
    history, _ = RunHistory().claim(claim())
    store.save_runs("alpha", "task-0001", history)
    assert runs_path(data_dir).read_bytes() == runs_to_bytes(history)
    history = history.report("r1", "running", actor="dispatcher", at=LATER)[0]
    store.save_runs("alpha", "task-0001", history)
    assert runs_path(data_dir).read_bytes() == runs_to_bytes(history)
    assert store.get_runs("alpha", "task-0001") == history
    assert card_file.read_bytes() == card_bytes
    assert sorted(p.name for p in card_file.parent.iterdir()) == [
        "task-0001.md",
        "task-0001.runs.jsonl",
    ]
    reloaded = MarkdownStore(data_dir)
    assert reloaded.get_runs("alpha", "task-0001") == history


def change_runner(path: Path) -> None:
    path.write_text(path.read_text().replace('"runner":null', '"runner":"me"'))


def replace_with_folder(path: Path) -> None:
    path.unlink()
    path.mkdir()


@pytest.mark.parametrize(
    "hand_edit",
    [change_runner, Path.unlink, replace_with_folder],
    ids=["changed", "deleted", "replaced"],
)
def test_a_hand_edited_runs_file_is_not_overwritten(
    tmp_path: Path, hand_edit: Any
) -> None:
    data_dir = tmp_path / "data"
    store = store_with_card(data_dir)
    history, _ = RunHistory().claim(claim())
    store.save_runs("alpha", "task-0001", history)
    hand_edit(runs_path(data_dir))
    before = snapshot(data_dir)
    after = history.report("r1", "failed", actor="dispatcher", at=LATER)[0]
    with pytest.raises(RunsFileChanged):
        store.check_runs_file("alpha", "task-0001")
    with pytest.raises(RunsFileChanged):
        store.save_runs("alpha", "task-0001", after)
    assert snapshot(data_dir) == before
    assert store.get_runs("alpha", "task-0001") == history


def test_a_runs_file_that_appeared_is_not_overwritten(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    store = store_with_card(data_dir)
    runs_path(data_dir).write_text(line(**FAILED))
    with pytest.raises(RunsFileChanged):
        store.save_runs("alpha", "task-0001", RunHistory().claim(claim())[0])
    assert runs_path(data_dir).read_text() == line(**FAILED)
    # A restart reads the person's file.
    reloaded = MarkdownStore(data_dir)
    assert reloaded.get_runs("alpha", "task-0001").runs[0].state == "failed"


def test_a_restart_after_a_hand_edit_loads_it(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    store = store_with_card(data_dir)
    store.save_runs("alpha", "task-0001", RunHistory().claim(claim())[0])
    change_runner(runs_path(data_dir))
    reloaded = MarkdownStore(data_dir)
    assert reloaded.get_runs("alpha", "task-0001").runs[0].runner == "me"
    reloaded.check_runs_file("alpha", "task-0001")


# 4.4 the server does not start


def bad_start(data_dir: Path) -> str:
    before = snapshot(data_dir)
    result = start_fails(base_env(KABAN_DATA_DIR=data_dir))
    assert result.status != 0
    assert snapshot(data_dir) == before
    lines = result.stderr.strip().splitlines()
    assert len(lines) == 1
    return result.stderr


def test_server_start_fails_on_a_bad_runs_file(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    store_with_card(data_dir)
    runs_path(data_dir).write_text(line() + "remember the milk\n")
    assert "task-0001.runs.jsonl" in bad_start(data_dir)


def test_server_start_fails_on_a_runs_file_without_a_card(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    store_with_card(data_dir)
    runs_path(data_dir, "task-9999").write_text(line(card="task-9999"))
    assert "task-9999.runs.jsonl" in bad_start(data_dir)


def test_server_start_fails_on_an_open_run_of_a_moved_card(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    store = store_with_card(data_dir)
    store.save_runs("alpha", "task-0001", RunHistory().claim(claim())[0])
    card_file = data_dir / "boards/alpha/cards/task-0001.md"
    card_file.write_text(card_file.read_text().replace("lane: propose", "lane: inbox"))
    assert "task-0001.runs.jsonl" in bad_start(data_dir)


# Review item 2: runs of visits the card has not made


@pytest.mark.parametrize(
    "content",
    [
        line(lane_revision=3, **FAILED).encode(),  # later than the card's visit 2
        line(lane="implement", **FAILED).encode(),  # the card's visit, another lane
        line(id="r1", lane_revision=9, **FAILED).encode(),
    ],
    ids=["later visit", "current visit in another lane", "far later visit"],
)
def test_runs_of_visits_the_card_has_not_made_stop_the_load(
    tmp_path: Path, content: bytes
) -> None:
    assert "line 1" in start_with(tmp_path, content)


def test_an_ended_run_of_an_earlier_visit_in_another_lane_is_accepted(
    tmp_path: Path,
) -> None:
    data_dir = tmp_path / "data"
    store_with_card(data_dir, card_in_propose(4))
    runs_path(data_dir).write_text(line(lane="implement", **FAILED))
    assert MarkdownStore(data_dir).get_runs("alpha", "task-0001").runs[0].lane == (
        "implement"
    )


def test_hand_written_line_ends_and_spaces_are_accepted_and_rewritten(
    tmp_path: Path,
) -> None:
    data_dir = tmp_path / "data"
    store_with_card(data_dir, card_in_propose(4))
    first = line(**FAILED).removesuffix("\n")
    second = line(id="r2", lane_revision=4).removesuffix("\n")
    runs_path(data_dir).write_bytes(f"  {first}  \r\n\t{second}\r\n".encode())
    store = MarkdownStore(data_dir)
    history = store.get_runs("alpha", "task-0001")
    assert [run.id for run in history.runs] == ["r1", "r2"]
    after = history.report("r2", "running", actor="dispatcher", at=LATER)[0]
    store.save_runs("alpha", "task-0001", after)
    assert runs_path(data_dir).read_bytes() == runs_to_bytes(after)
    assert b"\r" not in runs_path(data_dir).read_bytes()
