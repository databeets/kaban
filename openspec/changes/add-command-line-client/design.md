# Design

## Context

See `proposal.md` for why and what, and the three `cli-*` specs for behaviour. The client consumes the standing specs unchanged:

- **Boards and cards:** `GET`/`POST /api/v1/boards`, `GET`/`POST /api/v1/boards/<board>/cards` (with `?lane=`), and `POST /api/v1/boards/<board>/cards/<id>/move` (`boards` and `cards` specs).
- **Events:** `GET /api/v1/events/stream` (with `?board=`). It sends a comment line as soon as it opens, a keep-alive comment every 15 seconds in today's server, and `card.moved` messages with `event:`, `id:` and `data:` lines (`card-events` spec). It has no replay.
- **Request safety** (`request-safety` spec):
  - `Host` must be `127.0.0.1` or `localhost`.
  - A POST must not carry a foreign `Origin` and must be `application/json`.
  - The body is at most 1 MiB, with no repeated keys and no control characters outside the card body.
  - The server never redirects.
- **Refusals:** every refusal is `{"error": "..."}` with 400, 404, 405, 409, 413, 415 or 421.

The server is a `uv` project in `server/` (Python 3.14, hatchling, distribution `kaban`, console script `kaban`, started as `uv run --project server kaban`), and the web app has its own project in `web/`. The owner runs his own server as a background service on a port other than 4100. Agents run in several harnesses, all of which have a shell.

## Goals / Non-Goals

**Goals:**

- Meet every scenario with a small, plain, typed client the owner can review in one sitting.
- Make "HTTP only" structural: the client cannot import the server, and its tests talk to a real server over HTTP.
- Keep a client core that a future MCP server can call unchanged.

**Non-Goals:**

- `card show`, `card edit`, comments, actor identity, per-board lanes (later changes).
- An MCP server.
- Shell completion, colours, a config file, or several named servers (profiles).
- Event replay or a polling fallback (backend slice 3).

## Decisions

### 1. A separate `uv` project in `cli/`

```
cli/
  pyproject.toml        project "kaban-cli", no runtime dependencies, console script kaban
  .python-version       3.14
  uv.lock
  src/kaban_client/     the core: HTTP calls, errors, stream reading, lane names (no printing)
    __init__.py
    client.py           Client(base_url, timeout): list_boards, create_board, list_cards,
                        create_card, move_card, open_stream
    errors.py           ApiRefused(status, message), Unreachable(address, reason), UnexpectedAnswer
    shapes.py           the shape checks of decision 5
    stream.py           server-sent events parser yielding event dicts
    lanes.py            normalise_lane()
  src/kaban_cli/        the command line: arguments, settings, output, exit codes
    __init__.py
    __main__.py         main(): parse, run, map errors to exit codes
    parser.py           the argument grammar and the checks of decision 12 that run before it
    errors.py           UsageError, TimedOut
    settings.py         address, board and actor from flags and environment
    commands.py         one function per command
    output.py           text and JSON printing, error printing
    wait.py             the card wait loop (decision 6)
  scripts/snapshot_openapi.py
  tests/                the builder's tests, including openapi.snapshot.json
```

It has the same Python pin, build backend, and ruff, mypy (`strict`) and pytest settings as `server/`, and its own quality gate: the same four commands, run from `cli/`. `kaban_client` imports nothing from `kaban_cli`.

Rejected: a second console script in `server/`. It would install FastAPI, Pydantic and uvicorn for a client that needs none of them, and it would make importing server modules one line away.

### 2. Standard library only

- HTTP uses `http.client` (`HTTPConnection`, `HTTPSConnection`), not `urllib.request`. `card wait` must bound an open stream by the clock (decision 6), which needs the connection's socket at hand, and `urllib.request` hides it. `http.client` also never follows a redirect and never reads proxy settings, so both hold without extra handlers: a 3xx is `UnexpectedAnswer`, and `HTTP_PROXY` and the rest are never looked at.
- Bodies are `json.dumps(..., ensure_ascii=False).encode("utf-8")`, sent with `Content-Type: application/json` and `Accept: application/json`, plus `User-Agent: kaban-cli/<version>` and no `Origin`. The JSON comes from a `dict`, so keys can never repeat.
- Arguments use `argparse` with subparsers. Its usage errors already exit 2.
- Each request has a 10-second limit on the monotonic clock for the whole answer, status line to last body byte (the `cli-basics` spec). A socket timeout alone is not enough, because it restarts with every byte. So `watchdog.py` holds a `Watchdog`: once the connection is made (connecting itself is bounded by the socket timeout), a timer is started for the rest of the 10 seconds, counted from the request's start, and when it fires it shuts the socket down, which ends any read in progress. One clock thus covers connecting, sending, the status line, the headers and the body; reading in chunks with a shrinking socket timeout was rejected because it would not bound the header phase. After each call, the client checks whether the watchdog has fired: if it has, the answer counts as no answer even when it looks complete (an answer without a length ends when the connection does), and the result is `Unreachable`. For the event stream the watchdog covers the status line and headers and is cancelled once they are in.

