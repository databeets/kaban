"""Where the workflow of a command comes from: a file, standard input or an
example shipped with the client, turned into a definition before any request.

Everything that goes wrong here is a usage error, and the message names the
source and, for the content of a file, the line and place.
"""

import argparse
import sys

from kaban_cli.errors import UsageError
from kaban_client.shapes import JsonObject
from kaban_client.workflow_file import (
    MAX_FILE_BYTES,
    WorkflowFileError,
    definition_from_bytes,
    example,
)

STDIN = "-"


def definition_from_options(
    args: argparse.Namespace, *, required: bool
) -> JsonObject | None:
    """The definition named by `--workflow-file` or `--example`, `None` if
    neither is given and none is `required`."""
    if args.workflow_file is not None and args.example is not None:
        raise UsageError("give only one of --workflow-file and --example")
    if args.example is not None:
        try:
            return example(args.example)
        except WorkflowFileError as error:
            raise UsageError(f"--example: {error}") from None
    if args.workflow_file is None:
        if required:
            raise UsageError("give a workflow with --workflow-file or --example")
        return None
    source = args.workflow_file
    name = "standard input" if source == STDIN else source
    try:
        return definition_from_bytes(_read(source, name))
    except WorkflowFileError as error:
        raise UsageError(f"{name}: {error}") from None


def _read(source: str, name: str) -> bytes:
    """The source's bytes, at most one more than the limit: that is enough to
    tell "at" from "over" without holding more, whatever the source is."""
    try:
        if source == STDIN:
            raw = sys.stdin.buffer.read(MAX_FILE_BYTES + 1)
        else:
            with open(source, "rb") as file:
                raw = file.read(MAX_FILE_BYTES + 1)
    except OSError as error:
        raise UsageError(f"cannot read {name}: {error.strerror}") from None
    if len(raw) > MAX_FILE_BYTES:
        raise UsageError(
            f"{name} is larger than {MAX_FILE_BYTES} bytes, which no workflow is"
        )
    return raw
