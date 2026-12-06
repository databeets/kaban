"""`workflow show`, `workflow replace` and the workflow options of
`board create`, through `main()`, against a stand-in."""

import io
import json
import os
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import yaml

from kaban_client.workflow_file import EXAMPLES, MAX_FILE_BYTES
from tests.helpers import BOARD_ALPHA, Run, run
from tests.standin import Reply, StandIn

MakeStandIn = Callable[..., StandIn]

SRC = Path(__file__).parent.parent / "src" / "kaban_client" / "examples"
FACTORY_TEXT = (SRC / "factory.yaml").read_text(encoding="utf-8")
REVIEW_TEXT = (SRC / "document-review.yaml").read_text(encoding="utf-8")
FACTORY: dict[str, Any] = yaml.safe_load(FACTORY_TEXT)
REVIEW: dict[str, Any] = yaml.safe_load(REVIEW_TEXT)

DEFAULT: dict[str, Any] = {
    "start": "inbox",
    "lanes": [
        {
            "slug": "inbox",
            "name": "Inbox",
            "kind": "queue",
            "display": None,
            "skill": None,
            "runner": None,
        },
        {
            "slug": "propose",
            "name": "Propose",
            "kind": "agent",
            "display": None,
            "skill": "openspec-propose",
            "runner": "planner",
        },
    ],
    "transitions": [{"from": "inbox", "to": "propose", "by": ["owner"]}],
    "actors": None,
}
ENV = {"KABAN_BOARD": "alpha", "KABAN_ACTOR": "owner"}
TOKEN = "kaban_" + "ab" * 32


def replace(
    capsys: pytest.CaptureFixture[str], server: StandIn, *argv: str, **env: str
) -> Run:
    return run(
        capsys,
        "workflow",
        "replace",
        *argv,
        url=server.url,
        env={**ENV, **env} if env else ENV,
    )


def without_nulls(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: without_nulls(v) for k, v in value.items() if v is not None}
    if isinstance(value, list):
        return [without_nulls(item) for item in value]
    return value


@pytest.fixture
def source(tmp_path: Path) -> Callable[[str | bytes], str]:
    """Write a file; return its path."""

    def write(content: str | bytes) -> str:
        path = tmp_path / "workflow.yaml"
        if isinstance(content, str):
            content = content.encode("utf-8")
        path.write_bytes(content)
        return str(path)

    return write


def stdin(monkeypatch: pytest.MonkeyPatch, data: bytes) -> None:
    monkeypatch.setattr("sys.stdin", io.TextIOWrapper(io.BytesIO(data)))


# Help and grammar


def test_help_names_the_workflow_commands(capsys: pytest.CaptureFixture[str]) -> None:
    result = run(capsys, "--help")
    assert result.code == 0
    assert "workflow show" in result.out and "workflow replace" in result.out


@pytest.mark.parametrize("args", [("workflow",), ("workflow", "replace")])
def test_workflow_help_exits_0_and_names_both_options(
    capsys: pytest.CaptureFixture[str], args: tuple[str, ...]
) -> None:
    result = run(capsys, *args, "--help")
    assert result.code == 0
    if args[-1] == "replace":
        assert "--workflow-file" in result.out and "--example" in result.out
    else:
        assert "show" in result.out and "replace" in result.out


def test_board_create_help_names_both_options(
    capsys: pytest.CaptureFixture[str],
) -> None:
    out = run(capsys, "board", "create", "--help").out
    assert "--workflow-file" in out and "--example" in out


@pytest.mark.parametrize(
    "argv",
    [
        ("workflow",),
        ("workflow", "edit"),
        ("workflow", "--board", "alpha"),
        ("workflow", "edit", "--board", "alpha"),
    ],
)
def test_an_unknown_or_missing_workflow_command_is_usage(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn, argv: tuple[str, ...]
) -> None:
    server = stand_in(Reply(200, DEFAULT))
    result = run(capsys, *argv, url=server.url, env=ENV)
    assert (result.code, result.out) == (2, "")
    assert result.err != "" and server.seen == []