Rejected:

- `httpx`. It is the obvious choice but brings six packages, and it honours proxy variables by default.
- `click` or `typer`, which are dependencies for seven commands.

With no runtime dependencies, `uv tool install` is near instant and nothing can be broken by a third-party release.

### 3. Settings and their order

| What | Flag | Environment | Default |
| --- | --- | --- | --- |
| Address | `--url` | `KABAN_URL`, then `KABAN_PORT` | `http://127.0.0.1:4100` |
| Board | `--board`, `-b` | `KABAN_BOARD` | none (card commands refuse) |
| Actor | `--actor` | `KABAN_ACTOR` | none (writes refuse) |
| Output | `--json` | none | text |

Flags may come before or after the command's own arguments.

`KABAN_PORT` is honoured because the web app's development and preview servers already read it to find the server. One variable then points both at a server on another port. `KABAN_URL` wins when both are set.

The address is checked before anything is sent: `http` or `https`, a host, an optional port, and no path other than `/`. The client appends `/api/v1/...` itself, so `--url http://127.0.0.1:4100/api/v1` (a likely mistake) is refused rather than becoming `/api/v1/api/v1/...`.

There is no config file: environment variables are what every harness can set.

### 4. Lane names without a lane list

`normalise_lane` lowercases the value and replaces `_` and space with `-`. Nothing else happens. The client does not know the seven lanes, so a later change that gives boards their own lanes needs no client change, as long as slugs keep that form. The server stays the only judge: `done` is sent and refused, and the server's message is printed.

### 5. Output, errors and exit codes

Text output is tab-separated, one record per line, so it reads in a terminal and still works with `cut`:

| Command | Text output |
| --- | --- |
| `board list` | `alpha<TAB>Alpha project` |
| `card list` | `task-0001<TAB>inbox<TAB>Fix the login page` |
| `card add` | the new id, then the same three columns |
| `card move` | `task-0001<TAB>propose<TAB>revision 2` |
| `watch` | `<at><TAB><board><TAB><card><TAB><from or -><TAB><lane><TAB><actor>` |
| `card wait` | `task-0001<TAB>approve` |

Text output is not a contract (the `cli-basics` spec says so). `--json` prints the API's body as received (`json.dumps` of the parsed value, compact, one line), so its shape is whatever the API specs define and needs no client spec of its own.

Errors go to standard error:

- Text: `kaban: <message>`, where `<message>` is the server's `error` text for a refusal, made visible as below.
- With `--json`: `{"error": ..., "status": ...}`, with the text unchanged.

`status` is the HTTP status whenever an answer arrived. Every `UnexpectedAnswer` raised for an answer carries that answer's status, including the shape checks of `shapes.py` (which take the status from `_call`) and a bad message on the stream (the stream's 200). It is `null` for `Unreachable`, `UsageError` and `TimedOut` only.

In text mode, every string taken from an answer passes through one function in `output.py` before it is written, to standard output or standard error. It replaces each character in U+0000 to U+001F, U+007F to U+009F, U+202A to U+202E and U+2066 to U+2069 by `\u` and four lowercase hex digits. So an answer cannot send terminal escape sequences (title, colours) or reorder a line with direction overrides, and a tab or line feed inside a title cannot break the columns. The tabs and line ends the client writes itself are added after. `--json` output does not pass through it: it is `json.dumps` of the parsed value, which escapes C0 controls in JSON's own way and equals the answer as parsed JSON.

Exit codes are in the `cli-basics` spec:

| Code | Meaning |
| --- | --- |
| 0 | success |
| 1 | refused |
| 2 | usage |
| 3 | unreachable |
| 4 | not found |
| 5 | conflict |
| 6 | unexpected answer |
| 7 | timed out |

404 and 409 get their own codes because an agent's next step differs: create the missing thing, or accept that it exists. Every other refusal means "fix the request". Code 2 matches `argparse`. Codes 6 and 7 never overlap with a server refusal.

