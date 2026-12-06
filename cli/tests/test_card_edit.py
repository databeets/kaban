"""`card edit` and `card move --revision` through `main()`, against a stand-in
that records what it receives."""

import io
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from tests.helpers import Run, card, run
from tests.standin import Reply, Seen, StandIn

MakeStandIn = Callable[..., StandIn]

ENV = {"KABAN_BOARD": "alpha", "KABAN_ACTOR": "agent:test"}
PATH = "/api/v1/boards/alpha/cards/task-0001"


def recording(stand_in: MakeStandIn, edited: Reply | None = None) -> StandIn:
    """A stand-in whose card is at revision 7; an edit makes it revision 8."""

    def handle(seen: Seen) -> Reply:
        if seen.method == "GET":
            return Reply(200, card(revision=7))
        return edited or Reply(200, card(revision=8))

    return stand_in(handle)


def edit(capsys: pytest.CaptureFixture[str], server: StandIn, *argv: str) -> Run:
    return run(capsys, "card", "edit", "task-0001", *argv, url=server.url, env=ENV)


def sent(server: StandIn) -> list[tuple[str, str, Any]]:
    return [(s.method, s.target, s.json() if s.body else None) for s in server.seen]


# Task 4.2: the options of the command


def test_help_names_the_new_commands_and_the_two_options(
    capsys: pytest.CaptureFixture[str],
) -> None:
    top = run(capsys, "--help")
    assert "card show" in top.out and "card edit" in top.out
    result = run(capsys, "card", "edit", "--help")
    assert result.code == 0
    for text in ("--revision", "--latest", "between that read and the write"):
        assert text in result.out


