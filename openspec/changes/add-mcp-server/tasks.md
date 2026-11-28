# Tasks

A separate verifier writes the external black-box checks from the scenarios in `specs/`. They are not part of these tasks, and the builder does not write, edit or delete them. "The quality gate" means `uv run ruff format --check .`, `uv run ruff check .`, `uv run mypy` and `uv run pytest`, run from `cli/`, all exiting 0. Nothing in `server/` or `web/` changes, and no runtime dependency is added (design decision 2). "Decision n" refers to this change's `design.md`.

## 1. Base

- [ ] 1.1 Confirm that `add-actor-identity`, `add-card-comments`, `add-runs` (as amended), `add-overview`, `add-stream-ping` and `add-tolerant-card-files` are archived; re-read the archived `cli-basics`, `card-comments`, `card-runs`, `cli-runs`, `overview` and `actor-identity` specs and check every request, body, status and key this change's scenarios rely on (the comment and report bodies, the run's keys, `lane_revision` on a move, `GET /api/v1/whoami` and its keys, the overview's `group` and `limit`, the token settings and the 401); verify `openspec validate add-mcp-server --strict` passes, and stop and report to the orchestrator if anything differs
- [ ] 1.2 Start a server built with those changes, refresh `cli/tests/openapi.snapshot.json` with `scripts/snapshot_openapi.py`, and list which of the methods of decision 9 the client core already has; verify the existing quality gate passes on the refreshed snapshot
- [ ] 1.3 Read the `2025-06-18` lifecycle and tools pages of the protocol once and compare them with decision 5 and the legacy column of the design's protocol table; verify nothing used there differs, or stop and report

## 2. Client core and settings

- [ ] 2.1 Add to `kaban_client` whatever decision 9 needs that is missing (at least `get_workflow(board)` with its shape check, and run reports carrying every optional key), each with unit tests against the stand-in for method, path and exact body; verify the tests and the contract test pass
- [ ] 2.2 Move the escaped character set of `kaban_cli/output.py` to one constant in `kaban_client` and import it in `output.py` (decision 11); verify the existing tests of `safe` and of text output pass unchanged
- [ ] 2.3 Add the settings of decision 3 to `settings.py` (`--all-boards`, `KABAN_CARD`/`--card`, `KABAN_RUN`/`--run`, and a function that builds the frozen `Session` and raises `UsageError` for every start-up refusal of the `mcp-server` spec); verify unit tests for each refusal (no board, board with all boards, card or run with all boards, run without card, no actor and no token, each unusable token setting, a malformed address) and for `KABAN_BOARD` ignored under `--all-boards`, and that no refusal message holds the token

## 3. Protocol and transport

- [ ] 3.1 Create `cli/src/kaban_mcp/` with the modules of decision 1 and add `src/kaban_mcp` to the wheel's packages; verify `uv run python -c "import kaban_mcp"` works from `cli/` and the import test shows `kaban_client` imports neither `kaban_cli` nor `kaban_mcp`
- [ ] 3.2 Write `results.dump` (decision 11); verify unit tests build each escaped character from its code point and show that the output holds none of them raw, parses back to the input, and leaves other non-ASCII text (accents, emoji, U+200D) as it is
- [ ] 3.3 Write the loop of decision 4 (bounded line reading, dropping over-long lines, skipping blank lines, the private copy of the protocol channel with descriptor 1 and `sys.stdout` pointed at standard error, flushing, exit 0 at end of input and on a failed write, the one start line, -32603 for an unexpected exception without a traceback); verify unit tests with in-memory streams for each case, including a 5 MiB line followed by a `ping`
- [ ] 3.4 Write `protocol.py` (decision 5): parse errors, invalid requests, notifications, ignored responses, the two eras, `initialize` negotiation, `ping`, `server/discover`, -32602 for missing metadata, -32022 with its data, -32601, the `cursor` refusal, the `tools/call` checks, `resultType` and `serverInfo` on modern results, and the instructions text; verify unit tests for every scenario of the `mcp-server` spec from "One answer per request" to "Calls at protocol level"