An answer counts as the API only if it is a JSON object of the expected shape:

- `boards` or `cards` holding a list;
- a card object holding `id`;
- `error` holding a string, on a refusal.

Anything else is code 6. This catches a wrong `--url` pointing at another web server.

Every JSON parse (answers and stream messages) uses `json.loads(..., parse_constant=...)` with a function that raises `UnexpectedAnswer`. Python's parser otherwise accepts `NaN`, `Infinity` and `-Infinity`, which are not JSON, and `json.dumps` would write them back out to standard output.

### 6. Reading the stream; `watch` and `card wait`

`stream.py` reads the response line by line:

- `data:` lines are joined.
- A blank line ends a message.
- Comment lines (`:`) are dropped.
- Only messages with event type `card.moved` are yielded, as parsed JSON objects.

The stream's read timeout is 45 seconds of silence (no line at all), three keep-alive periods of today's server. Silence for that long counts as a lost connection. The keep-alive period is not in the API spec, so the 45 seconds is a client choice (see Risks).

`watch`:

- Opens the stream (filtered or not) and prints each event, flushing after every line, because the main reader is a pipe into a script.
- Stops on SIGINT with exit 0.
- Exits 3 when the stream ends or times out. It does not reconnect, because without replay a silent reconnect would hide a gap. A script that wants to continue restarts it and re-reads the card list.

`card wait <id> <lane>` must not miss a move between "check" and "listen", so it always listens first:

1. Open the stream filtered by the board. `open_stream` returns as soon as the response headers arrive, without waiting for the first comment line: the `card-events` spec counts a subscriber as connected once it has received the headers ("Delivery within one second"), so from then on no event can be missed. An unknown board answers 404, which is exit 4.
2. `GET .../cards?lane=<lane>`. A 400 here is the server refusing the lane, which is exit 1. If the card is in that list, print it and exit 0.
3. `GET .../cards`. If the card is not on the board, exit 4.
4. Read events. On an event for this card whose `lane` is the target, fetch `?lane=<lane>` once to print the card as listed, and exit 0. (If the card has already moved on, print it from the full list.)
5. When the connection is lost, retry from step 1 every second until the deadline. Repeating steps 2 and 3 after each reconnect covers moves made while disconnected.

The first answer decides whether a lost connection is retried. `wait_for_lane` keeps one flag, set when `open_stream` first returns with a 200. While it is unset, `Unreachable` is not retried: it ends the command with exit 3, as for every other command (a wrong `--url` or a server that is not running is reported, not waited out). Once it is set, `Unreachable` means the server went away and step 5 applies.

In step 4 the card printed is the one the list shows at that point. If it has already left the awaited lane, the command still exits 0 and prints its current lane: the event proved the card reached the lane, and the caller can see where it is now.

`--timeout` sets a deadline on the monotonic clock for the whole call. Every request is given at most the remaining time. Once the stream is open, `EventStream.shut_down_after` starts a `Watchdog` on its socket for the time left, so the stream ends at the deadline however steadily comment lines keep arriving; the deadline is also checked after every event that is not the awaited one. A stream that keeps talking therefore cannot hold the command past its limit. Passing the deadline exits 7, whatever is in progress, including a first request still waiting for its answer. Without `--timeout`, waiting has no limit.

### 7. Keeping the client in step with the API

- `scripts/snapshot_openapi.py` (standard library) saves a running server's `/api/openapi.json` to `cli/tests/openapi.snapshot.json`. It is run whenever the server's API changes, as the web app does with its own snapshot.
- Contract tests read the snapshot and fail when:
  - a path and method the client calls is missing;
  - the card-create request's properties differ from the client's set (`title`, `actor`, `body` and the field options of `card add`);
  - the move request's properties are not exactly `lane` and `actor`;
  - normalising one of the lane values in the move request's `lane` enum does not return the value unchanged.

  Today's document describes request bodies in full (with the lane enum) but response bodies only as plain objects. So the response keys the client relies on (`boards`, `cards`, `id`, `lane`, `revision`, `title`, `key`, `name`) are checked by the end-to-end test below, not against the snapshot.
- An end-to-end test starts the real server as a subprocess (`uv run --project ../server kaban-server` with a temporary `KABAN_DATA_DIR` and a free `KABAN_PORT`) and runs every command once through `main()`. It talks to the server over HTTP only, as a black-box check would. It is the builder's own test, not the verifier's checks.

