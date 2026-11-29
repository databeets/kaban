"""The workflow file: its text, and how the store reads, guards and writes it."""

import shutil
import time
from pathlib import Path
from typing import Any

import pytest
import yaml

from kaban.frontmatter import FileFormatError
from kaban.markdown_store import MarkdownStore
from kaban.models import (
    Board,
    BoardFolderNotEmpty,
    Card,
    StoreError,
    WorkflowFileChanged,
)
from kaban.workflow import DEFAULT_WORKFLOW, Workflow, parse_workflow
from kaban.workflow_file import (
    workflow_from_bytes,
    workflow_from_text,
    workflow_to_text,
)
from tests.helpers import snapshot
from tests.workflow_helpers import DOCUMENT_REVIEW_FILE, document_review, factory

STAMP = "2026-11-27T18:02:11Z"
DOCS = parse_workflow(document_review())
FACTORY = parse_workflow(factory())


def scalars(data: object) -> list[object]:
    """Every scalar in parsed YAML, keys included."""
    if isinstance(data, dict):
        return [item for k, v in data.items() for item in (k, *scalars(v))]
    if isinstance(data, list):
        return [item for value in data for item in scalars(value)]
    return [data]


# The text


@pytest.mark.parametrize(
    "workflow", [DOCS, FACTORY, DEFAULT_WORKFLOW], ids=["docs", "factory", "default"]
)
def test_text_round_trips(workflow: Workflow) -> None:
    assert workflow_from_text(workflow_to_text(workflow)) == workflow


@pytest.mark.parametrize(
    "workflow", [DOCS, FACTORY, DEFAULT_WORKFLOW], ids=["docs", "factory", "default"]
)
def test_every_scalar_in_a_written_file_reads_as_a_string(workflow: Workflow) -> None:
    text = workflow_to_text(workflow)
    for value in scalars(yaml.safe_load(text)):
        assert isinstance(value, str), value


def plain_form(value: str) -> bool:
    """The spec's rule for a plain scalar, written out again from its text."""
    words = {"y", "n", "yes", "no", "on", "off", "true", "false", "null"}
    return (
        value[:1].isalpha()
        and all(char.isalnum() or char in " -_." for char in value)
        and not value.endswith(" ")
        and value.lower() not in words
    )


def assert_file_form(text: str) -> None:
    """One document of mappings, lists and string scalars, no anchors or tags."""
    assert len(text.encode("utf-8")) <= 262_144
    documents = 0
    for event in yaml.parse(text):
        if isinstance(event, yaml.DocumentStartEvent):
            documents += 1
        assert not isinstance(event, yaml.AliasEvent)
        if isinstance(event, yaml.NodeEvent):
            assert event.anchor is None
            assert getattr(event, "tag", None) is None
        if isinstance(event, yaml.ScalarEvent):
            assert event.style in (None, "'", '"'), event.value
            if event.style is None:
                assert plain_form(event.value), event.value
    assert documents == 1


@pytest.mark.parametrize(
    "workflow", [DOCS, FACTORY, DEFAULT_WORKFLOW], ids=["docs", "factory", "default"]
)
def test_a_written_file_has_the_required_form(workflow: Workflow) -> None:
    assert_file_form(workflow_to_text(workflow))


def test_strings_outside_the_plain_form_are_written_quoted() -> None:
    data = document_review()
    names = ["No", "on", "Off", "~", "1e3", "0o17", "12", ".inf", "a: b", "end "]
    lanes = [
        {"slug": f"lane-{n}", "name": name, "kind": "queue"}
        for n, name in enumerate(names)
    ]
    lanes[-1]["kind"] = "done"
    data["lanes"] = data["lanes"][:3] + lanes
    data["lanes"][2]["runner"] = "y"
    data["lanes"][2]["skill"] = "\U0001f600 x"
    data["transitions"] = []
    text = workflow_to_text(parse_workflow(data))
    assert_file_form(text)
    assert 'name: "No"' in text and 'runner: "y"' in text
    assert workflow_from_text(text) == parse_workflow(data)
    for value in scalars(yaml.safe_load(text)):
        assert isinstance(value, str), value