def test_both_sources_are_usage_on_both_commands(
    capsys: pytest.CaptureFixture[str],
    stand_in: MakeStandIn,
    source: Callable[[str | bytes], str],
) -> None:
    server = stand_in(Reply(200, DEFAULT))
    path = source(FACTORY_TEXT)
    both = ("--workflow-file", path, "--example", "factory")
    first = replace(capsys, server, *both)
    second = run(
        capsys, "board", "create", "beta", "Beta", *both, url=server.url, env=ENV
    )
    for result in (first, second):
        assert (result.code, result.out) == (2, "")
        assert "--workflow-file" in result.err and "--example" in result.err
    assert server.seen == []


def test_stdin_dash_is_bound_as_the_value(
    capsys: pytest.CaptureFixture[str],
    stand_in: MakeStandIn,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    server = stand_in(Reply(200, DEFAULT))
    stdin(monkeypatch, FACTORY_TEXT.encode())
    result = replace(capsys, server, "--workflow-file", "-")
    assert result.code == 0
    assert server.seen[0].json()["workflow"] == FACTORY


# Where a workflow comes from


def test_replace_sends_exactly_actor_and_workflow_from_a_file(
    capsys: pytest.CaptureFixture[str],
    stand_in: MakeStandIn,
    source: Callable[[str | bytes], str],
) -> None:
    server = stand_in(Reply(200, DEFAULT))
    result = replace(capsys, server, "--workflow-file", source(REVIEW_TEXT))
    assert (result.code, result.err) == (0, "")
    (seen,) = server.seen
    assert (seen.method, seen.target) == ("PUT", "/api/v1/boards/alpha/workflow")
    assert seen.json() == {"actor": "owner", "workflow": REVIEW}
    assert list(seen.json()["workflow"]) == list(REVIEW)


def test_replace_from_standard_input(
    capsys: pytest.CaptureFixture[str],
    stand_in: MakeStandIn,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    server = stand_in(Reply(200, DEFAULT))
    stdin(monkeypatch, REVIEW_TEXT.encode())
    assert replace(capsys, server, "--workflow-file=-").code == 0
    assert server.seen[0].json() == {"actor": "owner", "workflow": REVIEW}


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        (name, yaml.safe_load((SRC / f"{name}.yaml").read_text(encoding="utf-8")))
        for name in EXAMPLES
    ],
)
def test_replace_from_each_example(
    capsys: pytest.CaptureFixture[str],
    stand_in: MakeStandIn,
    name: str,
    expected: dict[str, Any],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)  # nothing of the repository is near
    server = stand_in(Reply(200, DEFAULT))
    assert replace(capsys, server, "--example", name).code == 0
    assert server.seen[0].json()["workflow"] == expected


def test_replace_text_is_the_board_and_the_slugs_in_order(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(200, DEFAULT))
    result = replace(capsys, server, "--example", "factory")
    assert (result.code, result.out, result.err) == (0, "alpha\tinbox propose\n", "")


def test_replace_json_is_the_answer(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(200, DEFAULT))
    result = replace(capsys, server, "--example", "factory", "--json")
    assert result.code == 0 and result.out.count("\n") == 1
    assert json.loads(result.out) == DEFAULT


def test_replace_without_a_source_is_usage_naming_both(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(200, DEFAULT))
    result = replace(capsys, server)
    assert (result.code, result.out) == (2, "")
    assert "--workflow-file" in result.err and "--example" in result.err
    assert server.seen == []


def test_replace_needs_a_board_and_valid_actor_before_anything_else(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(200, DEFAULT))
    base = ("workflow", "replace", "--example", "factory")
    no_board = run(capsys, *base, url=server.url, env={"KABAN_ACTOR": "owner"})
    empty_flag = run(
        capsys,
        *base,
        "--actor",
        "",
        url=server.url,
        env={"KABAN_BOARD": "alpha"},
    )
    for result in (no_board, empty_flag):
        assert (result.code, result.out) == (2, "") and result.err != ""
    # A missing setting is reported before the source is looked at.
    unreadable = run(
        capsys,
        "workflow",
        "replace",
        "--workflow-file",
        "/no/such/file",
        url=server.url,
        env={"KABAN_ACTOR": "owner"},
    )
    assert unreadable.code == 2 and "board" in unreadable.err.lower()
    assert server.seen == []
    # Omitted or empty env actor defaults to owner.
    for env in ({"KABAN_BOARD": "alpha"}, {"KABAN_BOARD": "alpha", "KABAN_ACTOR": ""}):
        server.seen.clear()
        ok = run(capsys, *base, url=server.url, env=env)
        assert ok.code == 0 and server.seen[0].json()["actor"] == "owner"


