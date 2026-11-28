# Tasks

A separate verifier writes the external black-box checks from the scenarios in `specs/`. They are not part of these tasks, and the builder does not write, edit or delete them. "The quality gate" means `uv run ruff format --check .`, `uv run ruff check .`, `uv run mypy` and `uv run pytest`, run from `cli/`, all exiting 0. In `server/` only the command and distribution are renamed (group 1); nothing in `web/` changes. No runtime dependency is added (design decision 2). The other repositories' updates (proposal, Impact) are not tasks here.

## 1. Rename the server's command

- [ ] 1.1 In `server/pyproject.toml`, rename the distribution to `kaban-server` and the console script to `kaban-server = "kaban.__main__:main"`, keeping the import package `kaban`; run `uv lock`; verify from the repository root that `uv run --project server kaban-server` with a temporary `KABAN_DATA_DIR` answers `GET /api/v1/boards` with 200, that `server/.venv/bin` holds `kaban-server` and no `kaban`, and that `uv run --project server kaban` (with no client installed) exits non-zero without listening
- [ ] 1.2 Update any server test or document under `server/` that names the `kaban` command (the existing tests start the server with `python -m kaban`, which stays valid because the import package keeps its name), and add a test that reads `server/pyproject.toml` and fails unless `[project.scripts]` is exactly `{kaban-server}`; verify the server's quality gate passes from `server/`
- [ ] 1.3 Change both start commands in `README.md` ("Running the server" and "Serving the web app") to `uv run --project server kaban-server`, and add a line saying the command was renamed from `kaban`; verify `grep -n "project server kaban$\|project server kaban " README.md` finds nothing and the two commands work when copied as written

## 2. Project skeleton

- [ ] 2.1 Create the `uv` project in `cli/` as in design decision 1: `.python-version` 3.14, `requires-python = ">=3.14,<3.15"`, hatchling, packages `src/kaban_client` and `src/kaban_cli`, distribution `kaban-cli`, console script `kaban = "kaban_cli.__main__:main"`, no runtime dependencies, and dev dependencies `ruff`, `mypy`, `pytest` with the server's constraints and `exclude-newer` rule; verify `uv sync` succeeds, `uv run --project cli kaban --help` exits 0 from the repository root, and `uv tree` shows no runtime dependency
- [ ] 2.2 Configure ruff, mypy (`strict = true` over `src` and `tests`) and pytest as in `server/pyproject.toml`, with one placeholder test and a test that reads `cli/pyproject.toml` and fails unless `[project.scripts]` is exactly `{kaban}`; verify the quality gate passes
- [ ] 2.3 Add a test that fails if any module under `src/` imports `kaban` (the server package), `fastapi`, `starlette`, `uvicorn`, `pydantic` or `httpx`, or if `kaban_client` imports `kaban_cli`; verify it passes

## 3. Client core

- [ ] 3.1 Add `errors.py` and the HTTP layer of `client.py` (one opener with no proxies and no redirects, JSON requests with the headers of decision 2, 10-second timeout, status-to-error mapping, and the shape check of decision 5); verify unit tests against a local `http.server` stand-in show: success bodies parsed; `ApiRefused` with status and the server's text for 400, 404, 409 and 421; `UnexpectedAnswer` for 500, a 302 (not followed), HTML, and JSON of the wrong shape; `Unreachable` naming the address for a closed port and for a stand-in that never answers (within 15 seconds); and that the request sent has `Content-Type: application/json`, no `Origin`, and arrives directly while `HTTP_PROXY` and `ALL_PROXY` name a closed port
- [ ] 3.2 Add `list_boards`, `create_board`, `list_cards(board, lane)`, `create_card(board, fields)` and `move_card(board, id, lane, actor)`; verify unit tests against the stand-in show each method's method, path, query and JSON body, including that unset fields are not sent and that text is sent byte-for-byte (accents, emoji, a tab and CRLF in a body)
- [ ] 3.3 Add `lanes.py` with `normalise_lane`; verify unit tests map `needs_input`, `Needs input`, `NEEDS-INPUT` and `Needs_Input` to `needs-input`, leave `propose` unchanged, and leave `done` as `done`
- [ ] 3.4 Add `stream.py` and `open_stream(board)`; verify unit tests feed it SSE text with comment lines, a multi-line `data:`, an event of another type and two `card.moved` messages, and get exactly the two event objects in order; and that a stand-in that stops sending makes it raise `Unreachable` after the read timeout (shortened in the test)

## 4. Command line

