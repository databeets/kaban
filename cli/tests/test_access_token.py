"""The access token in the client (tasks 4.1 to 4.6), against stand-ins.

Tokens are made up at run time. The real server is in
`test_identity_end_to_end.py`.
"""

import json
import secrets
import socket
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from kaban_cli import settings
from kaban_cli.errors import UsageError
from tests.fakekaban import FakeKaban
from tests.helpers import BOARD_ALPHA, Run, card, run
from tests.standin import Reply, Seen, StandIn

MakeStandIn = Callable[..., StandIn]
ENV = {"KABAN_BOARD": "alpha"}
NO_TOKEN_REFUSAL = {
    "error": "a valid access token is needed for changes: send Authorization: "
    "Bearer <token>"
}


def made_up_token() -> str:
    return "kaban_" + secrets.token_hex(32)


def assert_no_trace(token: str, *texts: str) -> None:
    for text in texts:
        assert token not in text
        assert token.removeprefix("kaban_") not in text


# 4.1 the settings


def test_token_from_the_setting() -> None:
    token = made_up_token()
    found = settings.token_from({"KABAN_TOKEN": token})
    assert found is not None
    assert (found.value, found.source) == (token, "KABAN_TOKEN")
    assert token not in repr(found)


@pytest.mark.parametrize("ending", ["", "\n", "\r\n"])
def test_token_from_a_file(tmp_path: Path, ending: str) -> None:
    token = made_up_token()
    path = tmp_path / "token"
    path.write_bytes((token + ending).encode())
    found = settings.token_from({"KABAN_TOKEN_FILE": str(path)})
    assert found is not None
    assert (found.value, found.source) == (token, "KABAN_TOKEN_FILE")


@pytest.mark.parametrize("ending", ["\n\n", " ", " \n", "\n\r\n"])
def test_more_than_one_line_break_is_refused(tmp_path: Path, ending: str) -> None:
    token = made_up_token()
    path = tmp_path / "token"
    path.write_bytes((token + ending).encode())
    with pytest.raises(UsageError) as caught:
        settings.token_from({"KABAN_TOKEN_FILE": str(path)})
    assert_no_trace(token, str(caught.value))


def test_empty_settings_count_as_unset() -> None:
    assert settings.token_from({}) is None
    assert settings.token_from({"KABAN_TOKEN": "", "KABAN_TOKEN_FILE": ""}) is None
    token = made_up_token()
    found = settings.token_from(
        {"KABAN_TOKEN": "", "KABAN_TOKEN_FILE": ""} | {"KABAN_TOKEN": token}
    )
    assert found is not None and found.value == token


def test_both_settings_are_refused(tmp_path: Path) -> None:
    path = tmp_path / "token"
    path.write_text(made_up_token())
    with pytest.raises(UsageError):
        settings.token_from(
            {"KABAN_TOKEN": made_up_token(), "KABAN_TOKEN_FILE": str(path)}
        )


@pytest.mark.parametrize(
    "value", ["kaban_secret-typo", "nonsense", "KABAN_" + "a" * 64, "kaban_" + "A" * 64]
)
def test_a_value_without_the_form_is_not_echoed(value: str) -> None:
    with pytest.raises(UsageError) as caught:
        settings.token_from({"KABAN_TOKEN": value})
    assert value not in str(caught.value) and "secret-typo" not in str(caught.value)
    assert "KABAN_TOKEN" in str(caught.value)


def test_a_file_that_is_not_text(tmp_path: Path) -> None:
    path = tmp_path / "token"
    path.write_bytes(b"\xff" * 70)
    with pytest.raises(UsageError):
        settings.token_from({"KABAN_TOKEN_FILE": str(path)})


def test_no_option_for_the_token(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(201, card()))
    result = run(
        capsys,
        "card", "add", "A", "--board", "alpha", "--token", made_up_token(),
        "--url", server.url,
    )  # fmt: skip
    assert result.code == 2 and server.seen == []


