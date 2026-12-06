"""The command-line grammar: commands, arguments and options.

Settings flags (`--url`, `--board`, `--actor`, `--json`) are accepted before the
command and after it, so `kaban --json board list` and `kaban board list --json`
both work. They are declared twice for that: the command's copy has no default
of its own, so it never overwrites a value given before the command.
"""

import argparse
import math
import re
from collections.abc import Callable, Sequence
from typing import Any, NoReturn

from kaban_cli import commands
from kaban_cli.errors import UsageError
from kaban_cli.secret_ref import DEFAULT_KEYCHAIN_ACCOUNT, DEFAULT_KEYCHAIN_SERVICE
from kaban_client.client import JsonNumber
from kaban_client.workflow_file import EXAMPLES

COMMAND_LIST = """\
commands:
  board list                  list the boards
  board create KEY NAME       create a board
  board rename KEY NAME       rename a board
  board delete KEY            delete a board (needs --confirm KEY; nothing
                              is erased)
  card list                   list the cards of a board, optionally one lane
  card show ID                show a card with its body
  card add TITLE              add a card to the inbox
  card edit ID                change a card (optional --revision N or --latest)
  card eta [BOARD] ID         set or clear a card's ETA
  card move ID LANE           move a card to a lane
  card wait ID LANE           wait until a card is in a lane
  card comments ID            list a card's comments, questions and answers
  card comment ID             add a comment (--question, or --answers C)
  watch                       print card moves, edits, comments, runs and
                              board deletes
  workflow show               print a board's workflow as YAML
  workflow replace            replace a board's workflow from a file or example
  run claim CARD              claim a card's visit to its agent lane
                              (needs --lane-revision N)
  run start CARD RUN          mark a run running
  run report CARD RUN OUTCOME report done, needs-input or failed
  run list CARD               list a card's runs, newest first
  run show CARD RUN           show one run with its note
  run open                    list a board's open runs
  overview [GROUP]            what waits on the owner, agents working, what
                              waits on the outside, stuck, recently done,
                              across every board (--counts: counts only)
  whoami                      show which actor the access token acts as
  auth login                  store an access token in macOS Keychain
  auth status                 show resolved config, URL, and token status
  auth logout                 remove an access token from macOS Keychain
  mcp                         serve the Model Context Protocol on standard
                              input and output, for an agent harness

A value follows its option after a space or =, never glued on (-balpha is
refused), and is always taken as it is, also when it starts with - (--body -v).
A title or other argument that starts with - goes after --, which comes after
the command and its options:
  kaban card add -- "-WIP"
With --json, standard output is only ever the API's JSON, so --help cannot be
combined with it.

Lane names may be written in any letter case, with _ or a space for -:
needs_input and "Needs input" both mean needs-input.

exit codes: 0 success, 1 refused, 2 usage, 3 server unreachable,
4 not found, 5 conflict, 6 unexpected answer, 7 timed out

Start a server with kaban-server; this command is only its client.
"""

SETTINGS = """\
settings (each also an environment variable; a flag wins):
  KABAN_URL         server address, http://host[:port] (or --url)
  KABAN_PORT        port of a server on this machine, if KABAN_URL is unset
  KABAN_BOARD       board key (or --board)
  KABAN_ACTOR       who is acting (or --actor); defaults to owner (not needed
                    with a token)
  KABAN_TOKEN       access token for a server with identity on, sent on writes
  KABAN_TOKEN_FILE  file holding the access token instead (keep it private)
  KABAN_TOKEN_REF   secret ref (keychain:<svc>/<acct>, file:<path>, env:<VAR>)
  KABAN_CONFIG      path to Databeets config.toml (else DATABEETS_CONFIG)
  KABAN_NO_CONFIG   set 1/true/yes to skip loading any config.toml
There is no option for the token, so it never shows in the process list.
"""

# Hand-wrapped, because the help of `card edit` has to keep one phrase on one line.
EDIT_DESCRIPTION = """\
Change the fields named on the command line and leave the others alone.

Without --revision, the edit applies to the latest revision (same as --latest):
the client reads the card and then writes, which protects only against a change
between that read and the write.
--revision N: the edit is refused if the card is no longer at revision N; pass
the revision you read when you decided what to write.
--latest: explicit synonym for the default behaviour.

The body comes from --body, or from --body-file (- is stdin). Empty contents
from --body-file are refused; to empty the body on purpose, use --body "".
"""

