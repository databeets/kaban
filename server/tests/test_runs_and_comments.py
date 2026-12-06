"""A card with both comments and runs: interaction between the two features."""

import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest

from kaban.data_lock import LOCK_FILE
from kaban.sqlite_store import DB_FILE, SqliteStore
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


def _comment_rows(data_dir: Path, card: str) -> list[tuple[object, ...]]:
    with sqlite3.connect(data_dir / DB_FILE) as conn:
        return conn.execute(
            "SELECT * FROM comments WHERE board_key = 'alpha' AND card_id = ? "
            "ORDER BY seq",
            (card,),
        ).fetchall()


def _run_rows(data_dir: Path, card: str) -> list[tuple[object, ...]]:
    with sqlite3.connect(data_dir / DB_FILE) as conn:
        return conn.execute(
            "SELECT * FROM runs WHERE board_key = 'alpha' AND card_id = ? ORDER BY seq",
            (card,),
        ).fetchall()


def both_populated(tmp_path: Path) -> tuple[Path, str]:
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


def test_a_comment_leaves_runs_alone_and_a_claim_leaves_comments_alone(
    b: Board,
) -> None:
    card = b.in_propose()
    comment(b, card)
    comments = _comment_rows(b.data_dir, card)
    b.claimed(card)
    b.reported(card, "r1", "running")
    assert _comment_rows(b.data_dir, card) == comments
    runs = _run_rows(b.data_dir, card)
    comment(b, card, "question")
    assert _run_rows(b.data_dir, card) == runs
    comments = _comment_rows(b.data_dir, card)
    b.moved(card, "inbox")  # ends the run
    assert _comment_rows(b.data_dir, card) == comments
    assert _run_rows(b.data_dir, card) != runs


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


def test_the_store_reads_both_comments_and_runs_of_one_card(tmp_path: Path) -> None:
    data_dir, card = both_populated(tmp_path)
    (data_dir / LOCK_FILE).write_bytes(b"")
    with SqliteStore(data_dir) as store:
        assert [c.id for c in store.comment_thread("alpha", card).comments] == ["c1"]
        assert store.get_runs("alpha", card).open_run is not None
        assert store.comment_thread("alpha", card).questions == frozenset({"c1"})


def test_the_lock_file_is_ignored_by_the_store(tmp_path: Path) -> None:
    data_dir, card = both_populated(tmp_path)
    (data_dir / LOCK_FILE).write_text("")
    with SqliteStore(data_dir) as store:
        assert [c.id for c in store.list_cards("alpha")] == [card]
        assert len(store.comment_thread("alpha", card).comments) == 1
        assert len(store.get_runs("alpha", card).runs) == 1


def test_both_survive_a_restart_with_the_card_keys(tmp_path: Path) -> None:
    data_dir, card = both_populated(tmp_path)
    client, hub = new_board(data_dir)
    with client:
        b = Board(client, hub, data_dir)
        read = b.read(card)
        assert (read["comment_count"], read["run"]["state"]) == (1, "claimed")
        assert b.run(card)["state"] == "claimed"


def test_auto_resume_end_to_end_across_restart(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    client, hub = new_board(data_dir)
    with client:
        b = Board(client, hub, data_dir)
        b.board("alpha")
        card = b.in_propose()
        b.claimed(card)
        q_resp = b.client.post(
            f"/api/v1/boards/alpha/cards/{card}/comments",
            json={"actor": "agent:worker", "kind": "question", "text": "Which db?"},
        )
        assert q_resp.status_code == 201
        qid = q_resp.json()["id"]
        b.reported(card, "r1", "needs-input", question=qid)
        before_card = b.read(card)
        assert before_card["revision"] == 2 and before_card["lane_revision"] == 2

        # Non-owner answering does NOT bump lane_revision.
        helper_ans = b.client.post(
            f"/api/v1/boards/alpha/cards/{card}/comments",
            json={
                "actor": "agent:helper",
                "kind": "answer",
                "answers": qid,
                "text": "Maybe?",
            },
        )
        assert helper_ans.status_code == 201
        assert b.read(card)["lane_revision"] == 2

        # Ask second question so owner can answer and trigger auto-resume.
        q2_resp = b.client.post(
            f"/api/v1/boards/alpha/cards/{card}/comments",
            json={"actor": "agent:worker", "kind": "question", "text": "Confirm?"},
        )
        assert q2_resp.status_code == 201
        q2id = q2_resp.json()["id"]
        # Answering q2 resolves open_questions, bumping revision & lane_revision.
        listener = b.listen()
        owner_ans = b.client.post(
            f"/api/v1/boards/alpha/cards/{card}/comments",
            json={
                "actor": "owner",
                "kind": "answer",
                "answers": q2id,
                "text": "SQLite.",
            },
        )
        assert owner_ans.status_code == 201
        ev_list = []
        while not listener.queue.empty():
            ev_list.append(listener.queue.get_nowait().to_json())
        assert [e["kind"] for e in ev_list] == ["card.commented", "card.updated"]
        assert ev_list[1]["fields"] == ["lane_revision"]
        assert ev_list[1]["revision"] == 3

        after_card = b.read(card)
        assert (after_card["revision"], after_card["lane_revision"]) == (3, 3)
        assert after_card["run"] is None

        # New claim succeeds at lane_revision=3.
        resumed = b.claim(card, 3)
        assert resumed.status_code == 201
        assert resumed.json()["id"] == "r2"

    # Survives restart with clean SQLite validation.
    with SqliteStore(data_dir) as store:
        reloaded = store.get_card("alpha", card)
        assert reloaded is not None and reloaded.lane_revision == 3
        assert len(store.get_runs("alpha", card).runs) == 2
