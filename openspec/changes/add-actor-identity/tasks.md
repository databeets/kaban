# Tasks

The black-box checks are written by a separate verifier from the delta specs. The builder does not write, edit or delete them. "The server gate", "the client gate" and "the web gate" are the commands of design decision 12, run from `server/`, `cli/` and `web/`, each exiting 0. This change is built after `add-card-read-and-edit`, `add-command-line-client`, `add-cli-card-show-and-edit`, `add-board-workflows` and `add-web-card-panel` are archived; start from that code. Before starting, re-check each MODIFIED requirement of this change against the archived spec it modifies; a difference other than this change's own edits goes back to the planner. No dependency is added in any project (design decision 11). The builder's existing tests must pass unmodified. A test that has to change is a sign that behaviour changed with identity off, and goes back to the planner.

## 1. Server: tokens and the tokens file

- [x] 1.1 Add `server/src/kaban/tokens.py` with the token form pattern, `new_token()`, `token_hash(token)`, `new_id(existing)` and an `Entry` value (design decision 2). It imports nothing from the web layer. Verify unit tests show: tokens match `^kaban_[0-9a-f]{64}$` and 1,000 are all distinct; the hash equals `hashlib.sha256` of the UTF-8 text in lowercase hex; ids match `^[0-9a-f]{8}$` and a colliding draw is drawn again.
- [x] 1.2 Add `read_tokens_file(path)` as in design decision 3, raising `TokensFileError` with the file named. Use `O_NOFOLLOW`, `fstat` with `st_mode & 0o077 == 0`, the 1 MiB limit, a duplicate-key-refusing JSON hook, and every validation rule. Verify unit tests, one refused case per rule, each message naming the file and none holding a value from it:
  - a missing file, a folder, a symbolic link, mode 640, 604, 602 and 000;
  - invalid JSON and a repeated key;
  - `version` 2 and `true`, and an unknown key at each level;
  - a bad `id`, a repeated `id`, a bad `actor` (empty, line feed), a bad `created`, and a short, upper-case or repeated `sha256`.