EDIT_EPILOG = """\
--clear takes the name of an optional field: type, goal, impact, urgency,
source, repo, change, depends-on, ai-budget-usd, external-ref, start-date,
due-date or parent-id, or the same with _ in place of -. The title and the body
cannot be cleared.

An id that starts with - goes after --: kaban card edit --latest --title X -- -x
"""

NO_COMMAND = "no command given\n\n" + COMMAND_LIST


class Parser(argparse.ArgumentParser):
    """An argument parser that reports a mistake as `UsageError` instead of
    printing and exiting, so `main` can print it in text or JSON form."""

    def __init__(self, **kwargs: Any) -> None:
        # An abbreviated option is a typo to be refused, not a guess to make.
        kwargs.setdefault("allow_abbrev", False)
        super().__init__(**kwargs)

    def error(self, message: str) -> NoReturn:
        # `kaban: ` is added when it is printed, so leave it out of the prog.
        command = self.prog.removeprefix("kaban").strip()
        raise UsageError(f"{command}: {message}" if command else message)


def _integer(text: str) -> int:
    if not re.fullmatch(r"-?[0-9]+", text):
        raise argparse.ArgumentTypeError(f"{text!r} is not an integer")
    return int(text)


def _number(text: str) -> float:
    if not re.fullmatch(r"-?[0-9]+(\.[0-9]+)?", text):
        raise argparse.ArgumentTypeError(f"{text!r} is not a number")
    return float(text)


def _positive_integer(text: str) -> int:
    if not re.fullmatch(r"[0-9]+", text) or int(text) == 0:
        raise argparse.ArgumentTypeError(f"{text!r} is not a positive integer")
    return int(text)


def _cost(text: str) -> JsonNumber:
    """A cost in US dollars, sent as the number it is written as."""
    try:
        return JsonNumber(text)
    except ValueError:
        raise argparse.ArgumentTypeError(
            f"{text!r} is not a decimal number (digits, with at most one point)"
        ) from None


