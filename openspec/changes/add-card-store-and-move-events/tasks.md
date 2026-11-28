# Tasks

A separate verifier writes the external black-box checks from the scenarios in `specs/`. They are not part of these tasks, and the builder does not write, edit or delete them. "The quality gate" below means the four commands in design decision 6, run from `server/`, all exiting 0.

## 1. Project skeleton

- [ ] 1.1 Create the `uv` project in `server/` with a `src/kaban/` package, `.python-version` set to `3.14`, `requires-python = ">=3.14,<3.15"` and a `kaban` console script pointing at `kaban.__main__:main`; verify `uv sync` succeeds and `uv run python -c "import kaban"` exits 0 from `server/`
- [ ] 1.2 Add the runtime dependencies (`fastapi`, `uvicorn`, `pyyaml`) and dev dependencies (`ruff`, `mypy`, `types-PyYAML`, `pytest`, `httpx`) with the constraints and the `exclude-newer` date in design decision 4; verify `uv.lock` exists and `uv tree` shows no direct dependency outside that list
- [ ] 1.3 Configure ruff (format and the lint rule sets in decision 6), mypy (`strict = true` with the Pydantic plugin over `src` and `tests`) and pytest in `pyproject.toml`, with one placeholder test; verify the quality gate passes

## 2. Domain and request models

- [ ] 2.1 Add `lanes.py` with the seven slugs in board order, and `models.py` with frozen `Board` and `Card` dataclasses and functions that turn them into API JSON (cards with and without `body`); verify unit tests show the exact key sets of the `boards` and `cards` specs, unset optional fields as `null`, `depends_on` as `[]` when empty, and timestamps in the form `YYYY-MM-DDTHH:MM:SSZ`
- [ ] 2.2 Add the strict board-create model in `requests.py`; verify unit tests accept a valid body and refuse a key that breaks `^[a-z][a-z0-9]{1,19}$` (for example `Alpha-1`, `a`, `1abc`), a blank or multi-line name, a missing actor and an extra key
- [ ] 2.3 Add the strict card-create model; verify unit tests accept a valid body with every optional field and refuse: missing, blank and multi-line title; missing or empty actor; any unknown key, including `id`, `lane` and `revision`; `impact` of 0, 4, `"2"`, `2.5` and `true`; `ai_budget_usd` of -1, `"1"` and `true`; `type` values other than `change`, `note` and `duty:<name>`; `depends_on` that is not a list of strings or repeats an id
- [ ] 2.4 Add the strict move model and the `lane` query check; verify unit tests accept a valid move and refuse a missing lane, the lane `done`, and a missing or empty actor

## 3. Files and storage

- [ ] 3.1 Add `frontmatter.py` to write and parse board and card files as in design decision 13; verify unit tests show a round trip for cards with no optional fields, every optional field, an empty body and a multi-line body; that titles such as `yes`, `null` and `123` stay strings; that `depends_on` is written as a block list; that every frontmatter value is a string, number or list of strings; and that no key is `tags`, `aliases` or `cssclasses`
- [ ] 3.2 Add the `Store` protocol and `make_store` in `store.py`, and `MarkdownStore` in `markdown_store.py` (load at start; boards and cards saved, listed with an optional lane filter, and looked up), creating directories as needed; verify unit tests in a temporary directory show files at `boards/<board>/board.md` and `boards/<board>/cards/<id>.md`, and that a newly constructed store returns the same boards and cards
- [ ] 3.3 Add `next_card_id` and the list order as in design decision 11; verify unit tests show `task-0001` on a fresh store, one counter across two boards, `task-10000` after `task-9999`, `task-0011` after `task-0002` and `task-0010` (numeric comparison), cards listed by ascending number including across the four-to-five-digit boundary, and continuation after constructing a new store on the same directory
- [ ] 3.4 Make `MarkdownStore` refuse to start on a board or card file it cannot parse, without changing that file; verify a unit test shows the error and the file's bytes unchanged

## 4. Events

- [ ] 4.1 Add the `Event` dataclass and its JSON form in `events.py`; verify a unit test shows exactly the eleven keys of the `card-events` spec and the key `<card>:<lane>:<revision>`
- [ ] 4.2 Add `EventIdGenerator` as in design decision 12 with an injectable clock; verify unit tests with a fake clock show ids that are distinct and sort in order when the clock stands still, moves forward and moves backward
- [ ] 4.3 Add `EventHub` with subscribe (optional board filter), unsubscribe and publish over per-subscriber queues; verify unit tests show that two subscribers each get every event once and in order, that a filtered subscriber gets only its board's events, and that an unsubscribed queue gets nothing

