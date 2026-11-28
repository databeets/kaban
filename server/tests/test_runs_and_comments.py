"""A card with both a comments file and a runs file: what the two changes did
not know about each other (the merge of `add-card-comments` and `add-runs`)."""

import json
from collections.abc import Iterator
from pathlib import Path

import pytest

from kaban.data_lock import LOCK_FILE
from kaban.frontmatter import FileFormatError
from kaban.markdown_store import MarkdownStore
from tests.helpers import snapshot
from tests.process_helpers import base_env, start_fails
from tests.runs_helpers import Board, new_board


@pytest.fixture
def b(tmp_path: Path) -> Iterator[Board]:
    data_dir = tmp_path / "data"
    client, hub = new_board(data_dir)
    with client:
        board = Board(client, hub, data_dir)
        board.board("alpha")
        yield board


def comment(b: Board, card: str, kind: str = "comment", **extra: str) -> None:
    response = b.client.post(
        f"/api/v1/boards/alpha/cards/{card}/comments",
        json={"actor": "owner", "kind": kind, "text": "Which store?", **extra},
    )
    assert response.status_code == 201, response.text


def comments_file(b: Board, card: str) -> Path:
    return b.data_dir / "boards/alpha/cards" / f"{card}.comments.jsonl"


def both_files(tmp_path: Path) -> tuple[Path, str]:
    """A data directory whose card in `propose` has a question and an open run."""
    data_dir = tmp_path / "data"
    client, hub = new_board(data_dir)
    with client:
        b = Board(client, hub, data_dir)
        b.board("alpha")
        card = b.in_propose()
        comment(b, card, "question")
        b.claimed(card)
    return data_dir, card


def test_a_comment_leaves_the_runs_file_alone_and_a_claim_the_comments(
    b: Board,
) -> None:
    card = b.in_propose()
    comment(b, card)
    comments = comments_file(b, card).read_bytes()
    b.claimed(card)
    b.reported(card, "r1", "running")
    assert comments_file(b, card).read_bytes() == comments
    runs = b.runs_file(card).read_bytes()
    comment(b, card, "question")
    assert b.runs_file(card).read_bytes() == runs
    comments = comments_file(b, card).read_bytes()
    b.moved(card, "inbox")  # ends the run
    assert comments_file(b, card).read_bytes() == comments
    assert b.runs_file(card).read_bytes() != runs


def test_every_card_object_carries_both_changes_keys(b: Board) -> None:
    card = b.in_propose()
    comment(b, card, "question")
    claimed = b.claimed(card)
    read = b.read(card)
    assert (read["comment_count"], read["open_questions"]) == (1, ["c1"])
    assert read["run"]["id"] == claimed["id"]
    listed = b.client.get("/api/v1/boards/alpha/cards").json()["cards"][0]
    assert (listed["comment_count"], listed["run"]["state"]) == (1, "claimed")
    stale = b.client.patch(
        f"/api/v1/boards/alpha/cards/{card}",
        json={"actor": "owner", "revision": 1, "title": "X"},
    )
    assert stale.status_code == 409
    assert stale.json()["card"]["open_questions"] == ["c1"]
    assert stale.json()["card"]["run"]["id"] == "r1"
    moved = b.moved(card, "inbox")
    assert (moved["comment_count"], moved["run"]) == (1, None)


def test_a_needs_input_report_names_the_cards_question(b: Board) -> None:
    card = b.in_propose()
    comment(b, card, "question")
    comment(b, card, "answer", answers="c1")
    b.claimed(card)
    run = b.reported(card, "r1", "needs-input", question="c1")  # answered, still one
    assert run["question"] == "c1"
    other = b.in_propose()
    b.claimed(other)
    assert b.report(other, "r1", "needs-input", question="c1").status_code == 400