def test_both_settings_refuse_a_move_without_a_request(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn, tmp_path: Path
) -> None:
    server = stand_in(Reply(200, card()))
    path = tmp_path / "token"
    path.write_text(made_up_token())
    env = {"KABAN_TOKEN": made_up_token(), "KABAN_TOKEN_FILE": str(path)}
    result = run(
        capsys,
        "card", "move", "task-0001", "propose", "--board", "alpha", "--url", server.url,
        env=env,
    )  # fmt: skip
    assert result.code == 2 and server.seen == []


def test_token_file_missing(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn, tmp_path: Path
) -> None:
    server = stand_in(Reply(201, card()))
    missing = tmp_path / "nothing-here"
    result = run(
        capsys,
        "card", "add", "A", "--board", "alpha", "--url", server.url,
        env={"KABAN_TOKEN_FILE": str(missing)},
    )  # fmt: skip
    assert result.code == 2 and str(missing) in result.err and server.seen == []


def test_not_a_token(capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn) -> None:
    server = stand_in(Reply(201, card()))
    for extra in ([], ["--json"]):
        result = run(
            capsys,
            "card", "add", "A", "--board", "alpha", "--url", server.url, *extra,
            env={"KABAN_TOKEN": "kaban_secret-typo"},
        )  # fmt: skip
        assert result.code == 2 and "secret-typo" not in result.err + result.out
    assert server.seen == []


@pytest.mark.parametrize("value", ["nonsense", "\udcff"])
def test_reads_ignore_the_settings(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn, value: str
) -> None:
    server = stand_in(Reply(200, {"boards": [BOARD_ALPHA]}))
    for name in ("KABAN_TOKEN", "KABAN_TOKEN_FILE"):
        result = run(capsys, "board", "list", url=server.url, env={name: value})
        assert result.code == 0, result.err
    assert all("authorization" not in seen.headers for seen in server.seen)


# 4.2 no token in clear text to another host


def test_plain_http_to_a_named_host(capsys: pytest.CaptureFixture[str]) -> None:
    started = time.monotonic()
    result = run(
        capsys,
        "card", "add", "A", "--board", "alpha", "--url", "http://kaban.example:4180",
        env={"KABAN_TOKEN": made_up_token()},
    )  # fmt: skip
    assert result.code == 2 and time.monotonic() - started < 5
    assert result.out == "" and result.err


@pytest.mark.parametrize(
    "address",
    [
        "http://192.168.0.9:4180",
        "http://127.0.0.2:4180",
        "http://[::2]:1",
        "http://[::1]:4180",
    ],
)
def test_plain_http_to_other_addresses_is_refused(address: str) -> None:
    token = settings.Token(made_up_token(), "KABAN_TOKEN")
    with pytest.raises(UsageError):
        settings.check_token_transport(address, token)


@pytest.mark.parametrize(
    "address",
    [
        "https://kaban.example",
        "http://127.0.0.1:4180",
        "http://localhost:4180",
        "http://LOCALHOST:4180",
    ],
)
def test_https_and_loopback_are_allowed(address: str) -> None:
    settings.check_token_transport(address, settings.Token(made_up_token(), "x"))


def test_plain_http_to_loopback_carries_the_token(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(201, card()))
    token = made_up_token()
    result = run(
        capsys,
        "card", "add", "A", "--board", "alpha",
        "--url", f"http://localhost:{server.port}",
        env={"KABAN_TOKEN": token},
    )  # fmt: skip
    assert result.code == 0, result.err
    [seen] = server.seen
    assert seen.method == "POST"
    assert seen.headers["authorization"] == f"Bearer {token}"


# 4.3 the header on writes only


