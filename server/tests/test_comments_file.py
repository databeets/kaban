"""The comments file: its format, loading at start, and writing (tasks 2.1 to 2.3)."""

import json
import os
import unicodedata
from collections.abc import Callable
from pathlib import Path

import pytest

from kaban.comments import Comment, CommentsFileChanged, CommentsFull, comment_json
from kaban.comments_file import comment_line, thread_from_bytes, thread_to_bytes
from kaban.frontmatter import FileFormatError
from kaban.markdown_store import MarkdownStore
from kaban.models import Board, Card

STAMP = "2026-11-28T10:00:00Z"
BOARD = Board(key="alpha", name="Alpha", created=STAMP)
TAB, LINE_SEPARATOR, PARAGRAPH_SEPARATOR = chr(9), chr(0x2028), chr(0x2029)


def card(number: int = 1) -> Card:
    return Card(
        id=f"task-{number:04d}",
        board="alpha",
        title="A card",
        lane="inbox",
        revision=1,
        lane_revision=1,
        created=STAMP,
        updated=STAMP,
    )


def comment(number: int, kind: str = "comment", answers: str | None = None,
            text: str = "x") -> Comment:  # fmt: skip
    return Comment(
        id=f"c{number}",
        kind=kind,
        answers=answers,
        author="owner",
        created=STAMP,
        text=text,
    )


def started(data_dir: Path, cards: int = 1) -> MarkdownStore:
    store = MarkdownStore(data_dir)
    store.save_board(BOARD)
    for number in range(1, cards + 1):
        store.save_card(card(number))
    return store


def cards_dir(data_dir: Path) -> Path:
    return data_dir / "boards/alpha/cards"


def comments_path(data_dir: Path, card_id: str = "task-0001") -> Path:
    return cards_dir(data_dir) / f"{card_id}.comments.jsonl"


def snapshot(directory: Path) -> dict[str, bytes]:
    return {
        str(path.relative_to(directory)): path.read_bytes()
        for path in sorted(directory.rglob("*"))
        if path.is_file()
    }


def line(number: int, kind: str = "comment", answers: str | None = None,
         text: str = "x", **changes: object) -> str:  # fmt: skip
    data = {**comment_json(comment(number, kind, answers, text)), **changes}
    return json.dumps(data) + "\n"


# 2.1 Writing a thread


def test_each_line_parses_back_to_the_same_comment() -> None:
    comments = [
        comment(1, "question", text="Which store?"),
        comment(2, "answer", "c1", text="Files."),
        comment(3, text="one\ntwo" + TAB + "three\r\n" + LINE_SEPARATOR + "four"),
        comment(4, text="Café " + PARAGRAPH_SEPARATOR + " 👩" + chr(0x200D) + "💻"),
    ]
    thread = thread_from_bytes(b"".join(comment_line(c) for c in comments))
    data = thread_to_bytes(thread)
    lines = data.split(b"\n")
    assert lines[-1] == b"" and len(lines) == 5
    for raw, expected in zip(lines, comments, strict=False):
        parsed = json.loads(raw)
        assert list(parsed) == ["id", "kind", "answers", "author", "created", "text"]
        assert parsed == comment_json(expected)
    assert thread.comments == tuple(comments)


def test_no_raw_control_or_separator_in_the_bytes() -> None:
    text = "".join(chr(code) for code in (9, 10, 13)) + "a" + LINE_SEPARATOR
    data = comment_line(comment(1, text=text + PARAGRAPH_SEPARATOR))
    decoded = data.decode("utf-8")
    assert decoded.endswith("\n") and decoded.count("\n") == 1
    for char in decoded[:-1]:
        assert unicodedata.category(char) != "Cc", hex(ord(char))
        assert char not in (LINE_SEPARATOR, PARAGRAPH_SEPARATOR)


def test_text_outside_ascii_is_written_as_it_is() -> None:
    data = comment_line(comment(1, text="Café"))
    assert "Café".encode() in data and b"\\" not in data


# 2.2 Loading at start


def write_comments(
    data_dir: Path, text: str | bytes, card_id: str = "task-0001"
) -> Path:
    path = comments_path(data_dir, card_id)
    path.write_bytes(text.encode() if isinstance(text, str) else text)
    return path


def test_an_empty_file_is_valid_and_holds_no_comments(tmp_path: Path) -> None:
    started(tmp_path)
    write_comments(tmp_path, "")
    store = MarkdownStore(tmp_path)
    assert store.comment_thread("alpha", "task-0001").count == 0
    assert store.comment_thread("alpha", "task-0001").next_id == "c1"