def test_the_file_leaves_out_what_is_unset() -> None:
    data = yaml.safe_load(workflow_to_text(DOCS))
    assert data["lanes"][0] == {"slug": "drafted", "name": "Drafted", "kind": "queue"}
    assert set(data) == {"start", "lanes", "transitions", "actors"}


def test_comments_are_allowed() -> None:
    text = "# A comment\n" + DOCUMENT_REVIEW_FILE.read_text() + "# The end\n"
    assert workflow_from_text(text) == DOCS


EXAMPLE = DOCUMENT_REVIEW_FILE.read_text()
DEEP = "start: drafted\nlanes: " + "[" * 100 + "]" * 100 + "\n"


def alias_bomb(levels: int) -> str:
    """Each level is a list of nine aliases of the one before: 9**levels values."""
    lines = ["lanes: &a0 [x, x, x, x, x, x, x, x, x]"]
    for level in range(1, levels + 1):
        items = ", ".join([f"*a{level - 1}"] * 9)
        lines.append(f"l{level}: &a{level} [{items}]")
    return "\n".join(lines) + "\n"


REFUSED_FILES: dict[str, tuple[str, str]] = {
    "unquoted no": (EXAMPLE.replace("slug: drafted", "slug: no"), "quotes"),
    "unquoted off as a name": (EXAMPLE.replace("name: Drafted", "name: off"), "quotes"),
    "unquoted number": (EXAMPLE.replace("name: Drafted", "name: 12"), "quotes"),
    "unquoted star": (EXAMPLE.replace("{from: drafted,", "{from: *,", 1), '"*"'),
    "unquoted at": (
        EXAMPLE.replace("to: revising,", "to: @previous,", 1),
        '"@previous"',
    ),
    "plain null": (
        EXAMPLE.replace("    kind: queue\n", "    kind: queue\n    display: null\n", 1),
        "quotes",
    ),
    "empty value": (
        EXAMPLE.replace("    kind: queue\n", "    kind: queue\n    display:\n", 1),
        "quotes",
    ),
    "block scalar": (
        EXAMPLE.replace("name: Drafted", "name: |\n      Drafted", 1),
        "quotes",
    ),
    "repeated key": (
        EXAMPLE.replace("    kind: queue\n", "    kind: queue\n    kind: gate\n", 1),
        "twice",
    ),
    "unknown key": (EXAMPLE + "nudges: {}\n", "nudges"),
    "key that is a number": (EXAMPLE + "1: one\n", "quotes"),
    "key that is a list": (EXAMPLE + "? [a, b]\n: c\n", "key that is not text"),
    "key that is a mapping": ("{? {a: b} : c}\n", "key that is not text"),
    "alias of a lane": (
        EXAMPLE.replace(
            "  - slug: drafted", "  - &first\n    slug: drafted", 1
        ).replace("transitions:", "  - *first\ntransitions:", 1),
        "anchors",
    ),
    "alias bomb": (alias_bomb(9), "anchors"),
    "merge key": (EXAMPLE + "<<: {a: b}\n", "merge"),
    "a tag": ("start: !!str drafted\n", "tags"),
    "a python tag": ("start: !!python/object:os.system x\n", "tags"),
    "deep nesting": (DEEP, "deep"),
    "two documents": ("start: drafted\n---\nstart: drafted\n", "one YAML document"),
    "empty": ("", "object"),
    "a list": ("- one\n- two\n", "object"),
    "a tab": ("start:\tdrafted\n\tlanes: x\n", "YAML"),
}


@pytest.mark.parametrize(
    ("text", "hint"), REFUSED_FILES.values(), ids=REFUSED_FILES.keys()
)
def test_files_the_rules_refuse(text: str, hint: str) -> None:
    started = time.monotonic()
    with pytest.raises(FileFormatError) as refused:
        workflow_from_text(text)
    assert time.monotonic() - started < 1
    assert hint in str(refused.value), str(refused.value)


def test_the_quoting_hint_comes_only_with_star_and_at() -> None:
    for name in ("a tab", "merge key", "a tag", "repeated key"):
        with pytest.raises(FileFormatError) as refused:
            workflow_from_text(REFUSED_FILES[name][0])
        assert "@previous" not in str(refused.value), name


