"""The markdown store refuses to overwrite a card file changed from outside."""

import errno
import os
import stat
import threading
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

import pytest

from kaban.markdown_store import MarkdownStore
from kaban.models import Board, Card, CardFileChanged, CardIdTaken

STAMP = "2026-11-27T18:02:11Z"
BOARD = Board(key="alpha", name="Alpha", created=STAMP)
CARD = Card(
    id="task-0001",
    board="alpha",
    title="Old title",
    lane="inbox",
    revision=1,
    lane_revision=1,
    created=STAMP,
    updated=STAMP,
    body="Old body",
)


def started(data_dir: Path) -> MarkdownStore:
    store = MarkdownStore(data_dir)
    if store.get_board("alpha") is None:
        store.save_board(BOARD)
        store.save_card(CARD)
    return store


def path_of(data_dir: Path) -> Path:
    return data_dir / "boards/alpha/cards/task-0001.md"


def test_writes_over_our_own_writes_are_allowed(tmp_path: Path) -> None:
    store = started(tmp_path)
    for number in range(2, 5):
        store.save_card(replace(CARD, revision=number, title=f"T{number}"))
    assert path_of(tmp_path).read_text().count("title: T4") == 1


@pytest.mark.parametrize(
    ("old", "new"),
    [("Old body", "Hand body"), ("Old title", "Hand title"), ("inbox", "propose")],
)
def test_a_changed_file_is_refused_and_left_alone(
    tmp_path: Path, old: str, new: str
) -> None:
    store = started(tmp_path)
    path = path_of(tmp_path)
    path.write_text(path.read_text().replace(old, new))
    changed = path.read_bytes()
    with pytest.raises(CardFileChanged, match="restart"):
        store.check_card_file("alpha", "task-0001")
    with pytest.raises(CardFileChanged):
        store.save_card(replace(CARD, revision=2))
    assert path.read_bytes() == changed
    # The server's copy is still what reads answer.
    assert store.get_card("alpha", "task-0001") == CARD


def test_a_change_of_one_byte_in_the_same_length_is_seen(tmp_path: Path) -> None:
    store = started(tmp_path)
    path = path_of(tmp_path)
    path.write_text(path.read_text().replace("Old body", "Old bogy"))
    with pytest.raises(CardFileChanged):
        store.save_card(replace(CARD, revision=2))


def test_a_deleted_file_is_refused_and_not_recreated(tmp_path: Path) -> None:
    store = started(tmp_path)
    path_of(tmp_path).unlink()
    with pytest.raises(CardFileChanged, match="gone"):
        store.save_card(replace(CARD, revision=2))
    assert not path_of(tmp_path).exists()


def test_a_card_that_was_never_written_has_nothing_to_protect(tmp_path: Path) -> None:
    store = MarkdownStore(tmp_path)
    store.save_board(BOARD)
    store.check_card_file("alpha", "task-0001")
    store.save_card(CARD)


def test_other_cards_are_not_affected(tmp_path: Path) -> None:
    store = started(tmp_path)
    second = replace(CARD, id="task-0002")
    store.save_card(second)
    path_of(tmp_path).write_text("changed")
    store.save_card(replace(second, revision=2))


def test_a_restart_loads_the_hand_edit_and_allows_writes(tmp_path: Path) -> None:
    store = started(tmp_path)
    path = path_of(tmp_path)
    path.write_text(path.read_text().replace("Old body", "Hand body"))
    with pytest.raises(CardFileChanged):
        store.save_card(replace(CARD, revision=2))

    fresh = MarkdownStore(tmp_path)
    loaded = fresh.get_card("alpha", "task-0001")
    assert loaded is not None and loaded.body == "Hand body"
    fresh.save_card(replace(loaded, revision=2))
    assert "Hand body" in path.read_text()


def test_a_file_read_at_start_is_protected_from_the_first_write(
    tmp_path: Path,
) -> None:
    started(tmp_path)
    store = MarkdownStore(tmp_path)  # a restart: the card comes from the file
    path = path_of(tmp_path)
    path.write_text(path.read_text() + "\nHand note\n")
    with pytest.raises(CardFileChanged):
        store.save_card(replace(CARD, revision=2))


def test_start_does_not_rewrite_files(tmp_path: Path) -> None:
    started(tmp_path)
    before = path_of(tmp_path).read_bytes()
    MarkdownStore(tmp_path)
    assert path_of(tmp_path).read_bytes() == before


def test_a_file_replaced_by_rename_with_the_same_bytes_is_fine(
    tmp_path: Path,
) -> None:
    # Some editors save by writing a new file and renaming it over the old one.
    store = started(tmp_path)
    path = path_of(tmp_path)
    new = path.with_name("new-file")
    new.write_bytes(path.read_bytes())
    os.replace(new, path)
    store.save_card(replace(CARD, revision=2))


@pytest.mark.parametrize(
    "change",
    [
        lambda text: text.replace("\n", "\r\n"),
        lambda text: text + "\n",
        lambda text: text.removesuffix("\n"),
    ],
    ids=["line endings", "extra trailing newline", "no trailing newline"],
)
def test_a_change_of_line_endings_or_trailing_newline_is_refused(
    tmp_path: Path, change: Callable[[str], str]
) -> None:
    store = started(tmp_path)
    path = path_of(tmp_path)
    path.write_bytes(change(path.read_bytes().decode()).encode())
    with pytest.raises(CardFileChanged):
        store.save_card(replace(CARD, revision=2))


def test_an_unreadable_file_counts_as_changed(tmp_path: Path) -> None:
    store = started(tmp_path)
    path = path_of(tmp_path)
    path.chmod(0)
    try:
        with pytest.raises(CardFileChanged, match="cannot be read"):
            store.save_card(replace(CARD, revision=2))
    finally:
        path.chmod(0o644)


