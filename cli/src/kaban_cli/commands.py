"""One function per command.

Each takes the parsed arguments and the environment, talks to the server
through `kaban_client`, and prints the result. A failure is raised, not
printed: `main` turns it into a message and an exit code.
"""

import argparse
import contextlib
import getpass
import signal
import sys
from collections.abc import Iterator, Mapping

from kaban_cli import output, settings
from kaban_cli.config_file import (
    ConfigFile,
    is_no_config,
    load_config_file,
    write_client_token_ref,
)
from kaban_cli.errors import BoardGone, TokenRefused, UsageError, VisitRefused
from kaban_cli.secret_ref import (
    SecretRefError,
    delete_keychain_secret,
    has_keychain_secret,
    store_keychain_secret,
    validate_keychain_target,
)
from kaban_cli.settings import Token
from kaban_cli.wait import wait_for_lane
from kaban_cli.workflow_source import definition_from_options
from kaban_client.client import Client
from kaban_client.errors import ApiRefused, UnexpectedAnswer
from kaban_client.lanes import normalise_lane
from kaban_client.shapes import BOARD_DELETED, JsonObject
from kaban_client.workflow_file import WorkflowFileError, definition_to_text

Environment = Mapping[str, str]

# The API's limit on a card body (1 MiB).
MAX_BODY_BYTES = 1_048_576


def _client(args: argparse.Namespace, env: Environment) -> Client:
    """A client for reads: it never looks at the token settings."""
    return Client(settings.server_address(args.url, env))


def _write_actor(
    args: argparse.Namespace, env: Environment, token: Token | None
) -> str | None:
    """The actor to send. Without a token one is needed; with a token it is
    sent only when given, and the server otherwise takes the token's."""
    if token is None:
        return settings.actor_name(args.actor, env)
    return settings.optional_actor(args.actor, env)


def _write_client(
    args: argparse.Namespace, env: Environment, token: Token | None
) -> Client:
    """A client for writes, carrying the token, which plain http may not take
    to another machine."""
    address = settings.server_address(args.url, env)
    settings.check_token_transport(address, token)
    return Client(address, token=None if token is None else token.value)


@contextlib.contextmanager
def _token_hint(token: Token | None) -> Iterator[None]:
    """Give a 401 a hint about the token settings (shown in text output)."""
    try:
        yield
    except ApiRefused as error:
        if error.status != 401:
            raise
        if token is None:
            hint = (
                "this server needs an access token: set "
                f"{settings.TOKEN_SETTING} or {settings.TOKEN_FILE_SETTING} "
                f"or {settings.TOKEN_REF_SETTING}"
            )
        else:
            hint = f"the access token from {token.source} was refused"
        raise TokenRefused(error, hint) from None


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
    token = settings.token_from(env)
    actor = _write_actor(args, env, token)
    workflow = definition_from_options(args, required=False)
    client = _write_client(args, env, token)
    with _token_hint(token):
        board = client.create_board(args.key, args.name, actor, workflow)
    output.print_result(board, args.json, output.board_line)


def board_rename(args: argparse.Namespace, env: Environment) -> None:
    """Rename the board named by the argument in place."""
    if getattr(args, "board", None) is not None:
        raise UsageError(
            "board rename takes the board as its KEY argument; --board is not "
            "accepted with it"
        )
    token = settings.token_from(env)
    actor = _write_actor(args, env, token)
    client = _write_client(args, env, token)
    with _token_hint(token):
        board = client.rename_board(args.key, args.name, actor)
    output.print_result(board, args.json, output.board_line)