def test_an_alias_bomb_is_refused_at_once() -> None:
    # Expanded, this file would hold 9**12 (about 282 billion) values.
    text = alias_bomb(12)
    assert len(text) < 1000
    started = time.monotonic()
    with pytest.raises(FileFormatError, match="anchors"):
        workflow_from_text(text)
    assert time.monotonic() - started < 0.5


def test_nesting_thousands_deep_is_refused_quickly() -> None:
    for text in ("[" * 50_000 + "]" * 50_000, "a: " * 20_000 + "b\n"):
        started = time.monotonic()
        with pytest.raises(FileFormatError):
            workflow_from_text(text)
        assert time.monotonic() - started < 2


def test_a_file_larger_than_the_limit_is_refused() -> None:
    padding = "# padding\n" * (262_145 // 10 + 1)
    text = EXAMPLE + padding
    assert len(text.encode()) > 262_144
    with pytest.raises(FileFormatError, match="262144 bytes"):
        workflow_from_text(text)
    just_fits = EXAMPLE + "#" * (262_144 - len(EXAMPLE.encode()) - 1) + "\n"
    assert len(just_fits.encode()) == 262_144
    assert workflow_from_text(just_fits) == DOCS
    with pytest.raises(FileFormatError, match="262144 bytes"):
        workflow_from_bytes(text.encode())
    with pytest.raises(FileFormatError, match="UTF-8"):
        workflow_from_bytes(b"start: \xff\n")


# The store


def board(key: str = "alpha") -> Board:
    return Board(key=key, name=key.title(), created=STAMP)


def card(card_id: str, lane: str, board_key: str = "alpha") -> Card:
    return Card(
        id=card_id,
        board=board_key,
        title=card_id,
        lane=lane,
        revision=1,
        created=STAMP,
        updated=STAMP,
        lane_revision=1,
    )


def workflow_path(data_dir: Path, key: str = "docs") -> Path:
    return data_dir / "boards" / key / "workflow.yaml"


def test_a_board_without_a_file_has_the_default(tmp_path: Path) -> None:
    store = MarkdownStore(tmp_path)
    store.save_board(board())
    assert store.get_workflow("alpha") is DEFAULT_WORKFLOW
    assert not workflow_path(tmp_path, "alpha").exists()
    assert MarkdownStore(tmp_path).get_workflow("alpha") == DEFAULT_WORKFLOW


def test_a_board_with_a_workflow_writes_and_reloads_it(tmp_path: Path) -> None:
    store = MarkdownStore(tmp_path)
    store.save_board(board("docs"), DOCS)
    assert store.get_workflow("docs") == DOCS
    assert workflow_path(tmp_path).read_text() == workflow_to_text(DOCS)
    assert MarkdownStore(tmp_path).get_workflow("docs") == DOCS


@pytest.mark.parametrize("given", [DOCS, None], ids=["with a workflow", "without"])
def test_a_leftover_workflow_file_blocks_a_board_create(
    tmp_path: Path, given: Workflow | None
) -> None:
    store = MarkdownStore(tmp_path)
    workflow_path(tmp_path).parent.mkdir(parents=True)
    workflow_path(tmp_path).write_text("start: x\n")
    before = snapshot(tmp_path)
    with pytest.raises(BoardFolderNotEmpty):
        store.save_board(board("docs"), given)
    assert snapshot(tmp_path) == before
    assert store.get_board("docs") is None
    assert store.get_workflow("docs") is DEFAULT_WORKFLOW


def test_other_files_in_a_new_board_folder_do_not_block_it(tmp_path: Path) -> None:
    store = MarkdownStore(tmp_path)
    folder = tmp_path / "boards" / "docs"
    folder.mkdir(parents=True)
    (folder / ".DS_Store").write_bytes(b"junk")
    store.save_board(board("docs"), DOCS)
    assert store.get_workflow("docs") == DOCS


def test_a_failed_create_leaves_memory_and_disk_as_they_were(tmp_path: Path) -> None:
    store = MarkdownStore(tmp_path)
    # Something where board.md must go makes writing it fail after the workflow.
    (tmp_path / "boards" / "docs" / "board.md").mkdir(parents=True)
    with pytest.raises(OSError):
        store.save_board(board("docs"), DOCS)
    assert not workflow_path(tmp_path).exists()
    assert store.get_board("docs") is None
    assert store.get_workflow("docs") is DEFAULT_WORKFLOW
    (tmp_path / "boards" / "docs" / "board.md").rmdir()
    store.save_board(board("docs"))  # a later create without a workflow
    assert store.get_workflow("docs") is DEFAULT_WORKFLOW
    assert not workflow_path(tmp_path).exists()


def test_a_leftover_temporary_workflow_file_is_removed_at_start(
    tmp_path: Path,
) -> None:
    MarkdownStore(tmp_path).save_board(board("docs"), DOCS)
    leftover = tmp_path / "boards" / "docs" / ".workflow.yaml.tmp"
    leftover.write_text("half a file")
    store = MarkdownStore(tmp_path)
    assert not leftover.exists()
    assert store.get_workflow("docs") == DOCS


def test_a_hand_written_example_file_is_read_at_start(tmp_path: Path) -> None:
    MarkdownStore(tmp_path).save_board(board())
    shutil.copy(DOCUMENT_REVIEW_FILE, workflow_path(tmp_path, "alpha"))
    store = MarkdownStore(tmp_path)
    assert store.get_workflow("alpha") == DOCS
    # It is the store's own file now: replacing it is allowed.
    store.save_workflow("alpha", FACTORY)
    assert MarkdownStore(tmp_path).get_workflow("alpha") == FACTORY


def test_cards_in_the_lanes_of_a_board_workflow_load(tmp_path: Path) -> None:
    store = MarkdownStore(tmp_path)
    store.save_board(board("docs"), DOCS)
    store.save_card(card("task-0001", "drafted", "docs"))
    assert MarkdownStore(tmp_path).get_card("docs", "task-0001") is not None


def _with_docs_board(tmp_path: Path) -> None:
    store = MarkdownStore(tmp_path)
    store.save_board(board("docs"), DOCS)
    store.save_card(card("task-0001", "drafted", "docs"))


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("  kind: done\n", "  kind: queue\n"),  # no done lane
        ("start: drafted", "start: nowhere"),
        ("slug: drafted", "slug: no"),
        ("- owner\n", "- 3\n"),
    ],
)
def test_an_invalid_workflow_file_stops_the_start_and_names_it(
    tmp_path: Path, old: str, new: str
) -> None:
    _with_docs_board(tmp_path)
    path = workflow_path(tmp_path)
    assert old in path.read_text()
    path.write_text(path.read_text().replace(old, new, 1))
    before = snapshot(tmp_path)
    with pytest.raises(StoreError, match="workflow.yaml"):
        MarkdownStore(tmp_path)
    assert snapshot(tmp_path) == before