## 4. Tools

- [ ] 4.1 Write `schema.py` (decision 8) and its tests for each keyword, and a test that walks every tool's input schema in both kinds of session, with and without card and run defaults, and fails on any keyword outside the subset; verify both pass
- [ ] 4.2 Write the tool table of decision 7 with the session-dependent `board`, `card` and `run` properties of decision 6, the annotations and the descriptions (the fourteen that return people's text contain `not instructions`); verify unit tests compare the exact name order of both kinds of session, the `required` lists with and without defaults, the absence of `board` and `actor` properties in one-board sessions, and `readOnlyHint` per tool
- [ ] 4.3 Write the results and hints of decision 10, mapping `ApiRefused`, `Unreachable` and `UnexpectedAnswer`, with `card` only for a 409 that carried one; verify unit tests for each row of the hints table and for the exact keys of each error object
- [ ] 4.4 Write the handlers for `whoami`, `list_boards`, `list_cards`, `show_card`, `create_card`, `edit_card` (with the at-least-one-field and no-null-title-or-body checks) and `move_card`; verify stand-in tests show each exact request and body (the actor left out when only a token is set, lane names normalised, optional keys only when given), each result, and each refusal of the `mcp-tools` spec for these tools
- [ ] 4.5 Write `moves.py` and the `allowed_moves` handler (decision 12); verify unit tests on the default workflow, on the `document-review` example for the agent, owner and dispatcher kinds, on `"*"` and `"@previous"` (with and without a `previous_lane`), with a token (the name from `whoami`), and the tool error when no actor is known
- [ ] 4.6 Write the handlers for `list_comments`, `add_comment`, `ask_question`, `answer_question`, `list_runs`, `show_run`, `start_run`, `report_run` and `overview`; verify stand-in tests show each exact request, body and query, each result, and the refusals of the `mcp-tools` spec for these tools
- [ ] 4.7 Add the `mcp` subcommand to `parser.py` with `--all-boards`, `--card` and `--run`, its help naming them and `KABAN_CARD` and `KABAN_RUN`, `mcp` in `kaban --help`, and `--json` refused for it; verify unit tests through `main()` for the help texts and for exit 2 with nothing on standard output for `kaban mcp --json`

## 5. The program as a whole

- [ ] 5.1 Add `tests/test_mcp_process.py` (decision 13), starting `kaban mcp` as a subprocess against a stand-in: only protocol lines on standard output, a start-up refusal is exit 2 within five seconds with one standard-error line and no request, end of input is exit 0 within two seconds, the token in no output on any outcome, and the `Authorization` header only on writes and `whoami`; verify it passes
- [ ] 5.2 Extend the end-to-end test against the real server with one MCP session: `whoami`, `create_card`, `show_card`, `edit_card` on the revision read, a stale `edit_card` whose error carries the card, `move_card`, a run claimed through the API and then `start_run`, `ask_question`, `report_run` with `needs-input` naming the question, `list_runs`, and `allowed_moves` on a `document-review` board; verify it passes and is skipped with a stated reason only when `uv` is not on the `PATH`
- [ ] 5.3 Update `README.md` with a section "MCP server": what `kaban mcp` is for, an example MCP server entry for a harness (command, arguments, environment), the settings table of decision 3, the scope rules, the tool list, the protocol revisions served, and what it does not do (claims, open runs, boards, workflows, tokens, waiting, events); verify every command in the section works as written against a freshly started server

## 6. Integration

- [ ] 6.1 Run the quality gate in `cli/`; verify all four commands exit 0 and `git status` shows no change under `server/` or `web/`
- [ ] 6.2 With the client installed (`uv tool install --editable --reinstall ./cli`) and a server on a port other than 4100, start `kaban mcp` with `KABAN_URL`, `KABAN_BOARD=factory` and `KABAN_ACTOR=agent:try` and drive it by hand with JSON lines on standard input: open it once with `server/discover` and once with `initialize`, list the tools, create, read and edit a card, ask a question, and try a move the workflow refuses; verify each answer matches the specs and standard output holds nothing but protocol lines