def test_a_hand_written_file_is_read_and_left_as_it_is(tmp_path: Path) -> None:
    started(tmp_path)
    by_hand = (
        line(1, "question")
        + '{"text": "By hand.", "id": "c2", "kind": "answer", "answers": "c1", '
        '"author": "owner", "created": "2026-01-02T03:04:05Z"}\n'
    )
    path = write_comments(tmp_path, by_hand)
    before = snapshot(tmp_path)
    store = MarkdownStore(tmp_path)
    thread = store.comment_thread("alpha", "task-0001")
    assert [c.id for c in thread.comments] == ["c1", "c2"]
    assert thread.comments[1].text == "By hand."
    assert thread.open_questions == ()
    assert snapshot(tmp_path) == before and path.read_text() == by_hand


def test_the_next_id_after_a_hand_written_gap(tmp_path: Path) -> None:
    started(tmp_path)
    write_comments(tmp_path, line(1) + line(5))
    store = MarkdownStore(tmp_path)
    assert store.comment_thread("alpha", "task-0001").next_id == "c6"
    store.add_comment("alpha", "task-0001", comment(6))
    assert store.comment_thread("alpha", "task-0001").count == 3


BAD_FILES: dict[str, Callable[[], str | bytes]] = {
    "not JSON": lambda: line(1) + "remember the milk\n",
    "not an object": lambda: '["c1"]\n',
    "a blank line": lambda: line(1) + "\n" + line(2),
    "an extra key": lambda: line(1, card="task-0001"),
    "a missing key": lambda: '{"id": "c1", "kind": "comment", "answers": null}\n',
    "a repeated key": lambda: line(1)[:-2] + ', "id": "c1"}\n',
    "a bad time": lambda: line(1, created="yesterday"),
    "blank text": lambda: line(1).replace('"text": "x"', '"text": " "'),
    "ids not increasing": lambda: line(2) + line(1),
    "the same id twice": lambda: line(1) + line(1),
    "an answer to nothing": lambda: line(1, "answer", "c9"),
    "an answer to a comment": lambda: line(1) + line(2, "answer", "c1"),
    "a second answer": lambda: (
        line(1, "question") + line(2, "answer", "c1") + line(3, "answer", "c1")
    ),
    "no final line feed": lambda: line(1)[:-1],
    "invalid UTF-8": lambda: bytes([0xFF, 0xFE]),
    "501 lines": lambda: "".join(line(n) for n in range(1, 502)),
    "11 MB of text": lambda: "".join(
        line(n, text="a" * 1_000_000) for n in range(1, 12)
    ),
}


@pytest.mark.parametrize("name", sorted(BAD_FILES))
def test_an_invalid_file_stops_the_load_naming_it(tmp_path: Path, name: str) -> None:
    started(tmp_path)
    path = write_comments(tmp_path, BAD_FILES[name]())
    before = snapshot(tmp_path)
    with pytest.raises(FileFormatError) as raised:
        MarkdownStore(tmp_path)
    assert str(path) in str(raised.value)
    assert snapshot(tmp_path) == before


def test_the_message_names_the_line(tmp_path: Path) -> None:
    started(tmp_path)
    write_comments(tmp_path, line(1) + line(2) + "remember the milk\n")
    with pytest.raises(FileFormatError, match="line 3"):
        MarkdownStore(tmp_path)


def test_a_file_for_a_missing_card_stops_the_load(tmp_path: Path) -> None:
    started(tmp_path)
    path = write_comments(tmp_path, line(1), card_id="task-9999")
    with pytest.raises(FileFormatError, match="task-9999") as raised:
        MarkdownStore(tmp_path)
    assert str(path) in str(raised.value)


def test_a_directory_in_its_place_stops_the_load(tmp_path: Path) -> None:
    started(tmp_path)
    path = comments_path(tmp_path)
    path.mkdir()
    with pytest.raises(FileFormatError) as raised:
        MarkdownStore(tmp_path)
    assert str(path) in str(raised.value)
    assert path.is_dir()


@pytest.mark.skipif(os.geteuid() == 0, reason="the superuser reads any file")
def test_an_unreadable_file_stops_the_load(tmp_path: Path) -> None:
    started(tmp_path)
    path = write_comments(tmp_path, line(1))
    path.chmod(0)
    try:
        with pytest.raises(FileFormatError) as raised:
            MarkdownStore(tmp_path)
        assert str(path) in str(raised.value)
    finally:
        path.chmod(0o600)


