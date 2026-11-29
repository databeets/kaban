import errno
import os
import stat
from dataclasses import replace
from pathlib import Path

import pytest

from kaban.config import Settings
from kaban.frontmatter import FileFormatError, card_to_text
from kaban.markdown_store import MarkdownStore
from kaban.models import Board, Card, StoreError
from kaban.store import make_store
from kaban.workflow import DEFAULT_WORKFLOW, parse_workflow
from tests.workflow_helpers import document_review

STAMP = "2026-11-27T18:02:11Z"


def board(key: str) -> Board:
    return Board(key=key, name=key.title(), created=STAMP)


def card(card_id: str, board_key: str = "alpha", lane: str = "inbox") -> Card:
    return Card(
        id=card_id,
        board=board_key,
        title=card_id,
        lane=lane,
        revision=1,
        lane_revision=1,
        created=STAMP,
        updated=STAMP,
    )


def new_store(tmp_path: Path) -> MarkdownStore:
    store = MarkdownStore(tmp_path)
    store.save_board(board("alpha"))
    store.save_board(board("beta"))
    return store


def test_files_are_where_the_contract_says(tmp_path: Path) -> None:
    store = new_store(tmp_path)
    store.save_card(card("task-0001"))
    assert (tmp_path / "boards/alpha/board.md").is_file()
    assert (tmp_path / "boards/alpha/cards/task-0001.md").is_file()


def test_data_dir_is_created(tmp_path: Path) -> None:
    MarkdownStore(tmp_path / "new" / "dir")
    assert (tmp_path / "new" / "dir").is_dir()


def test_new_store_returns_same_boards_and_cards(tmp_path: Path) -> None:
    store = new_store(tmp_path)
    store.save_card(card("task-0001"))
    store.save_card(replace(card("task-0002", "beta"), body="hello", impact=2))
    again = MarkdownStore(tmp_path)
    assert sorted(b.key for b in again.list_boards()) == ["alpha", "beta"]
    assert again.get_board("alpha") == store.get_board("alpha")
    assert again.get_card("alpha", "task-0001") == store.get_card("alpha", "task-0001")
    assert again.get_card("beta", "task-0002") == store.get_card("beta", "task-0002")


def test_lookups_and_lane_filter(tmp_path: Path) -> None:
    store = new_store(tmp_path)
    store.save_card(card("task-0001"))
    store.save_card(card("task-0002", lane="propose"))
    store.save_card(card("task-0003", "beta"))
    assert store.get_board("nosuch") is None
    assert store.get_card("alpha", "task-0003") is None
    assert [c.id for c in store.list_cards("alpha")] == ["task-0001", "task-0002"]
    assert [c.id for c in store.list_cards("alpha", "propose")] == ["task-0002"]
    assert store.list_cards("nosuch") == []


def test_fresh_store_starts_at_one(tmp_path: Path) -> None:
    assert MarkdownStore(tmp_path).next_card_id() == "task-0001"


def test_one_counter_across_boards(tmp_path: Path) -> None:
    store = new_store(tmp_path)
    store.save_card(card(store.next_card_id(), "alpha"))
    store.save_card(card(store.next_card_id(), "beta"))
    store.save_card(card(store.next_card_id(), "alpha"))
    assert [c.id for c in store.list_cards("alpha")] == ["task-0001", "task-0003"]
    assert [c.id for c in store.list_cards("beta")] == ["task-0002"]


def test_counter_grows_past_four_digits(tmp_path: Path) -> None:
    store = new_store(tmp_path)
    store.save_card(card("task-9999"))
    assert store.next_card_id() == "task-10000"


def test_numeric_not_text_comparison(tmp_path: Path) -> None:
    store = new_store(tmp_path)
    store.save_card(card("task-0002"))
    store.save_card(card("task-0010"))
    assert store.next_card_id() == "task-0011"


def test_list_order_across_digit_boundary(tmp_path: Path) -> None:
    store = new_store(tmp_path)
    for card_id in ["task-10000", "task-9999", "task-0001"]:
        store.save_card(card(card_id))
    expected = ["task-0001", "task-9999", "task-10000"]
    assert [c.id for c in store.list_cards("alpha")] == expected
    assert [c.id for c in MarkdownStore(tmp_path).list_cards("alpha")] == expected


