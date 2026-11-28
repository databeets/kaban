# Proposal

## Why

Agents now work the owner's own Kaban board, and so far they do it with hand-written HTTP calls from a shell: the right path, the JSON content type, the `actor`, the exact lane slug. One such call used `needs_input` for `needs-input` and was refused. An MCP server is not needed for this yet, since anything with a shell can reach the HTTP API. What is missing is a small command-line client that makes those calls tidy and hard to get wrong, for the owner and for agents in any harness. It is shaped so that an MCP server can later sit on the same client core, for clients without a shell or when permissions per tool matter.

The change is done when, against a running Kaban server, one command lists and creates boards, lists, adds and moves cards, prints card events as they arrive, and waits until a card reaches a lane. Each command prints readable text by default and stable JSON on request, and ends with an exit code an agent can branch on, passing on the server's own message when the server refuses.

## What Changes

- **BREAKING:** the server's command is renamed from `kaban` to `kaban-server` (start: `uv run --project server kaban-server`), and its distribution from `kaban` to `kaban-server`. The plain name `kaban` goes to the client. The server's installation provides no `kaban`, so an old start line fails instead of starting anything.
- A new command-line client, `kaban`, in a new `uv` project `cli/` (distribution `kaban-cli`) beside `server/`. It talks to a Kaban server only through the HTTP API under `/api/v1`. It reads no card files and imports nothing from the server, so it works against any Kaban server that passes the API's checks, including a later rewrite.
- Commands for today's API:
  - `board list` and `board create <key> <name>`.
  - `card list [--lane <lane>]`.
  - `card add <title>` with an option for every optional card field and for the body (as text, from a file or from standard input).
  - `card move <id> <lane>`.
- Two commands on the event stream:
  - `watch` prints `card.moved` events as they arrive, optionally for one board. A dispatcher-like script can be built on it.
  - `card wait <id> <lane>` returns once the card is in that lane, optionally with a time limit.
- How it finds the server:
  - `--url`, or the setting `KABAN_URL`. Failing both, `KABAN_PORT` gives `http://127.0.0.1:<port>`, and the default is `http://127.0.0.1:4100`. So a server on another port is set once in the environment.
  - The board comes from `--board` or `KABAN_BOARD`.
  - The actor comes from `--actor` or `KABAN_ACTOR`, and every write needs one.
- Lane names are accepted in any letter case, with `_` or a space in place of `-`. So `needs_input` and `Needs input` both mean `needs-input`.
- Output and errors:
  - Readable text by default. With `--json`, exactly the API's JSON response on standard output, or one JSON object per line for `watch`.
  - Errors go to standard error, as one line, or as a JSON object with `--json`, and carry the server's `error` text (in text mode with control characters made visible).
  - Safe to script: option values are taken literally, text that starts with `-` goes after `--`, and with `--json` standard output only ever holds the API's JSON.
  - Fixed exit codes:

    | Code | Meaning |
    | --- | --- |
    | 0 | success |
    | 1 | refused |
    | 2 | usage |
    | 3 | server unreachable |
    | 4 | not found |
    | 5 | conflict |
    | 6 | unexpected answer |
    | 7 | timed out |

- Not in this change, each a later change:
  - `card show` and `card edit`. They follow the next backend slice, which adds reading one card and editing fields with a revision check.
  - An MCP server.
  - Comments, real actor identity, boards with their own lanes, and the web board's card panel.

## Capabilities

### New Capabilities

- `cli-basics`: how the client is invoked, finds the server, states the board and actor, reads lane names, prints text or JSON, reports errors, and which exit code means what.
- `cli-boards-and-cards`: the board and card commands (list and create boards; list, add and move cards) and what each sends and prints.
- `cli-events`: following the event stream (`watch`) and waiting for a card to reach a lane (`card wait`).

### Modified Capabilities

- `server-config`: one added requirement, "Start command": the server starts with `kaban-server`, and its installation provides no `kaban`. The black-box checks start the server by its documented command, so the command is now part of the contract. No existing requirement changes.

The client consumes the API as the standing specs define it (`boards`, `cards`, `card-events`, `request-safety`) and changes nothing else on the server.

## Impact

- New folder `cli/`: its own `pyproject.toml`, `uv.lock` and `.python-version` (3.14, like the server), a client core package and a command package, tests, and a saved copy of the server's OpenAPI document. No runtime dependencies beyond the Python standard library.
- `server/`: the script and distribution renamed to `kaban-server`, and the server tests that name the command updated. No behaviour change.
- This repository's `README.md`: the two server start commands (in "Running the server" and "Serving the web app") become `uv run --project server kaban-server`. A new "Command-line client" section covers the client, and a note covers uninstalling an old `kaban` tool. The in-flight change `add-web-board` names the old start command once (its design, decision 15) and is left to its planner.
- **For the verifier** (the checks repository, not edited by this change):
  - its default start command (`harness/server.py`: the docstring, `DEFAULT_CMD`, and the argument list), and the `KABAN_CMD` default and the start command named in its `README.md` (two places), become `uv run --project <KABAN_REPO>/server kaban-server`;
  - the note in `QUESTIONS.md` item 26 that quotes the old command;
  - new checks for the `cli-*` specs and the server's "Start command", with the client run as `uv run --project <KABAN_REPO>/cli kaban` by default (a new setting, for example `KABAN_CLI_CMD`, to override it).