def test_other_names_are_ignored(tmp_path: Path) -> None:
    started(tmp_path)
    # (A visible `notes.comments.jsonl` stops the start: see review round 1 below.)
    for name in (".task-0001.comments.jsonl", "x.jsonl", "task-0001.notes.json"):
        (cards_dir(tmp_path) / name).write_text("remember the milk\n")
    assert MarkdownStore(tmp_path).comment_thread("alpha", "task-0001").count == 0


def test_a_leftover_temporary_file_is_removed_after_a_good_start(
    tmp_path: Path,
) -> None:
    started(tmp_path)
    leftover = cards_dir(tmp_path) / ".task-0001.comments.jsonl.tmp"
    leftover.write_text("half a li")
    MarkdownStore(tmp_path)
    assert not leftover.exists()


# 2.3 Adding a comment


def test_the_first_comment_creates_the_file_and_the_card_file_is_untouched(
    tmp_path: Path,
) -> None:
    store = started(tmp_path)
    card_file = cards_dir(tmp_path) / "task-0001.md"
    card_bytes = card_file.read_bytes()
    assert not comments_path(tmp_path).exists()
    store.add_comment("alpha", "task-0001", comment(1, "question"))
    store.add_comment("alpha", "task-0001", comment(2, "answer", "c1"))
    assert card_file.read_bytes() == card_bytes
    lines = comments_path(tmp_path).read_text().splitlines()
    assert [json.loads(raw)["id"] for raw in lines] == ["c1", "c2"]
    assert sorted(p.name for p in cards_dir(tmp_path).iterdir()) == [
        "task-0001.comments.jsonl",
        "task-0001.md",
    ]


def test_a_refused_comment_writes_nothing(tmp_path: Path) -> None:
    store = started(tmp_path)
    for number in range(1, 501):
        store.add_comment("alpha", "task-0001", comment(number))
    before = snapshot(tmp_path)
    with pytest.raises(CommentsFull):
        store.add_comment("alpha", "task-0001", comment(501))
    assert snapshot(tmp_path) == before
    assert store.comment_thread("alpha", "task-0001").count == 500


def changed_by_hand(data_dir: Path) -> None:
    with comments_path(data_dir).open("a") as handle:
        handle.write(line(2))


def deleted(data_dir: Path) -> None:
    comments_path(data_dir).unlink()


def replaced_by_a_directory(data_dir: Path) -> None:
    comments_path(data_dir).unlink()
    comments_path(data_dir).mkdir()


def same_length_other_byte(data_dir: Path) -> None:
    path = comments_path(data_dir)
    path.write_text(path.read_text().replace('"x"', '"y"'))


@pytest.mark.parametrize(
    "change",
    [changed_by_hand, deleted, replaced_by_a_directory, same_length_other_byte],
)
def test_a_changed_file_is_refused_and_left_alone(
    tmp_path: Path, change: Callable[[Path], None]
) -> None:
    store = started(tmp_path)
    store.add_comment("alpha", "task-0001", comment(1))
    change(tmp_path)
    before = snapshot(tmp_path)
    with pytest.raises(CommentsFileChanged):
        store.add_comment("alpha", "task-0001", comment(2))
    assert snapshot(tmp_path) == before
    if change is replaced_by_a_directory:
        assert comments_path(tmp_path).is_dir()
    # Reads answer what the store last read or wrote.
    assert [c.id for c in store.comment_thread("alpha", "task-0001").comments] == ["c1"]


def test_a_file_that_appeared_for_a_card_without_comments_is_refused(
    tmp_path: Path,
) -> None:
    store = started(tmp_path)
    write_comments(tmp_path, line(1))
    with pytest.raises(CommentsFileChanged):
        store.add_comment("alpha", "task-0001", comment(1))
    assert comments_path(tmp_path).read_text() == line(1)
    assert store.comment_thread("alpha", "task-0001").count == 0


def test_a_restart_after_a_hand_edit_reads_it_and_allows_adds_again(
    tmp_path: Path,
) -> None:
    store = started(tmp_path)
    store.add_comment("alpha", "task-0001", comment(1, "question"))
    with comments_path(tmp_path).open("a") as handle:
        handle.write(line(2, "answer", "c1", text="By hand."))
    with pytest.raises(CommentsFileChanged):
        store.add_comment("alpha", "task-0001", comment(2))
    restarted = MarkdownStore(tmp_path)
    thread = restarted.comment_thread("alpha", "task-0001")
    assert (thread.count, thread.open_questions) == (2, ())
    restarted.add_comment("alpha", "task-0001", comment(3))
    assert len(comments_path(tmp_path).read_text().splitlines()) == 3


