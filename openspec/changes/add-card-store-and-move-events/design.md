# Design

## Context

See `proposal.md` for why and what, and the five specs for behaviour. The repo has no code yet. The owner chose Python managed with `uv` for now, and a rewrite in Go later is possible. He reads Python best and will review this slice line by line, so the code must be plain and easy to verify by behaviour. Users are the owner and perhaps other developers later, on their own machines. Planned later in the same process: an MCP server over the same operations. Planned later in the repo: a web frontend in `web/` (probably a single-page app in a WebView inside a macOS app).

## Goals / Non-Goals

**Goals:**

- Meet every scenario in the specs with the smallest amount of plain, typed Python.
- Keep the HTTP API, the event shape and the file formats free of anything Python-specific, so another implementation could replace this one and pass the same checks.
- Keep storage behind one interface, chosen by `KABAN_STORAGE`, so a database can replace the files later without touching the HTTP layer.
- Serve a machine-readable description of the API for the later web app, for a possible rewrite, and for an owner who checks behaviour in a browser.
- Leave room for an MCP server and a Jira sync without building either.

**Non-Goals:**

- Anything a later slice replaces (see decision 15).
- Performance beyond one owner and a few agents: tens of cards per minute, a handful of stream subscribers.
- More than one server process on one data directory.
- Running as a background service (see decision 17).

## Decisions

### 1. The contract boundary

The contract is what an outside client, or a person with a text editor or Obsidian, can see. A rewrite in Go must keep these unchanged:

- The HTTP API: paths, methods, request and response JSON keys and types, status codes, and the `{"error": "..."}` body on every refusal.
- The event: its eleven keys and their types, the `<card>:<lane>:<revision>` key, and the SSE framing (`event: card.moved`, `id:`, one JSON object in `data:`, an opening comment line right after the headers, optional further comment lines).
- Event ids: opaque strings that sort in emission order. The format in decision 12 is not part of the contract.
- The files: `<data>/boards/<board>/board.md` and `<data>/boards/<board>/cards/<id>.md`, the `---` delimiters, the key sets, the YAML scalar types, block-style lists, and the body after the frontmatter.
- Timestamps: exactly `YYYY-MM-DDTHH:MM:SSZ`, UTC.
- Base path: every endpoint under `/api/v1`; every path outside `/api/` reserved for the web app and answering 404 with the JSON error body (decision 18).
- Ids: board keys `^[a-z][a-z0-9]{1,19}$`; card ids `^[a-z]{4}-[0-9]{4,}$`, which today are always `task-NNNN` from one server-wide counter (decision 11).
- Configuration: `KABAN_DATA_DIR`, `KABAN_STORAGE` (accepted value `markdown`), `KABAN_PORT` (default 4100), and binding to `127.0.0.1`.
- Order: cards listed by ascending card number.
- Request safety: the checks and statuses of decision 19 (421, 403, 415, 413), their order, the character rules, the 1000-event subscriber cap, and no redirects.

A rewrite may change freely: the module structure, the storage interface, the concurrency model, the event id format (as long as ids are unique and sort), key order and quoting style inside the YAML, whitespace around the body, keep-alive timing, the wording of error messages, the start command, and the generated API description pages (decision 3).

Nothing in the contract may expose Python: no exception names or tracebacks in error bodies, no `!!python/...` YAML tags, and no framework-default error shapes such as FastAPI's 422 with a `detail` list.

### 2. Python 3.14, pinned through `uv`