def board_delete(args: argparse.Namespace, env: Environment) -> None:
    """Delete the board named by the argument, never by a setting. Every check
    comes before any request, and nothing is ever read from standard input."""
    if getattr(args, "board", None) is not None:
        raise UsageError(
            "board delete takes the board as its KEY argument; --board is not "
            "accepted with it"
        )
    if args.confirm is None:
        raise UsageError(
            f"board delete needs --confirm {output.safe(args.key)}: the board's key "
            "again, to show it is the board meant"
        )
    if args.confirm != args.key:
        raise UsageError(
            f"--confirm {output.safe(args.confirm)} is not the key "
            f"{output.safe(args.key)}; it must repeat it exactly"
        )
    token = settings.token_from(env)
    actor = _write_actor(args, env, token)
    client = _write_client(args, env, token)
    with _token_hint(token):
        answer = client.delete_board(args.key, args.confirm, actor)
    output.print_result(answer, args.json, output.deleted_line)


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
    return _read_text_file(args.body_file, "a body")


def _read_text_file(path: str, what: str) -> str:
    """The UTF-8 text of a file, `-` being standard input, as it is. Anything
    unreadable, too long or not UTF-8 is a usage error, before a request."""
    try:
        # One byte more than the limit is read, to tell "at" from "over"
        # without ever holding more than that: a runaway pipe or a device file
        # must not grow the process until it dies.
        if path == "-":
            raw = sys.stdin.buffer.read(MAX_BODY_BYTES + 1)
        else:
            with open(path, "rb") as file:
                raw = file.read(MAX_BODY_BYTES + 1)
    except OSError as error:
        raise UsageError(f"cannot read {path}: {error.strerror}") from None
    if len(raw) > MAX_BODY_BYTES:
        raise UsageError(
            f"{path} is longer than {MAX_BODY_BYTES} bytes, the most {what} can hold"
        )
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        raise UsageError(f"{path} is not valid UTF-8 text") from None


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
    "start_date",
    "due_date",
    "parent_id",
)


def card_add(args: argparse.Namespace, env: Environment) -> None:
    board = settings.board_key(args.board, env)
    token = settings.token_from(env)
    actor = _write_actor(args, env, token)
    fields: JsonObject = {"title": args.title}
    if actor is not None:
        fields["actor"] = actor
    # Only what was given is sent, so the server's own defaults apply.
    for field in CARD_FIELDS:
        value = getattr(args, field)
        if value is not None:
            fields[field] = value
    body = _body_text(args)
    if body is not None:
        fields["body"] = body
    client = _write_client(args, env, token)
    with _token_hint(token):
        card = client.create_card(board, fields)
    output.print_result(card, args.json, output.card_line)


def card_show(args: argparse.Namespace, env: Environment) -> None:
    board = settings.board_key(args.board, env)
    client = _client(args, env)
    card = client.get_card(board, args.id)
    if args.json:
        output.print_json(card)
        return
    children: list[JsonObject] = []
    try:
        listed = client.list_cards(board)["cards"]
        children = [
            item
            for item in listed
            if isinstance(item, dict) and item.get("parent_id") == card.get("id")
        ]
    except UnexpectedAnswer:
        # Tolerate minimal single-card stand-ins that only serve GET /cards/{id}.
        children = []
    output.print_text(output.card_details(card, children))


def _clearable(name: str) -> str:
    """The field key a `--clear` name stands for. `-` and `_` are the same
    letter in a name, as in lane names."""
    wanted = name.replace("_", "-")
    for field in CARD_FIELDS:
        if field.replace("_", "-") == wanted:
            return field
    names = ", ".join(field.replace("_", "-") for field in CARD_FIELDS)
    raise UsageError(f"cannot clear {name!r}; the names that can be cleared: {names}")


def _edit_changes(args: argparse.Namespace) -> JsonObject:
    """What the edit changes, from the options. Every mistake is found here,
    before a request is sent."""
    changes: JsonObject = {}
    if args.title is not None:
        changes["title"] = args.title
    for field in CARD_FIELDS:
        value = getattr(args, field)
        if value is not None:
            changes[field] = value
    body = _body_text(args)
    if body is not None:
        if args.body_file is not None and body == "":
            # An agent harness whose pipe is empty would otherwise wipe a card.
            raise UsageError(
                '--body-file gave no text; to empty the body, use --body ""'
            )
        changes["body"] = body
    given = set(changes)
    for name in args.clear or []:
        field = _clearable(name)
        if field in given:
            raise UsageError(f"{name} is both set and cleared")
        # Clearing a field twice is clearing it once.
        changes[field] = None  # sent as JSON null
    if not changes:
        raise UsageError("nothing to change: name a field, --body or --clear")
    return changes