def test_comments_are_kept_per_card(tmp_path: Path) -> None:
    store = started(tmp_path, cards=2)
    store.add_comment("alpha", "task-0001", comment(1))
    store.add_comment("alpha", "task-0001", comment(2))
    store.add_comment("alpha", "task-0002", comment(1))
    restarted = MarkdownStore(tmp_path)
    assert restarted.comment_thread("alpha", "task-0001").count == 2
    assert restarted.comment_thread("alpha", "task-0002").count == 1
    assert restarted.comment_thread("alpha", "task-0002").next_id == "c2"


# Review round 1


def test_a_file_over_32_mib_stops_the_load_without_being_read_whole(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from kaban import markdown_store

    started(tmp_path)
    path = comments_path(tmp_path)
    limit = 33_554_432
    with path.open("wb") as handle:
        handle.truncate(limit + 10_000_000)  # sparse: big on paper, cheap on disk
    sizes: list[int | None] = []
    real = markdown_store._read_regular_file

    def watched(target: Path, max_bytes: int | None = None) -> bytes:
        sizes.append(max_bytes)
        return real(target, max_bytes)

    monkeypatch.setattr(markdown_store, "_read_regular_file", watched)
    with pytest.raises(FileFormatError, match="33554432") as raised:
        MarkdownStore(tmp_path)
    assert str(path) in str(raised.value)
    assert sizes[-1] == limit


def test_a_file_of_exactly_32_mib_is_judged_by_its_lines(tmp_path: Path) -> None:
    started(tmp_path)
    path = comments_path(tmp_path)
    path.write_bytes(b"x" * 33_554_431 + b"\n")
    with pytest.raises(FileFormatError, match="line 1"):
        MarkdownStore(tmp_path)


@pytest.mark.parametrize(
    "name",
    ["notes.comments.jsonl", "task-1.comments.jsonl", "TASK-0001.comments.jsonl"],
)
def test_a_comments_file_that_names_no_card_id_stops_the_load(
    tmp_path: Path, name: str
) -> None:
    started(tmp_path)
    path = cards_dir(tmp_path) / name
    path.write_text(line(1))
    before = snapshot(tmp_path)
    with pytest.raises(FileFormatError) as raised:
        MarkdownStore(tmp_path)
    assert str(path) in str(raised.value)
    assert snapshot(tmp_path) == before


def test_a_hidden_comments_file_is_still_ignored(tmp_path: Path) -> None:
    started(tmp_path)
    (cards_dir(tmp_path) / ".notes.comments.jsonl").write_text("remember the milk\n")
    assert MarkdownStore(tmp_path).comment_thread("alpha", "task-0001").count == 0


@pytest.mark.parametrize("change", ["deleted", "edited"])
def test_no_comment_on_a_card_whose_file_was_deleted_or_changed(
    tmp_path: Path, change: str
) -> None:
    from kaban.models import CardFileChanged

    store = started(tmp_path)
    card_file = cards_dir(tmp_path) / "task-0001.md"
    if change == "deleted":
        card_file.unlink()
    else:
        card_file.write_text(card_file.read_text().replace("A card", "By hand"))
    before = snapshot(tmp_path)
    with pytest.raises(CardFileChanged):
        store.add_comment("alpha", "task-0001", comment(1))
    assert snapshot(tmp_path) == before
    assert not comments_path(tmp_path).exists()


def test_a_persons_raw_separators_are_kept_and_the_servers_line_has_none(
    tmp_path: Path,
) -> None:
    started(tmp_path)
    by_hand = line(1).replace('"text": "x"', '"text": "a' + LINE_SEPARATOR + 'b"')
    by_hand_bytes = by_hand.encode("utf-8")
    assert LINE_SEPARATOR.encode("utf-8") in by_hand_bytes
    comments_path(tmp_path).write_bytes(by_hand_bytes)
    store = MarkdownStore(tmp_path)
    store.add_comment(
        "alpha", "task-0001", comment(2, text="c" + PARAGRAPH_SEPARATOR + "d")
    )
    data = comments_path(tmp_path).read_bytes()
    assert data.startswith(by_hand_bytes)
    written = data[len(by_hand_bytes) :].decode("utf-8")
    assert LINE_SEPARATOR not in written and PARAGRAPH_SEPARATOR not in written
    assert json.loads(written)["text"] == "c" + PARAGRAPH_SEPARATOR + "d"
