"""Text that looks like options, bytes that are not text, characters that
rewrite a terminal, and answers that only look like the API's."""

import json
from collections.abc import Callable

import pytest

from tests.helpers import card, run
from tests.standin import Reply, StandIn

MakeStandIn = Callable[..., StandIn]
ENV = {"KABAN_BOARD": "alpha", "KABAN_ACTOR": "agent:test"}


# Values that start with "-"


def test_a_title_after_dashes_is_taken_literally_even_when_it_is_help(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    created = card(title="--help")
    server = stand_in(Reply(201, created))
    result = run(
        capsys, "card", "add", "--json", "--", "--help", url=server.url, env=ENV
    )
    assert result.code == 0
    assert json.loads(result.out) == created
    assert server.seen[0].json()["title"] == "--help"


@pytest.mark.parametrize("title", ["-WIP", "--json", "-b", "--"])
def test_titles_that_look_like_options_work_after_dashes(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn, title: str
) -> None:
    server = stand_in(Reply(201, card(title=title)))
    result = run(
        capsys, "card", "add", "-b", "alpha", "--", title, url=server.url, env=ENV
    )
    assert result.code == 0
    assert server.seen[0].json()["title"] == title
    assert "kaban" not in result.err


def test_an_unquoted_dash_title_without_dashes_is_a_usage_error(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(201, card()))
    result = run(capsys, "card", "add", "-WIP", url=server.url, env=ENV)
    assert (result.code, result.out) == (2, "") and server.seen == []


def test_option_values_are_always_literal(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(201, card()))
    result = run(
        capsys, "card", "add", "T", "--body", "-v", "--goal", "--help",
        "--type", "-x", "--source", "--json", "--external-ref", "-b",
        "--actor", "-me", "--board", "-alpha", "--repo", "--",
        url=server.url, env=ENV,
    )  # fmt: skip
    assert result.code == 0
    sent = server.seen[0]
    assert sent.target == "/api/v1/boards/-alpha/cards"
    assert sent.json() == {
        "title": "T", "actor": "-me", "body": "-v", "goal": "--help",
        "type": "-x", "source": "--json", "external_ref": "-b", "repo": "--",
    }  # fmt: skip


def test_lane_and_short_board_values_are_literal_too(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(200, {"cards": []}))
    run(capsys, "card", "list", "-b", "-x", "--lane", "-y", url=server.url, env={})
    assert server.seen[0].target == "/api/v1/boards/-x/cards?lane=-y"


def test_the_url_value_may_start_with_a_dash_and_is_then_refused_as_an_address(
    capsys: pytest.CaptureFixture[str],
) -> None:
    result = run(capsys, "board", "list", "--url", "-x")
    assert result.code == 2 and "not a server address" in result.err


@pytest.mark.parametrize(
    "argv",
    [
        ("--help", "--json"),
        ("--json", "card", "add", "--help"),
        ("card", "add", "--json", "-h"),
        ("card", "add", "--help", "-b", "alpha", "--json"),
    ],
)
def test_help_with_json_is_a_usage_error_and_never_help_text(
    capsys: pytest.CaptureFixture[str], argv: tuple[str, ...]
) -> None:
    result = run(capsys, *argv)
    assert (result.code, result.out) == (2, "")
    error = json.loads(result.err)
    assert error["status"] is None and "--json" in error["error"]


def test_a_help_text_title_without_dashes_and_with_json_is_not_help(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(201, card()))
    result = run(
        capsys,
        "card",
        "add",
        "--help",
        "-b",
        "alpha",
        "--json",
        url=server.url,
        env=ENV,
    )
    assert (result.code, result.out) == (2, "") and server.seen == []


def test_help_without_json_still_works_and_explains_the_dashes(
    capsys: pytest.CaptureFixture[str],
) -> None:
    result = run(capsys, "card", "add", "--help")
    example = 'kaban card add -- "-WIP"'
    assert result.code == 0 and example in result.out
    assert example in run(capsys, "--help").out


def test_json_after_dashes_does_not_count_as_the_json_flag_in_an_error(
    capsys: pytest.CaptureFixture[str],
) -> None:
    result = run(capsys, "card", "bogus", "--", "--json")
    assert result.code == 2 and not result.err.startswith("{")


# Bytes that are not UTF-8 (they reach Python as lone surrogates)

BAD = "caf\udce9"


@pytest.mark.parametrize(
    "argv",
    [
        ("card", "add", BAD),
        ("card", "add", "T", "--body", BAD),
        ("card", "add", "T", "--body-file", BAD),
        ("card", "move", BAD, "propose"),
        ("card", "list", "--lane", BAD),
        ("board", "create", "alpha", BAD),
        ("card", "add", "T", "--", BAD),
    ],
)
def test_text_that_is_not_utf8_is_a_usage_error_for_every_argument(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn, argv: tuple[str, ...]
) -> None:
    server = stand_in(Reply(201, card()))
    result = run(capsys, *argv, url=server.url, env=ENV)
    assert (result.code, result.out) == (2, "")
    assert result.err.count("\n") == 1 and "UTF-8" in result.err
    assert server.seen == []


def test_not_utf8_as_json_and_in_the_settings(
    capsys: pytest.CaptureFixture[str],
) -> None:
    result = run(capsys, "card", "list", "--json", env={"KABAN_BOARD": BAD})
    assert result.code == 2 and json.loads(result.err)["status"] is None


# Characters that could rewrite a terminal


# Built from code points, so no raw control character sits in this file.
ESC, BEL, C1, OVERRIDE, TAB, LF = (chr(c) for c in (0x1B, 0x07, 0x9B, 0x202E, 9, 10))
ISOLATE, MARK = chr(0x2066), chr(0x200E)  # the mark is now escaped too
EVIL = f"ok{ESC}[31m red {OVERRIDE}evil{BEL} {C1} {ISOLATE}done{TAB}tab{MARK}"
ESCAPED = "ok\\u001b[31m red \\u202eevil\\u0007 \\u009b \\u2066done\\u0009tab\\u200e"


def test_text_output_writes_dangerous_characters_out(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(200, {"cards": [card(title=EVIL)]}))
    result = run(capsys, "card", "list", url=server.url, env=ENV)
    # The tabs the client adds between columns stay; the one in the title is escaped.
    assert result.out == f"task-0001\tinbox\t{ESCAPED}\n"


def test_json_output_is_the_answer_unchanged(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    body = {"cards": [card(title=EVIL)]}
    server = stand_in(Reply(200, body))
    result = run(capsys, "card", "list", "--json", url=server.url, env=ENV)
    assert json.loads(result.out) == body


def test_error_lines_write_dangerous_characters_out_but_json_errors_do_not(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    message = f"bad{ESC}[2J{LF}second{TAB}line"
    server = stand_in(Reply(400, {"error": message}))
    text = run(capsys, "board", "list", url=server.url)
    assert text.err == "kaban: bad\\u001b[2J\\u000asecond\\u0009line\n"
    as_json = run(capsys, "board", "list", "--json", url=server.url)
    assert json.loads(as_json.err) == {"error": message, "status": 400}


def test_a_lone_surrogate_in_an_answer_never_breaks_printing(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(
        Reply(200, '{"cards": [{"id": "a", "lane": "inbox", "title": "\\ud800"}]}')
    )
    text = run(capsys, "card", "list", url=server.url, env=ENV)
    assert (text.code, text.out) == (0, "a\tinbox\t\\ud800\n")
    as_json = run(capsys, "card", "list", "--json", url=server.url, env=ENV)
    assert (
        as_json.code == 0 and json.loads(as_json.out)["cards"][0]["title"] == "\ud800"
    )


# Answers that are not the API's


@pytest.mark.parametrize(
    "reply",
    [
        Reply(200, {"cards": []}),
        Reply(200, {"boards": [{"key": "a"}]}),
        Reply(200, "[1, 2]"),
    ],
)
def test_a_wrong_shape_carries_the_real_status_in_the_json_error(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn, reply: Reply
) -> None:
    server = stand_in(reply)
    result = run(capsys, "board", "list", "--json", url=server.url)
    assert result.code == 6
    assert json.loads(result.err)["status"] == 200


def test_a_wrong_card_shape_on_create_has_its_status(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(201, {"id": "x"}))
    result = run(capsys, "card", "add", "A", "--json", url=server.url, env=ENV)
    assert result.code == 6 and json.loads(result.err)["status"] == 201


@pytest.mark.parametrize(
    "text",
    [
        '{"boards": [], "x": NaN}',
        '{"boards": [], "x": -Infinity}',
        '{"boards": [], "x": 1e999}',
    ],
)
def test_nan_and_infinities_are_an_unexpected_answer(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn, text: str
) -> None:
    server = stand_in(Reply(200, text))
    result = run(capsys, "board", "list", "--json", url=server.url)
    assert (result.code, result.out) == (6, "")
    assert json.loads(result.err)["status"] == 200


@pytest.mark.parametrize("text", ["-WIP", "-5", "-", "-a b", "--nope", "-x=1"])
def test_dash_text_before_the_dashes_is_refused_without_a_request(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn, text: str
) -> None:
    server = stand_in(Reply(201, card()))
    for argv in (("card", "add", text), ("card", "move", text, "propose")):
        result = run(capsys, *argv, url=server.url, env=ENV)
        assert (result.code, result.out) == (2, ""), argv
        assert '--, as in: kaban card add -- "-WIP"' in result.err
    assert server.seen == []


@pytest.mark.parametrize("text", ["-WIP", "-5", "-", "-a b"])
def test_the_same_text_is_a_title_after_the_dashes(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn, text: str
) -> None:
    server = stand_in(Reply(201, card(title=text)))
    result = run(capsys, "card", "add", "--", text, url=server.url, env=ENV)
    assert result.code == 0 and server.seen[0].json()["title"] == text


def test_equals_form_negative_numbers_and_option_names_as_values(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(400, {"error": "impact out of range"}))
    result = run(
        capsys, "card", "add", "T", "--impact", "-1", "--goal=--json",
        "--type", "--help", url=server.url, env=ENV,
    )  # fmt: skip
    assert result.code == 1  # sent, and the server refused it
    assert server.seen[0].json()["impact"] == -1
    assert server.seen[0].json()["goal"] == "--json"
    assert server.seen[0].json()["type"] == "--help"


def test_json_as_an_option_value_is_not_the_json_flag(
    capsys: pytest.CaptureFixture[str],
) -> None:
    result = run(capsys, "card", "add", "T", "--goal", "--json", "--bogus")
    assert result.code == 2 and result.err.startswith("kaban: ")


def test_the_bad_argument_is_named_by_position_without_echoing_it(
    capsys: pytest.CaptureFixture[str],
) -> None:
    result = run(capsys, "card", "add", BAD)
    assert result.err == "kaban: argument 3 is not valid UTF-8 text\n"


@pytest.mark.parametrize(
    ("reply", "status"),
    [
        (Reply(500, {"error": "internal error"}), 500),
        (Reply(302, "", headers={"Location": "http://127.0.0.1:1/"}), 302),
        (Reply(200, "<html></html>", content_type="text/html"), 200),
    ],
)
def test_an_unexpected_answer_carries_its_status(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn, reply: Reply, status: int
) -> None:
    server = stand_in(reply)
    result = run(capsys, "board", "list", "--json", url=server.url)
    assert (result.code, result.out) == (6, "")
    assert json.loads(result.err)["status"] == status


def test_a_separator_before_the_command_is_a_usage_error(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(201, card()))
    for argv in (
        ("--", "card", "add", "--help", "--json"),
        ("--", "card", "add", "-5", "-b", "alpha", "--json"),
        ("--json", "--", "board", "list"),
    ):
        result = run(capsys, *argv, url=server.url, env=ENV)
        assert (result.code, result.out) == (2, ""), argv
    assert server.seen == []


def test_an_option_of_another_command_is_refused_by_the_walk(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(200, {"boards": []}))
    result = run(capsys, "board", "list", "--lane", "inbox", url=server.url)
    assert result.code == 2 and "not an option of this command" in result.err
    assert (
        run(capsys, "card", "list", "--timeout", "3", url=server.url, env=ENV).code == 2
    )
    assert run(capsys, "board", "list", "--json", url=server.url).code == 0
    assert server.seen != [] and len(server.seen) == 1


def test_a_short_option_glued_to_its_value_is_refused(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(200, {"cards": []}))
    result = run(capsys, "card", "list", "-balpha", url=server.url)
    assert result.code == 2 and server.seen == []
    assert "never glued on" in run(capsys, "--help").out