- [ ] 4.1 Add `settings.py` with the order of design decision 3 and the address check; verify unit tests cover `--url` over `KABAN_URL` over `KABAN_PORT` over the default, the accepted address forms (with and without port and trailing slash, `https`), the refused ones (`ftp://`, no scheme, a path), board and actor from flag and environment, and an empty actor
- [ ] 4.2 Add the no-command usage message (it names every command and says a server is started with `kaban-server`), `output.py` and the exit-code mapping in `__main__.py` (decision 5); verify unit tests show text and JSON forms for each command's result, errors on standard error as one text line or one JSON object with `status` (a number or `null`), nothing on standard output on failure, and each error type giving its exit code
- [ ] 4.3 Add `board list` and `board create` in `commands.py`; verify unit tests through `main()` against the stand-in show the spec's text output (sorted by key, nothing for no boards), JSON passthrough, exit 2 for a missing name or actor with no request made, and exit 5 for a 409
- [ ] 4.4 Add `card list` and `card move`; verify unit tests through `main()` show the text lines in the API's order, the lane normalised in both commands, exit 2 without a board, and exit 4 for a 404
- [ ] 4.5 Add `card add` with every field option, repeated `--depends-on`, integer and number parsing, and `--body`/`--body-file` (including `-` for standard input); verify unit tests through `main()` show the body sent for every option, exit 2 with no request for `--impact two`, `--impact 2.5`, `--ai-budget-usd cheap`, both body options, a missing file and a file holding `FF FE`, and text output starting with the new id

## 5. Events

- [ ] 5.1 Add `watch` (filter from `--board`/`KABAN_BOARD`, `--all-boards`, one flushed line per event, exit 0 on SIGINT, exit 3 when the stream ends, exit 4 for an unknown board); verify unit tests with a stand-in stream show the text and JSON lines, and a test running the command as a subprocess with its output on a pipe receives a line before the stand-in sends its next message
- [ ] 5.2 Add `card wait` in `wait.py` with the steps of design decision 6 and `--timeout`; verify unit tests with a stand-in cover: already in the lane, an event for another card, then the right one; a disconnect followed by a list that shows the card already moved; exit 4 for an unknown card or board; exit 1 for a refused lane; exit 7 at the deadline with nothing printed; and exit 2 for `--timeout 0`, `-1` and `soon`

## 6. Keeping in step with the API

- [ ] 6.1 Add `scripts/snapshot_openapi.py` and save `tests/openapi.snapshot.json` from a running server; verify the script writes the file and exits 0 with a server running, and exits non-zero with a one-line message without one
- [ ] 6.2 Add the contract tests of design decision 7 over the snapshot; verify they pass, and fail when a copy of the snapshot has an extra create-card property or a renamed path (checked once by hand, then reverted)
- [ ] 6.3 Add the end-to-end test that starts the real server with `uv run --project ../server kaban-server` on a free port and a temporary data directory, and runs through `main()`: board create, board list, card add with every option, card list with a lane, card move with `needs_input`, `watch` receiving that move, and `card wait` for a lane the card reaches; verify it passes, and that it is skipped with a stated reason only when `uv` is not on the `PATH`

## 7. Documentation

- [ ] 7.1 Add a "Command-line client" section to `README.md`: `uv tool install --editable ./cli` and `uv run --project cli kaban`, the settings table of design decision 3, the commands with one example each, `--json`, the exit codes, a note that agents should use `--json` and `--timeout`, and the steps for a machine that had the server installed as a `uv` tool before the rename (`uv tool uninstall kaban`, then check `uv tool list` and `command -v kaban`); verify every example works when copied as written against a freshly started server
- [ ] 7.2 Update the README's "Planned layout" with `cli/`; verify the section lists `server/`, `web/`, `cli/` and `design/`

## 8. Integration

- [ ] 8.1 Run the quality gate in `cli/` and the server's quality gate in `server/`; verify all eight commands exit 0 and that `git status` shows no change under `web/` and, under `server/`, only the rename of group 1
- [ ] 8.2 Install with `uv tool install --editable ./cli`, start a server with `uv run --project server kaban-server` on a port other than 4100, check that `uv run --project server kaban` now runs the client and exits 2 naming `kaban-server`, set only `KABAN_URL`, `KABAN_ACTOR=owner` and `KABAN_BOARD=factory`, and with `kaban` alone create board `factory`, add a card, move it to `needs_input`, watch the move arrive in a second terminal, and wait for it to reach `needs-input`; verify each step's output and exit code match the specs