def answer_by_method(seen: Seen) -> Reply:
    if seen.method == "GET" and "/cards/" in seen.target:
        return Reply(200, card(revision=3))
    if seen.method == "GET":
        return Reply(200, {"cards": [card()], "boards": [BOARD_ALPHA]})
    if seen.method == "PATCH":
        return Reply(200, card(revision=4))
    if seen.target == "/api/v1/boards":
        return Reply(201, BOARD_ALPHA)
    return Reply(201 if seen.target.endswith("/cards") else 200, card())


def test_header_on_every_write_and_none_on_reads(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(answer_by_method)
    token = made_up_token()
    env = {**ENV, "KABAN_TOKEN": token}
    commands = [
        ["card", "move", "task-0001", "propose"],
        ["card", "add", "A"],
        ["board", "create", "alpha", "Alpha project"],
        ["card", "edit", "task-0001", "--title", "X", "--latest"],
        ["card", "list"],
        ["card", "show", "task-0001"],
        ["board", "list"],
    ]
    for command in commands:
        result = run(capsys, *command, url=server.url, env=env)
        assert result.code == 0, (command, result.err)
    methods = [(seen.method, seen.headers.get("authorization")) for seen in server.seen]
    bearer = f"Bearer {token}"
    assert methods == [
        ("POST", bearer),
        ("POST", bearer),
        ("POST", bearer),
        ("GET", None),
        ("PATCH", bearer),
        ("GET", None),
        ("GET", None),
        ("GET", None),
        ("GET", None),
    ]


def test_header_on_a_move_none_on_the_read_of_latest(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(answer_by_method)
    token = made_up_token()
    result = run(
        capsys,
        "card", "edit", "task-0001", "--title", "X", "--latest",
        "--board", "alpha", "--url", server.url,
        env={"KABAN_TOKEN": token},
    )  # fmt: skip
    assert result.code == 0, result.err
    get, patch = server.seen
    assert (get.method, "authorization" in get.headers) == ("GET", False)
    assert (patch.method, patch.headers["authorization"]) == (
        "PATCH",
        f"Bearer {token}",
    )


def run_in_thread(
    capsys: pytest.CaptureFixture[str], *argv: str, env: dict[str, str], url: str
) -> tuple[threading.Thread, list[Run]]:
    results: list[Run] = []

    def target() -> None:
        results.append(run(capsys, *argv, url=url, env=env))

    thread = threading.Thread(target=target)
    thread.start()
    return thread, results


def test_no_header_on_the_streams_of_watch_and_wait(
    capsys: pytest.CaptureFixture[str], fake_kaban: FakeKaban
) -> None:
    env = {**ENV, "KABAN_TOKEN": made_up_token()}
    fake_kaban.add_card("task-0001")
    waiter, waited = run_in_thread(
        capsys, "card", "wait", "task-0001", "propose", "--timeout", "10",
        env=env, url=fake_kaban.url,
    )  # fmt: skip
    fake_kaban.wait_for_subscribers(1)
    fake_kaban.move("task-0001", "propose")
    waiter.join(10)
    assert waited and waited[0].code == 0, waited
    watcher, watched = run_in_thread(capsys, "watch", env=env, url=fake_kaban.url)
    fake_kaban.wait_for_opens(2)  # the wait's stream was the first
    fake_kaban.drop_streams()
    watcher.join(10)
    assert watched and watched[0].code == 3
    seen = fake_kaban.server.seen
    assert seen and all(s.method == "GET" for s in seen)
    assert all("authorization" not in s.headers for s in seen)


def test_without_a_token_no_header_is_sent(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(answer_by_method)
    env = {**ENV, "KABAN_ACTOR": "owner"}
    for command in (["card", "move", "task-0001", "propose"], ["card", "add", "A"]):
        assert run(capsys, *command, url=server.url, env=env).code == 0
    assert all("authorization" not in seen.headers for seen in server.seen)


# 4.4 a token stands in for the actor


def test_a_token_stands_in_for_the_actor(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(200, card(lane="propose")))
    result = run(
        capsys,
        "card", "move", "task-0001", "propose", "--board", "alpha", "--url", server.url,
        env={"KABAN_TOKEN": made_up_token()},
    )  # fmt: skip
    assert result.code == 0, result.err
    [seen] = server.seen
    assert seen.method == "POST"
    assert seen.json() == {"lane": "propose"}


def test_without_an_actor_every_write_body_leaves_it_out(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(answer_by_method)
    env = {**ENV, "KABAN_TOKEN": made_up_token()}
    for command in (
        ["card", "add", "A"],
        ["board", "create", "alpha", "Alpha project"],
        ["card", "edit", "task-0001", "--title", "X", "--revision", "3"],
        ["card", "move", "task-0001", "propose", "--revision", "3"],
    ):
        assert run(capsys, *command, url=server.url, env=env).code == 0
    bodies = [seen.json() for seen in server.seen]
    assert bodies == [
        {"title": "A"},
        {"key": "alpha", "name": "Alpha project"},
        {"revision": 3, "title": "X"},
        {"lane": "propose", "revision": 3},
    ]


@pytest.mark.parametrize("source", ["flag", "env"])
def test_a_token_with_an_actor_sends_both(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn, source: str
) -> None:
    server = stand_in(Reply(201, card()))
    token = made_up_token()
    flag = ["--actor", "owner"] if source == "flag" else []
    env = {
        "KABAN_TOKEN": token,
        **({"KABAN_ACTOR": "owner"} if source == "env" else {}),
    }
    result = run(
        capsys,
        "card", "add", "A", "--board", "alpha", "--url", server.url, *flag, env=env,
    )  # fmt: skip
    assert result.code == 0
    [seen] = server.seen
    assert seen.json() == {"title": "A", "actor": "owner"}
    assert seen.headers["authorization"] == f"Bearer {token}"


# 4.5 the refused token


def refused_with(status: int, body: dict[str, Any]) -> Reply:
    return Reply(status, body)


def test_no_token_for_a_server_that_needs_one(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(refused_with(401, NO_TOKEN_REFUSAL))
    result = run(
        capsys, "card", "add", "A", url=server.url, env={**ENV, "KABAN_ACTOR": "owner"}
    )
    assert result.code == 1 and result.out == ""
    [line] = result.err.splitlines()
    assert NO_TOKEN_REFUSAL["error"] in line
    assert "KABAN_TOKEN " in line and "KABAN_TOKEN_FILE" in line


@pytest.mark.parametrize("source", ["KABAN_TOKEN", "KABAN_TOKEN_FILE"])
def test_token_refused(
    capsys: pytest.CaptureFixture[str],
    stand_in: MakeStandIn,
    tmp_path: Path,
    source: str,
) -> None:
    server = stand_in(refused_with(401, NO_TOKEN_REFUSAL))
    token = made_up_token()
    path = tmp_path / "token"
    path.write_text(token + "\n")
    env = {**ENV, source: token if source == "KABAN_TOKEN" else str(path)}
    result = run(capsys, "card", "add", "A", url=server.url, env=env)
    assert result.code == 1
    [line] = result.err.splitlines()
    assert f"the access token from {source} was refused" in line
    assert_no_trace(token, result.out, result.err)


def test_refused_token_as_json(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(refused_with(401, NO_TOKEN_REFUSAL))
    for env in (
        {**ENV, "KABAN_ACTOR": "owner"},
        {**ENV, "KABAN_TOKEN": made_up_token()},
    ):
        result = run(capsys, "card", "add", "A", "--json", url=server.url, env=env)
        assert result.code == 1 and result.out == ""
        error = json.loads(result.err)
        assert error == {"error": NO_TOKEN_REFUSAL["error"], "status": 401}


def test_other_refusals_get_no_hint(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(refused_with(403, {"error": "not you"}))
    env = {**ENV, "KABAN_TOKEN": made_up_token()}
    result = run(capsys, "card", "add", "A", url=server.url, env=env)
    assert (result.code, result.err) == (1, "kaban: not you\n")


@pytest.mark.parametrize("as_json", [False, True])
@pytest.mark.parametrize(
    "outcome",
    ["success", "401", "403", "404", "409", "unreachable", "usage", "plain-http"],
)
def test_the_token_is_never_printed(
    capsys: pytest.CaptureFixture[str],
    stand_in: MakeStandIn,
    closed_port: int,
    outcome: str,
    as_json: bool,
) -> None:
    token = made_up_token()
    replies = {
        "success": Reply(201, card()),
        "401": refused_with(401, NO_TOKEN_REFUSAL),
        "403": refused_with(403, {"error": "actor does not match"}),
        "404": refused_with(404, {"error": "board not found"}),
        "409": refused_with(409, {"error": "stale", "card": card(revision=2)}),
    }
    url = {"unreachable": f"http://127.0.0.1:{closed_port}"}.get(outcome)
    if outcome == "plain-http":
        url = "http://kaban.example"
    if outcome in replies:
        url = stand_in(replies[outcome]).url
    argv = ["card", "edit", "task-0001", "--title", "X", "--revision", "1"]
    if outcome == "usage":
        argv = [
            "card",
            "edit",
            "task-0001",
            "--title",
            "X",
            "--revision",
            "1",
            "--latest",
        ]
    if as_json:
        argv.append("--json")
    result = run(capsys, *argv, url=url, env={**ENV, "KABAN_TOKEN": token})
    expected = {"success": 0, "401": 1, "403": 1, "404": 4, "409": 5}
    expected |= {"unreachable": 3, "usage": 2, "plain-http": 2}
    assert result.code == expected[outcome], result.err
    assert_no_trace(token, result.out, result.err)


# 4.6 help


def test_help_names_the_settings(capsys: pytest.CaptureFixture[str]) -> None:
    result = run(capsys, "--help")
    assert result.code == 0
    assert "KABAN_TOKEN " in result.out and "KABAN_TOKEN_FILE" in result.out


# Review fix: no token over plain http to `::1`


class SixListener:
    """A listener on `[::1]` at a given port, as another local program could run."""

    def __init__(self, port: int) -> None:
        self.sock = socket.socket(socket.AF_INET6, socket.SOCK_STREAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind(("::1", port))
        self.sock.listen(8)
        self.sock.settimeout(0.5)

    def connected(self) -> bool:
        try:
            conn, _ = self.sock.accept()
        except TimeoutError:
            return False
        conn.close()
        return True

    def close(self) -> None:
        self.sock.close()


def test_plain_http_to_ipv6_loopback_is_refused_without_a_connection(
    capsys: pytest.CaptureFixture[str], closed_port: int
) -> None:
    listener = SixListener(closed_port)
    try:
        result = run(
            capsys,
            "card", "add", "A", "--board", "alpha",
            "--url", f"http://[::1]:{closed_port}",
            env={"KABAN_TOKEN": made_up_token()},
        )  # fmt: skip
        assert result.code == 2 and result.out == "" and result.err
        assert not listener.connected()
    finally:
        listener.close()


def test_localhost_with_a_token_goes_to_127_0_0_1_only(
    capsys: pytest.CaptureFixture[str], stand_in: MakeStandIn
) -> None:
    server = stand_in(Reply(201, card()))
    listener = SixListener(server.port)
    token = made_up_token()
    try:
        for _ in range(3):
            result = run(
                capsys,
                "card", "add", "A", "--board", "alpha",
                "--url", f"http://localhost:{server.port}",
                env={"KABAN_TOKEN": token},
            )  # fmt: skip
            assert result.code == 0, result.err
        assert not listener.connected()
    finally:
        listener.close()
    assert len(server.seen) == 3
    for seen in server.seen:
        assert seen.headers["host"] == f"localhost:{server.port}"
        assert seen.headers["authorization"] == f"Bearer {token}"
