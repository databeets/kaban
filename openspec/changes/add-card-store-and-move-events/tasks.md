# Tasks

A separate verifier writes the external black-box checks from the scenarios in `specs/`. They are not part of these tasks, and the builder does not write, edit or delete them. "The quality gate" below means the four commands in design decision 6, run from `server/`, all exiting 0.

## 1. Project skeleton

- [x] 1.1 Create the `uv` project in `server/` with a `src/kaban/` package, `.python-version` set to `3.14`, `requires-python = ">=3.14,<3.15"` and a `kaban` console script pointing at `kaban.__main__:main`; verify `uv sync` succeeds and `uv run python -c "import kaban"` exits 0 from `server/`
- [x] 1.2 Add the runtime dependencies (`fastapi`, `uvicorn`, `pyyaml`) and dev dependencies (`ruff`, `mypy`, `types-PyYAML`, `pytest`, `httpx`) with the constraints and the `exclude-newer` date in design decision 4; verify `uv.lock` exists and `uv tree` shows no direct dependency outside that list
- [x] 1.3 Configure ruff (format and the lint rule sets in decision 6), mypy (`strict = true` with the Pydantic plugin over `src` and `tests`) and pytest in `pyproject.toml`, with one placeholder test; verify the quality gate passes

## 2. Domain and request models

- [x] 2.1 Add `lanes.py` with the seven slugs in board order, and `models.py` with frozen `Board` and `Card` dataclasses and functions that turn them into API JSON (cards with and without `body`); verify unit tests show the exact key sets of the `boards` and `cards` specs, unset optional fields as `null`, `depends_on` as `[]` when empty, and timestamps in the form `YYYY-MM-DDTHH:MM:SSZ`
- [x] 2.2 Add the strict board-create model in `requests.py`; verify unit tests accept a valid body and refuse a key that breaks `^[a-z][a-z0-9]{1,19}$` (for example `Alpha-1`, `a`, `1abc`), a blank or multi-line name, a missing actor and an extra key
- [x] 2.3 Add the strict card-create model; verify unit tests accept a valid body with every optional field and refuse: missing, blank and multi-line title; missing or empty actor; any unknown key, including `id`, `lane` and `revision`; `impact` of 0, 4, `"2"`, `2.5` and `true`; `ai_budget_usd` of -1, `"1"` and `true`; `type` values other than `change`, `note` and `duty:<name>`; `depends_on` that is not a list of strings or repeats an id
- [x] 2.4 Add the strict move model and the `lane` query check; verify unit tests accept a valid move and refuse a missing lane, the lane `done`, and a missing or empty actor

## 3. Files and storage

- [x] 3.1 Add `frontmatter.py` to write and parse board and card files as in design decision 13; verify unit tests show a round trip for cards with no optional fields, every optional field, an empty body and a multi-line body; that titles such as `yes`, `null` and `123` stay strings; that `depends_on` is written as a block list; that every frontmatter value is a string, number or list of strings; and that no key is `tags`, `aliases` or `cssclasses`
- [x] 3.2 Add the `Store` protocol and `make_store` in `store.py`, and `MarkdownStore` in `markdown_store.py` (load at start; boards and cards saved, listed with an optional lane filter, and looked up), creating directories as needed; verify unit tests in a temporary directory show files at `boards/<board>/board.md` and `boards/<board>/cards/<id>.md`, and that a newly constructed store returns the same boards and cards
- [x] 3.3 Add `next_card_id` and the list order as in design decision 11; verify unit tests show `task-0001` on a fresh store, one counter across two boards, `task-10000` after `task-9999`, `task-0011` after `task-0002` and `task-0010` (numeric comparison), cards listed by ascending number including across the four-to-five-digit boundary, and continuation after constructing a new store on the same directory
- [x] 3.4 Make `MarkdownStore` refuse to start on a board or card file it cannot parse, without changing that file; verify a unit test shows the error and the file's bytes unchanged

## 4. Events

- [x] 4.1 Add the `Event` dataclass and its JSON form in `events.py`; verify a unit test shows exactly the eleven keys of the `card-events` spec and the key `<card>:<lane>:<revision>`
- [x] 4.2 Add `EventIdGenerator` as in design decision 12 with an injectable clock; verify unit tests with a fake clock show ids that are distinct and sort in order when the clock stands still, moves forward and moves backward
- [x] 4.3 Add `EventHub` with subscribe (optional board filter), unsubscribe and publish over per-subscriber queues; verify unit tests show that two subscribers each get every event once and in order, that a filtered subscriber gets only its board's events, and that an unsubscribed queue gets nothing

## 5. Board service (single writer)