def test_a_directory_in_place_of_the_file_counts_as_changed(tmp_path: Path) -> None:
    store = started(tmp_path)
    path = path_of(tmp_path)
    path.unlink()
    path.mkdir()
    with pytest.raises(CardFileChanged, match="cannot be read"):
        store.save_card(replace(CARD, revision=2))
    assert path.is_dir()


def test_a_write_leaves_no_temporary_file_and_the_loader_ignores_one(
    tmp_path: Path,
) -> None:
    started(tmp_path)
    folder = path_of(tmp_path).parent
    assert sorted(p.name for p in folder.iterdir()) == ["task-0001.md"]
    (folder / ".task-0001.md.tmp").write_text("half a fi")  # a crashed write
    assert MarkdownStore(tmp_path).get_card("alpha", "task-0001") == CARD


def test_a_failed_write_leaves_the_old_file_whole(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = started(tmp_path)
    before = path_of(tmp_path).read_bytes()

    def fail(source: object, target: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(os, "replace", fail)
    with pytest.raises(OSError, match="disk full"):
        store.save_card(replace(CARD, revision=2, title="New"))
    assert path_of(tmp_path).read_bytes() == before
    assert sorted(p.name for p in path_of(tmp_path).parent.iterdir()) == [
        "task-0001.md"
    ]
    assert store.get_card("alpha", "task-0001") == CARD


def refused_without_blocking(store: MarkdownStore) -> None:
    """Save a card that must be refused, failing the test instead of hanging."""
    outcome: list[BaseException] = []

    def attempt() -> None:
        try:
            store.save_card(replace(CARD, revision=2))
        except BaseException as error:  # noqa: BLE001 - recorded, then inspected
            outcome.append(error)

    thread = threading.Thread(target=attempt, daemon=True)
    thread.start()
    thread.join(timeout=5)
    assert not thread.is_alive(), "reading the card file blocked"
    assert isinstance(outcome[0], CardFileChanged)


def test_a_named_pipe_in_place_of_the_file_is_refused_without_blocking(
    tmp_path: Path,
) -> None:
    store = started(tmp_path)
    path = path_of(tmp_path)
    path.unlink()
    os.mkfifo(path)
    refused_without_blocking(store)
    assert stat.S_ISFIFO(path.lstat().st_mode)


def test_a_link_to_something_that_is_not_a_regular_file_is_refused(
    tmp_path: Path,
) -> None:
    store = started(tmp_path)
    path = path_of(tmp_path)
    path.unlink()
    pipe = tmp_path / "pipe"
    os.mkfifo(pipe)
    path.symlink_to(pipe)
    refused_without_blocking(store)
    path.unlink()
    path.symlink_to(tmp_path)  # a directory
    refused_without_blocking(store)


def test_a_named_pipe_stops_the_start_instead_of_blocking_it(
    tmp_path: Path,
) -> None:
    started(tmp_path)
    path = path_of(tmp_path)
    path.unlink()
    os.mkfifo(path)
    failure: list[BaseException] = []

    def start() -> None:
        try:
            MarkdownStore(tmp_path)
        except BaseException as error:  # noqa: BLE001
            failure.append(error)

    thread = threading.Thread(target=start, daemon=True)
    thread.start()
    thread.join(timeout=5)
    assert not thread.is_alive(), "the start blocked on a pipe"
    assert "task-0001.md" in str(failure[0])


def test_a_leftover_temporary_hard_link_is_not_written_through(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = started(tmp_path)
    path = path_of(tmp_path)
    leftover = path.with_name(".task-0001.md.tmp")
    os.link(path, leftover)  # as left by a crash between a link and its removal
    before = path.read_bytes()

    def fail(source: object, target: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(os, "replace", fail)
    with pytest.raises(OSError, match="disk full"):
        store.save_card(replace(CARD, revision=2, title="New"))
    assert path.read_bytes() == before  # the old file is whole, not emptied


def test_leftover_temporary_files_are_removed_at_start(tmp_path: Path) -> None:
    started(tmp_path)
    leftover = path_of(tmp_path).with_name(".task-0001.md.tmp")
    leftover.write_text("half a fi")
    MarkdownStore(tmp_path)
    assert not leftover.exists()
    assert path_of(tmp_path).exists()


def refuse_links(monkeypatch: pytest.MonkeyPatch) -> None:
    def no_links(source: object, target: object) -> None:
        raise OSError(errno.ENOTSUP, "Operation not supported")

    monkeypatch.setattr(os, "link", no_links)


def test_a_create_works_on_a_filesystem_that_cannot_link(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    refuse_links(monkeypatch)
    store = MarkdownStore(tmp_path)
    store.save_board(BOARD)
    store.save_card(CARD)
    assert MarkdownStore(tmp_path).get_card("alpha", "task-0001") == CARD
    assert sorted(p.name for p in path_of(tmp_path).parent.iterdir()) == [
        "task-0001.md"
    ]


def test_a_clash_is_still_skipped_on_a_filesystem_that_cannot_link(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    refuse_links(monkeypatch)
    store = MarkdownStore(tmp_path)
    store.save_board(BOARD)
    first = store.next_card_id()
    path_of(tmp_path).parent.mkdir(parents=True)
    path_of(tmp_path).write_text("made by hand")  # appears after the check
    with pytest.raises(CardIdTaken):
        store.save_card(replace(CARD, id=first))
    assert path_of(tmp_path).read_text() == "made by hand"
    assert store.next_card_id() == "task-0002"