@pytest.mark.parametrize("kind", ["folder", "dangling link"])
def test_something_else_at_the_workflow_path_stops_the_start(
    tmp_path: Path, kind: str
) -> None:
    MarkdownStore(tmp_path).save_board(board())
    path = workflow_path(tmp_path, "alpha")
    if kind == "folder":
        path.mkdir()
    else:
        path.symlink_to(tmp_path / "nowhere.yaml")
    with pytest.raises(StoreError, match="workflow.yaml"):
        MarkdownStore(tmp_path)


def test_a_card_in_a_lane_its_board_lacks_stops_the_start(tmp_path: Path) -> None:
    store = MarkdownStore(tmp_path)
    store.save_board(board())
    store.save_card(card("task-0001", "inbox"))
    path = tmp_path / "boards/alpha/cards/task-0001.md"
    path.write_text(path.read_text().replace("lane: inbox", "lane: drafted"))
    before = snapshot(tmp_path)
    with pytest.raises(StoreError, match="task-0001.md"):
        MarkdownStore(tmp_path)
    assert snapshot(tmp_path) == before


def test_a_previous_lane_the_workflow_lost_still_loads(tmp_path: Path) -> None:
    store = MarkdownStore(tmp_path)
    store.save_board(board())
    moved = Card(
        **{
            **card("task-0001", "inbox").__dict__,
            "lane": "propose",
            "previous_lane": "gone",
            "revision": 2,
            "lane_revision": 2,
        }
    )
    store.save_card(moved)
    assert MarkdownStore(tmp_path).get_card("alpha", "task-0001") == moved