- [x] 5.1 Add `BoardService.create_board` in `board_service.py` under the writer lock, refusing a duplicate key; verify unit tests with an in-memory `Store` show the saved board, the duplicate refusal and that no event is published
- [x] 5.2 Add `BoardService.create_card`: under the lock, check that the board exists and that every `depends_on` id exists on the same board, allocate the id only after validation, set `inbox`, revision 1 and `created` = `updated`, save, then publish one event with `from` `null`; verify unit tests with a fake clock show the card, the saved copy, the single event, and refusal (with no save and no event) for an unknown board, a missing dependency and a dependency on another board
- [x] 5.3 Add `BoardService.move_card`: report an unknown board or a card not on that board as not found; return the card unchanged for a same-lane move with no save and no event; otherwise bump revision by one, set `updated`, keep everything else, save, then publish one event with `from`; verify unit tests cover all paths and that refusals leave the store and the hub untouched, and that a card whose dependency is in `inbox` can still be moved
- [x] 5.4 Verify with a unit test that concurrent card creates on one board (20 started together with `asyncio.gather`) on a fresh store get the ids `task-0001` to `task-0020`, and that their events' ids sort in the same order as the card numbers

## 6. HTTP API, configuration and start command

- [x] 6.1 Add `config.py` reading `KABAN_DATA_DIR` (default `./data`), `KABAN_STORAGE` (default `markdown`, the only accepted value) and `KABAN_PORT` (default 4100, otherwise 1 to 65535); verify unit tests cover defaults, set values, a non-numeric port, port 0 and an unknown storage value
- [x] 6.2 Add `api.py` with `POST /api/v1/boards`, `GET /api/v1/boards`, `POST /api/v1/boards/{board}/cards`, `GET /api/v1/boards/{board}/cards` and `POST /api/v1/boards/{board}/cards/{id}/move`, plus the error handlers in design decision 3, so every refusal (validation, 404, 405, 409, malformed JSON) is `{"error": ...}` with 400, 404, 405 or 409 and never 422 or `detail`, and any path outside `/api/` answers 404 with that body (design decision 18); verify `TestClient` tests cover one success per route and each refusal in the `boards` and `cards` specs, 404 for `GET /boards` and `GET /boards/factory`, and that refused requests leave the data directory unchanged
- [x] 6.3 Make `GET /api/openapi.json` describe every route with 400, 404 and 409 error responses and no 422 entries, and keep `GET /api/docs`; verify a test parses `/api/openapi.json`, finds all six paths and no `422` response, and gets 200 from `/api/docs`
- [x] 6.4 Add `GET /api/v1/events/stream` with the optional `board` filter as in design decision 10 (404 for an unknown board, subscribe before responding, SSE framing, keep-alive comment, unsubscribe on disconnect, `Cache-Control: no-cache`); verify a test that runs uvicorn on a free port in a background thread, connects with `httpx`, creates a board and a card and moves the card, and receives the two events, correctly framed, within one second each, plus a filtered connection that receives no event from another board
- [x] 6.5 Add `__main__.py` binding `127.0.0.1` on `KABAN_PORT` with one worker, stopping cleanly on SIGTERM, and exiting with status 2 and a one-line message on bad config; verify by running the command in design decision 7 against a temporary directory and getting 200 from `GET /api/v1/boards`, by running it without `KABAN_PORT` and getting 200 on port 4100, and by running it with `KABAN_PORT=notaport` and with `KABAN_STORAGE=sqlite` and getting status 2 each time
- [x] 6.6 Add a "Running the server" section to `README.md` with the exact start command, the three settings and their defaults (port 4100), the localhost-only binding, creating the `factory` board with one `curl`, where `/api/docs` and `/api/openapi.json` are served, and the quality-gate commands; verify the documented commands work when copied as written

## 7. Integration

- [x] 7.1 Run the quality gate on the whole project; verify all four commands exit 0
- [x] 7.2 Run the README's start command on an empty directory and, with `curl` only, create board `factory`, create a card, list it, move it to `propose`, watch `GET /api/v1/events/stream?board=factory` in a second terminal, and read `boards/factory/cards/task-0001.md`; verify two events arrive (keys `task-0001:inbox:1` and `task-0001:propose:2`) and the file shows `lane: propose` and `revision: 2`
- [x] 7.3 Open `boards/factory/` as a folder in Obsidian (or, without Obsidian, check the file against design decision 13 by eye); verify the card's properties show as properties, with `depends_on` as a list and `impact` as a number

## 8. Request safety and spec gaps