def test_counter_continues_after_restart(tmp_path: Path) -> None:
    store = new_store(tmp_path)
    store.save_card(card("task-0007"))
    assert MarkdownStore(tmp_path).next_card_id() == "task-0008"


def test_unparsable_card_file_stops_start_and_is_untouched(tmp_path: Path) -> None:
    store = new_store(tmp_path)
    store.save_card(card("task-0001"))
    path = tmp_path / "boards/alpha/cards/task-0001.md"
    path.write_bytes(b"---\ntitle: [broken\n---\n")
    before = path.read_bytes()
    with pytest.raises(FileFormatError, match="task-0001.md"):
        MarkdownStore(tmp_path)
    assert path.read_bytes() == before


def test_unparsable_board_file_stops_start(tmp_path: Path) -> None:
    new_store(tmp_path)
    path = tmp_path / "boards/alpha/board.md"
    path.write_bytes(b"not a board")
    with pytest.raises(FileFormatError):
        MarkdownStore(tmp_path)
    assert path.read_bytes() == b"not a board"


def test_card_file_in_wrong_place_is_refused(tmp_path: Path) -> None:
    store = new_store(tmp_path)
    wrong = tmp_path / "boards/alpha/cards/task-0005.md"
    wrong.parent.mkdir(parents=True, exist_ok=True)
    wrong.write_text(card_to_text(card("task-0001")), encoding="utf-8")
    with pytest.raises(FileFormatError):
        MarkdownStore(tmp_path)
    assert store.get_card("alpha", "task-0005") is None


def test_make_store_builds_markdown(tmp_path: Path) -> None:
    store = make_store(Settings(data_dir=tmp_path, storage="markdown", port=1))
    assert store.list_boards() == []


def test_data_dir_that_is_a_file_is_a_store_error(tmp_path: Path) -> None:
    blocked = tmp_path / "file"
    blocked.write_text("x")
    with pytest.raises(StoreError):
        MarkdownStore(blocked)


def corrupt(tmp_path: Path, relative: str, old: str, new: str) -> None:
    path = tmp_path / relative
    path.write_text(path.read_text().replace(old, new), encoding="utf-8")


@pytest.mark.parametrize(
    ("relative", "old", "new"),
    [
        ("boards/alpha/board.md", "name: Alpha", "name: ''"),
        ("boards/alpha/board.md", "created: '2026", "created: 'x2026"),
        ("boards/alpha/cards/task-0001.md", "lane: inbox", "lane: done"),
        ("boards/alpha/cards/task-0001.md", "title: task-0001", "title: ''"),
        ("boards/alpha/cards/task-0001.md", "revision: 1", "revision: 0"),
        ("boards/alpha/cards/task-0001.md", "board: alpha", "board: beta"),
        ("boards/alpha/cards/task-0001.md", "id: task-0001", "id: task-0002"),
        ("boards/alpha/cards/task-0001.md", "updated: '2026", "updated: '26"),
    ],
)
def test_files_the_server_could_not_have_written_stop_the_start(
    tmp_path: Path, relative: str, old: str, new: str
) -> None:
    store = new_store(tmp_path)
    store.save_card(card("task-0001"))
    corrupt(tmp_path, relative, old, new)
    before = (tmp_path / relative).read_bytes()
    with pytest.raises(StoreError):
        MarkdownStore(tmp_path)
    assert (tmp_path / relative).read_bytes() == before


def test_board_folder_with_an_invalid_key_stops_the_start(tmp_path: Path) -> None:
    store = MarkdownStore(tmp_path)
    store.save_board(board("alpha"))
    (tmp_path / "boards" / "alpha").rename(tmp_path / "boards" / "Alpha-1")
    with pytest.raises(StoreError):
        MarkdownStore(tmp_path)