def _check_base(args: argparse.Namespace) -> None:
    """An edit names what it is based on with exactly one of `--revision` and
    `--latest`: checked here, not by the argument parser, so the message is
    ours and only `card edit` can give it."""
    if (args.revision is None) == (not args.latest):
        raise UsageError("an edit needs exactly one of --revision N and --latest")


def card_edit(args: argparse.Namespace, env: Environment) -> None:
    _check_base(args)
    board = settings.board_key(args.board, env)
    token = settings.token_from(env)
    actor = _write_actor(args, env, token)
    changes = _edit_changes(args)
    client = _write_client(args, env, token)
    revision: int = args.revision
    if args.latest:
        # Protects only against a change between this read and the write.
        # A read: the client sends it without the token.
        revision = client.get_card(board, args.id)["revision"]
    with _token_hint(token):
        card = client.edit_card(board, args.id, revision, changes, actor)
    output.print_result(card, args.json, lambda c: output.edited_line(c, revision))


def card_eta(args: argparse.Namespace, env: Environment) -> None:
    if args.second is not None:
        if args.board is not None and args.board != args.first:
            raise UsageError("board was given both as an argument and with --board")
        board, card_id = args.first, args.second
    else:
        board = settings.board_key(args.board, env)
        card_id = args.first
    if args.clear:
        if any(value is not None for value in (args.eta, args.status, args.note)):
            raise UsageError(
                "--clear cannot be combined with --eta, --status or --note"
            )
        eta = eta_status = eta_note = None
    else:
        if all(value is None for value in (args.eta, args.status, args.note)):
            raise UsageError(
                "give --clear or at least one of --eta, --status, --note"
            )
        eta, eta_status, eta_note = args.eta, args.status, args.note
    token = settings.token_from(env)
    actor = _write_actor(args, env, token)
    client = _write_client(args, env, token)
    with _token_hint(token):
        card = client.set_card_eta(
            board,
            card_id,
            actor,
            eta=eta,
            eta_status=eta_status,
            eta_note=eta_note,
        )
    output.print_result(card, args.json, output.eta_line)


def card_move(args: argparse.Namespace, env: Environment) -> None:
    board = settings.board_key(args.board, env)
    token = settings.token_from(env)
    actor = _write_actor(args, env, token)
    lane = normalise_lane(args.lane)
    client = _write_client(args, env, token)
    with _token_hint(token):
        try:
            card = client.move_card(
                board, args.id, lane, actor, args.revision, args.lane_revision
            )
        except ApiRefused as error:
            if args.lane_revision is not None and error.card is not None:
                raise VisitRefused(error) from None
            raise
    output.print_result(card, args.json, output.moved_line)


def card_wait(args: argparse.Namespace, env: Environment) -> None:
    board = settings.board_key(args.board, env)
    address = settings.server_address(args.url, env)
    lane = normalise_lane(args.lane)
    _stop_on_sigint()
    card = wait_for_lane(address, board, args.id, lane, args.timeout)
    output.print_result(card, args.json, output.waited_line)


