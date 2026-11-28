"""One function per command.

Each takes the parsed arguments and the environment, talks to the server
through `kaban_client`, and prints the result. A failure is raised, not
printed: `main` turns it into a message and an exit code.
"""

import argparse
import contextlib
import signal
import sys
from collections.abc import Mapping

from kaban_cli import output, settings
from kaban_cli.errors import UsageError
from kaban_cli.wait import wait_for_lane
from kaban_client.client import Client
from kaban_client.lanes import normalise_lane
from kaban_client.shapes import JsonObject

Environment = Mapping[str, str]


def _client(args: argparse.Namespace, env: Environment) -> Client:
    return Client(settings.server_address(args.url, env))


def _stop_on_sigint() -> None:
    """Make Ctrl-C raise `KeyboardInterrupt`, even when a shell started this
    process as a background job with SIGINT ignored."""
    # ValueError: not the main thread (only in tests); nothing can be changed.
    with contextlib.suppress(ValueError):
        signal.signal(signal.SIGINT, signal.default_int_handler)


def board_list(args: argparse.Namespace, env: Environment) -> None:
    body = _client(args, env).list_boards()
    if args.json:
        output.print_json(body)
        return
    for board in output.sorted_boards(body):
        output.print_line(output.board_line(board))


def board_create(args: argparse.Namespace, env: Environment) -> None:
    actor = settings.actor_name(args.actor, env)
    board = _client(args, env).create_board(args.key, args.name, actor)
    output.print_result(board, args.json, output.board_line)


def card_list(args: argparse.Namespace, env: Environment) -> None:
    board = settings.board_key(args.board, env)
    lane = None if args.lane is None else normalise_lane(args.lane)
    body = _client(args, env).list_cards(board, lane)
    if args.json:
        output.print_json(body)
        return
    for card in body["cards"]:
        output.print_line(output.card_line(card))


def _body_text(args: argparse.Namespace) -> str | None:
    """The card body from `--body` or `--body-file` (`-` is standard input),
    exactly as given. Anything unreadable is a usage error, before a request."""
    if args.body_file is None:
        text: str | None = args.body
        return text
    try:
        if args.body_file == "-":
            raw = sys.stdin.buffer.read()
        else:
            with open(args.body_file, "rb") as file:
                raw = file.read()
    except OSError as error:
        raise UsageError(f"cannot read {args.body_file}: {error.strerror}") from None
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        raise UsageError(f"{args.body_file} is not valid UTF-8 text") from None


# The optional card fields, named as the option's `args` attribute and as the
# request's key (the same).
CARD_FIELDS = (
    "type",
    "goal",
    "impact",
    "urgency",
    "source",
    "repo",
    "change",
    "depends_on",
    "ai_budget_usd",
    "external_ref",
)


def card_add(args: argparse.Namespace, env: Environment) -> None:
    board = settings.board_key(args.board, env)
    actor = settings.actor_name(args.actor, env)
    fields: JsonObject = {"title": args.title, "actor": actor}
    # Only what was given is sent, so the server's own defaults apply.
    for field in CARD_FIELDS:
        value = getattr(args, field)
        if value is not None:
            fields[field] = value
    body = _body_text(args)
    if body is not None:
        fields["body"] = body
    card = _client(args, env).create_card(board, fields)
    output.print_result(card, args.json, output.card_line)


def card_move(args: argparse.Namespace, env: Environment) -> None:
    board = settings.board_key(args.board, env)
    actor = settings.actor_name(args.actor, env)
    lane = normalise_lane(args.lane)
    card = _client(args, env).move_card(board, args.id, lane, actor)
    output.print_result(card, args.json, output.moved_line)


def card_wait(args: argparse.Namespace, env: Environment) -> None:
    board = settings.board_key(args.board, env)
    address = settings.server_address(args.url, env)
    lane = normalise_lane(args.lane)
    _stop_on_sigint()
    card = wait_for_lane(address, board, args.id, lane, args.timeout)
    output.print_result(card, args.json, output.waited_line)


def watch(args: argparse.Namespace, env: Environment) -> None:
    """Print each `card.moved` event as it arrives, until interrupted.

    It does not reconnect: the stream has no replay, so a quiet reconnect would
    hide a gap. A lost connection ends it with exit 3, and the caller starts it
    again after re-reading the cards.
    """
    board = None if args.all_boards else settings.optional_board(args.board, env)
    client = _client(args, env)
    _stop_on_sigint()
    try:
        with client.open_stream(board) as stream:
            for event in stream:
                output.print_result(event, args.json, output.event_line)
    except KeyboardInterrupt:
        return
