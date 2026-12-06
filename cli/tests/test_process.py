"""The client run as a separate process, for what only a process shows: what
goes to which stream, the encoding of the streams, and a pipe closed early."""

import json
import os
import subprocess
import sys
from collections.abc import Callable

from tests.helpers import card
from tests.standin import Reply, StandIn

MakeStandIn = Callable[..., StandIn]


def kaban_process(
    *argv: str | bytes, url: str | None = None, extra: dict[str, str] | None = None
) -> subprocess.Popen[bytes]:
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith("KABAN_") and k != "DATABEETS_CONFIG"
    }
    env["KABAN_NO_CONFIG"] = "1"
    env.update(extra or {})
    if url is not None:
        env["KABAN_URL"] = url
    return subprocess.Popen(
        [sys.executable, "-m", "kaban_cli", *argv],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=env,
    )


def run_process(
    *argv: str | bytes, url: str | None = None, extra: dict[str, str] | None = None
) -> tuple[int, bytes, bytes]:
    process = kaban_process(*argv, url=url, extra=extra)
    out, err = process.communicate(timeout=30)
    return process.returncode, out, err


def test_help_goes_to_standard_output_and_nothing_to_standard_error() -> None:
    code, out, err = run_process("--help")
    assert code == 0 and b"card wait" in out and err == b""


def test_a_usage_error_goes_to_standard_error_only() -> None:
    code, out, err = run_process("card", "delete", "x")
    assert (code, out) == (2, b"")
    assert err.startswith(b"kaban: ") and err.count(b"\n") == 1


def test_a_refusal_goes_to_standard_error_only(stand_in: MakeStandIn) -> None:
    server = stand_in(Reply(404, {"error": "no such board"}))
    code, out, err = run_process("card", "list", "-b", "x", url=server.url)
    assert (code, out, err) == (4, b"", b"kaban: no such board\n")


def test_bytes_that_are_not_utf8_in_an_argument_are_exit_2_not_a_traceback() -> None:
    for argv in (
        ("card", "add", b"caf\xe9"),
        ("card", "add", "T", "--body-file", b"/tmp/\xff"),
        ("card", "add", "--json", "--", b"\xff"),
    ):
        code, out, err = run_process(
            *argv, extra={"KABAN_BOARD": "a", "KABAN_ACTOR": "x"}
        )
        assert (code, out) == (2, b""), argv
        assert b"Traceback" not in err and err.count(b"\n") == 1, err


def test_streams_are_utf8_whatever_the_locale_says(stand_in: MakeStandIn) -> None:
    title = "Café 👩‍💻"
    server = stand_in(Reply(200, {"cards": [card(title=title)]}))
    # An ASCII-only terminal would fail on the title if the streams were left alone.
    extra = {"PYTHONIOENCODING": "ascii", "LC_ALL": "C", "KABAN_BOARD": "alpha"}
    code, out, err = run_process("card", "list", url=server.url, extra=extra)
    assert (code, err) == (0, b"")
    # The zero width joiner of the emoji is in the escaped set.
    shown = title.replace("\u200d", "\\u200d")
    assert out.decode("utf-8") == f"task-0001\tinbox\t{shown}\n"
    code, out, err = run_process("card", "list", "--json", url=server.url, extra=extra)
    assert json.loads(out.decode("utf-8"))["cards"][0]["title"] == title


def test_an_error_with_unicode_does_not_fail_on_an_ascii_stream(
    stand_in: MakeStandIn,
) -> None:
    server = stand_in(Reply(400, {"error": "pas de café 👩"}))
    extra = {"PYTHONIOENCODING": "ascii", "LC_ALL": "C"}
    code, out, err = run_process("board", "list", url=server.url, extra=extra)
    assert (code, out) == (1, b"")
    assert err.decode("utf-8") == "kaban: pas de café 👩\n"


def test_a_pipe_closed_early_ends_quietly(stand_in: MakeStandIn) -> None:
    cards = [card(f"task-{n:05d}", title="x" * 50) for n in range(30000)]
    server = stand_in(Reply(200, {"cards": cards}))
    process = kaban_process(
        "card", "list", url=server.url, extra={"KABAN_BOARD": "alpha"}
    )
    assert process.stdout is not None
    process.stdout.close()  # the reader goes away at once, as `| head -1` does
    _, err = process.communicate(timeout=30)
    assert process.returncode == 0
    assert err == b""