## 5. Board service (single writer)

- [ ] 5.1 Add `BoardService.create_board` in `board_service.py` under the writer lock, refusing a duplicate key; verify unit tests with an in-memory `Store` show the saved board, the duplicate refusal and that no event is published
- [ ] 5.2 Add `BoardService.create_card`: under the lock, check that the board exists and that every `depends_on` id exists on the same board, allocate the id only after validation, set `inbox`, revision 1 and `created` = `updated`, save, then publish one event with `from` `null`; verify unit tests with a fake clock show the card, the saved copy, the single event, and refusal (with no save and no event) for an unknown board, a missing dependency and a dependency on another board
- [ ] 5.3 Add `BoardService.move_card`: report an unknown board or a card not on that board as not found; return the card unchanged for a same-lane move with no save and no event; otherwise bump revision by one, set `updated`, keep everything else, save, then publish one event with `from`; verify unit tests cover all paths and that refusals leave the store and the hub untouched, and that a card whose dependency is in `inbox` can still be moved
- [ ] 5.4 Verify with a unit test that concurrent card creates on one board (20 started together with `asyncio.gather`) on a fresh store get the ids `task-0001` to `task-0020`, and that their events' ids sort in the same order as the card numbers

## 6. HTTP API, configuration and start command

- [ ] 6.1 Add `config.py` reading `KABAN_DATA_DIR` (default `./data`), `KABAN_STORAGE` (default `markdown`, the only accepted value) and `KABAN_PORT` (default 4100, otherwise 1 to 65535); verify unit tests cover defaults, set values, a non-numeric port, port 0 and an unknown storage value
- [ ] 6.2 Add `api.py` with `POST /boards`, `GET /boards`, `POST /boards/{board}/cards`, `GET /boards/{board}/cards` and `POST /boards/{board}/cards/{id}/move`, plus the error handlers in design decision 3, so every refusal (validation, 404, 405, 409, malformed JSON) is `{"error": ...}` with 400, 404, 405 or 409 and never 422 or `detail`; verify `TestClient` tests cover one success per route and each refusal in the `boards` and `cards` specs, and that refused requests leave the data directory unchanged
- [ ] 6.3 Make `GET /openapi.json` describe every route with 400, 404 and 409 error responses and no 422 entries, and keep `GET /docs`; verify a test parses `/openapi.json`, finds all six paths and no `422` response, and gets 200 from `/docs`
- [ ] 6.4 Add `GET /events/stream` with the optional `board` filter as in design decision 10 (404 for an unknown board, subscribe before responding, SSE framing, keep-alive comment, unsubscribe on disconnect, `Cache-Control: no-cache`); verify a test that runs uvicorn on a free port in a background thread, connects with `httpx`, creates a board and a card and moves the card, and receives the two events, correctly framed, within one second each, plus a filtered connection that receives no event from another board
- [ ] 6.5 Add `__main__.py` binding `127.0.0.1` on `KABAN_PORT` with one worker, stopping cleanly on SIGTERM, and exiting with status 2 and a one-line message on bad config; verify by running the command in design decision 7 against a temporary directory and getting 200 from `GET /boards`, by running it without `KABAN_PORT` and getting 200 on port 4100, and by running it with `KABAN_PORT=notaport` and with `KABAN_STORAGE=sqlite` and getting status 2 each time
- [ ] 6.6 Add a "Running the server" section to `README.md` with the exact start command, the three settings and their defaults (port 4100), the localhost-only binding, creating the `factory` board with one `curl`, where `/docs` and `/openapi.json` are served, and the quality-gate commands; verify the documented commands work when copied as written

## 7. Integration

- [ ] 7.1 Run the quality gate on the whole project; verify all four commands exit 0
- [ ] 7.2 Run the README's start command on an empty directory and, with `curl` only, create board `factory`, create a card, list it, move it to `propose`, watch `GET /events/stream?board=factory` in a second terminal, and read `boards/factory/cards/task-0001.md`; verify two events arrive (keys `task-0001:inbox:1` and `task-0001:propose:2`) and the file shows `lane: propose` and `revision: 2`
- [ ] 7.3 Open `boards/factory/` as a folder in Obsidian (or, without Obsidian, check the file against design decision 13 by eye); verify the card's properties show as properties, with `depends_on` as a list and `impact` as a number

## Workflow follow-up

- Hand the running server to the verifier's black-box checks; failures are fixed in `server/`, never in the checks.
- Archive the change once the owner has accepted the checks' results.
- Follow-up change: `add-macos-background-service` (design decision 17).