def test_save_board_writes_atomically_and_syncs_directories(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    replaced: list[tuple[Path, Path]] = []
    synced_dirs: list[Path] = []
    real_replace = os.replace

    def spy_replace(src: str | os.PathLike[str], dst: str | os.PathLike[str]) -> None:
        src_path = Path(src)
        assert src_path.name == ".board.md.tmp"
        replaced.append((src_path, Path(dst)))
        real_replace(src, dst)

    from kaban import markdown_store as store_module

    real_sync_dir = store_module._sync_dir

    def spy_sync_dir(directory: Path) -> None:
        synced_dirs.append(directory)
        real_sync_dir(directory)

    monkeypatch.setattr(os, "replace", spy_replace)
    monkeypatch.setattr(store_module, "_sync_dir", spy_sync_dir)

    store = MarkdownStore(tmp_path)
    store.save_board(board("alpha"))
    board_dir = tmp_path / "boards" / "alpha"
    assert replaced == [(board_dir / ".board.md.tmp", board_dir / "board.md")]
    assert not (board_dir / ".board.md.tmp").exists()
    assert board_dir in synced_dirs
    assert (tmp_path / "boards") in synced_dirs
    assert MarkdownStore(tmp_path).get_board("alpha") == board("alpha")


def test_failed_new_board_cleans_up_directory_so_startup_succeeds(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = MarkdownStore(tmp_path)
    real_replace = os.replace

    def fail_board_replace(
        src: str | os.PathLike[str], dst: str | os.PathLike[str]
    ) -> None:
        if Path(dst).name == "board.md":
            raise OSError("disk full")
        real_replace(src, dst)

    monkeypatch.setattr(os, "replace", fail_board_replace)
    with pytest.raises(OSError, match="disk full"):
        store.save_board(board("alpha"))
    assert not (tmp_path / "boards" / "alpha").exists()
    assert store.get_board("alpha") is None
    assert MarkdownStore(tmp_path).list_boards() == []

    docs = parse_workflow(document_review())
    with pytest.raises(OSError, match="disk full"):
        store.save_board(board("docs"), docs)
    assert not (tmp_path / "boards" / "docs").exists()
    assert store.get_board("docs") is None
    assert store.get_workflow("docs") is DEFAULT_WORKFLOW
    assert MarkdownStore(tmp_path).list_boards() == []


def test_failed_existing_board_save_preserves_old_board_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = MarkdownStore(tmp_path)
    store.save_board(board("alpha"))
    board_path = tmp_path / "boards" / "alpha" / "board.md"
    before = board_path.read_bytes()

    def fail_replace(src: str | os.PathLike[str], dst: str | os.PathLike[str]) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(os, "replace", fail_replace)
    with pytest.raises(OSError, match="disk full"):
        store.save_board(replace(board("alpha"), name="Updated"))
    assert board_path.read_bytes() == before
    assert not (board_path.parent / ".board.md.tmp").exists()
    assert store.get_board("alpha") == board("alpha")


def test_sync_dir_ignores_unsupported_filesystem_errors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    real_fsync = os.fsync

    def fail_dir_fsync(fd: int) -> None:
        if stat.S_ISDIR(os.fstat(fd).st_mode):
            raise OSError(errno.EINVAL, "Invalid argument")
        real_fsync(fd)

    monkeypatch.setattr(os, "fsync", fail_dir_fsync)
    docs = parse_workflow(document_review())
    store = MarkdownStore(tmp_path)
    store.save_board(board("docs"), docs)
    store.save_workflow("docs", DEFAULT_WORKFLOW)
    store.save_card(card("task-0001", board_key="docs", lane="inbox"))
    store.save_card(
        replace(card("task-0001", board_key="docs", lane="inbox"), revision=2)
    )
    reloaded = MarkdownStore(tmp_path)
    assert reloaded.get_board("docs") == board("docs")
    reloaded_card = reloaded.get_card("docs", "task-0001")
    assert reloaded_card is not None and reloaded_card.revision == 2


def test_leftover_board_temporary_file_is_removed_at_start(tmp_path: Path) -> None:
    store = MarkdownStore(tmp_path)
    store.save_board(board("alpha"))
    leftover = tmp_path / "boards" / "alpha" / ".board.md.tmp"
    leftover.write_text("half a board", encoding="utf-8")
    reloaded = MarkdownStore(tmp_path)
    assert not leftover.exists()
    assert reloaded.get_board("alpha") == board("alpha")