def test_the_loader_reads_both_files_of_one_card(tmp_path: Path) -> None:
    data_dir, card = both_files(tmp_path)
    (data_dir / LOCK_FILE).write_bytes(b"")
    store = MarkdownStore(data_dir)
    assert [c.id for c in store.comment_thread("alpha", card).comments] == ["c1"]
    assert store.get_runs("alpha", card).open_run is not None
    assert store.comment_thread("alpha", card).questions == frozenset({"c1"})


def bad_load(data_dir: Path) -> str:
    before = snapshot(data_dir)
    with pytest.raises(FileFormatError) as caught:
        MarkdownStore(data_dir)
    assert snapshot(data_dir) == before
    return str(caught.value)


def test_a_bad_runs_file_is_named_beside_a_good_comments_file(tmp_path: Path) -> None:
    data_dir, card = both_files(tmp_path)
    runs = data_dir / "boards/alpha/cards" / f"{card}.runs.jsonl"
    runs.write_text(runs.read_text() + "remember the milk\n")
    message = bad_load(data_dir)
    assert f"{card}.runs.jsonl" in message and "comments" not in message


def test_a_bad_comments_file_is_named_beside_a_good_runs_file(tmp_path: Path) -> None:
    data_dir, card = both_files(tmp_path)
    comments = data_dir / "boards/alpha/cards" / f"{card}.comments.jsonl"
    comments.write_text(comments.read_text() + "remember the milk\n")
    message = bad_load(data_dir)
    assert f"{card}.comments.jsonl" in message and ".runs.jsonl" not in message


@pytest.mark.parametrize("suffix", [".runs.jsonl", ".comments.jsonl"])
def test_a_file_for_no_card_names_that_file(tmp_path: Path, suffix: str) -> None:
    data_dir, card = both_files(tmp_path)
    cards = data_dir / "boards/alpha/cards"
    source = cards / f"{card}{suffix}"
    (cards / f"task-9999{suffix}").write_text(
        source.read_text().replace(card, "task-9999")
    )
    message = bad_load(data_dir)
    assert f"task-9999{suffix}" in message
    result = start_fails(base_env(KABAN_DATA_DIR=data_dir))
    assert result.status != 0 and f"task-9999{suffix}" in result.stderr


def test_neither_name_rule_catches_the_others_file(tmp_path: Path) -> None:
    """`<card>.runs.jsonl` does not end in `.comments.jsonl` and the reverse;
    each loader reads its own files only, and a file both rules could match
    is judged by the comments rule, which owns the name's end."""
    data_dir, card = both_files(tmp_path)
    store = MarkdownStore(data_dir)
    assert store.get_runs("alpha", card).runs and store.comment_thread("alpha", card)
    cards = data_dir / "boards/alpha/cards"
    odd = cards / f"{card}.runs.comments.jsonl"
    odd.write_text("")
    assert f"{card}.runs.comments.jsonl" in bad_load(data_dir)
    odd.unlink()
    # A name the runs loader does not take as a card's is left alone, as before.
    (cards / f"{card}.comments.runs.jsonl").write_text("anything\n")
    MarkdownStore(data_dir)


def test_the_lock_file_is_ignored_by_both_loaders(tmp_path: Path) -> None:
    data_dir, card = both_files(tmp_path)
    (data_dir / LOCK_FILE).write_text("")
    store = MarkdownStore(data_dir)
    assert [c.id for c in store.list_cards("alpha")] == [card]
    assert len(store.comment_thread("alpha", card).comments) == 1
    assert len(store.get_runs("alpha", card).runs) == 1


def test_both_files_survive_a_restart_with_the_card_keys(tmp_path: Path) -> None:
    data_dir, card = both_files(tmp_path)
    client, hub = new_board(data_dir)
    with client:
        b = Board(client, hub, data_dir)
        read = b.read(card)
        assert (read["comment_count"], read["run"]["state"]) == (1, "claimed")
        line = json.loads(b.runs_file(card).read_text())
        assert line["state"] == "claimed"