def test_both_bases_is_exit_2_naming_both_options(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = recording(stand_in)
    result = edit(capsys, server, "--title", "X", "--revision", "1", "--latest")
    assert (result.code, result.out) == (2, "")
    assert "--revision" in result.err and "--latest" in result.err
    assert server.seen == []


def test_both_bases_as_json_is_one_error_object_with_a_null_status(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = recording(stand_in)
    result = edit(
        capsys, server, "--title", "X", "--revision", "1", "--latest", "--json"
    )
    assert (result.code, result.out) == (2, "")
    error = json.loads(result.err)
    assert error["status"] is None and "--latest" in error["error"]
    assert server.seen == []


def test_without_revision_or_latest_applies_to_the_latest(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = recording(stand_in)
    result = edit(capsys, server, "--title", "B")
    assert result.code == 0
    assert sent(server) == [
        ("GET", PATH, None),
        ("PATCH", PATH, {"revision": 7, "actor": "agent:test", "title": "B"}),
    ]
    as_json = edit(capsys, server, "--title", "C", "--json")
    assert as_json.code == 0 and json.loads(as_json.out)["revision"] == 8


def test_title_is_not_an_option_of_card_add(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = recording(stand_in)
    result = run(capsys, "card", "add", "A", "--title", "X", url=server.url, env=ENV)
    assert (result.code, result.out) == (2, "")
    assert server.seen == []


@pytest.mark.parametrize("revision", ["0", "-1", "1.5", "two", "", "+1"])
def test_a_revision_that_is_not_a_positive_integer_is_exit_2(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn, revision: str
) -> None:
    server = recording(stand_in)
    result = edit(capsys, server, "--title", "X", "--revision", revision)
    assert (result.code, result.out) == (2, "")
    assert server.seen == []


# Task 4.3: the request body


@pytest.mark.parametrize(
    ("argv", "changes"),
    [
        (("--title", "New"), {"title": "New"}),
        (("--type", "duty:triage"), {"type": "duty:triage"}),
        (("--goal", "g1"), {"goal": "g1"}),
        (("--source", "agent"), {"source": "agent"}),
        (("--repo", "kaban"), {"repo": "kaban"}),
        (("--change", "add-x"), {"change": "add-x"}),
        (("--external-ref", "ABC-1"), {"external_ref": "ABC-1"}),
        (("--start-date", "2026-12-01"), {"start_date": "2026-12-01"}),
        (("--due-date", "2026-12-15"), {"due_date": "2026-12-15"}),
        (("--parent-id", "task-0002"), {"parent_id": "task-0002"}),
        (("--start-date", ""), {"start_date": ""}),
        (("--due-date", ""), {"due_date": ""}),
        (("--parent-id", ""), {"parent_id": ""}),
        (("--impact", "2"), {"impact": 2}),
        (("--urgency", "-1"), {"urgency": -1}),
        (("--ai-budget-usd", "2.5"), {"ai_budget_usd": 2.5}),
        (("--ai-budget-usd", "3"), {"ai_budget_usd": 3}),
        (("--depends-on", "b", "--depends-on", "a"), {}),  # filled in below
        (("--body", "Text\n"), {"body": "Text\n"}),
        (("--body", ""), {"body": ""}),
        (("--body", "-v"), {"body": "-v"}),  # a value is literal
        (("--title", "-WIP"), {"title": "-WIP"}),
    ],
)
def test_each_option_is_sent_as_its_field_and_nothing_else(
    capsys: pytest.CaptureFixture[str],
    stand_in: MakeStandIn,
    argv: tuple[str, ...],
    changes: dict[str, Any],
) -> None:
    if argv[0] == "--depends-on":
        changes = {"depends_on": ["b", "a"]}
    server = recording(stand_in)
    result = edit(capsys, server, *argv, "--revision", "3")
    assert result.code == 0
    assert sent(server) == [
        ("PATCH", PATH, {"revision": 3, "actor": "agent:test", **changes})
    ]


@pytest.mark.parametrize(
    ("name", "key"),
    [
        ("type", "type"),
        ("goal", "goal"),
        ("impact", "impact"),
        ("urgency", "urgency"),
        ("source", "source"),
        ("repo", "repo"),
        ("change", "change"),
        ("depends-on", "depends_on"),
        ("depends_on", "depends_on"),
        ("ai-budget-usd", "ai_budget_usd"),
        ("ai_budget_usd", "ai_budget_usd"),
        ("external-ref", "external_ref"),
        ("external_ref", "external_ref"),
        ("start-date", "start_date"),
        ("start_date", "start_date"),
        ("due-date", "due_date"),
        ("due_date", "due_date"),
        ("parent-id", "parent_id"),
        ("parent_id", "parent_id"),
    ],
)
def test_clear_sends_null_for_either_spelling(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn, name: str, key: str
) -> None:
    server = recording(stand_in)
    result = edit(capsys, server, "--clear", name, "--revision", "1")
    assert result.code == 0
    assert sent(server) == [
        ("PATCH", PATH, {"revision": 1, "actor": "agent:test", key: None})
    ]


def test_clear_may_be_repeated_and_mixed_with_sets(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = recording(stand_in)
    result = edit(
        capsys,
        server,
        "--clear",
        "goal",
        "--clear",
        "depends-on",
        "--impact",
        "2",
        "--latest",
    )
    assert result.code == 0
    assert sent(server)[1][2] == {
        "revision": 7,
        "actor": "agent:test",
        "impact": 2,
        "goal": None,
        "depends_on": None,
    }


def test_text_is_sent_exactly_as_given(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    title = "Café 👩‍💻"
    body = "Line one\n\tLine two\r\n"
    server = recording(stand_in)
    edit(capsys, server, "--title", title, "--body", body, "--revision", "1")
    assert sent(server)[0][2]["title"] == title
    assert sent(server)[0][2]["body"] == body


def test_a_body_from_a_file_and_from_standard_input(
    capsys: pytest.CaptureFixture[str],
    stand_in: MakeStandIn,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    path = tmp_path / "body.txt"
    path.write_bytes(b"From file\n")
    server = recording(stand_in)
    edit(capsys, server, "--body-file", str(path), "--revision", "1")
    monkeypatch.setattr("sys.stdin", io.TextIOWrapper(io.BytesIO(b"Piped\n")))
    edit(capsys, server, "--body-file", "-", "--revision", "1")
    assert [change[2]["body"] for change in sent(server)] == ["From file\n", "Piped\n"]


@pytest.mark.parametrize(
    "bad",
    [
        (),  # nothing named
        ("--clear", "title"),
        ("--clear", "body"),
        ("--clear", "colour"),
        ("--goal", "g1", "--clear", "goal"),
        ("--depends-on", "a", "--clear", "depends-on"),
        ("--impact", "2", "--clear", "impact"),
        ("--clear", "depends_on", "--depends-on", "a"),
        ("--body", "x", "--body-file", "-"),
        ("--body-file", "missing.txt"),
        ("--body-file", "bad.bin"),
        ("--body-file", "empty.txt"),
        ("--impact", "two"),
        ("--urgency", "2.5"),
        ("--ai-budget-usd", "cheap"),
    ],
)
@pytest.mark.parametrize("base", [("--latest",), ("--revision", "1")])
def test_usage_errors_are_exit_2_with_no_request(
    capsys: pytest.CaptureFixture[str],
    stand_in: MakeStandIn,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    bad: tuple[str, ...],
    base: tuple[str, ...],
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "bad.bin").write_bytes(b"\xff\xfe")
    (tmp_path / "empty.txt").write_bytes(b"")
    server = recording(stand_in)
    result = edit(capsys, server, *bad, *base)
    assert (result.code, result.out) == (2, "")
    assert result.err.startswith("kaban: ") and server.seen == []


def test_an_empty_standard_input_is_refused_and_says_how_to_empty_a_body(
    capsys: pytest.CaptureFixture[str],
    stand_in: MakeStandIn,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("sys.stdin", io.TextIOWrapper(io.BytesIO(b"")))
    server = recording(stand_in)
    result = edit(capsys, server, "--body-file", "-", "--latest")
    assert (result.code, result.out) == (2, "")
    assert '--body ""' in result.err and server.seen == []


def test_an_empty_body_file_is_still_fine_for_card_add(
    capsys: pytest.CaptureFixture[str],
    stand_in: MakeStandIn,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("sys.stdin", io.TextIOWrapper(io.BytesIO(b"")))
    server = stand_in(Reply(201, card()))
    result = run(
        capsys, "card", "add", "A", "--body-file", "-", url=server.url, env=ENV
    )
    assert result.code == 0 and server.seen[0].json()["body"] == ""


@pytest.mark.parametrize(
    "env",
    [{"KABAN_ACTOR": "agent:test"}, {}],
    ids=["no-board", "neither"],
)
def test_no_board_or_empty_actor_flag_is_exit_2_with_no_request(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn, env: dict[str, str]
) -> None:
    server = recording(stand_in)
    for base in (("--latest",), ("--revision", "1"), ()):
        result = run(
            capsys,
            "card",
            "edit",
            "task-0001",
            "--title",
            "X",
            *base,
            url=server.url,
            env=env,
        )
        assert (result.code, result.out) == (2, "")
    assert server.seen == []
    empty_actor = run(
        capsys,
        "card",
        "edit",
        "task-0001",
        "--title",
        "X",
        "--actor",
        "",
        url=server.url,
        env={"KABAN_BOARD": "alpha"},
    )
    assert (empty_actor.code, empty_actor.out) == (2, "") and server.seen == []


def test_edit_without_actor_defaults_to_owner(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = recording(stand_in)
    result = run(
        capsys,
        "card",
        "edit",
        "task-0001",
        "--title",
        "X",
        url=server.url,
        env={"KABAN_BOARD": "alpha"},
    )
    assert result.code == 0
    assert sent(server) == [
        ("GET", PATH, None),
        ("PATCH", PATH, {"revision": 7, "actor": "owner", "title": "X"}),
    ]


# Task 4.4: reading, writing and the output


def test_a_stated_revision_sends_one_patch_and_no_read(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = recording(stand_in)
    result = edit(capsys, server, "--title", "B", "--revision", "3")
    assert result.code == 0
    assert [(s.method, s.target) for s in server.seen] == [("PATCH", PATH)]


def test_latest_reads_then_writes_the_revision_it_read(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = recording(stand_in)
    result = edit(capsys, server, "--title", "B", "--latest")
    assert result.code == 0
    assert sent(server) == [
        ("GET", PATH, None),
        ("PATCH", PATH, {"revision": 7, "actor": "agent:test", "title": "B"}),
    ]


def test_latest_on_an_unknown_card_sends_no_edit(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(404, {"error": "no such card"}))
    result = edit(capsys, server, "--title", "B", "--latest")
    assert (result.code, result.out) == (4, "")
    assert [(s.method, s.target) for s in server.seen] == [("GET", PATH)]


def test_a_refused_edit_of_an_unknown_card_is_exit_4(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(404, {"error": "no such card"}))
    result = edit(capsys, server, "--title", "B", "--revision", "1")
    assert (result.code, result.out) == (4, "")


def test_a_change_between_the_read_and_the_write_is_exit_5(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    now = card(revision=8)
    server = stand_in(
        lambda seen: (
            Reply(200, card(revision=7))
            if seen.method == "GET"
            else Reply(409, {"error": "stale revision", "card": now})
        )
    )
    result = edit(capsys, server, "--title", "B", "--latest")
    assert (result.code, result.out) == (5, "")


def test_the_edit_line_shows_the_new_revision(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = recording(stand_in, Reply(200, card(lane="propose", revision=8)))
    result = edit(capsys, server, "--title", "B", "--latest")
    assert (result.code, result.err) == (0, "")
    assert result.out == "task-0001\tpropose\trevision 8\n"


def test_an_edit_that_changes_nothing_says_unchanged(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = recording(stand_in, Reply(200, card(revision=7)))
    latest = edit(capsys, server, "--title", "A", "--latest")
    stated = edit(capsys, server, "--title", "A", "--revision", "7")
    assert latest.out == stated.out == "task-0001\tinbox\trevision 7\tunchanged\n"


def test_edit_json_is_the_answer_as_received(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    answer = card(revision=8) | {"goal": None}
    server = recording(stand_in, Reply(200, answer))
    result = edit(capsys, server, "--title", "B", "--latest", "--json")
    assert json.loads(result.out) == answer


# Task 4.5: move --revision


def test_move_sends_revision_only_when_given(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(200, card(lane="implement", revision=5)))
    with_it = run(
        capsys,
        "card",
        "move",
        "task-0001",
        "implement",
        "--revision",
        "4",
        url=server.url,
        env=ENV,
    )
    without = run(
        capsys, "card", "move", "task-0001", "implement", url=server.url, env=ENV
    )
    assert with_it.code == without.code == 0
    first, second = (s.json() for s in server.seen)
    assert first == {"lane": "implement", "actor": "agent:test", "revision": 4}
    assert second == {"lane": "implement", "actor": "agent:test"}


@pytest.mark.parametrize("revision", ["0", "-1", "1.5", "two"])
def test_a_bad_move_revision_is_exit_2_with_no_request(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn, revision: str
) -> None:
    server = stand_in(Reply(200, card()))
    result = run(
        capsys,
        "card",
        "move",
        "task-0001",
        "propose",
        "--revision",
        revision,
        url=server.url,
        env=ENV,
    )
    assert (result.code, result.out) == (2, "")
    assert server.seen == []


# Review fixes


@pytest.mark.parametrize(
    "clears",
    [
        ("goal", "goal"),
        ("depends-on", "depends_on"),
        ("ai-budget-usd", "ai_budget_usd"),
    ],
)
def test_clearing_a_field_twice_is_clearing_it_once(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn, clears: tuple[str, str]
) -> None:
    server = recording(stand_in)
    result = edit(
        capsys, server, "--clear", clears[0], "--clear", clears[1], "--revision", "1"
    )
    assert result.code == 0
    key = clears[1]
    assert sent(server) == [
        ("PATCH", PATH, {"revision": 1, "actor": "agent:test", key: None})
    ]


def test_set_and_cleared_names_the_option_as_typed(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = recording(stand_in)
    result = edit(
        capsys, server, "--depends-on", "a", "--clear", "depends_on", "--latest"
    )
    assert result.code == 2 and "depends_on is both set and cleared" in result.err
    assert server.seen == []


def test_the_pair_message_comes_from_card_edit_only(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = recording(stand_in)
    other = run(
        capsys, "card", "show", "--", "--revision --latest", url=server.url, env=ENV
    )
    assert "exactly one of" not in other.err
    assert server.seen[0].target == "/api/v1/boards/alpha/cards/--revision%20--latest"
    both = edit(capsys, server, "--title", "X", "--revision", "1", "--latest")
    assert both.code == 2 and "use either --revision N or --latest" in both.err


def test_help_still_shows_both_options(capsys: pytest.CaptureFixture[str]) -> None:
    result = run(capsys, "card", "edit", "--help")
    assert "--revision N" in result.out and "--latest" in result.out


def test_the_help_of_card_add_says_an_empty_body_file_is_accepted(
    capsys: pytest.CaptureFixture[str],
) -> None:
    result = run(capsys, "card", "add", "--help")
    assert "empty --body-file is accepted" in " ".join(result.out.split())


LIMIT = 1_048_576


@pytest.mark.parametrize("command", ["add", "edit"])
@pytest.mark.parametrize(("size", "accepted"), [(LIMIT, True), (LIMIT + 1, False)])
@pytest.mark.parametrize("source", ["file", "stdin"])
def test_a_body_source_is_limited_to_one_mebibyte(
    capsys: pytest.CaptureFixture[str],
    stand_in: MakeStandIn,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    command: str,
    size: int,
    accepted: bool,
    source: str,
) -> None:
    data = b"x" * size
    if source == "file":
        path = tmp_path / "body.txt"
        path.write_bytes(data)
        where = str(path)
    else:
        monkeypatch.setattr("sys.stdin", io.TextIOWrapper(io.BytesIO(data)))
        where = "-"
    server = recording(stand_in, Reply(200, card(revision=8)))
    argv = ("add", "A") if command == "add" else ("edit", "task-0001", "--latest")
    result = run(capsys, "card", *argv, "--body-file", where, url=server.url, env=ENV)
    if accepted:
        assert result.code == 0
        assert len(server.seen[-1].json()["body"]) == LIMIT
    else:
        assert (result.code, result.out) == (2, "") and server.seen == []


@pytest.mark.parametrize("revision", [True, 0, "7", 1.5])
def test_a_read_revision_that_is_not_a_positive_integer_sends_no_edit(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn, revision: object
) -> None:
    server = stand_in(Reply(200, card() | {"revision": revision}))
    result = edit(capsys, server, "--title", "B", "--latest")
    assert (result.code, result.out) == (6, "")
    assert [s.method for s in server.seen] == ["GET"]


def test_a_field_cleared_in_both_spellings_three_times_is_sent_once(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = recording(stand_in)
    argv = ("--clear", "external-ref", "--clear", "external_ref")
    result = edit(capsys, server, *argv, "--clear", "external-ref", "--revision", "1")
    assert result.code == 0
    assert sent(server) == [
        ("PATCH", PATH, {"revision": 1, "actor": "agent:test", "external_ref": None})
    ]
