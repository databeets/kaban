"""The `kaban` command: parse, run, and turn every failure into an exit code."""

import io
import os
import sys
from collections.abc import Mapping, Sequence

from kaban_cli import output
from kaban_cli.errors import (
    BoardGone,
    NoCommand,
    TimedOut,
    TokenRefused,
    UsageError,
    VisitRefused,
)
from kaban_cli.parser import NO_COMMAND, bind_values, build_parser, prepare
from kaban_cli.settings import TOKEN_FILE_SETTING, TOKEN_REF_SETTING, TOKEN_SETTING
from kaban_client.errors import (
    ApiRefused,
    ClientError,
    Unreachable,
)

OK = 0
REFUSED = 1
USAGE = 2
UNREACHABLE = 3
NOT_FOUND = 4
CONFLICT = 5
UNEXPECTED = 6
TIMED_OUT = 7
INTERRUPTED = 130  # the shell's convention for a command ended by Ctrl-C


def _exit_code(error: ClientError) -> int:
    if isinstance(error, BoardGone):
        return NOT_FOUND
    if isinstance(error, ApiRefused):
        if error.status == 404:
            return NOT_FOUND
        if error.status == 409:
            return CONFLICT
        return REFUSED
    if isinstance(error, Unreachable):
        return UNREACHABLE
    return UNEXPECTED


def _check_encodable(args: Sequence[str], environment: Mapping[str, str]) -> None:
    """Python hands bytes that are not UTF-8 over as lone surrogates, which can
    be neither sent nor printed. Refuse them here, once, for everything, without
    echoing them."""
    for position, arg in enumerate(args, start=1):
        try:
            arg.encode("utf-8")
        except UnicodeEncodeError:
            raise UsageError(f"argument {position} is not valid UTF-8 text") from None
    for name, value in environment.items():
        # The token settings are read by write commands only, and checked there.
        if name.startswith("KABAN_") and name not in (
            TOKEN_SETTING,
            TOKEN_FILE_SETTING,
            TOKEN_REF_SETTING,
        ):
            try:
                value.encode("utf-8")
            except UnicodeEncodeError:
                raise UsageError(f"{name} is not valid UTF-8 text") from None


def main(
    argv: Sequence[str] | None = None, env: Mapping[str, str] | None = None
) -> int:
    args_in = list(sys.argv[1:] if argv is None else argv)
    environment = os.environ if env is None else env
    # Text may hold anything, so write it as UTF-8 whatever the locale says.
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(encoding="utf-8")
    # A usage error can happen before `--json` is parsed; look for it anyway
    # (but not after `--`, where it is text).
    parser = build_parser()
    as_json = "--json" in bind_values(parser, args_in)[0]
    try:
        _check_encodable(args_in, environment)
        args = parser.parse_args(prepare(parser, args_in))
        as_json = args.json
        if args.group is None:
            raise NoCommand(NO_COMMAND)
        args.run(args, environment)
    except SystemExit as stop:  # `--help` prints and exits 0
        return stop.code if isinstance(stop.code, int) else OK
    except UsageError as error:
        # The no-command message is our own and has several lines.
        output.print_error(
            str(error), None, as_json, multiline=isinstance(error, NoCommand)
        )
        return USAGE
    except TimedOut as error:
        output.print_error(str(error), None, as_json)
        return TIMED_OUT
    except ClientError as error:
        card = error.card if isinstance(error, ApiRefused) else None
        lanes = error.lanes if isinstance(error, ApiRefused) else None
        run = error.run if isinstance(error, ApiRefused) else None
        hint = error.hint if isinstance(error, TokenRefused) else None
        output.print_error(
            error.message,
            error.status,
            as_json,
            card=card,
            hint=hint,
            lanes=lanes,
            run=run,
            lane_revision=isinstance(error, VisitRefused),
        )
        return _exit_code(error)
    except KeyboardInterrupt:
        return INTERRUPTED
    except BrokenPipeError:
        # The reader of our output went away (`kaban watch | head -1`).
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        return OK
    return OK


if __name__ == "__main__":
    sys.exit(main())