- [x] 1.3 Add `write_tokens_file(path, entries)`: a temporary file created with `O_CREAT | O_EXCL` and mode 600 in the same folder, `fsync`, `os.replace`, then `fsync` of the folder, and removal of stray `.tokens-*.tmp` files. Verify unit tests show: a written file reads back equal; mode 600 on a new file and on a replaced one; and a write into a missing folder raises without creating it.
- [x] 1.4 Add `find_actor(entries, token)`: it hashes once, compares with every entry using `hmac.compare_digest` without stopping early, and returns the actor or `None`. Verify unit tests for a match, no match, a token one character off, and two entries for one actor.
- [x] 1.5 Review fix (item 3): open the tokens file with `O_NONBLOCK`, so a named pipe, a device or a folder at the path is refused at once (the start exits 2, a write gets 503, reads go on) instead of blocking the event loop. Verified by unit tests and subprocess tests with a real FIFO at start and while running, a device, a folder and a symbolic link, each within 5 seconds.
- [x] 1.6 Review fix (item 4): judge "inside the data directory or the web folder" by folder identity (device and inode up the tokens file's real path), and refuse a tokens file with more than one hard link at start and while running. Verified by tests with the data directory spelled in another letter case, a symbolic-link alias, a hard link into the web folder before the start (exit 2) and one made while running (503, then 201 once removed).

## 2. Server: identity on writes

- [x] 2.1 Add `KABAN_TOKENS_FILE` to `config.py` (unset means off, empty means a configuration error, relative paths resolved against the working directory). In `__main__.py`, after the web app folder check, read the file once and refuse a file inside the data directory or the web app folder, all through `_fail` with exit 2. Verify `test_main.py` subprocess tests that the server exits 2 without listening, naming the setting or file on standard error, for each scenario of `server-config` "Invalid tokens file stops the start" and "Tokens file apart from the data and the web app". Verify also that it starts for "Tokens file beside the data directory" and "Tokens file without tokens", and that no file's bytes or mode changed.
- [x] 2.2 Add the token check to `safety.py`, after the Origin check and before the content-type check, for POST, PATCH and PUT in the API space only (design decision 4). Answer 401 with the fixed body and `WWW-Authenticate: Bearer realm="kaban"`, or 503 with its fixed body, and put the actor in `scope["state"]`. With identity off the step does nothing. Verify unit tests for:
  - every scenario of `actor-identity` "Writes need a valid token", "One answer for every refused token", "How a token is sent", "Writes outside the API are unchanged" and "Reads stay open";
  - the new scenarios of `request-safety` "Order of checks";
  - a write with any `Authorization` header passing unchanged with identity off.
- [x] 2.3 Make `actor` optional (`str | None`, `null` as unset, text rules unchanged) in every write request model. Add `ActorClaim` with `resolve()` (the table in design decision 4) and `ActorMismatchError`, and pass a claim into every write method of `BoardService`, resolved after the method's existing 400 checks and before the workflow's rules. Map `ActorMismatchError` to 403 in `api.py`. Verify:
  - unit tests for each row of the table;
  - that with identity off every existing "missing actor" and "replacement body without an actor" test still answers 400 unmodified;
  - `TestClient` tests for every scenario of "The write is made as the token's actor" and "A named actor must be the token's actor".
- [x] 2.4 Add a test that walks every route of the app whose method is POST, PATCH or PUT and that sends each one, with identity on, a request without a token (401) and a request with the dispatcher's token and `"actor": "owner"` on an existing board and card (403). A route added later without the check then fails this test. Verify it passes and lists at least board create, card create, move, edit and workflow replacement.
- [x] 2.5 Verify, with `TestClient` and identity on, that events and the workflow use the resolved name: every scenario of "The workflow judges the token's actor", the changed `board-workflows` "Actor kinds" scenario "The token's name decides the kind", and that `card.moved`, `card.updated` and `workflow.replaced` carry the token's actor when the body has none.
- [x] 2.6 Make the safety layer refuse writes with 503 when the tokens file cannot be read, without stopping the server, and log one line naming the file and the reason. Verify unit tests for each scenario of "Tokens file unusable while running", including that a fixed file is used at the next write.
- [x] 2.7 Add the logging of design decision 6:
  - the start line;
  - one line per 401 with the reason, method and path, without the query;
  - the redaction filter on the `uvicorn`, `uvicorn.error`, `uvicorn.access` and `kaban` loggers, installed whether identity is on or off.

  Verify a subprocess test that captures the server's standard output and standard error across the scenarios of "Tokens are never shown" and "Token-shaped text is kept out of the log", and finds no token or 64-hex run in them.
- [x] 2.8 Add 401, 403 and 503 to the OpenAPI error responses of every write operation, and a `bearer` HTTP security scheme declared on write operations through the document only (design decision 5). Verify a test that `/api/openapi.json` shows the scheme, the three responses on card create, move, edit, board create and workflow replacement, and `actor` as not required. Then run the server gate.
- [x] 2.9 Review fix (item 2): redaction decides on percent-decoded text but writes the original text with the matching span hidden, and every log line escapes control characters, line breaks, escape bytes and direction characters in request text; the 401 line logs the path as sent. Verified by unit tests with an encoded and a raw line break and ESC in a query, a path, the 401 line, the access line and a traceback, and a subprocess test with the reviewed requests (`?q=x%0Aforged-line%1B%5B31m`, in a path segment, beside a token encoded in full).
- [x] 2.10 Review fix (item 5): every `BoardService` write takes an `ActorClaim` only (a plain name is a `TypeError` and a type error); `ActorClaim.unproven(name)` is the one way to name an actor without proof, used by the identity-off path and by tests. The tests that call the service directly now pass claims. Verified by the server gate.
- [x] 2.11 Review round 2 (item 4): a test that every `BoardService` write refuses a plain string as its actor with `TypeError`, writing nothing and emitting no event.

## 3. Server: the token commands

- [x] 3.1 In `__main__.main()`, dispatch on `sys.argv[1:]`: empty serves; `token add|list|remove` runs `token_commands.py`; anything else prints one usage line on standard error and exits 2 (design decision 7). Verify subprocess tests for every scenario of the changed `server-config` "Start command" and of "Arguments of the server command", including that nothing listens on the port after `token list`, `serve` and `token frobnicate`.
- [x] 3.2 Add `token add <actor>`, `token list` and `token remove <id>` as in the `access-tokens` spec and design decision 7. Verify subprocess tests for every scenario of:
  - "Token form", "Add a token", "Tokens file format", "New tokens file is private" and "Actor of a new token";
  - "Several tokens for one actor", "List tokens" and "Remove a token";
  - "Token commands need the setting" and "Token commands refuse an unusable file".

  Verify also that standard output of `add` is exactly the token and a line feed.
- [x] 3.3 Verify a subprocess test with a running server for both scenarios of "Changes apply without a restart", and for "A file written by hand is accepted" with a hash the test computes for a made-up token.
- [x] 3.4 Add an "Actor identity" section to `README.md`:
  - what it is for, and that reads stay open and why;
  - what a program running as the owner can still do (design, Risks, item 1);
  - `KABAN_TOKENS_FILE`, a private folder created with mode 700, the three `kaban-server token` commands with a made-up example token, and saving a new token to a file with `>`;
  - the status codes 401, 403 and 503 and their place in the order of checks, and that `actor` is optional with identity on;
  - switching on and off, following the design's Migration Plan.

  Add `KABAN_TOKENS_FILE` to the settings table, and the token step to the order of checks line. Verify that every documented command works when copied as written, then run the server gate.
- [x] 3.5 Review fix (item 6): `token add` and `token remove` hold an `flock` on `tokens.json.lock` beside the file for their whole read and write, and stray temporary files are removed only under it; a token is printed only once stored. Verified by a subprocess test with twelve concurrent `token add` commands: all exit 0, the file holds twelve entries, and every printed token works against a running server.
- [x] 3.6 Review fix (item 7): a token's actor is at most 100 code points (in `token add` and in the file), and every line the token commands write escapes control and direction characters as the client does. Verified by tests for 100 and 101 code points and for a name with a direction override and an isolate in `add`, `list` and `remove`.
- [x] 3.7 Review fix (item 10): README: the token file made private from the start with `(umask 077; ...)`, `KABAN_TOKEN_FILE` preferred and no real token in an `export` line, the board opened at `127.0.0.1` with a token, the corrected sentence on what the Host and Origin checks stop, and that any token may create a board and be named its owner. Verified by running the documented command and checking the file's mode.
- [x] 3.8 Review round 2 (item 1): a lock file that cannot be locked (a named pipe, a file system without `flock`) is one line on standard error naming it by its path, exit 2, nothing on standard output and nothing written. Verified by a unit test and a subprocess test with a named pipe at `tokens.json.lock`, for `add` and `remove`.
- [x] 3.9 Review round 2 (item 2): `token add` and `token remove` take the lock without blocking, retrying for at most 10 seconds, then exit 2 with one line and nothing written; the README says so, and that the lock file holds no data, and that HTTPS to `localhost` is not pinned to `127.0.0.1`. Verified by a unit test with a short wait, a subprocess test against a lock the test holds (exit 2 after 10 seconds, file unchanged), and the twelve concurrent adds, which still all succeed.

## 4. Command-line client

- [x] 4.1 Add `token_from(env)` to `settings.py` (design decision 8): `KABAN_TOKEN`, else `KABAN_TOKEN_FILE` with one trailing line break removed; an empty value counts as unset; both set, an unreadable file or a bad form is a `UsageError` that never holds the value. Call it for write commands only. Verify unit tests for every scenario of "Access token setting" and "Unusable token setting", including that `board list` with `KABAN_TOKEN=nonsense` exits 0.
- [x] 4.2 Refuse a token with an `http://` address whose host is not `127.0.0.1`, `localhost` or `[::1]`, before any request. Verify unit tests for both scenarios of "No token in clear text to another host", and that `https://kaban.example` is allowed.
- [x] 4.3 Give `kaban_client.Client` an optional `token`, and add the header in `_call` for POST, PATCH and PUT only. Verify stand-in tests that a move, an add, a board create and the `PATCH` of `card edit` carry `Authorization: Bearer <token>`, and that the `GET` of `card edit --latest`, `card list`, `card show` and the stream of `watch` and `card wait` carry none.
- [x] 4.4 Make the actor optional when a token is set, and leave `actor` out of the body when none is given. Verify stand-in tests for every scenario of "A token stands in for the actor", including the exact body `{"lane": "propose"}`, and that without a token every existing actor test passes unmodified.
- [x] 4.5 Add the 401 hint of design decision 8 in text mode, keeping the JSON error object unchanged. Verify tests for every scenario of "Refused access token". Verify also a test that, for each exit path of a write command with a token set (success, 401, 403, 404, 409, unreachable, usage error, with and without `--json`), neither output stream contains the token or its 64 hexadecimal characters ("The token is never printed").
- [x] 4.6 Add the "Settings" paragraph to `kaban --help`, refresh `cli/tests/openapi.snapshot.json` from a server built with groups 2 and 3, and extend the contract test to the optional `actor`. Add `KABAN_TOKEN` and `KABAN_TOKEN_FILE` to the README's "Command-line client" section, with a made-up token and advice to keep the file private. Verify "Help names the settings" in a test, then run the client gate.
- [x] 4.7 Review fix (item 1): the client sends a token over plain `http://` only to `127.0.0.1` and `localhost`, connects to `127.0.0.1` for `localhost` (the `Host` header as written), and refuses `[::1]` with exit 2; the page takes, keeps and sends a token only at `127.0.0.1` or over HTTPS, and elsewhere its dialog offers only a link to the same page at `127.0.0.1`, focused. Verified by client tests with a listener on `[::1]` at the stand-in's port that receives nothing, and page tests at `localhost` (no header, storage not read, no `Token` field or `Save token`, the exact link).

## 5. Web board

- [x] 5.1 Add `web/src/api/token.ts` (design decision 9). It keeps the token under `kaban.accessToken`, with every storage access in `try`/`catch`, an in-memory fallback, and `storageWorks()`. Verify unit tests for save, read, forget and replace, and for storage that throws on every call.
- [x] 5.2 In `web/src/api/client.ts`, add `Authorization: Bearer <token>` to POST, PATCH and PUT when a token is held, and none to reads. Raise `AccessTokenRefused { hadToken }`, a subclass of the existing refusal error, for a 401. Verify unit tests with a mocked `fetch` for the header on a move, a create, an edit and a board create; no header on board, card and card-list reads; and both values of `hadToken`.
- [x] 5.3 Add `AccessTokenDialog`: the password field `Token` with autocomplete and spellcheck off, `Save token`, `Cancel`, and, when a token is saved, the saved text and `Forget token`. Saving trims the text and checks the token form, showing the message at the field. Add the storage note, focus trapping and the return of focus. Verify component tests for every scenario of "Saving a token", "The saved token is never shown" and "Replace or forget the token", and for the storage note.
- [x] 5.4 Wire the shell: on `AccessTokenRefused`, after the caller's usual undo, add the notice and open the dialog. Show the top bar's `Access token` control once a token is held or a 401 has been seen. Verify tests for every scenario of "Nothing new without identity", "Asked for when a write is refused", "The token is sent on writes only", "Remembered in this browser" and "A saved token refused", and that a card's undo after a 401 behaves as after any other refusal.
- [x] 5.5 Add the dialog's colour pairs to `check:contrast`. Refresh `src/api/openapi.snapshot.json` with `npm run api:snapshot` against a server built with groups 2 and 3, and make the contract test accept the optional `actor` while `types.ts` keeps sending it. Add a short paragraph on the web board's token to the README's "Web app" section. Verify that the preview server (`npm run build && npm run preview`) reports no content security policy violation while the dialog is opened, used and closed, then run the web gate.
- [x] 5.6 Review fix (item 8): the identity-on API description is saved from a server with identity on (`openapi.identity.snapshot.json`, in the web project and the client) and the contract tests read it. Verified by the web and client contract tests.
- [x] 5.7 Review fix (item 9): whether the token is "saved in this browser" is decided by writing a probe key to local storage and removing it; where the write throws, the dialog says before saving that the token will not be remembered, and after saving says it is kept for this page only. Verified by unit and page tests with storage that reads but refuses writes.
- [x] 5.8 Review round 2 (item 3): while the token dialog is open, everything behind it is inert, the card panel's root included, and the panel's Escape handling does nothing; Escape closes the dialog only, from the dialog and from a notice's control. Verified by page tests over an open panel (every panel control under `inert`, Tab kept in the dialog, Escape from the dialog and from a notice leaving the panel open with its draft) and in headless Chrome (a panel control cannot take the focus).

## 6. Integration

- [x] 6.1 With identity off, run the server gate, the client gate and the web gate on the finished tree. Start the server on a copy of a data directory written before this change. Verify that the existing tests pass unmodified, that a `curl` create and move with `"actor": "owner"` and no header behave as before, and that the card files are byte-for-byte unchanged apart from the moved card.
- [x] 6.2 With identity on, run a server with `KABAN_WEB_DIR=web/dist` and a tokens file outside the data directory holding tokens for `owner` and `dispatcher`, and create board `docs` with the `document-review` example with the owner's token. Then:
  - with `curl`, try the dispatcher's token on `awaiting-decision` to `decided`, with `"actor": "owner"` and without an actor (both 403);
  - make the same move with the owner's token (200);
  - walk a card with `kaban` using `KABAN_TOKEN_FILE`;
  - in a browser, make a change, enter the owner's web token in the dialog, repeat the change, reload, and forget the token;
  - remove the dispatcher's token while the server runs and see its next write refused.

  Verify each outcome, that the events carry `owner` and `dispatcher` as expected, and that `grep` finds no token in the server's captured output or in the data directory.

## Workflow follow-up

- Hand the running server to the verifier's black-box checks. They need a way to start the server with `KABAN_TOKENS_FILE` and to run `kaban-server token` with the same environment, and a browser session for `web-access-token`.
- At archive, update the Purpose of `openspec/specs/request-safety/spec.md`: it says the server "has no authentication", which is no longer true with identity on.
- Switching identity on for the owner's own server is his step, following the design's Migration Plan. It is not part of this change.
- Archive the change once the owner has accepted the checks' results.