def watch(args: argparse.Namespace, env: Environment) -> None:
    """Print each `card.moved`, `card.updated`, `card.commented`, `run.changed`
    and `board.deleted` event as it arrives, until interrupted. A `watch` that
    follows one board ends with exit 4 after that board's `board.deleted`.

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
                # The followed board is gone: its stream ends now, and there
                # is nothing to reconnect to (exit 4, not 3).
                if (
                    board is not None
                    and event.get("kind") == BOARD_DELETED
                    and event.get("board") == board
                ):
                    raise BoardGone(board)
    except KeyboardInterrupt:
        return


# Comments (add-card-comments)


def card_comments(args: argparse.Namespace, env: Environment) -> None:
    board = settings.board_key(args.board, env)
    body = _client(args, env).list_comments(board, args.id)
    if args.json:
        output.print_json(body)
    else:
        output.print_text(output.comments_text(body))


def _comment_kind(args: argparse.Namespace) -> tuple[str | None, str | None]:
    """`kind` and `answers` to send: none for a plain comment."""
    if args.question and args.answers is not None:
        raise UsageError("a comment is a --question or --answers, not both")
    if args.question:
        return "question", None
    if args.answers is not None:
        return "answer", args.answers
    return None, None


def _comment_text(args: argparse.Namespace) -> str:
    """The text from exactly one of `--text` and `--text-file`, as given."""
    if (args.text is None) == (args.text_file is None):
        raise UsageError("a comment needs exactly one of --text and --text-file")
    if args.text_file is None:
        text: str = args.text
        return text
    text = _read_text_file(args.text_file, "a comment")
    if text == "":
        # An agent harness whose pipe is empty would otherwise send nothing.
        raise UsageError("--text-file gave no text")
    return text


def card_comment(args: argparse.Namespace, env: Environment) -> None:
    board = settings.board_key(args.board, env)
    token = settings.token_from(env)
    actor = _write_actor(args, env, token)
    kind, answers = _comment_kind(args)
    text = _comment_text(args)
    client = _write_client(args, env, token)
    with _token_hint(token):
        comment = client.add_comment(board, args.id, actor, text, kind, answers)
    output.print_result(
        comment, args.json, lambda c: output.comment_added_line(args.id, c)
    )


# The workflow commands. A workflow is passed through whole: the client reads
# and writes its file form and checks nothing else; the server judges it.

# The client's answer check accepts any 2xx; a workflow is read with a 200.
ANSWERED = 200


def workflow_show(args: argparse.Namespace, env: Environment) -> None:
    board = settings.board_key(args.board, env)
    body = _client(args, env).get_workflow(board)
    if args.json:
        output.print_json(body)
        return
    try:
        text = definition_to_text(body)
    except WorkflowFileError as error:
        raise UnexpectedAnswer(f"{error}; use --json", ANSWERED) from None
    output.print_text(text)


def workflow_replace(args: argparse.Namespace, env: Environment) -> None:
    board = settings.board_key(args.board, env)
    token = settings.token_from(env)
    actor = _write_actor(args, env, token)
    workflow = definition_from_options(args, required=True)
    assert workflow is not None  # it was required
    client = _write_client(args, env, token)
    with _token_hint(token):
        answer = client.replace_workflow(board, workflow, actor)
    output.print_result(
        answer, args.json, lambda body: output.workflow_line(board, body)
    )


# Runs (the `cli-runs` spec)

OUTCOMES = ("done", "needs-input", "failed")


def _outcome(text: str) -> str:
    """An outcome, read as a lane name is (`Needs_Input` is `needs-input`)."""
    outcome = normalise_lane(text)
    if outcome not in OUTCOMES:
        raise UsageError(
            f"{text!r} is not an outcome; use one of {', '.join(OUTCOMES)}"
        )
    return outcome


def _note_text(args: argparse.Namespace) -> str | None:
    """The note from `--note` or `--note-file` (`-` is standard input), as given.
    Empty contents from a file are refused."""
    if args.note_file is None:
        text: str | None = args.note
        return text
    text = _read_text_file(args.note_file, "a note file")
    if text == "":
        raise UsageError(f"{args.note_file} gave no text for the note")
    return text


def _run_write(
    args: argparse.Namespace, env: Environment
) -> tuple[str, str | None, Client, Token | None]:
    """The board, actor, client and token of a run write, every setting checked
    before a request."""
    board = settings.board_key(args.board, env)
    token = settings.token_from(env)
    actor = _write_actor(args, env, token)
    return board, actor, _write_client(args, env, token), token


def run_claim(args: argparse.Namespace, env: Environment) -> None:
    board, actor, client, token = _run_write(args, env)
    with _token_hint(token):
        run = client.claim_run(
            board, args.card, args.lane_revision, actor, args.reporter
        )
    output.print_result(run, args.json, output.run_line)


def run_start(args: argparse.Namespace, env: Environment) -> None:
    board, actor, client, token = _run_write(args, env)
    with _token_hint(token):
        run = client.report_run(board, args.card, args.run_id, actor, "running")
    output.print_result(run, args.json, output.run_line)


def run_report(args: argparse.Namespace, env: Environment) -> None:
    outcome = _outcome(args.outcome)
    board = settings.board_key(args.board, env)
    note = _note_text(args)
    token = settings.token_from(env)
    actor = _write_actor(args, env, token)
    client = _write_client(args, env, token)
    with _token_hint(token):
        run = client.report_run(
            board,
            args.card,
            args.run_id,
            actor,
            outcome,
            note=note,
            cost_usd=args.cost_usd,
            question=args.question,
        )
    output.print_result(run, args.json, output.run_line)


def run_list(args: argparse.Namespace, env: Environment) -> None:
    board = settings.board_key(args.board, env)
    body = _client(args, env).list_runs(board, args.card)
    if args.json:
        output.print_json(body)
        return
    for run in body["runs"]:
        output.print_line(output.run_list_line(run))


def run_show(args: argparse.Namespace, env: Environment) -> None:
    board = settings.board_key(args.board, env)
    run = _client(args, env).get_run(board, args.card, args.run_id)
    if args.json:
        output.print_json(run)
    else:
        output.print_text(output.run_details(run))


def run_open(args: argparse.Namespace, env: Environment) -> None:
    board = settings.board_key(args.board, env)
    body = _client(args, env).open_runs(board)
    if args.json:
        output.print_json(body)
        return
    for run in body["runs"]:
        output.print_line(output.open_run_line(run))


# The overview (add-overview)

OVERVIEW_GROUPS = (
    "waiting-on-me",
    "agents-working",
    "waiting-outside",
    "stuck",
    "recently-done",
)


def _overview_group(text: str | None) -> str | None:
    """A group id, read as a lane name is (`Waiting_On_Me` is `waiting-on-me`)."""
    if text is None:
        return None
    group = normalise_lane(text)
    if group not in OVERVIEW_GROUPS:
        raise UsageError(
            f"{text!r} is not a group of the overview; use one of "
            f"{', '.join(OVERVIEW_GROUPS)}"
        )
    return group


def overview(args: argparse.Namespace, env: Environment) -> None:
    """Every board's overview: no board and no actor are needed or used."""
    group = _overview_group(args.overview_group)
    limit = 0 if args.counts else None
    answer = _client(args, env).overview(group, limit)
    if args.json:
        output.print_json(answer)
    else:
        output.print_text(output.overview_text(answer, args.counts))