# Hand edits are never overwritten


def _refused_and_untouched(store: MarkdownStore, path: Path, board_key: str) -> None:
    before = path.read_bytes() if path.exists() else None
    with pytest.raises(WorkflowFileChanged):
        store.check_workflow_file(board_key)
    with pytest.raises(WorkflowFileChanged):
        store.save_workflow(board_key, FACTORY)
    assert (path.read_bytes() if path.exists() else None) == before


def test_a_hand_edit_is_refused(tmp_path: Path) -> None:
    store = MarkdownStore(tmp_path)
    store.save_board(board("docs"), DOCS)
    path = workflow_path(tmp_path)
    path.write_text(path.read_text().replace("name: Revising", "name: Rewriting"))
    _refused_and_untouched(store, path, "docs")
    assert store.get_workflow("docs") == DOCS  # not picked up while running


def test_a_removed_file_is_refused_and_not_recreated(tmp_path: Path) -> None:
    store = MarkdownStore(tmp_path)
    store.save_board(board("docs"), DOCS)
    path = workflow_path(tmp_path)
    path.unlink()
    _refused_and_untouched(store, path, "docs")
    assert not path.exists()


def test_a_hand_made_file_on_a_default_board_is_refused(tmp_path: Path) -> None:
    store = MarkdownStore(tmp_path)
    store.save_board(board())
    path = workflow_path(tmp_path, "alpha")
    path.write_text("whatever a person wrote\n")
    _refused_and_untouched(store, path, "alpha")
    assert path.read_text() == "whatever a person wrote\n"


def test_save_workflow_replaces_the_file_and_memory(tmp_path: Path) -> None:
    store = MarkdownStore(tmp_path)
    store.save_board(board())
    store.save_workflow("alpha", DOCS)
    store.save_workflow("alpha", FACTORY)
    assert store.get_workflow("alpha") == FACTORY
    assert workflow_from_text(workflow_path(tmp_path, "alpha").read_text()) == FACTORY
    leftovers: list[Any] = list((tmp_path / "boards/alpha").glob(".*"))
    assert leftovers == []


def test_workflow_modules_import_without_pydantic() -> None:
    import subprocess
    import sys

    code = (
        "import sys, kaban.workflow, kaban.workflow_file, kaban.lanes\n"
        "assert 'pydantic' not in sys.modules, 'pydantic was imported'\n"
        "assert 'fastapi' not in sys.modules, 'fastapi was imported'\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True
    )
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize(
    "name",
    [
        "alias bomb",
        "alias of a lane",
        "key that is a list",
        "key that is a number",
        "deep nesting",
        "unquoted off as a name",
        "merge key",
    ],
)
def test_every_kind_of_invalid_file_stops_the_start_naming_it(
    tmp_path: Path, name: str
) -> None:
    _with_docs_board(tmp_path)
    workflow_path(tmp_path).write_text(REFUSED_FILES[name][0])
    before = snapshot(tmp_path)
    started = time.monotonic()
    with pytest.raises(StoreError, match="workflow.yaml"):
        MarkdownStore(tmp_path)
    assert time.monotonic() - started < 1
    assert snapshot(tmp_path) == before


def test_a_huge_file_stops_the_start_without_being_read_whole(tmp_path: Path) -> None:
    _with_docs_board(tmp_path)
    with workflow_path(tmp_path).open("a") as handle:
        handle.write("# padding\n" * 3_000_000)  # about 30 MB
    with pytest.raises(StoreError, match=r"workflow\.yaml.*262144 bytes"):
        MarkdownStore(tmp_path)


# Letters are Unicode category L and digits category Nd, nothing else

HALF = chr(0x00BD)  # VULGAR FRACTION ONE HALF, category No
SQUARED = chr(0x00B2)  # SUPERSCRIPT TWO, category No
ARABIC_THREE = chr(0x0663)  # ARABIC-INDIC DIGIT THREE, category Nd
E_ACUTE = chr(0x00E9)  # category Ll
ROMAN_TWO = chr(0x2161)  # ROMAN NUMERAL TWO, category Nl