- **For the macOS app repository's builder:** the manual step in its `README.md` that starts the server (`uv run --project server kaban`) becomes `... kaban-server`.
- **The owner's background service** starts the server by its command. It is changed by the orchestrator at the deploy that carries the rename, in the same step (see `design.md`, Migration Plan).
- `README.md` gains a "Command-line client" section: how to install it with `uv tool install`, the settings, the commands and the exit codes.
- Agents' instructions (in the owner's harness setups, outside this repo) can replace hand-written `curl` calls with `kaban`.
- Relation to the sibling change for the next backend slice: no dependency either way. This change ships first or in parallel. `card show` and `card edit` are added in a small follow-up once that slice's API is archived.

## Confirmed at review (2026-11-28)

1. **Names.** The server's command becomes `kaban-server`, and the client takes the plain name `kaban`. The short name goes to what people and agents type many times a day. The server is started by a background service and rarely typed, and "server" says what it is. The rename is cheap now, with one user. It is part of this change.
2. **Where it lives.** A separate `uv` project `cli/` with no runtime dependencies, installed with `uv tool install --editable ./cli`.
3. **Reading and editing one card.** This change ships without `card show` and `card edit`. They follow `add-card-read-and-edit`.
4. **Events.** `watch` and `card wait` are included now.
5. **The actor.** Every write states it with `--actor` or `KABAN_ACTOR`, with no default.
6. **Lane names.** Forgiving: any letter case, with `_` or space for `-`. The server judges the result.

## Remaining assumptions

Precision points settled in the plan. Correct any at approval.

1. The server's distribution is renamed to `kaban-server` along with its command; its import package stays `kaban`.
2. There is no compatibility shim for the old name. Running `kaban` with no command prints usage that names `kaban-server`, which also catches an old start line once the client is installed.
3. The address falls back to `KABAN_PORT` when `KABAN_URL` is unset, as the web tooling does.
4. The exit codes are 0 to 7 as in the `cli-basics` spec. 404 and 409 have their own codes; every other refusal is 1.
5. Text output is tab-separated and not a contract; `--json` is.
6. `watch` exits 3 on a lost connection instead of reconnecting, because the stream has no replay. `card wait` reconnects and re-checks, once it has had an answer from the server (item 10).

Added at the first amendment, after an independent code review of the build found behaviour that goes wrong when agents script the client. These were settled by the orchestrator as precision, not by the owner:

7. **Option values are literal.** The value of an option that takes a value is always taken as given, also when it starts with `-` (for example `--body "-v"` or `--body "--help"`).
8. **Positional text that starts with `-` follows `--`.** A title or other positional text that starts with `-` must come after `--` (`kaban card add -- "-WIP"`); the help text says so. Before `--`, such an argument is read as an option, so an unknown one is a usage error.
9. **With `--json`, standard output is only ever the API's JSON.** Asking for help together with `--json` is a usage error: exit 2, the error as JSON on standard error, nothing on standard output. Before this, `kaban card add "--help" --json` printed help text and exited 0 with no card created.
10. **`card wait` reports an unreachable server.** If the server cannot be reached at the start (before the client has had any answer from it), `card wait` exits 3 like every other command. It reconnects and re-checks only after it has once had an answer.
11. **Time limits are on the clock.** "No answer within 10 seconds" means the whole answer to an ordinary request: a server that keeps sending a little at a time still ends with exit 3 after 10 seconds. `--timeout` on `card wait` limits the whole call: a stream that keeps sending without the awaited event still ends with exit 7 at the limit.
12. **Text that is not valid UTF-8** in any argument, or in the path given to `--body-file`, is a usage error: exit 2 with a one-line message, never a crash and never exit 1.
13. **Control characters in text output.** In text mode (not `--json`), control characters from an answer, and the Unicode direction embedding, override and isolate characters, are written as `\uXXXX`, so that an answer cannot change the terminal's title or colours or reorder the line. This covers the server's `error` text on standard error too. `--json` output is exactly the API's JSON, unchanged.
14. **`status` in a JSON error** carries the HTTP status whenever there was an HTTP answer, also when the answer did not have the API's shape; it is `null` only when there was no answer.
15. **`NaN` and infinities** in an answer make it an unexpected answer (exit 6); they are never passed on to standard output.
16. **Kept as built:** when the card has already left the lane `card wait` waited for, the command still succeeds (exit 0) and prints the card as it is now, so the printed lane can differ from the awaited one.
17. **`--` only after the command.** A `--` that comes before the command is a usage error (exit 2, no request); the separator is only meaningful after the command and its options.
18. **A value follows its option after a space or `=`.** A short option glued to its value (`-balpha`) is not accepted and exits 2.