def test_the_actor_flag_wins_for_a_replacement(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(200, DEFAULT))
    result = replace(
        capsys,
        server,
        "--example",
        "factory",
        "--actor",
        "owner",
        KABAN_ACTOR="agent:test",
    )
    assert result.code == 0 and server.seen[0].json()["actor"] == "owner"


def test_replace_sends_unknown_keys_and_slugs_as_written(
    capsys: pytest.CaptureFixture[str],
    stand_in: MakeStandIn,
    source: Callable[[str | bytes], str],
) -> None:
    server = stand_in(Reply(200, DEFAULT))
    text = (
        REVIEW_TEXT.replace("start: drafted", "start: Drafted")
        + '# limits\naging:\n  approve: {stuck_after: "2d"}\n'
        + "nudges: {}\ncolour: Red\n"
    )
    assert replace(capsys, server, "--workflow-file", source(text)).code == 0
    sent = server.seen[0].json()["workflow"]
    assert sent == yaml.safe_load(text) and sent["start"] == "Drafted"
    assert list(sent)[-3:] == ["aging", "nudges", "colour"]


def test_replace_sends_json_with_nulls_unchanged(
    capsys: pytest.CaptureFixture[str],
    stand_in: MakeStandIn,
    source: Callable[[str | bytes], str],
) -> None:
    server = stand_in(Reply(200, DEFAULT))
    text = (
        '{"start": "todo", "lanes": [{"slug": "todo", "name": "To do", '
        '"kind": "queue", "skill": null}], "transitions": [], "actors": null}'
    )
    assert replace(capsys, server, "--workflow-file", source(text)).code == 0
    assert server.seen[0].json()["workflow"] == json.loads(text)


def too_long() -> str:
    base = FACTORY_TEXT
    return base + "#" * (MAX_FILE_BYTES - len(base.encode()) - 1) + "\n"