def whoami(args: argparse.Namespace, env: Environment) -> None:
    """Ask which actor the token acts as. The token is taken and checked as a
    write takes it, and sent on this one read."""
    token = settings.token_from(env)
    client = _write_client(args, env, token)
    with _token_hint(token):
        answer = client.whoami()
    output.print_result(answer, args.json, output.whoami_line)


# Auth (keychain + config.toml)


def _read_stdin_token() -> str:
    limit = settings.MAX_TOKEN_FILE_BYTES
    buffer = getattr(sys.stdin, "buffer", None)
    if buffer is not None:
        raw: bytes = buffer.read(limit + 1)
        if len(raw) > limit:
            raise UsageError(
                f"standard input is longer than {limit} bytes, not an access token"
            )
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            text = ""
    else:
        text = sys.stdin.read(limit + 1)
        if len(text) > limit:
            raise UsageError(
                f"standard input is longer than {limit} bytes, not an access token"
            )
    if text.endswith("\r\n"):
        return text[:-2]
    return text.removesuffix("\n")


def auth_login(args: argparse.Namespace, env: Environment) -> None:
    """Store an access token in macOS Keychain via `security -i` stdin."""
    service: str = args.service
    account: str = args.account
    try:
        validate_keychain_target(service, account)
    except SecretRefError as error:
        raise UsageError(str(error)) from None
    if args.token_stdin:
        raw_token = _read_stdin_token()
        source_label = "standard input"
    else:
        try:
            raw_token = getpass.getpass("Access token: ")
        except EOFError:
            raise UsageError("no access token provided on input") from None
        source_label = "access token"
    token = settings.validate_token_value(raw_token, source_label)
    try:
        token_ref = store_keychain_secret(service, account, token)
    except SecretRefError as error:
        raise UsageError(str(error)) from None
    written_path = write_client_token_ref(env, token_ref) if args.write_config else None
    if args.json:
        output.print_json(
            {
                "service": service,
                "account": account,
                "token_ref": token_ref,
                "config": None if written_path is None else str(written_path),
            }
        )
        return
    line = f"stored token in keychain ({token_ref})"
    if written_path is not None:
        line += f"\tconfig: {written_path}"
    output.print_line(line)