- [x] 8.1 Add the pure ASGI middleware in `safety.py` with the Host check (421) as in design decision 19; verify unit tests show 421 with a JSON `error` body for a foreign host on a GET, a POST and the stream, and 200 for `127.0.0.1`, `localhost`, `LOCALHOST:4100` and `127.0.0.1:<port>`
- [x] 8.2 Add the Origin check on POST (403) to the middleware; verify unit tests show 403 for `https://evil.example`, `null` and `https://localhost:5173`, acceptance of `http://localhost:5173`, `http://127.0.0.1` and no `Origin`, and that a GET with a foreign `Origin` answers 200
- [x] 8.3 Add the content-type check on POST (415); verify unit tests show 415 for no `Content-Type`, `text/plain`, `application/x-www-form-urlencoded` and `multipart/form-data`, and acceptance of `application/json; charset=utf-8` and `Application/JSON`
- [x] 8.4 Add the 1,048,576-byte limit (413) for bodies with a `Content-Length` and for chunked bodies; verify unit tests show 413 at 1,048,577 bytes both ways and acceptance at exactly 1,048,576
- [x] 8.5 Make the handlers look up the board and card before reading the body, read and validate the body explicitly as in decision 19, keep the request schemas in `/api/openapi.json` with `openapi_extra`, and build the app with `redirect_slashes=False`; verify unit tests for each scenario of "Order of checks" in the `request-safety` spec, 404 without `Location` for `/api/v1/boards/`, and that `/api/openapi.json` still shows a request body for each POST
- [x] 8.6 Add the `Line` and `Body` string types in `text.py` and use them for every string field, and refuse a body that is not valid UTF-8; verify unit tests refuse NUL, U+0085, U+2028, U+2029, LF in a title, and a lone surrogate (`\ud800`) in any field, and accept tabs and line breaks in `body`, accents, emoji and U+200D
- [x] 8.7 Treat JSON `null` as unset for optional create fields (`depends_on` becomes `[]`) and refuse `null` for required fields; verify unit tests for the scenarios of "Null means unset" in the `cards` spec, including the absent keys in the file
- [x] 8.8 Bound each subscriber queue at 1000 and close the stream on overflow as in decision 19; verify a unit test on `EventHub` with a subscriber that never drains, and a test with real uvicorn in which one client stops reading while 20,000 cards are created, another client receives every event, every create answers 201, and the stalled client sees the stream end
- [x] 8.9 Make the move response and each listed card carry exactly the card field keys without `body`; verify unit tests compare the key sets of the create, list and move responses with the `cards` spec
- [x] 8.10 Cover the remaining scenarios added in this amendment (board timestamp form and board-create refusals; card title, actor, type, string, decimal, null, duplicate-dependency and error-body refusals; same-lane `updated`; filtered order; files without unset or reserved keys and with a numeric budget; no event on board create; ids across boards; data-directory creation and the `./data` default; ports 0 and 65536); verify each has a passing unit test
- [x] 8.11 Update every `curl` write in `README.md` to send `-H 'Content-Type: application/json'` and add a short note on the Host, Origin, content-type and size checks; verify the documented commands work when copied as written
- [x] 8.12 Run the quality gate; verify all four commands exit 0

## 9. Walkthrough fixes

- [x] 9.1 Drop a JSON `null` only for documented optional fields of a card create, and refuse any undocumented key whatever its value in board create, card create and move; verify unit tests for the three "Unknown null key" scenarios of the `cards` spec
- [x] 9.2 Make `MarkdownStore` skip and never touch files and folders whose name starts with a dot, at every level under the data directory; verify unit tests for the four scenarios of "Hidden entries are ignored" in the `card-files` spec
- [x] 9.3 Close a dropped subscriber's connection as in design decision 19 (cancel the blocked write and return mid-response); verify a test with real uvicorn showing that the server's end of a stalled connection leaves `ESTABLISHED` within one second of the drop while the client has not read, and that other subscribers keep receiving events
- [x] 9.4 Refuse a whitespace-only `actor` in board create, card create and move; verify unit tests for the three "Whitespace-only actor" scenarios
- [x] 9.5 Apply the duty-name rule (one or more characters, none with the Unicode White_Space property); verify unit tests refuse `duty:weekly review`, `duty: triage`, `duty:a\u00a0b` and `duty:`, and accept `duty:triage`
- [x] 9.6 Refuse JSON bodies with a repeated key in any object; verify unit tests for the two scenarios of "No repeated keys" in the `request-safety` spec, including a repeated key in a nested object
- [x] 9.7 Validate every field in `Board` and `Card` construction and every store-dependent rule in `BoardService`, as in design decision 21; verify a parametrised test that passes every invalid value from the request tests straight to `BoardService` and gets a refusal with no file written, and a save-then-reload test for every field at its limits
- [x] 9.8 Move the Pydantic types out of `text.py` into `requests.py`, leaving plain functions in `text.py`, and follow the import rule in design decision 5; verify a test that imports `kaban.markdown_store` and `kaban.board_service` in a fresh interpreter and finds `pydantic` absent from `sys.modules`
- [x] 9.9 Define storage names once in `store.BACKENDS` and validate `KABAN_STORAGE` against it, with any failure while building the store reported as one line and exit status 2 (design decision 22); verify unit tests and a `test_main.py` run with a store that fails to build
- [x] 9.10 Pin the writer lock with a test store whose `save` awaits; verify that 20 concurrent creates give consecutive ids with the lock and that the same test fails when the lock is replaced by a no-op
- [x] 9.11 Remove anything in code comments or `README.md` that relies on the old design wording (unbounded queues, an exact 404 message); verify by reading, and run the quality gate with all four commands exiting 0

## Workflow follow-up

- Hand the running server to the verifier's black-box checks; failures are fixed in `server/`, never in the checks.
- Archive the change once the owner has accepted the checks' results.
- Follow-up change: `add-macos-background-service` (design decision 17).