def test_a_file_at_the_limit_is_sent_and_one_byte_more_is_not(
    capsys: pytest.CaptureFixture[str],
    stand_in: MakeStandIn,
    source: Callable[[str | bytes], str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    server = stand_in(Reply(200, DEFAULT))
    text = too_long()
    assert len(text.encode()) == MAX_FILE_BYTES
    assert replace(capsys, server, "--workflow-file", source(text)).code == 0
    assert server.seen[0].json()["workflow"] == FACTORY
    over = text + "#"
    for how in ("file", "stdin"):
        server.seen.clear()
        if how == "file":
            result = replace(capsys, server, "--workflow-file", source(over))
        else:
            stdin(monkeypatch, over.encode())
            result = replace(capsys, server, "--workflow-file", "-")
        assert (result.code, result.out) == (2, "")
        assert "larger" in result.err and server.seen == []


@pytest.mark.parametrize(
    "content",
    [b"\xff\xfe", b"", b"# nothing", b"- a\n- b", b"todo", b"   \n\n"],
)
def test_files_that_are_not_workflows_are_usage(
    capsys: pytest.CaptureFixture[str],
    stand_in: MakeStandIn,
    source: Callable[[str | bytes], str],
    content: bytes,
) -> None:
    server = stand_in(Reply(200, DEFAULT))
    result = replace(capsys, server, "--workflow-file", source(content))
    assert (result.code, result.out) == (2, "") and result.err != ""
    assert server.seen == []


def test_a_missing_file_a_folder_and_empty_stdin_are_usage(
    capsys: pytest.CaptureFixture[str],
    stand_in: MakeStandIn,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    server = stand_in(Reply(200, DEFAULT))
    for path in (str(tmp_path / "nothing"), str(tmp_path), ""):
        result = replace(capsys, server, "--workflow-file", path)
        assert (result.code, result.out) == (2, "") and (
            "cannot read" in result.err or "not a regular file" in result.err
        )
    stdin(monkeypatch, b"")
    result = replace(capsys, server, "--workflow-file", "-")
    assert result.code == 2 and "standard input" in result.err
    assert server.seen == []


@pytest.mark.parametrize(
    ("change", "line"),
    [
        ((4, "    name: &n Drafted"), 4),
        ((4, "    name: !!str Drafted"), 4),
        ((4, "    <<: {name: Drafted}"), 4),
        ((4, "    name: |", "      Drafted"), 4),
        ((4, "    name: off"), 4),
        ((4, "    name: Drafted", "    name: Again"), 5),
    ],
)
def test_a_refused_file_names_the_line_and_sends_nothing(
    capsys: pytest.CaptureFixture[str],
    stand_in: MakeStandIn,
    source: Callable[[str | bytes], str],
    change: tuple[Any, ...],
    line: int,
) -> None:
    server = stand_in(Reply(200, DEFAULT))
    lines = REVIEW_TEXT.split("\n")
    lines[change[0] - 1 : change[0]] = list(change[1:])
    result = replace(capsys, server, "--workflow-file", source("\n".join(lines)))
    assert (result.code, result.out) == (2, "")
    assert f"line {line}" in result.err and server.seen == []


def test_the_place_of_an_unquoted_word_is_named(
    capsys: pytest.CaptureFixture[str],
    stand_in: MakeStandIn,
    source: Callable[[str | bytes], str],
) -> None:
    server = stand_in(Reply(200, DEFAULT))
    result = replace(
        capsys,
        server,
        "--workflow-file",
        source(REVIEW_TEXT.replace("name: Drafted", "name: off")),
    )
    assert result.code == 2 and "lanes[0].name" in result.err and "line 4" in result.err


@pytest.mark.parametrize("name", ["Factory", "kanban"])
def test_an_unknown_example_is_usage_naming_all(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn, name: str
) -> None:
    server = stand_in(Reply(200, DEFAULT))
    result = replace(capsys, server, "--example", name)
    assert (result.code, result.out) == (2, "")
    for shipped in EXAMPLES:
        assert shipped in result.err
    assert server.seen == []


@pytest.mark.parametrize(
    "text",
    ['{"start": "a", "start": "b", "lanes": []}', '{"start": "a", "n": NaN}'],
)
def test_json_the_client_refuses_is_usage(
    capsys: pytest.CaptureFixture[str],
    stand_in: MakeStandIn,
    source: Callable[[str | bytes], str],
    text: str,
) -> None:
    server = stand_in(Reply(200, DEFAULT))
    result = replace(capsys, server, "--workflow-file", source(text))
    assert (result.code, result.out) == (2, "") and server.seen == []


# Refusals of the server


@pytest.mark.parametrize(("status", "code"), [(400, 1), (403, 1), (404, 4), (409, 5)])
def test_the_servers_refusals_keep_their_text_and_exit_codes(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn, status: int, code: int
) -> None:
    server = stand_in(Reply(status, {"error": "the server's é words"}))
    result = replace(capsys, server, "--example", "factory")
    assert (result.code, result.out) == (code, "")
    assert result.err == "kaban: the server's é words\n"


def test_lanes_that_hold_cards_as_json(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(
        Reply(
            409, {"error": "lanes still hold cards", "lanes": ["implement", "verify"]}
        )
    )
    result = replace(capsys, server, "--example", "document-review", "--json")
    assert (result.code, result.out) == (5, "")
    assert result.err.count("\n") == 1
    error = json.loads(result.err)
    assert error == {
        "error": "lanes still hold cards",
        "status": 409,
        "lanes": ["implement", "verify"],
    }
    assert list(error) == ["error", "status", "lanes"]


def test_lanes_that_hold_cards_as_text(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(
        Reply(
            409, {"error": "lanes still hold cards", "lanes": ["implement", "verify"]}
        )
    )
    result = replace(capsys, server, "--example", "document-review")
    assert (result.code, result.out) == (5, "")
    assert result.err == (
        "kaban: lanes still hold cards (lanes that hold cards: implement, verify)\n"
    )


def test_a_lane_name_is_escaped_in_the_error_line(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(
        Reply(409, {"error": "in use", "lanes": ["a\x1b[2Jb", "c\u202ed"]})
    )
    result = replace(capsys, server, "--example", "factory")
    assert result.err.count("\n") == 1 and "\x1b" not in result.err
    assert "a\\u001b[2Jb, c\\u202ed" in result.err


@pytest.mark.parametrize("flag", [[], ["--json"]])
@pytest.mark.parametrize(
    "body",
    [
        {"error": "the workflow file was changed by hand"},
        {"error": "x", "lanes": "implement"},
    ],
)
def test_a_conflict_without_lanes_is_as_before(
    capsys: pytest.CaptureFixture[str],
    stand_in: MakeStandIn,
    body: dict[str, Any],
    flag: list[str],
) -> None:
    server = stand_in(Reply(409, body))
    result = replace(capsys, server, "--example", "factory", *flag)
    assert (result.code, result.out) == (5, "")
    if flag:
        assert set(json.loads(result.err)) == {"error", "status"}
    else:
        assert result.err == f"kaban: {body['error']}\n"


def test_lanes_outside_a_409_are_not_shown(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(400, {"error": "bad workflow", "lanes": ["inbox"]}))
    result = replace(capsys, server, "--example", "factory", "--json")
    assert result.code == 1
    assert json.loads(result.err) == {"error": "bad workflow", "status": 400}


def test_the_conflict_card_output_is_unchanged(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    card = {"id": "task-0001", "revision": 4}
    server = stand_in(Reply(409, {"error": "stale revision", "card": card}))
    result = run(
        capsys, "card", "move", "task-0001", "propose", url=server.url, env=ENV
    )
    assert result.err == "kaban: stale revision (the card is now at revision 4)\n"
    as_json = run(
        capsys,
        "card",
        "move",
        "task-0001",
        "propose",
        "--json",
        url=server.url,
        env=ENV,
    )
    assert list(json.loads(as_json.err)) == ["error", "status", "card"]


@pytest.mark.parametrize("answer", [{"start": "inbox"}, {"lanes": [{"slug": 1}]}, []])
def test_an_unusable_answer_is_exit_6_with_nothing_on_stdout(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn, answer: Any
) -> None:
    server = stand_in(Reply(200, json.dumps(answer)))
    show = run(capsys, "workflow", "show", url=server.url, env=ENV)
    put = replace(capsys, server, "--example", "factory", "--json")
    assert (show.code, show.out) == (6, "") and (put.code, put.out) == (6, "")


# Show


def show(
    capsys: pytest.CaptureFixture[str], server: StandIn, *argv: str, env: Any = ENV
) -> Run:
    return run(capsys, "workflow", "show", *argv, url=server.url, env=env)


def test_show_prints_yaml_without_nulls(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(200, DEFAULT))
    result = show(capsys, server)
    assert (result.code, result.err) == (0, "")
    assert result.out == (
        "start: inbox\n"
        "lanes:\n"
        "  - slug: inbox\n"
        "    name: Inbox\n"
        "    kind: queue\n"
        "  - slug: propose\n"
        "    name: Propose\n"
        "    kind: agent\n"
        "    skill: openspec-propose\n"
        "    runner: planner\n"
        "transitions:\n"
        "  - from: inbox\n"
        "    to: propose\n"
        "    by:\n"
        "      - owner\n"
    )
    (seen,) = server.seen
    assert (seen.method, seen.target) == ("GET", "/api/v1/boards/alpha/workflow")


def test_show_json_is_the_answer_with_its_nulls(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(200, DEFAULT))
    result = show(capsys, server, "--json")
    assert result.code == 0 and result.out.count("\n") == 1
    assert json.loads(result.out) == DEFAULT


def test_show_needs_no_actor_and_takes_the_board_from_the_setting(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(200, DEFAULT))
    result = show(capsys, server, env={"KABAN_BOARD": "docs"})
    assert result.code == 0
    assert server.seen[0].target == "/api/v1/boards/docs/workflow"


def test_show_without_a_board_is_usage(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(200, DEFAULT))
    result = show(capsys, server, env={})
    assert (result.code, result.out) == (2, "") and server.seen == []


def test_show_of_an_unknown_board_is_not_found(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(404, {"error": "no such board"}))
    result = show(capsys, server, "--board", "nosuch")
    assert (result.code, result.out) == (4, "")
    assert server.seen[0].target == "/api/v1/boards/nosuch/workflow"


@pytest.mark.parametrize("extra", [2, True, ["a", None]])
def test_show_refuses_what_yaml_cannot_hold_and_points_to_json(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn, extra: Any
) -> None:
    body = {**DEFAULT, "zz": extra}
    server = stand_in(Reply(200, body))
    result = show(capsys, server)
    assert (result.code, result.out) == (6, "")
    assert "--json" in result.err and "zz" in result.err
    as_json = show(capsys, server, "--json")
    assert as_json.code == 0 and json.loads(as_json.out) == body


def test_show_keeps_the_answers_order_and_unknown_keys(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    body = {
        "actors": {"owner": ["owner"]},
        "transitions": [],
        "lanes": [{"slug": "b"}, {"slug": "a"}],
        "start": "b",
        "outcomes": {},
        "aging": {"approve": {"stuck_after": "2d", "run_stuck_after": None}},
        "zz": {"list": ["x", "Y z"], "map": {"k": "v"}},
    }
    server = stand_in(Reply(200, body))
    out = show(capsys, server).out
    parsed = yaml.safe_load(out)
    assert list(parsed) == list(body)
    assert parsed == without_nulls(body)
    assert out.index("slug: b") < out.index("slug: a")


def test_show_escapes_and_quotes(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    lane = {**DEFAULT["lanes"][0], "name": "In\x1b]0;x\x07\u202ebox", "runner": "y"}
    other = {**DEFAULT["lanes"][1], "name": "12", "skill": "a\nstart: archive"}
    server = stand_in(Reply(200, {**DEFAULT, "lanes": [lane, other]}))
    out = show(capsys, server).out
    for char in ("\x1b", "\x07", "\u202e"):
        assert char not in out
    assert "\\u001b]0;x\\u0007\\u202e" in out
    assert not any(line.startswith("start: archive") for line in out.split("\n"))
    parsed = yaml.safe_load(out)
    assert parsed["start"] == "inbox"
    assert parsed["lanes"][0]["name"] == "In\x1b]0;x\x07\u202ebox"
    assert parsed["lanes"][0]["runner"] == "y"
    assert (parsed["lanes"][1]["name"], parsed["lanes"][1]["skill"]) == (
        "12",
        "a\nstart: archive",
    )


def test_what_show_prints_replace_takes_back(
    capsys: pytest.CaptureFixture[str],
    stand_in: MakeStandIn,
    source: Callable[[str | bytes], str],
) -> None:
    body = {**FACTORY, "lanes": [{**lane, "skill": None} for lane in FACTORY["lanes"]]}
    server = stand_in(Reply(200, body))
    shown = show(capsys, server).out
    again = replace(capsys, server, "--workflow-file", source(shown))
    assert again.code == 0
    assert server.seen[-1].json()["workflow"] == without_nulls(body)
    as_json = show(capsys, server, "--json").out
    assert replace(capsys, server, "--workflow-file", source(as_json)).code == 0
    assert server.seen[-1].json()["workflow"] == body


# Board create


def create(
    capsys: pytest.CaptureFixture[str], server: StandIn, *argv: str, env: Any = ENV
) -> Run:
    return run(
        capsys, "board", "create", "alpha", "Alpha", *argv, url=server.url, env=env
    )


def test_create_without_a_workflow_sends_exactly_as_before(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(201, BOARD_ALPHA))
    result = create(capsys, server)
    assert (result.code, result.out) == (0, "alpha\tAlpha project\n")
    assert server.seen[0].json() == {"key": "alpha", "name": "Alpha", "actor": "owner"}


def test_create_with_a_file_and_with_an_example(
    capsys: pytest.CaptureFixture[str],
    stand_in: MakeStandIn,
    source: Callable[[str | bytes], str],
) -> None:
    server = stand_in(Reply(201, BOARD_ALPHA))
    assert create(capsys, server, "--workflow-file", source(FACTORY_TEXT)).code == 0
    assert create(capsys, server, "--example", "document-review").code == 0
    first, second = (seen.json() for seen in server.seen)
    assert list(first) == ["key", "name", "actor", "workflow"]
    assert first["workflow"] == FACTORY and second["workflow"] == REVIEW


def test_create_with_a_file_from_standard_input(
    capsys: pytest.CaptureFixture[str],
    stand_in: MakeStandIn,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    server = stand_in(Reply(201, BOARD_ALPHA))
    stdin(monkeypatch, REVIEW_TEXT.encode())
    assert create(capsys, server, "--workflow-file", "-").code == 0
    assert server.seen[0].json()["workflow"] == REVIEW


def test_create_refuses_the_same_sources_before_any_request(
    capsys: pytest.CaptureFixture[str],
    stand_in: MakeStandIn,
    source: Callable[[str | bytes], str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    server = stand_in(Reply(201, BOARD_ALPHA))
    stdin(monkeypatch, b"")
    attempts = [
        ("--workflow-file", "-"),
        ("--workflow-file", source("")),
        ("--workflow-file", source("a: &x b")),
        ("--workflow-file", "/no/such"),
        ("--example", "kanban"),
    ]
    for attempt in attempts:
        result = create(capsys, server, *attempt)
        assert (result.code, result.out) == (2, "") and result.err != ""
    assert server.seen == []


def test_create_needs_valid_actor_before_the_source_is_read(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(201, BOARD_ALPHA))
    result = create(
        capsys, server, "--actor", "", "--workflow-file", "/no/such", env={}
    )
    assert result.code == 2 and "actor" in result.err.lower()
    assert server.seen == []


def test_the_server_refusal_of_a_definition_is_shown(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(400, {"error": "lanes[2].kind: robot is not a kind"}))
    result = create(capsys, server, "--example", "factory")
    assert (result.code, result.out) == (1, "")
    assert "lanes[2].kind" in result.err


# Access tokens (identity on): a replacement and a create are writes


def test_a_token_stands_in_for_the_actor_on_a_replacement_and_a_create(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(200, DEFAULT))
    env = {"KABAN_BOARD": "alpha", "KABAN_TOKEN": TOKEN}
    done = run(
        capsys, "workflow", "replace", "--example", "factory", url=server.url, env=env
    )
    shown = run(capsys, "workflow", "show", url=server.url, env=env)
    assert (done.code, shown.code) == (0, 0), (done.err, shown.err)
    put, get = server.seen
    assert put.headers["authorization"] == f"Bearer {TOKEN}"
    assert list(put.json()) == ["workflow"]
    assert "authorization" not in get.headers
    assert TOKEN not in done.out + done.err + shown.out + shown.err


def test_a_refused_token_gets_its_hint_on_a_replacement(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(401, {"error": "unknown token"}))
    env = {"KABAN_BOARD": "alpha", "KABAN_TOKEN": TOKEN}
    result = run(
        capsys, "workflow", "replace", "--example", "factory", url=server.url, env=env
    )
    assert result.code == 1 and "KABAN_TOKEN" in result.err


def test_a_named_pipe_nothing_writes_to_is_refused_without_waiting(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn, tmp_path: Path
) -> None:
    pipe = tmp_path / "pipe"
    os.mkfifo(pipe)
    server = stand_in(Reply(200, DEFAULT))
    started = time.monotonic()
    result = replace(capsys, server, "--workflow-file", str(pipe))
    assert time.monotonic() - started < 5
    assert (result.code, result.out) == (2, "")
    assert "not a regular file" in result.err and server.seen == []


def test_a_device_is_refused(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(200, DEFAULT))
    result = replace(capsys, server, "--workflow-file", "/dev/zero")
    assert (result.code, result.out) == (2, "")
    assert "not a regular file" in result.err and server.seen == []


def test_json_with_a_byte_order_mark_is_read_as_json(
    capsys: pytest.CaptureFixture[str],
    stand_in: MakeStandIn,
    source: Callable[[str | bytes], str],
) -> None:
    server = stand_in(Reply(200, DEFAULT))
    content = b"\xef\xbb\xbf" + b'{"start": "a", "lanes": [], "n": 3}'
    assert replace(capsys, server, "--workflow-file", source(content)).code == 0
    assert server.seen[0].json()["workflow"] == {"start": "a", "lanes": [], "n": 3}


@pytest.mark.parametrize(
    "text",
    [
        '{"a": ' + "[" * 65 + "]" * 65 + "}",
        '{"n": 1e400}',
        '{"n": ' + "9" * 401 + "}",
        '{"n": ' + "9" * 5000 + "}",
    ],
)
def test_json_beyond_the_limits_is_usage_in_the_clients_own_words(
    capsys: pytest.CaptureFixture[str],
    stand_in: MakeStandIn,
    source: Callable[[str | bytes], str],
    text: str,
) -> None:
    server = stand_in(Reply(200, DEFAULT))
    result = replace(capsys, server, "--workflow-file", source(text))
    assert (result.code, result.out) == (2, "") and server.seen == []
    assert result.err.count("\n") == 1 and "sys." not in result.err
    assert "int" not in result.err.lower().replace("integer", "").replace("print", "")


def test_json_at_the_limits_is_sent(
    capsys: pytest.CaptureFixture[str],
    stand_in: MakeStandIn,
    source: Callable[[str | bytes], str],
) -> None:
    server = stand_in(Reply(200, DEFAULT))
    text = '{"a": ' + "[" * 63 + "]" * 63 + ', "n": ' + "9" * 400 + ', "f": 1.5e300}'
    assert replace(capsys, server, "--workflow-file", source(text)).code == 0
    sent = server.seen[0].json()["workflow"]
    assert sent["n"] == int("9" * 400) and sent["f"] == 1.5e300


def test_a_key_too_long_for_the_file_form_is_refused_in_text_only(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    body = {**DEFAULT, "k" * 1100: "v"}
    server = stand_in(Reply(200, body))
    result = show(capsys, server)
    assert (result.code, result.out) == (6, "") and "--json" in result.err
    assert len(result.err) < 500
    as_json = show(capsys, server, "--json")
    assert as_json.code == 0 and json.loads(as_json.out) == body
    fits = stand_in(Reply(200, {**DEFAULT, "k" * 1000: "v"}))
    assert show(capsys, fits).code == 0


def test_an_error_quotes_only_a_short_piece_of_the_text(
    capsys: pytest.CaptureFixture[str],
    stand_in: MakeStandIn,
    source: Callable[[str | bytes], str],
) -> None:
    server = stand_in(Reply(200, DEFAULT))
    for text in (
        "a: " + "x+" * 130_000 + "\n",
        "a: b\n" + "k" * 100_000 + ": v\n" + "k" * 100_000 + ": w\n",
        "a: &" + "n" * 100_000 + " b\n",
        '{"a": 1, "' + "k" * 100_000 + '": 1, "' + "k" * 100_000 + '": 2}',
    ):
        result = replace(capsys, server, "--workflow-file", source(text))
        assert result.code == 2 and len(result.err) < 1000, result.err[:200]
    unknown = replace(capsys, server, "--example", "z" * 100_000)
    assert unknown.code == 2 and len(unknown.err) < 400


def test_board_create_with_a_token_and_no_actor(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(201, BOARD_ALPHA))
    env = {"KABAN_TOKEN": TOKEN}
    result = run(
        capsys,
        "board",
        "create",
        "alpha",
        "Alpha",
        "--example",
        "factory",
        url=server.url,
        env=env,
    )
    assert result.code == 0, result.err
    (seen,) = server.seen
    assert seen.headers["authorization"] == f"Bearer {TOKEN}"
    assert list(seen.json()) == ["key", "name", "workflow"]