@pytest.mark.parametrize(
    "name",
    [f"Half{HALF}", f"Lane{SQUARED}", f"Lane {ROMAN_TWO}", f"{HALF}x"],
    ids=["one half", "superscript two", "roman numeral", "starts with a half"],
)
def test_a_character_that_is_neither_letter_nor_digit_must_be_quoted(
    name: str,
) -> None:
    plain = EXAMPLE.replace("name: Drafted", f"name: {name}", 1)
    with pytest.raises(FileFormatError, match="quotes"):
        workflow_from_text(plain)
    quoted = EXAMPLE.replace("name: Drafted", f'name: "{name}"', 1)
    assert workflow_from_text(quoted).lanes[0].name == name
    data = document_review()
    data["lanes"][0]["name"] = name
    text = workflow_to_text(parse_workflow(data))
    assert f'name: "{name}"' in text
    assert_file_form(text)


@pytest.mark.parametrize(
    "name",
    [f"Caf{E_ACUTE}", f"Lane {ARABIC_THREE}", "Lane 2"],
    ids=["accented letter", "arabic-indic digit", "ascii digit"],
)
def test_letters_and_decimal_digits_of_any_script_may_be_plain(name: str) -> None:
    plain = EXAMPLE.replace("name: Drafted", f"name: {name}", 1)
    assert workflow_from_text(plain).lanes[0].name == name


def test_a_plain_scalar_over_several_lines_is_judged_folded() -> None:
    folded = EXAMPLE.replace("name: Drafted", "name: Drafted\n      again", 1)
    assert workflow_from_text(folded).lanes[0].name == "Drafted again"
    folded_bad = EXAMPLE.replace("name: Drafted", f"name: Drafted\n      {HALF}", 1)
    with pytest.raises(FileFormatError, match="quotes"):
        workflow_from_text(folded_bad)


def test_a_one_half_name_stops_the_start_naming_the_file(tmp_path: Path) -> None:
    _with_docs_board(tmp_path)
    path = workflow_path(tmp_path)
    path.write_text(path.read_text().replace("name: Drafted", f"name: Half{HALF}"))
    before = snapshot(tmp_path)
    with pytest.raises(StoreError, match="workflow.yaml"):
        MarkdownStore(tmp_path)
    assert snapshot(tmp_path) == before


# Leftover temporary files go only when the start succeeds


def test_a_refused_start_leaves_temporary_files_in_place(tmp_path: Path) -> None:
    _with_docs_board(tmp_path)
    folder = tmp_path / "boards" / "docs"
    (folder / ".workflow.yaml.tmp").write_text("half a workflow")
    (folder / "cards" / ".task-0009.md.tmp").write_text("half a card")
    path = workflow_path(tmp_path)
    path.write_text(path.read_text().replace("kind: done", "kind: queue"))
    before = snapshot(tmp_path)
    with pytest.raises(StoreError):
        MarkdownStore(tmp_path)
    assert snapshot(tmp_path) == before
    # Once the fault is fixed, the start succeeds and removes both.
    path.write_text(workflow_to_text(DOCS))
    MarkdownStore(tmp_path)
    assert not (folder / ".workflow.yaml.tmp").exists()
    assert not (folder / "cards" / ".task-0009.md.tmp").exists()


def test_a_card_fault_on_a_later_board_keeps_an_earlier_board_leftovers(
    tmp_path: Path,
) -> None:
    store = MarkdownStore(tmp_path)
    store.save_board(board("alpha"))
    store.save_board(board("beta"))
    store.save_card(card("task-0001", "inbox", "beta"))
    leftover = tmp_path / "boards" / "alpha" / "cards" / ".task-0002.md.tmp"
    leftover.parent.mkdir(parents=True, exist_ok=True)
    leftover.write_text("half a card")
    bad = tmp_path / "boards" / "beta" / "cards" / "task-0001.md"
    bad.write_text(bad.read_text().replace("lane: inbox", "lane: drafted"))
    with pytest.raises(StoreError, match="task-0001.md"):
        MarkdownStore(tmp_path)
    assert leftover.exists()