def auth_status(args: argparse.Namespace, env: Environment) -> None:
    """Report config path, resolved URL, token source, and keychain presence."""
    service: str = args.service
    account: str = args.account
    try:
        validate_keychain_target(service, account)
    except SecretRefError as error:
        raise UsageError(str(error)) from None
    disabled = is_no_config(env)
    config = ConfigFile() if disabled else load_config_file(env)
    url = settings.server_address(args.url, env)
    token_source, token_ref = settings.describe_token_source(env, config)
    try:
        stored = has_keychain_secret(service, account)
    except SecretRefError as error:
        raise UsageError(str(error)) from None
    if args.json:
        output.print_json(
            {
                "config": (
                    "disabled via KABAN_NO_CONFIG"
                    if disabled
                    else (None if config.path is None else str(config.path))
                ),
                "config_exists": config.exists,
                "url": url,
                "token_source": token_source,
                "token_ref": token_ref,
                "service": service,
                "account": account,
                "stored": stored,
            }
        )
        return
    if disabled:
        config_text = "disabled via KABAN_NO_CONFIG"
    elif config.path is None:
        config_text = "none"
    elif config.exists:
        config_text = str(config.path)
    else:
        config_text = f"{config.path} (not found)"
    lines = [
        f"config: {config_text}",
        f"url: {url}",
        f"token_source: {token_source}",
    ]
    if token_ref is not None:
        lines.append(f"token_ref: {token_ref}")
    lines.append(
        f"keychain: {service}/{account} (stored: {'true' if stored else 'false'})"
    )
    output.print_text("\n".join(lines) + "\n")


def auth_logout(args: argparse.Namespace, env: Environment) -> None:
    """Delete an access token from macOS Keychain."""
    service: str = args.service
    account: str = args.account
    try:
        validate_keychain_target(service, account)
        delete_keychain_secret(service, account)
    except SecretRefError as error:
        raise UsageError(str(error)) from None
    token_ref = f"keychain:{service}/{account}"
    if args.json:
        output.print_json(
            {
                "service": service,
                "account": account,
                "token_ref": token_ref,
                "deleted": True,
            }
        )
        return
    output.print_line(f"removed keychain entry ({token_ref})")


# The MCP program (add-mcp-server)


def mcp(args: argparse.Namespace, env: Environment) -> None:
    """Build the session (every start-up refusal is a `UsageError`, before
    anything is read or sent), then serve until standard input ends."""
    if args.json:
        raise UsageError(
            "mcp writes protocol messages on standard output; --json does not apply"
        )
    session = settings.mcp_session(
        url=args.url,
        board=args.board,
        all_boards=args.all_boards,
        card=args.card,
        run=args.mcp_run,
        actor=args.actor,
        env=env,
    )
    from kaban_mcp.serve import run  # only now: the command line stays light

    run(session)