A rewrite of the server in Go leaves the client untouched as long as it passes the same API checks. The snapshot is then refreshed from the new server and the contract tests show any difference.

### 8. Installing and running

- From the repository root, with no install: `uv run --project cli kaban board list`.
- For the owner's shell and every agent harness: `uv tool install --editable ./cli`. This installs the tool `kaban-cli` and puts its one command `kaban` on the `PATH` (in `uv`'s tool directory). `--editable` makes it follow the checkout, so a pulled change needs no reinstall. After a change to `pyproject.toml`, run `uv tool install --editable --reinstall ./cli`.
- Settings go in the shell profile or the harness's environment: `KABAN_URL` (or `KABAN_PORT`) once for the owner's service, `KABAN_ACTOR=owner` for the owner, `KABAN_ACTOR=agent:<name>` for each agent, and `KABAN_BOARD=factory` where one board is used.

### 9. The names: the client is `kaban`, the server becomes `kaban-server`

The short name goes to what people and agents type many times a day. The server is started by a background service and rarely typed, and "server" says what it is, where "daemon" would only say how it is run. With one user the rename is cheap now and only gets dearer.

| | Distribution (`uv tool list`) | Command | Import package |
| --- | --- | --- | --- |
| Server, `server/` | `kaban-server` (was `kaban`) | `kaban-server` (was `kaban`) | `kaban` (unchanged) |
| Client, `cli/` | `kaban-cli` | `kaban` | `kaban_client`, `kaban_cli` |

The server's import package keeps its name. Renaming it would touch every module and test for no visible gain, and it is not part of any contract.

The server's distribution is renamed as well, so that no `uv` tool or environment called `kaban` remains to be confused with the client. Its start command becomes `uv run --project server kaban-server`. The `server-config` delta makes the command a requirement, because the black-box checks start the server by its documented command. It also requires that the server's installation provides no `kaban`, so an old start line cannot silently start anything.

The old start line `uv run --project server kaban` fails in one of two ways:

- `uv run` syncs the project first, which reinstalls it under its new name and removes the old entry point, so the command is not found.
- If the client is installed, `uv run` finds `kaban` on the `PATH` and runs the client. With no command, the client exits 2 with a usage message naming `kaban-server` (`cli-basics`, "No command given").

Either way, nothing listens and the exit status is non-zero. A deliberate shim (a server-side `kaban` that prints "renamed") was rejected: it would claim the name the client now owns.

How the two projects are kept from both claiming `kaban`:

- **Packaging.** Only `cli/pyproject.toml` declares a script `kaban`. A unit test in each project reads its own `pyproject.toml`: the server's `[project.scripts]` must be exactly `{kaban-server}`, and the client's exactly `{kaban}`.
- **An old server tool install.** If the server was ever installed as a `uv` tool before the rename (tool `kaban`, command `kaban`), `uv tool install ./cli` refuses, because the command already belongs to another tool. The README tells the reader to run `uv tool uninstall kaban` first, and to check with `uv tool list` and `command -v kaban` that the remaining `kaban` is the client.
- **An old server environment.** A checkout's `server/.venv/bin/kaban` from before the rename is removed by the first `uv run --project server ...` or `uv sync` after the pull. A tasks step checks that `server/.venv/bin` holds `kaban-server` and no `kaban` afterwards. An activated old environment could still shadow the client until then; the README says to re-sync.
- **The order on `PATH`.** The client lives in `uv`'s tool directory, and the server is never installed there. Nothing else in this repository puts a `kaban` on the `PATH`.

### 10. Keeping the door open for MCP

`kaban_client` is the whole contract with the server:

- typed methods, one per endpoint, that return the parsed JSON;
- three error types;
- an event iterator;
- the lane normaliser.

It knows nothing about argument parsing, printing or exit codes. A later MCP server is a third package (in this project, or a project depending on it) that exposes the same methods as tools: `list_boards`, `create_board`, `list_cards`, `add_card`, `move_card`, and later `show_card` and `edit_card`. Each `ApiRefused` becomes a tool error carrying the server's message. Permissions per tool then become a matter for that server's configuration, not for this client.

### 11. Following up when the next backend slice lands

That slice is `add-card-read-and-edit`. Its assumptions were approved on 2026-11-28:

- a `revision` is required on an edit and optional on a move;
- a `card.updated` event carries the changed fields' names only;
- cards gain the read-only key `lane_revision`.

So the follow-up commands can be planned against it:

- `card show <id>` (`GET .../cards/<id>`, one card with its body) and `card edit <id> --<field> ... --revision <n>` (`PATCH .../cards/<id>`) become two methods in `kaban_client` and two commands.
- `card move` gains an optional `--revision`.
- `watch` may then print `card.updated` events as well.

A stale revision there is a 409 whose body holds `error` and `card`. That already maps to exit 5 here, and the shape check accepts it, because it holds `error`. Its added `lane_revision` card key passes through `--json` untouched. Nothing in this change needs to move for that.

### 12. Reading the command line for scripts

`argparse` alone gets several things wrong for a caller that passes text it did not write. `parser.py` therefore walks the arguments once before `argparse` sees them, up to the first `--`:

- **Option values are literal.** For each option that takes a value (known from the parser's own table), the next argument is its value whatever it looks like, and the pair is handed on as `--option=value`. `argparse` would otherwise refuse `--body -v` ("expected one argument") or read `--body --help` as a request for help. `--option=value` given by the caller is passed on as it is.
- **Dash text follows `--`.** Any other argument before `--` that starts with `-` must be an option the command has; if it is not, the walk raises `UsageError`, whose message says that text starting with `-` goes after `--`. `argparse` would otherwise take `-5`, `-` or `-a b` as positional text. After `--`, everything is positional. The help's epilog shows `kaban card add -- "-WIP"`.
- **Help with `--json`.** If `--json` and `--help` or `-h` both appear before `--` (as options, not as values), the walk raises `UsageError` before `argparse` can print help, so standard output stays empty and the error is JSON. The early `--json` check in `main()` likewise looks only before `--` and skips option values.
- **UTF-8.** Python hands undecodable bytes of `argv` over as lone surrogates. Each argument is encoded with strict UTF-8 first; one that fails is a `UsageError` naming its position, without echoing the bytes. This covers the `--body-file` path, and it means no later `encode` can raise.

Rejected: switching to another parser library (decision 2 keeps the standard library), and dropping `argparse` for a hand-written grammar, which would be more code to review for seven commands.

## Risks / Trade-offs

- [Text output changes and breaks someone's `grep`] → the spec says text is for people; agents are told to use `--json`.
- [`watch` exits on a dropped connection and the caller misses events while restarting] → stated in the spec (exit 3). The caller re-reads the list after a restart. Slice 3's replay will let `watch` resume from the last event id.
- [The server's keep-alive period changes and idle streams time out] → 45 seconds is three times today's period. If a rewrite changes it, the end-to-end test against that server shows it. The period could be added to the `card-events` spec if it matters.
- [An agent harness kills long tool calls, so an unlimited `card wait` gets cut off] → agents pass `--timeout` and loop. Exit 7 makes "still waiting" distinguishable from failure.
- [Ignoring proxy variables would block a future remote server behind a proxy] → a remote server needs authentication first, and that change can add a proxy setting.
- [A title such as `-5` or `-` is refused unless it follows `--`] → one fixed rule is easier to script than guessing which dash text is an option. The usage message and the help say what to do.
- [Escaping in text output changes what a person sees of a title holding control characters] → the server refuses those in titles anyway; `--json` shows the exact text.
- [Lane forgiveness hides that the true slug is `needs-input`] → the server's answers and `--json` output always show the slug.
- [The OpenAPI snapshot goes stale] → contract tests only protect against the snapshot they read. The end-to-end test against the real server catches the rest, and refreshing the snapshot is a task step whenever the API changes.

## Migration Plan

The client is new and optional. The rename is not: every place that starts the server by its old command must change in the same step as the code.

1. In this repository, the change renames the script and the distribution, updates the two start commands in `README.md`, and updates the server tests that name the command (tasks group 1).
2. **The owner's own background service** starts the server by its command. It is updated by the orchestrator at the deploy that first carries the rename: the service's start line changes from `kaban` to `kaban-server` in that same step, before the service is restarted. A deploy across the rename that changes only the code leaves the service unable to start.
3. **An automatic roll-back** to a revision before the rename must restore the old start line together with the old code. Rolling back the code alone leaves a start line naming a command that the old revision does not have.
4. The verifier's checks repository and the macOS app repository update their start commands themselves (lists in `proposal.md`, Impact). Until the checks repository's default command is changed, its runs against this change set `KABAN_CMD` to the new command.
5. On each machine: `uv tool uninstall kaban` if the server was ever installed as a tool, then `uv tool install --editable ./cli`.

Rolling back the whole change: restore the old start line, revert the commit, `uv tool uninstall kaban-cli`, and delete `cli/`.