def _positive_seconds(text: str) -> float:
    try:
        seconds = float(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{text!r} is not a number") from None
    if not math.isfinite(seconds) or seconds <= 0:
        raise argparse.ArgumentTypeError(f"{text!r} is not a positive number")
    return seconds


def _add_settings(parser: Parser, *, before_command: bool) -> None:
    """The flags every command takes. See the module note on the two copies."""
    default: Any = {} if before_command else {"default": argparse.SUPPRESS}
    parser.add_argument(
        "--url", metavar="URL", help="server address (KABAN_URL)", **default
    )
    parser.add_argument(
        "--board", "-b", metavar="KEY", help="board (KABAN_BOARD)", **default
    )
    parser.add_argument(
        "--actor", metavar="NAME", help="who is acting (KABAN_ACTOR)", **default
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="print the API's JSON instead of text",
        **default,
    )


def _add_field_options(parser: argparse.ArgumentParser) -> None:
    """The card field options, declared once for `card add` and `card edit`.
    The names in `commands.CARD_FIELDS` are these options' names."""
    for option, help_text in (
        ("--type", "card type, for example duty:triage"),
        ("--goal", "goal the card serves"),
        ("--source", "where the card came from"),
        ("--repo", "repository the card concerns"),
        ("--change", "OpenSpec change the card concerns"),
        ("--external-ref", "reference in another system"),
    ):
        parser.add_argument(option, metavar="TEXT", help=help_text)
    parser.add_argument("--impact", type=_integer, metavar="N", help="impact")
    parser.add_argument("--urgency", type=_integer, metavar="N", help="urgency")
    parser.add_argument(
        "--ai-budget-usd", type=_number, metavar="USD", help="budget for AI work"
    )
    parser.add_argument(
        "--depends-on",
        action="append",
        metavar="ID",
        help="id of a card this one depends on; may be repeated",
    )
    parser.add_argument(
        "--start-date",
        metavar="YYYY-MM-DD",
        help="planned start date (YYYY-MM-DD)",
    )
    parser.add_argument(
        "--due-date",
        metavar="YYYY-MM-DD",
        help="due date (YYYY-MM-DD)",
    )
    parser.add_argument(
        "--parent-id",
        metavar="ID",
        help="id of the parent card on the same board",
    )


def _add_body_options(parser: argparse.ArgumentParser) -> None:
    body = parser.add_mutually_exclusive_group()
    body.add_argument("--body", metavar="TEXT", help="the card's body")
    body.add_argument(
        "--body-file", metavar="PATH", help="read the body from a file; - is stdin"
    )


def _add_workflow_source_options(parser: argparse.ArgumentParser) -> None:
    """Where a workflow comes from, at most one of two (`workflow replace`
    needs exactly one, which `workflow_source` checks)."""
    source = parser.add_mutually_exclusive_group()
    source.add_argument(
        "--workflow-file",
        metavar="PATH",
        help="read the workflow from a YAML or JSON file; - is stdin",
    )
    source.add_argument(
        "--example",
        metavar="NAME",
        help="use a workflow shipped with the client: " + ", ".join(EXAMPLES),
    )


def _option_tables(parser: argparse.ArgumentParser) -> tuple[dict[str, str], set[str]]:
    """What the parser and all of its commands accept: every spelling of every
    option that takes a value, mapped to its long spelling, and every spelling
    of every option at all."""
    values: dict[str, str] = {}
    every: set[str] = set()
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            for child in action.choices.values():
                child_values, child_every = _option_tables(child)
                values.update(child_values)
                every |= child_every
        else:
            every.update(action.option_strings)
            if action.nargs != 0 and action.option_strings:
                long = max(action.option_strings, key=len)
                values.update({spelling: long for spelling in action.option_strings})
    return values, every


def _own_values(parser: argparse.ArgumentParser) -> dict[str, str]:
    """This parser's own options that take a value (not its commands'), each
    spelling mapped to its long spelling."""
    values: dict[str, str] = {}
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            continue
        if action.nargs != 0 and action.option_strings:
            long = max(action.option_strings, key=len)
            values.update({spelling: long for spelling in action.option_strings})
    return values


def _subcommand(
    parser: argparse.ArgumentParser, token: str
) -> argparse.ArgumentParser | None:
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            child: argparse.ArgumentParser | None = action.choices.get(token)
            return child
    return None


def bind_values(
    parser: argparse.ArgumentParser, argv: Sequence[str]
) -> tuple[list[str], list[str]]:
    """Split `argv` at the first `--` that is not an option's value, and hand
    each option its next argument as its value, whatever that looks like:
    `--body -v` becomes `--body=-v`. Returns the arguments before the `--`,
    so bound, and those from the `--` on.

    Only the options of the root and of the command named so far count: one
    spelling can take a value in one command and none in another (`--question`
    of `run report` and of `card comment`)."""
    values = _own_values(parser)
    current = parser
    before: list[str] = []
    index = 0
    while index < len(argv):
        token = argv[index]
        if token == "--":
            break
        if token in values and index + 1 < len(argv):
            token = f"{values[token]}={argv[index + 1]}"
            index += 1
        elif not token.startswith("-"):
            child = _subcommand(current, token)
            if child is not None:  # else a positional, or a command argparse refuses
                current = child
                values = {**values, **_own_values(child)}
        before.append(token)
        index += 1
    return before, list(argv[index:])


def _own_options(parser: argparse.ArgumentParser) -> set[str]:
    """The options this parser itself has, not those of its commands."""
    return {
        spelling
        for action in parser._actions
        if not isinstance(action, argparse._SubParsersAction)
        for spelling in action.option_strings
    }


def _options_of_command(
    parser: argparse.ArgumentParser, before: Sequence[str]
) -> set[str] | None:
    """The options the command named in `before` accepts: those of the root,
    of its group and of the command itself. `None` when no command is named
    (or an unknown one), which `argparse` will report."""
    known = _own_options(parser)
    for token in before:
        if token.startswith("-"):
            continue
        subparsers = [
            action
            for action in parser._actions
            if isinstance(action, argparse._SubParsersAction)
        ]
        if not subparsers:
            return known  # `parser` is the command; the rest is its text
        if token not in subparsers[0].choices:
            return None
        parser = subparsers[0].choices[token]
        known |= _own_options(parser)
    has_commands = any(
        isinstance(action, argparse._SubParsersAction) for action in parser._actions
    )
    return None if has_commands else known


def prepare(parser: argparse.ArgumentParser, argv: Sequence[str]) -> list[str]:
    """Walk the arguments once before `argparse` sees them (design decision 12).

    Option values are literal. Any other argument before `--` that starts with
    `-` must be an option of the command given: text that starts with `-` goes
    after `--`, where everything is text. A `--` before the command is refused.
    And `--help` with `--json` is refused, so a script that asks for JSON never
    gets help text instead.
    """
    before, rest = bind_values(parser, argv)
    if rest and all(token.startswith("-") for token in before):
        raise UsageError("-- comes after the command and its options, not before")
    known = _options_of_command(parser, before)
    _, every = _option_tables(parser)
    for token in before:
        name = token.split("=", 1)[0]
        if not token.startswith("-"):
            continue
        if known is not None and name not in known and name in every:
            raise UsageError(f"{name} is not an option of this command")
        if name not in every:
            raise UsageError(
                f"{token!r} is not an option; text that starts with - goes after "
                '--, as in: kaban card add -- "-WIP"'
            )
    if "--json" in before and ("-h" in before or "--help" in before):
        raise UsageError("--help cannot be combined with --json")
    return before + rest


def build_parser() -> Parser:
    root = Parser(
        prog="kaban",
        description="Work a Kaban board through its HTTP API.",
        epilog=COMMAND_LIST + "\n" + SETTINGS,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    _add_settings(root, before_command=True)
    groups = root.add_subparsers(dest="group", metavar="COMMAND")

    def leaf(
        parent: argparse._SubParsersAction[Parser],
        name: str,
        help_text: str,
        **kwargs: Any,
    ) -> Parser:
        kwargs.setdefault("description", help_text)
        parser = parent.add_parser(name, help=help_text, **kwargs)
        _add_settings(parser, before_command=False)
        return parser

    board = groups.add_parser("board", help="boards")
    board_commands = board.add_subparsers(
        dest="command", metavar="COMMAND", required=True
    )
    board_list = leaf(board_commands, "list", "list the boards")
    board_list.set_defaults(run=commands.board_list)
    board_create = leaf(board_commands, "create", "create a board")
    board_create.add_argument("key", help="board key, for example factory")
    board_create.add_argument("name", help="board name")
    _add_workflow_source_options(board_create)
    board_create.set_defaults(run=commands.board_create)
    board_rename = leaf(
        board_commands,
        "rename",
        "rename a board",
        epilog=(
            "The board is the KEY argument only: KABAN_BOARD never chooses it, and\n"
            "--board is refused. A name that starts with - goes after --:\n"
            '  kaban board rename alpha -- "-WIP"'
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    board_rename.add_argument("key", help="key of the board to rename")
    board_rename.add_argument("name", help="new board name")
    board_rename.set_defaults(run=commands.board_rename)
    board_delete = leaf(
        board_commands,
        "delete",
        "delete a board",
        epilog=(
            "The board is the KEY argument only: KABAN_BOARD never chooses it, and\n"
            "--board is refused. --confirm must repeat KEY exactly; nothing is\n"
            "asked at a terminal. Nothing is erased: the board and its cards are\n"
            "soft-deleted and kept in the server's database."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    board_delete.add_argument("key", help="key of the board to delete")
    board_delete.add_argument(
        "--confirm", metavar="KEY", help="the board's key again, exactly"
    )
    board_delete.set_defaults(run=commands.board_delete)

    card = groups.add_parser("card", help="cards")
    card_commands = card.add_subparsers(
        dest="command", metavar="COMMAND", required=True
    )
    card_list = leaf(card_commands, "list", "list the cards of a board")
    card_list.add_argument("--lane", help="only the cards in this lane")
    card_list.set_defaults(run=commands.card_list)

    card_show = leaf(card_commands, "show", "show a card with its body")
    card_show.add_argument("id", help="card id")
    card_show.set_defaults(run=commands.card_show)

    card_add = leaf(card_commands, "add", "add a card to the inbox")
    card_add.epilog = (
        'A title that starts with - goes after --: kaban card add -- "-WIP"\n'
        "An empty --body-file is accepted here (an empty body); card edit "
        "refuses one."
    )
    card_add.add_argument("title")
    _add_field_options(card_add)
    _add_body_options(card_add)
    card_add.set_defaults(run=commands.card_add)

    card_edit = leaf(
        card_commands,
        "edit",
        "change a card",
        description=EDIT_DESCRIPTION,
        epilog=EDIT_EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    card_edit.add_argument("id", help="card id")
    # `card add` has the title as an argument because a card always has one; an
    # edit may leave it alone.
    card_edit.add_argument("--title", metavar="TEXT", help="the card's new title")
    _add_field_options(card_edit)
    _add_body_options(card_edit)
    card_edit.add_argument(
        "--clear",
        action="append",
        metavar="FIELD",
        help="clear an optional field; may be repeated",
    )
    # Optional; when neither is given, `commands.card_edit` uses the latest.
    base = card_edit.add_argument_group(
        "what the edit is based on (optional, defaults to latest)"
    )
    base.add_argument(
        "--revision",
        type=_positive_integer,
        metavar="N",
        help="refuse the edit if the card is no longer at revision N",
    )
    base.add_argument(
        "--latest",
        action="store_true",
        help="read the card first and edit that revision",
    )
    card_edit.set_defaults(run=commands.card_edit)

    card_eta = leaf(card_commands, "eta", "set or clear a card's ETA")
    card_eta.add_argument(
        "first",
        metavar="BOARD_OR_ID",
        help="board key (followed by card id) or card id (using --board / KABAN_BOARD)",
    )
    card_eta.add_argument(
        "second",
        metavar="CARD",
        nargs="?",
        help="card id when a board key is given first",
    )
    card_eta.add_argument(
        "--eta",
        metavar="ISO",
        help="estimated completion time as UTC YYYY-MM-DDTHH:MM:SSZ",
    )
    card_eta.add_argument(
        "--status",
        metavar="STATUS",
        help="ETA status: on-track, delayed, stuck or queued",
    )
    card_eta.add_argument(
        "--note",
        metavar="TEXT",
        help="short single-line ETA note (max 200 chars)",
    )
    card_eta.add_argument(
        "--clear",
        action="store_true",
        help="clear the card's ETA, status and note",
    )
    card_eta.set_defaults(run=commands.card_eta)

    card_move = leaf(card_commands, "move", "move a card to a lane")
    card_move.add_argument("id", help="card id")
    card_move.add_argument("lane")
    card_move.add_argument(
        "--revision",
        type=_positive_integer,
        metavar="N",
        help="refuse the move if the card is no longer at revision N",
    )
    card_move.add_argument(
        "--lane-revision",
        type=_positive_integer,
        metavar="N",
        help="refuse the move if the card has left the visit to its lane that "
        "began at revision N",
    )
    card_move.set_defaults(run=commands.card_move)

    card_wait = leaf(card_commands, "wait", "wait until a card is in a lane")
    card_wait.add_argument("id", help="card id")
    card_wait.add_argument("lane")
    card_wait.add_argument(
        "--timeout",
        type=_positive_seconds,
        metavar="SECONDS",
        help="give up with exit code 7 after this long (default: wait forever)",
    )
    card_wait.set_defaults(run=commands.card_wait)

    _add_comment_commands(card_commands, leaf)

    watch = leaf(
        groups, "watch", "print card moves, edits, comments and runs as they happen"
    )
    watch.add_argument(
        "--all-boards",
        action="store_true",
        help="watch every board, even when a board is set",
    )
    watch.set_defaults(run=commands.watch)

    _add_workflow_commands(groups, leaf)

    _add_run_commands(groups, leaf)

    overview = leaf(
        groups,
        "overview",
        "show what waits on the owner, which agents work, what waits on the "
        "outside, what is stuck and what was recently done, across every board",
    )
    overview.add_argument(
        "overview_group",
        metavar="GROUP",
        nargs="?",
        help="only this group: waiting-on-me, agents-working, waiting-outside, "
        "stuck or recently-done",
    )
    overview.add_argument(
        "--counts", action="store_true", help="print each group's count only"
    )
    overview.set_defaults(run=commands.overview)

    who = leaf(groups, "whoami", "show which actor the access token acts as")
    who.set_defaults(run=commands.whoami)

    _add_auth_commands(groups, leaf)

    _add_mcp_command(groups, leaf)

    return root


# Comments (add-card-comments)

COMMENT_DESCRIPTION = """\
Add a comment to a card. With --question it is a question; with --answers C it
is the answer to the question C of the same card. A question has at most one
answer.

The text comes from exactly one of --text and --text-file (- is stdin). Empty
contents from --text-file are refused.
"""


def _add_comment_commands(
    card_commands: argparse._SubParsersAction[Parser],
    leaf: Callable[..., Parser],
) -> None:
    card_comments = leaf(
        card_commands, "comments", "list a card's comments, oldest first"
    )
    card_comments.add_argument("id", help="card id")
    card_comments.set_defaults(run=commands.card_comments)

    card_comment = leaf(
        card_commands,
        "comment",
        "add a comment, a question or an answer to a card",
        description=COMMENT_DESCRIPTION,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    card_comment.add_argument("id", help="card id")
    card_comment.add_argument("--text", metavar="TEXT", help="the comment's text")
    card_comment.add_argument(
        "--text-file", metavar="PATH", help="read the text from a file; - is stdin"
    )
    card_comment.add_argument(
        "--question", action="store_true", help="the comment is a question"
    )
    card_comment.add_argument(
        "--answers", metavar="COMMENT", help="the id of the question this answers"
    )
    card_comment.set_defaults(run=commands.card_comment)


def _add_workflow_commands(
    groups: argparse._SubParsersAction[Parser],
    leaf: Callable[..., Parser],
) -> None:
    """The `workflow` group: show and replace a board's workflow."""
    workflow = groups.add_parser("workflow", help="a board's workflow")
    subcommands = workflow.add_subparsers(
        dest="command", metavar="COMMAND", required=True
    )
    show = leaf(
        subcommands,
        "show",
        "print a board's workflow as YAML that workflow replace takes back",
    )
    show.set_defaults(run=commands.workflow_show)
    replace = leaf(
        subcommands,
        "replace",
        "replace a board's workflow (needs --workflow-file or --example)",
    )
    _add_workflow_source_options(replace)
    replace.set_defaults(run=commands.workflow_replace)


def _add_run_commands(
    groups: argparse._SubParsersAction[Parser], leaf: Callable[..., Parser]
) -> None:
    """The `run` group (the `cli-runs` spec)."""
    run = groups.add_parser("run", help="agent runs")
    run_commands = run.add_subparsers(dest="command", metavar="COMMAND", required=True)

    claim = leaf(run_commands, "claim", "claim a card's visit to its agent lane")
    claim.add_argument("card", help="card id")
    claim.add_argument(
        "--lane-revision",
        type=_positive_integer,
        required=True,
        metavar="N",
        help="the card's lane_revision, from the card or its card.moved event",
    )
    claim.add_argument(
        "--reporter", metavar="ACTOR", help="the actor that may report for the run"
    )
    claim.set_defaults(run=commands.run_claim)

    start = leaf(run_commands, "start", "mark a run running")
    start.add_argument("card", help="card id")
    start.add_argument("run_id", metavar="run", help="run id, for example r1")
    start.set_defaults(run=commands.run_start)

    report = leaf(run_commands, "report", "report how a run ended")
    report.add_argument("card", help="card id")
    report.add_argument("run_id", metavar="run", help="run id, for example r1")
    report.add_argument("outcome", help="done, needs-input or failed")
    note = report.add_mutually_exclusive_group()
    note.add_argument("--note", metavar="TEXT", help="a short note on the outcome")
    note.add_argument(
        "--note-file", metavar="PATH", help="read the note from a file; - is stdin"
    )
    report.add_argument(
        "--cost-usd", type=_cost, metavar="USD", help="what the run cost, in US dollars"
    )
    report.add_argument(
        "--question",
        metavar="COMMENT",
        help="for needs-input: the id of the question comment, for example c2",
    )
    report.set_defaults(run=commands.run_report)

    listed = leaf(run_commands, "list", "list a card's runs, newest first")
    listed.add_argument("card", help="card id")
    listed.set_defaults(run=commands.run_list)

    show = leaf(run_commands, "show", "show one run with its note")
    show.add_argument("card", help="card id")
    show.add_argument("run_id", metavar="run", help="run id, for example r1")
    show.set_defaults(run=commands.run_show)

    open_runs = leaf(run_commands, "open", "list a board's open runs")
    open_runs.set_defaults(run=commands.run_open)


# The MCP program (add-mcp-server)

MCP_DESCRIPTION = """\
Serve the Model Context Protocol (MCP) over standard input and output, for an
agent harness that starts this command as a child process. It reads one
JSON-RPC message per line until its input ends, writes only protocol messages
on standard output, and works the board through the Kaban server's HTTP API as
one actor. It sends no request before the first tool call.
"""

MCP_EPILOG = """\
settings (each also an environment variable; an option wins):
  --url URL         KABAN_URL, or KABAN_PORT: the server address
  --board, -b KEY   KABAN_BOARD: the one board the tools reach
  --all-boards      every board instead; each card tool then takes a board
                    (KABAN_BOARD is ignored)
  --card ID         KABAN_CARD: the card the tools default to (one board only)
  --run RUN         KABAN_RUN: the run the tools default to (needs a card)
  --actor NAME      KABAN_ACTOR: who acts; defaults to owner (not needed with a
                    token)
  KABAN_TOKEN       access token, KABAN_TOKEN_FILE (a file holding it), or
                    KABAN_TOKEN_REF (secret ref); read at start and sent on
                    writes and whoami only
A session needs a board or --all-boards. --json does not apply: standard output
carries protocol messages.
"""


def _add_auth_commands(
    groups: argparse._SubParsersAction[Parser], leaf: Callable[..., Parser]
) -> None:
    """The `auth` group: login, status, and logout."""
    auth = groups.add_parser("auth", help="manage keychain credentials and config")
    auth_commands = auth.add_subparsers(
        dest="command", metavar="COMMAND", required=True
    )

    login = leaf(auth_commands, "login", "store an access token in macOS Keychain")
    login.add_argument(
        "--service",
        default=DEFAULT_KEYCHAIN_SERVICE,
        metavar="NAME",
        help=f"keychain service name (default: {DEFAULT_KEYCHAIN_SERVICE})",
    )
    login.add_argument(
        "--account",
        default=DEFAULT_KEYCHAIN_ACCOUNT,
        metavar="NAME",
        help=f"keychain account name (default: {DEFAULT_KEYCHAIN_ACCOUNT})",
    )
    login.add_argument(
        "--token-stdin",
        action="store_true",
        help="read the access token from standard input instead of prompting",
    )
    login.add_argument(
        "--write-config",
        action="store_true",
        help="write [client].token_ref to config.toml (mode 0600)",
    )
    login.set_defaults(run=commands.auth_login)

    status = leaf(
        auth_commands, "status", "show resolved config, URL, and keychain status"
    )
    status.add_argument(
        "--service",
        default=DEFAULT_KEYCHAIN_SERVICE,
        metavar="NAME",
        help=f"keychain service name (default: {DEFAULT_KEYCHAIN_SERVICE})",
    )
    status.add_argument(
        "--account",
        default=DEFAULT_KEYCHAIN_ACCOUNT,
        metavar="NAME",
        help=f"keychain account name (default: {DEFAULT_KEYCHAIN_ACCOUNT})",
    )
    status.set_defaults(run=commands.auth_status)

    logout = leaf(auth_commands, "logout", "delete an access token from macOS Keychain")
    logout.add_argument(
        "--service",
        default=DEFAULT_KEYCHAIN_SERVICE,
        metavar="NAME",
        help=f"keychain service name (default: {DEFAULT_KEYCHAIN_SERVICE})",
    )
    logout.add_argument(
        "--account",
        default=DEFAULT_KEYCHAIN_ACCOUNT,
        metavar="NAME",
        help=f"keychain account name (default: {DEFAULT_KEYCHAIN_ACCOUNT})",
    )
    logout.set_defaults(run=commands.auth_logout)


def _add_mcp_command(
    groups: argparse._SubParsersAction[Parser], leaf: Callable[..., Parser]
) -> None:
    mcp = leaf(
        groups,
        "mcp",
        "serve the Model Context Protocol on standard input and output",
        description=MCP_DESCRIPTION,
        epilog=MCP_EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    mcp.add_argument(
        "--all-boards",
        action="store_true",
        help="serve every board; each card tool then takes a board",
    )
    mcp.add_argument(
        "--card", metavar="ID", help="the card the tools default to (KABAN_CARD)"
    )
    mcp.add_argument(
        "--run",
        dest="mcp_run",  # `run` is the command's function
        metavar="RUN",
        help="the run the tools default to (KABAN_RUN)",
    )
    mcp.set_defaults(run=commands.mcp)
