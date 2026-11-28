"""The `workflow` commands: show a board's workflow and replace it.

A workflow is passed through whole. The client reads and writes its file form
and checks nothing else; the server judges the definition.
"""

import argparse

from kaban_cli import output, settings
from kaban_cli.commands import (
    Environment,
    _client,
    _token_hint,
    _write_actor,
    _write_client,
)
from kaban_cli.workflow_source import definition_from_options
from kaban_client.errors import UnexpectedAnswer
from kaban_client.workflow_file import WorkflowFileError, definition_to_text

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