`.python-version` holds `3.14` and `pyproject.toml` says `requires-python = ">=3.14,<3.15"`. Checked on the package index on 2026-11-27: every dependency below declares 3.14 support; `uvicorn` 0.54.0, `httpx` 0.28.1 and the MCP SDK `mcp` 2.3.0 do not yet list 3.15. 3.14 has had a year of patch releases (Homebrew has 3.14.10 on the owner's Mac; `uv` can also fetch it). Rejected: 3.15, too new for the server and MCP libraries; 3.13, works but gains nothing.

### 3. Framework: FastAPI on Uvicorn

Facts checked on the package index on 2026-11-27:

- The official MCP Python SDK, `mcp` 2.3.0, depends on `starlette>=0.48.0` (for Python 3.14), `pydantic>=2.12.0`, `uvicorn>=0.31.1`, `sse-starlette>=3.0.0`, `anyio`, `httpx2`, `jsonschema`, `pyjwt[crypto]`, `python-multipart`, `opentelemetry-api`, `mcp-types`, `typing-extensions` and `typing-inspection`. Its documentation ("Add to an existing app", `run/asgi/`) mounts the server into a Starlette or other ASGI app with `Mount(..., app=mcp.streamable_http_app())`, and the host app's lifespan must run `mcp.session_manager.run()`.
- FastAPI 0.162.7 depends on `starlette>=0.46.0`, `pydantic>=2.9.0`, `anyio`, `typing-extensions`, `typing-inspection`, `annotated-doc` and `opentelemetry-api`.

So the planned MCP server brings Starlette, Pydantic and Uvicorn into this process anyway. FastAPI adds little on top of that (FastAPI itself and `annotated-doc`), and it buys three things the owner asked for:

- Request bodies declared as Pydantic models, which leaves less hand-written validation code to review.
- A generated OpenAPI 3 description at `GET /api/openapi.json`, which the later web app can generate a client from and a rewrite can check itself against.
- A browsable docs page at `GET /api/docs` where the owner can try every endpoint without reading code.

The cost, stated honestly: Pydantic is a large compiled dependency (`pydantic-core`, which has a cp314 wheel), FastAPI releases often (four releases in the week before this note), and FastAPI's defaults (422 with `detail`, silent coercion in lax mode, ignoring extra fields) contradict the contract, so they must be switched off deliberately and tested. FastAPI's routing and dependency-injection layer is also one more thing between a request and the code that handles it.

How the contract is kept:

- Every request model uses `ConfigDict(strict=True, extra="forbid")`. Strict mode refuses `"2"` for an integer and `true` for an integer or number; `extra="forbid"` refuses unknown keys, including `id`, `lane` and `revision` in a create. Single-line and non-blank strings, the `type` pattern, the 1 to 3 range and non-negative budgets are field constraints or small validators on the model.
- Exception handlers turn `RequestValidationError` (including a body that is not JSON or not an object) into 400 `{"error": "<field>: <reason>"}`, and every `HTTPException` (404, 405, 409) into `{"error": "..."}`. No response has a `detail` key.
- The `lane` query parameter and the `board` stream filter are validated the same way.
- The OpenAPI description lists 400, 404 and 409 with the error model; the default 422 entries are removed from the generated document.
- The docs page loads its script from a public CDN, which is acceptable on localhost. `/api/docs` and `/api/openapi.json` are conveniences and not part of the black-box contract in this slice.

Rejected:

- Plain Starlette: smaller, but MCP brings Pydantic anyway, and hand-written validation plus a hand-written OpenAPI document is more code to review, not less.
- Flask: synchronous WSGI. Each open event stream would hold a worker thread, and the MCP SDK's server is an ASGI (Starlette) app, so it could not be mounted into the same process without a bridge or a second server.

No blocker was found. The SSE stream uses FastAPI's `StreamingResponse` directly; `sse-starlette` is not needed until MCP brings it.

### 4. Dependencies

Constraints pin the major or minor line; `uv.lock` records exact versions. `[tool.uv] exclude-newer` is set to a date at least two weeks before locking, so nothing newer than two weeks is resolved. The versions below were checked on the package index on 2026-11-27; where the lock resolved a different version, the table says so.

| Package | Version | Constraint | Why |
| --- | --- | --- | --- |
| `fastapi` | 0.162.5 resolved (lists 3.14) | `>=0.162,<0.163` | Routing, Pydantic request models, OpenAPI and `/api/docs` (decision 3). |
| `pydantic` (via FastAPI) | 2.14.3 | not listed directly | Strict request models. |
| `starlette` (via FastAPI) | 1.10.0 | not listed directly | ASGI toolkit under FastAPI; MCP mounts into it later. |
| `uvicorn` | 0.54.0 | `>=0.54,<0.55`, plain, not `[standard]` | ASGI server; no compiled extras. |
| `pyyaml` | 6.0.3 (cp314 wheels) | `>=6.0.3,<7` | Frontmatter via `safe_load` and `safe_dump`. Rejected: `ruamel.yaml` (keeps comments on round trip, which matters only once hand edits arrive in slice 4); `python-frontmatter` (saves about ten lines). |
| `ruff` (dev) | 0.17.5 | `>=0.17,<0.18` | Formatter and linter. |
| `mypy` (dev) | 2.4.1 | `>=2.4,<3` | Type checker with the Pydantic plugin; pyright rejected because it needs Node. |
| `types-PyYAML` (dev) | 6.0.12.20261111 resolved | `>=6.0.12` | Stubs for PyYAML. |
| `hatchling` (build backend) | per lock | `>=1.27,<2` in `[build-system]` | Builds the `kaban` package so `uv` can install it with its console script. |
| `pytest` (dev) | 9.2.0 | `>=9.2,<10` | The builder's unit tests. |
| `httpx` (dev) | 0.28.1 | `>=0.28.1,<0.29` | Needed by `TestClient`, and reads the stream in tests. |

The MCP SDK is not added in this slice.

### 5. Repo layout

The `uv` project lives in `server/`, so `web/` can sit beside it with its own toolchain:

```
server/
  pyproject.toml       project, dependencies, ruff/mypy/pytest settings, console script `kaban`
  .python-version      3.14
  uv.lock
  src/kaban/
    __init__.py
    __main__.py        main(): reads config, builds the store and the app, runs uvicorn
    config.py          Settings(data_dir, storage, port) from the environment
    lanes.py           the seven lane slugs, in board order
    models.py          Board and Card dataclasses (the domain, no Pydantic)
    text.py            Line and Body string types: the character rules (decision 19)
    requests.py        strict Pydantic models for request bodies and query values
    frontmatter.py     Board/Card <-> Markdown file text
    store.py           Store protocol, the BACKENDS table and make_store(settings)
    markdown_store.py  MarkdownStore: the files backend
    events.py          Event dataclass, EventIdGenerator, EventHub (subscriber fan-out)
    board_service.py   BoardService: create board, create card, move card, the writer lock
    safety.py          ASGI middleware: Host, Origin, content type and size checks (decision 19)
    api.py             FastAPI app, routes, error handlers, SSE endpoint, OpenAPI tweaks
  tests/               the builder's unit tests, one file per module
```

Each module does one thing. The rule that holds, and that a test checks:

- The web layer (`requests.py`, `safety.py`, `api.py`) is imported only by `api.py` and `__main__.py`. FastAPI and Pydantic are imported only by `requests.py` and `api.py`; `safety.py` uses Starlette only.
- The domain, storage, service, events and frontmatter modules (`models.py`, `text.py`, `frontmatter.py`, `markdown_store.py`, `store.py`, `board_service.py`, `events.py`) load without FastAPI or Pydantic. `test_domain_and_storage_import_without_pydantic` imports them in a fresh interpreter and asserts that neither `pydantic` nor `fastapi` is in `sys.modules`.
- There are no runtime import cycles. The real dependency order, lowest first:
  - `lanes.py`, `text.py` and `events.py`, which import nothing from Kaban;
  - `models.py` (uses `lanes`, `text`);
  - `frontmatter.py` (uses `models`);
  - `markdown_store.py` (uses `frontmatter`, `models`);
  - `store.py` (uses `markdown_store`, `models`);
  - `config.py` (uses `store`, for the `BACKENDS` names of decision 22);
  - `board_service.py` (uses `events`, `models`, `store`);
  - `requests.py` (uses `lanes`, `models`, `text`) and `safety.py`;
  - `api.py`;
  - `__main__.py`.
- `store.py` refers to `config.Settings` only under `TYPE_CHECKING`, because `config.py` imports `store.py`.

The layout list above is grouped by role, not by import order.

Type hints on every function, `mypy --strict`, no metaclasses, no decorators beyond FastAPI's routes, no dynamic attribute tricks. External black-box checks are not part of `server/` and are not written by the builder.

### 6. Quality gate

All run from `server/`; "passing" means each exits 0:

- `uv run ruff format --check .`: no file would be reformatted.
- `uv run ruff check .`: no findings with rule sets `E`, `F`, `W`, `I`, `B`, `UP`, `SIM`.
- `uv run mypy`: no errors in `src/` and `tests/` with `strict = true` and the Pydantic plugin.
- `uv run pytest`: every test passes; no skips without a written reason.

### 7. Starting the server

From the repository root:

```
KABAN_DATA_DIR=/absolute/path/to/data uv run --project server kaban
```

`kaban` is the console script for `kaban.__main__:main`. `KABAN_PORT` defaults to 4100 and `KABAN_STORAGE` to `markdown`. `KABAN_DATA_DIR` defaults to `./data` relative to the working directory and is created if missing. If `KABAN_PORT` is set to anything but an integer from 1 to 65535, or `KABAN_STORAGE` is not `markdown`, the server prints one line to stderr and exits with status 2 without listening. It binds `127.0.0.1` only, runs one worker, and stops cleanly on SIGINT or SIGTERM. An outside checker knows it is ready when `GET /api/v1/boards` answers. The owner's first step after starting is `curl -X POST localhost:4100/api/v1/boards -H 'Content-Type: application/json' -d '{"key":"factory","name":"Factory","actor":"owner"}'`. Every `curl` write must send `Content-Type: application/json` (decision 19); `curl -d` alone sends a form type and gets 415..

### 8. Storage behind one interface, selected by `KABAN_STORAGE`

`store.py` defines a `Store` protocol with synchronous methods: `list_boards()`, `get_board(key)`, `save_board(board)`, `list_cards(board, lane)`, `get_card(board, card_id)`, `next_card_id()` and `save_card(card)`; `list_cards` returns cards in ascending card number. `BoardService` and `api` see only this protocol. `make_store(settings)` looks the setting up in the `BACKENDS` table, `{"markdown": MarkdownStore}` (decision 22), so adding SQLite later is one new class and one table entry.

`MarkdownStore` reads every `<data>/boards/*/board.md` and `<data>/boards/*/cards/*.md` at start into dictionaries. At every level it skips any file or folder whose name starts with a dot (an Obsidian `.obsidian/` folder, `.trash/`, `.DS_Store`), and it never writes, renames or deletes such entries. Reads are served from memory; `save_*` writes the file and then updates memory.

A later migration between backends would need: a stopped server, a one-shot command that copies every board and card with ids, revisions and timestamps unchanged, the card counter, and the event log once it exists; a check that the copy lists the same boards, cards and events; and a decision about Obsidian, since a database backend loses the readable folder unless it also exports one.

### 9. Single writer and concurrency

One process, one uvicorn worker, one asyncio event loop. `BoardService` holds one `asyncio.Lock`, and every write (board create, card create, move) runs entirely under it: check, build the new value, save, then publish the event. The file write is synchronous inside the lock, which blocks the loop for the time it takes to write a few hundred bytes; acceptable at this size, and it keeps the order of writes and events identical. Reads take no lock; they read dictionaries that change only between awaits. Today nothing awaits inside the locked block, so a test without the lock would still pass. A unit test therefore uses a store whose `save` awaits, and shows that concurrent creates stay consecutive with the lock and break without it.

### 10. Event fan-out and delivery within one second

`EventHub` keeps one `asyncio.Queue(maxsize=1000)` per subscriber (decision 19), each with an optional board filter. `GET /api/v1/events/stream` checks the filter (404 for an unknown board), registers its queue, then returns the streaming response, so a client that has received the headers is subscribed. `publish` calls `put_nowait` on every matching queue inside the writer lock, so the event is queued before the HTTP response for the write is sent. Queued is not delivered: the response bytes are normally written first, and each stream task writes `event: card.moved`, `id: <id>`, `data: <json>` and a blank line on a later turn of the event loop. A client may rely on the event arriving within one second of the response, and on events arriving in emission order. It may not rely on the event being readable when the response arrives, nor on any order between a response and the event it caused. As soon as the headers are sent, the stream writes an opening comment line (today `: connected`). This was already implemented and is now part of the contract (`card-events`, "Stream opens at once"), not undocumented behaviour: the macOS system HTTP client reports a streamed response as started only when the first body bytes arrive, and would otherwise wait up to 15 seconds. The comment's text stays free. Idle streams get a `: keep-alive` comment every 15 seconds; the queue is removed on disconnect. Responses carry `Cache-Control: no-cache`.

### 11. Id allocation

A card id is a four-letter prefix, a hyphen and a number: `^[a-z]{4}-[0-9]{4,}$`. The number is zero-padded to four digits and grows past four when needed (`task-0001`, `task-9999`, `task-10000`), so ids up to `task-9999` sort correctly as text and file names list in order. In this slice the prefix is always `task`; there is no way to choose another.

One counter serves the whole server. `next_card_id()` returns `task-` plus the highest number among all loaded cards on all boards, plus one (1 on a fresh server), formatted with `f"{n:04d}"`. Numbers are parsed from ids with `^[a-z]{4}-([0-9]{4,})$` and compared as integers, never as strings, because `task-10000` sorts before `task-9999` as text. `next_card_id()` is called under the writer lock, after validation, and the card is saved before the lock is released. A refused create therefore uses no number, the highest number on disk always belongs to the last card created, and a restart continues from it. Nothing deletes cards in this slice.

Adding prefixes later (for example a four-letter code per workstream) needs no change to the contract. The id pattern already allows any four lowercase letters, clients must treat ids as opaque strings that match it, and the shared counter keeps numbers unique across prefixes. Only the way a prefix is chosen would be new. The list order stays ascending by number.

Ids no longer contain the board key, so board keys need no hyphen rule for splitting. The rule stays `^[a-z][a-z0-9]{1,19}$` anyway: it is already reviewed, it maps cleanly to an uppercase Jira project key (Jira keys have no hyphens), and relaxing it later breaks nothing, while tightening it would.

### 12. Event ids

`EventIdGenerator` makes ids of the form `<13-digit milliseconds since epoch>-<6-digit sequence>`, for example `1795802531123-000000`. Fixed width makes string order equal numeric order. If the clock reads the same or an earlier millisecond than the last id, the generator keeps the last millisecond and increments the sequence; otherwise the sequence resets to 0. It runs only under the writer lock, so ids are unique and increase across all boards within a process. Rejected: ULID, which is not ordered within a millisecond without extra code or a dependency, and is harder to read. Across restarts the clock carries the order, which is enough until slice 3 bases ids on the persistent log.

### 13. File format and Obsidian

Obsidian's documentation on properties (obsidian.md/help/properties) lists the types Text, List, Number, Checkbox, Date, Date & time and Tags. Lists are written one `- value` per line. Nested properties are not supported in the properties view. `tags`, `aliases` and `cssclasses` are default properties, and a property name has one type across the vault. Date & time is stored as `2020-08-21T10:30:00`: local time, no offset. The documentation says nothing about time zones. Forum reports from 2026 say values with `Z` or an offset are not read as Date & time.

`frontmatter.py` therefore writes:

- A flat mapping in a fixed key order: `id`, `board`, `title`, `lane`, then the optional fields that are set, then `revision`, `created`, `updated`. A board file has `key`, `name`, `created`.
- `yaml.safe_dump(..., sort_keys=False, allow_unicode=True, default_flow_style=False)`, so lists are block style. PyYAML quotes strings that would otherwise read back as another type (titles such as `yes`, and the timestamps).
- `---`, the frontmatter, `---`, a blank line, the body, a final newline.

Timestamps stay `2026-11-27T18:02:11Z` and show in Obsidian as Text, not Date & time. They still sort correctly as text, and they are unambiguous across machines and time zones. The options were:

- (a) Keep UTC with `Z`, shown as text. This is the choice.
- (b) Write local time without an offset. Obsidian then reads it as Date & time, but the value depends on the server's time zone and is ambiguous at daylight-saving changes, and a container in UTC would write different values from a Mac.
- (c) Write both forms. That doubles the fields and creates two values that can disagree.

(a) is the least bad. The owner can still sort and filter on the text value in Obsidian.

### 14. Dependencies, AI budget and Jira compatibility

`depends_on` is a list of card ids on the same board, checked at create time against the store under the writer lock: each id must exist, and no id may appear twice. Since there is no update endpoint and new ids cannot be named before they exist, self-dependencies and cycles cannot occur in this slice. Nothing is computed from the list.

`ai_budget_usd` is an optional non-negative number, stored and returned. It is a YAML number in the file and a Number property in Obsidian.

`external_ref` is an optional free string, reserved for the identifier of the same item in an outside tracker (for example `ABC-123`). Nothing sets it automatically.

How a later Jira sync would map a card. Field and link names were checked against Atlassian's developer documentation: the create-issue REST example, and the issue-linking model with the default `Blocks` link type (inward "is blocked by", outward "blocks").

| Kaban | Jira | Note |
| --- | --- | --- |
| `title` | `summary` | One line in both. |
| `body` | `description` | REST v3 takes Atlassian Document Format, so a sync converts Markdown to it. |
| `lane` | `status` | Changed through workflow transitions, not by setting a field; a sync needs a per-project lane-to-status table. |
| board key | project key | By sync configuration, not by equality: Jira project keys are uppercase and may differ. |
| `id` | issue key (`ABC-123`) | Not the same value; the Jira key is kept in `external_ref`. |
| `external_ref` | issue key | Set by the sync when it creates or links an issue. |
| `type` | `issuetype` | For example `change` to Task or Story, by configuration. |
| `impact`, `urgency` | `priority`, or custom fields | Jira has one `priority`; a sync derives it or uses two custom number fields. |
| `depends_on` | issue links of type `Blocks` | This card "is blocked by" each listed card. |
| `goal`, `source`, `repo`, `change`, `ai_budget_usd` | labels, remote links or custom fields | By configuration. |
| `created`, `updated` | `created`, `updated` | Jira's own; not written by a sync. |

Nothing in this schema blocks such a sync: fields are flat, ids are stable, and the only extra field it needs is `external_ref`.

### 15. Deliberately simple in this slice

The builder must not build these; later slices replace them:

- No event log on disk and no replay: an event reaches only subscribers connected when it happens (slice 3).
- No atomic write, temporary file or `fsync`: `save_*` writes the file in place (slice 2).
- No `If-Match`, stale-write refusal, get-one or update endpoints (slice 2).
- No file watching, rescans or handling of hand-edited files; the store reads files once at start and refuses to start on a file it cannot parse, leaving that file untouched (slice 4).
- No `blocked` flag, cycle check or move refusal for dependencies; no budget enforcement; no sync.
- No JSON logs or `/health`; uvicorn's default log to stdout is fine (slice 6).
- No authentication, other bind address, CORS, board rename or delete, card delete, or second storage backend.

### 16. Lanes and the OpenSpec workflow

No behaviour change. The installed CLI's own guide lists the workflow as explore (optional), propose, apply, verify (optional), archive, with `update` for revising a change. The generated skills in `.agents/skills/` do not include a verify skill: the guide names `openspec-verify-change`, but only its "without skills" description is present.

### 17. Deployment

The server is one foreground process, configured only by environment variables, logging to stdout and stderr, and stopping on SIGTERM. The same program then runs under launchd on a Mac, systemd on Linux, or in a container. A follow-up change, `add-macos-background-service`, will add a per-user launch agent that starts at login, restarts on failure, writes its logs to a known location, and sets an absolute `KABAN_DATA_DIR`.

So that change stays easy, this slice must not:

- depend on the working directory, except for the documented `./data` default, which a service always overrides;
- rely on an interactive shell's `PATH`, profile or a terminal;
- prompt for input or write anywhere except the data directory, stdout and stderr;
- exit with status 0 on a configuration error, so a supervisor can tell failure from a clean stop.

### 18. API base path and the web app

The API lives under `/api/v1`. All API routes hang off one `APIRouter(prefix="/api/v1")`, so no route spells out the prefix, and a later `/api/v2` would be a second router beside it. The FastAPI app is built with `docs_url="/api/docs"`, `openapi_url="/api/openapi.json"` and `redoc_url=None`. Both pages are conveniences outside the black-box contract.

Every other path is reserved for the web app. In this slice it falls through to the app's 404 handler, which returns the JSON `error` body; the wording of the message is not part of the contract. The readiness check for a checker is `GET /api/v1/boards`.

Later:

- The web app will be served from `/` by a static-files mount added after the API router, with a fallback to its `index.html` for its own page addresses (for example `/boards/factory`).
- The MCP server will be mounted at `/api/mcp`, beside the versioned API and outside the web app's space.

Reason for the split: the web app's page addresses would collide with API paths at the root, and the version in the path lets the contract evolve without breaking clients.

### 19. Request safety

There is still no authentication. These checks stand in for it on the owner's machine, against web pages in his browser and against DNS rebinding.

One plain ASGI middleware, `safety.py`, wraps the whole app and checks every request in this order, answering with the JSON error body at the first failure:

1. **Host (421).** Take the `Host` header, strip a `:port`, lowercase it, and accept only `127.0.0.1` or `localhost`. This applies to every method, including the stream.
2. **Origin (403), POST only.** If an `Origin` header is present, it must match `^http://(127\.0\.0\.1|localhost)(:[0-9]{1,5})?$`, compared case-insensitively. `null`, `https://...` and anything else are refused. A missing `Origin` passes.
3. **Content type (415), POST only.** The media type before any `;`, trimmed and lowercased, must be `application/json`. A missing header is refused.
4. **Size (413).** A declared `Content-Length` above 1,048,576 is refused without reading the body into memory. Otherwise the middleware reads the body, counting bytes, and refuses as soon as the count passes the limit, so a chunked body is capped too.

Answering an early refusal (421, 403, 415, 413): the middleware first reads and discards the rest of the request body, bounded at 4 MiB (`DRAIN_MAX_BYTES`) and 2 seconds (`DRAIN_SECONDS`), and keeps none of it. If a bound is reached first, it answers with `Connection: close`. The reason: if the server answers and closes while a client is still sending, the client's TCP stack can receive a reset and lose the reply. This was reproduced in 5% of attempts with a browser-style client, and in 0% after the change. It replaces the first design's "refuse at once on a declared length", which only ever saved the time to read a body that is now discarded anyway.

The middleware is a pure ASGI callable rather than Starlette's `BaseHTTPMiddleware`, which buffers responses and would break the event stream.

After the middleware comes routing: unknown paths answer 404 and wrong methods 405, both with the JSON body. The app is built with `redirect_slashes=False`, so `/api/v1/boards/` is a 404 and never a redirect.

The handlers then look up the board and card first and answer 404 if either is missing. Only after that do they read and validate the body: `json.loads` of the UTF-8 decoded bytes, where a decoding or JSON error is a 400, then `Model.model_validate(data, strict=True)`. The body is not declared as a FastAPI parameter, because FastAPI parses and validates a declared body before the handler runs, which would put 400 before 404. The models' JSON schemas are attached to each route with `openapi_extra`, so `/api/openapi.json` still describes the request bodies.

Text rules live in `text.py` as two annotated string types used by every model field:

- `Line`: refuses any character of category Cc (U+0000 to U+001F, U+007F to U+009F; this covers LF, CR and U+0085), U+2028, U+2029, and any surrogate code point. A lone surrogate survives `json.loads` as a surrogate code point, so the check catches it.
- `Body`: the same, except that U+0009, U+000A and U+000D are allowed.

Format characters such as U+200D (used in emoji sequences) are category Cf and pass.

`null` handling: optional model fields default to `None`, and a JSON `null` is the same as leaving them out, with `depends_on` normalised to `[]`. Required fields (`title`, `actor`, `lane`, `key`, `name`) have no default and do not accept `None`, so `null` is a 400.

Slow subscribers: each subscriber's queue is `asyncio.Queue(maxsize=1000)`. It holds only events not yet written to the connection. Once the stream task writes an event, it waits on uvicorn's flow control if the socket is full, and new events pile up in the queue. When `put_nowait` raises `QueueFull`, the hub removes that subscriber and sets its `dropped` signal. The stream response (`EventStream` in `api.py`, written by hand rather than with `StreamingResponse`) races each write against that signal and against a client disconnect, so a write blocked on a full socket is abandoned when the signal fires.

The connection is then aborted, not closed politely. A close marker behind 999 queued events is not enough, because the writing loop is blocked and never reaches it. Returning mid-response is not enough either: Uvicorn's close is polite and waits for buffered data to be written, so it never completes for a client that never reads.

Plain ASGI has no "abort" call. The middleware therefore looks for the transport behind the `receive` callable Uvicorn provides (`receive.__self__.transport`), and if it has an `abort` method, offers it to the app under the scope key `kaban.abort_connection`. The stream calls it after a drop. If the transport is not found, for example after a Uvicorn change, nothing is offered and the stream falls back to returning mid-response, the polite close.

A dropped client sees the stream end without the final chunk of the chunked encoding, which is a truncated response rather than a clean end. Clients should treat any end of the stream as a reason to reconnect.

`test_subscriber_that_stops_reading_is_dropped_and_others_are_not` in `test_stream.py` guards the abort over a real socket: it fails if the server's end of the stalled connection is still `ESTABLISHED`, according to `lsof`, one second after the drop. Publishing never blocks, so other subscribers and the writer lock are unaffected. Kernel buffers on loopback can hold thousands of events before backpressure starts, so the black-box scenario allows up to 20,000 creates.

### 20. Every SHALL has a scenario

Every SHALL clause in the specs has at least one scenario. A verifier writes checks only from scenarios, so a clause without one can be broken unnoticed, as the move response's key set was in the first build. A clause not worth a check is softened or removed, not left uncovered. Spec edits keep this rule. There is no exception at present. The one clause that is hard to observe, the slow-subscriber close, is checked from outside the process through the operating system's socket table: the server's end of the stalled connection leaves `ESTABLISHED` while the client has still not read.

### 21. Every entry point validates through the same rules, and the store can always load what it wrote

HTTP is the first entry point; the planned MCP server will be a second. The walkthrough showed that calling `BoardService` directly with a multi-line title or the lane `done` wrote files that made the next start refuse the data directory. So the domain layer refuses what the loader would refuse:

- `Board` and `Card` in `models.py` check every field in `__post_init__`: the key and id patterns, lanes, the `type` rule including duty names, ranges, the budget, the character rules from `text.py`, and timestamps. They raise a domain error that the API maps to 400.
- `BoardService` checks what needs the store (the board exists, the dependencies exist on the same board and do not repeat) for every caller.
- `frontmatter.py` builds the same dataclasses when it parses a file, so loading and creating apply one set of rules.
- `requests.py` stays as the HTTP layer's first check, for its exact 400 messages and for OpenAPI, but correctness no longer depends on it.

Tests: every invalid value from the request tests is also refused when passed to `BoardService` directly, with no file written. A save-then-reload test covers every field at its limits.

### 22. Storage names are defined in one place

`store.BACKENDS` is the only list of accepted storage names. `config.py` validates `KABAN_STORAGE` against `BACKENDS.keys()`, so a name cannot be valid in one place and missing in the other. `__main__.py` turns any failure while building the store into one line on stderr and exit status 2, never a traceback.

### 23. Behaviour inherited from libraries

Some contract behaviour comes from the libraries rather than this code:

- Pydantic strict-mode rules: an integer is accepted for a float field, `2.0` is refused for an integer, booleans are refused for both. The error `type` strings feed the 400 messages.
- Starlette's middleware order, and when FastAPI reads query parameters relative to dependencies.
- Uvicorn's flow control, and the transport reached through its `receive` callable for aborting a dropped subscriber (decision 19).
- PyYAML's quoting.

Tests pin each of these: the strict-mode and error-message tests, the order-of-checks tests, the slow-subscriber close test and the frontmatter round-trip tests. Upgrades are deliberate: `exclude-newer` and `uv.lock` stay, a dependency moves only in its own change, and the full quality gate and black-box checks run before it lands.

## Risks / Trade-offs

- [A synchronous file write blocks the event loop] → files are tiny and writes rare; move writes to a thread when the database store arrives or if a check shows latency.
- [A stalled subscriber holds a connection and up to 1000 events until it is dropped] → the cap bounds memory, and the drop closes the connection within one second; slice 3 adds polling, which lets a dropped client catch up.
- [FastAPI defaults leak through: 422, `detail`, coercion, extra keys] → strict models, `extra="forbid"`, explicit handlers, and unit tests for each refusal shape; the black-box checks catch anything left.
- [FastAPI and Pydantic churn] → `exclude-newer`, `uv.lock`, minor-version caps, upgrades on purpose.
- [A hand-deleted highest card file would let its id be reused] → out of scope until slice 4, which can keep the counter in a small file in the data directory.
- [A clock moved back across a restart could make new event ids sort before old ones] → visible only once ids are persisted; slice 3 bases ids on the log.
- [A kill mid-write leaves a truncated file] → accepted until slice 2 adds atomic writes; the server refuses to start rather than overwrite it.
- [Obsidian shows `created` and `updated` as text] → accepted; see decision 13.
- [The abort depends on Uvicorn's internals (`receive.__self__.transport`), which are not a public interface] → a minor Uvicorn upgrade can silently turn the abort into the polite close; the real-socket test above fails if that happens, and Uvicorn moves only by a deliberate upgrade (decision 23).
- [Kernel buffers hide a stalled subscriber for a while] → the cap counts only server-side events; the stall is still bounded by buffer size plus 1000 events.
- [Host and Origin checks would block a future remote client or reverse proxy] → those need authentication anyway; the allowed lists become configuration in that change.
- [A dependency list fixed at create time is too rigid] → the update endpoint in slice 2 can make it editable, with cycle refusal added then.

## Migration Plan

None: this is the first code in the repo, with no existing data. Rolling back means deleting `server/`.
