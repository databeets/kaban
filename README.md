# Kaban

Kaban is a kanban board that acts as the system of record for a personal "AI factory". Cards move through workflow lanes (such as Backlog, Inbox, Propose, Approve, Implement, Verify, Land, Needs input, Archive), and moving a card into an agent lane triggers AI agent work.

Stack: Python (`uv`) for the server, CLI/MCP client, and E2E suite; React, TypeScript, and Vite for the web app.

## Highlights

- **SQLite WAL storage (`kaban.db`, schema v3)**: boards, workflows, cards (including ETA metadata), dependencies, comments, runs, and recent SSE events live in a single WAL-mode SQLite database inside `KABAN_DATA_DIR`, with automatic v1/v2 → v3 migration on startup.
- **Pluggable per-board workflows**: custom lanes (`queue`, `agent`, `gate`, `waiting`, `done`), `column`/`rail` displays, role-scoped transitions (including `"@previous"`, with `owner` allowed to move a card between any two distinct lanes regardless of `transitions`), run outcomes, and aging limits. Ships with `factory`, `document-review`, `amy`, `reviews`, `writing`, `incidents`, `projects`, and `personal` examples; boards without a workflow get an 8-lane default.
- **HTTP API + live SSE stream**: `/api/v1` REST endpoints plus `/api/v1/events/stream` emitting `card.moved`, `card.updated`, `card.commented`, `card.eta`, `workflow.replaced`, `run.changed`, `board.deleted`, and `stream.ping` (with SQLite-backed replay).
- **Comments, runs, ETA, and cross-board Overview**: `question`/`answer` comment threads, agent run claims/reports, `PUT .../eta` tracking (`on-track`, `delayed`, `stuck`, `queued`), and `GET /api/v1/overview` surfacing `waiting-on-me`, `agents-working`, `waiting-outside`, `stuck` (including `run-stalled`), and `recently-done`.
- **Web UI, CLI, MCP server, and E2E suite**: single-page React + Vite app in `web/` (served directly by `kaban-server` via `KABAN_WEB_DIR`), CLI (`kaban`) and MCP server (`kaban mcp`) in `cli/`, and Playwright + MCP SDK end-to-end checks in `e2e/`.

## Repository layout

- `server/`: the Python backend (`kaban-server`) and SQLite WAL store.
- `web/`: the React + TypeScript + Vite web frontend (see "Web app" below).
- `cli/`: the command-line client `kaban` and MCP server `kaban mcp` (see "Command-line client" below).
- `e2e/`: Playwright browser smoke tests and MCP SDK end-to-end checks (see "End-to-end tests" below).
- `examples/`: shipped workflow examples (`examples/workflows/factory.yaml`, `document-review.yaml`, `amy.yaml`, `reviews.yaml`, `writing.yaml`, `incidents.yaml`, `projects.yaml`, `personal.yaml`).
- `scripts/`: utility scripts (such as `scripts/morning_brief.py`).
- `design/`: the board mock-up (`design/board-mockup/`) and Kaban logo (`design/logo/`).
- `openspec/`: OpenSpec configuration and retirement note (`openspec/README.md`).

## Setup

- Install the OpenSpec CLI (optional, only used when explicitly requested for larger changes), for example with Homebrew: `brew install openspec`.
- Turn off its usage telemetry before first use: `openspec config set telemetry.enabled false`. In containers and other non-interactive runs, set `OPENSPEC_TELEMETRY=0` instead.

## How work is done here

- Contract truth lives in the OpenAPI snapshots (`cli/tests/openapi*.snapshot.json`, `web/src/api/` type checks) and the `server/`, `cli/`, `web/`, and `e2e/` test suites.
- OpenSpec is optional and used when explicitly requested for larger changes.

## Running the server

From the repository root:

```
KABAN_DATA_DIR=/absolute/path/to/data uv run --project server kaban-server
```

The server's command was renamed from `kaban` to `kaban-server`: the plain name `kaban` now belongs to the command-line client.

Settings (`KABAN_*` environment variables override `[server]` in `~/.config/databeets/config.toml`, unless `KABAN_NO_CONFIG=1` is set; for the port, a top-level loopback `url` in `config.toml` such as `http://127.0.0.1:4199` sets the server port when `KABAN_PORT` and `[server].port` are unset):

| Variable | Default | Meaning |
| --- | --- | --- |
| `KABAN_DATA_DIR` | `./data` | Directory holding `kaban.db` (and its WAL/SHM sidecars and `.kaban.lock`). Created if missing. |
| `KABAN_STORAGE` | `sqlite` | Storage backend. `sqlite` is the only one. |
| `KABAN_PORT` | `4180` | TCP port, 1 to 65535 (falls back to `[server].port`, then the port of a top-level loopback `url` in `config.toml` such as `http://127.0.0.1:4199`, then `4180`). |
| `KABAN_WEB_DIR` | unset (no app) | Folder of built web app files to serve outside the API. Must exist, hold an `index.html` and not overlap `KABAN_DATA_DIR`. A relative path is taken from the working directory (or relative to `config.toml` when configured there). |
| `KABAN_TOKENS_FILE` | unset (identity off) | The tokens file. Set (or configured via `[server].tokens_file`), actor identity is on and every write needs an access token (see "Actor identity"). Must be a valid tokens file outside `KABAN_DATA_DIR` and `KABAN_WEB_DIR`. |
| `KABAN_WORKFLOWS_DIR` | `<config_dir>/workflows` if `config.toml` & folder exist, else unset | Directory of `<key>.yaml` board/workflow files kept in live two-way sync with `kaban.db` (also configurable via `[server].workflows_dir`; created if missing, must not overlap `KABAN_DATA_DIR` or `KABAN_WEB_DIR`). |
| `KABAN_CONFIG` | unset (`~/.config/databeets/config.toml`) | Explicit path to `config.toml` (else `DATABEETS_CONFIG`, `XDG_CONFIG_HOME/databeets/config.toml`, or `~/.config/databeets/config.toml`). |
| `KABAN_NO_CONFIG` | unset | Set to `1`, `true`, or `yes` to skip loading any `config.toml` file. |

### Storage and migration

Kaban stores all state (boards, workflows, cards, dependencies, comments, runs, recent `events`, and `next_card_seq`) in `<KABAN_DATA_DIR>/kaban.db` using SQLite in WAL mode (schema v3; `journal_mode=WAL`, `synchronous=FULL`, `foreign_keys=ON`, `busy_timeout=5000`). Existing v1/v2 databases auto-migrate to v3 on startup. On startup the server verifies database integrity and schema invariants and refuses to start (exit status 2) if `kaban.db` is corrupt.

To migrate a legacy Markdown `KABAN_DATA_DIR` (`boards/<key>/{board.md,workflow.yaml,cards/*.md,*.comments.jsonl,*.runs.jsonl}`) to SQLite:

```
uv run --project server python server/scripts/migrate_markdown_to_sqlite.py <source_dir> <dest_dir> --dry-run
uv run --project server python server/scripts/migrate_markdown_to_sqlite.py <source_dir> <dest_dir>
```

Pass `--force` to overwrite an existing non-empty `<dest_dir>/kaban.db`. Source and destination may be the same directory (the legacy `boards/` folder is left untouched).

A bad value makes the server print one line to stderr and exit with status 2 without listening.

The server listens on `127.0.0.1` only. The HTTP API is under `/api/v1`; the API space is `/api` and every path under `/api/`, and an unknown path there answers 404. Every other path is reserved for the web app: without `KABAN_WEB_DIR` it answers 404; with it, `GET` and `HEAD` are answered with a file from that folder or `index.html` (see "Serving the web app"), and other methods with 405. The server is ready when `GET /api/v1/boards` answers.

Create the `factory` board:

```
curl -X POST localhost:4180/api/v1/boards -H 'Content-Type: application/json' -d '{"key":"factory","name":"Factory","actor":"owner"}'
```

Every request is checked in this order: `Host` must be `localhost` or `127.0.0.1` (421); a POST, PATCH or PUT with an `Origin` header needs a loopback origin (403); with actor identity on, a POST, PATCH or PUT in the API space needs a valid access token (401, or 503 when the tokens file cannot be used); a POST, PATCH or PUT must have `Content-Type: application/json` (415); the body must be at most 1,048,576 bytes (413). Then an unknown board, card or run is 404, and only then is the body validated (400; for a comment, that includes an answer naming no question of the card). With identity on, an `actor` in the body that is not the token's actor is refused next (403). After that come the board workflow's rules (see "Board workflows": for a move, 409 when no transition allows it, then 403 for the wrong kind of actor; for a replacement, 403 for an actor who is not an owner, then 409 for lanes that hold cards), and last the other conflicts (409 for a stale `revision` or `lane_revision`, or for a comment a question already answered or a card whose comments are full). For runs, the dispatcher check of a claim and the reporter check of a report count as the workflow's rules (403), and every refusal with a `reason` as a conflict (409); see "Runs". With identity on, `GET /api/v1/whoami` has the token check of a write, right after the `Host` check.

The generated API description is at `http://127.0.0.1:4180/api/openapi.json` and a page to try it at `http://127.0.0.1:4180/api/docs`.

### Reading and editing a card

Create a card on the `factory` board, then read it. The answer has every card field and the `body`:

```
curl -X POST localhost:4180/api/v1/boards/factory/cards -H 'Content-Type: application/json' -d '{"title":"Fix the login page","body":"First draft","actor":"owner"}'
curl localhost:4180/api/v1/boards/factory/cards/task-0001
```

An edit is a `PATCH` on the card's address. It names the `revision` it is based on (the one just read), an `actor`, and the fields to change. Each named field is replaced whole (`body` and `depends_on` too), a field set to `null` is cleared, and fields not named keep their values:

```
curl -X PATCH localhost:4180/api/v1/boards/factory/cards/task-0001 -H 'Content-Type: application/json' -d '{"revision":1,"actor":"owner","body":"Decision: use files.","impact":2}'
```

The answer is the edited card with `revision` 2. Moving a card to another lane can name a `revision` the same way; without one, a move applies whatever the card's revision is.

Repeating the same command now is refused, because the card has moved on to revision 2. The answer is `409` with the error and the card as it is now, so the client can show it, merge its change and send it again with the new revision:

```
{"error":"the card is at revision 2, not the revision sent","card":{"id":"task-0001","revision":2,"body":"Decision: use files.", ...}}
```

An edit that changes nothing answers 200 and writes nothing. An edit that changes something emits one `card.updated` event with the names of the changed fields (not their values). `lane_revision` on a card is the revision at which it entered its current lane; edits do not change it. Cards, their bodies, and `next_card_seq` live in `kaban.db` (SQLite WAL, schema v3), and card ids increment monotonically across boards without reuse.

A card's ETA metadata (`eta`, `eta_status` of `on-track`, `delayed`, `stuck` or `queued`, and a single-line `eta_note` up to 200 characters) can be set or cleared independently with `PUT /api/v1/boards/<key>/cards/<id>/eta` without bumping `revision`. Each change writes `eta_updated` in SQLite and emits a `card.eta` SSE event; setting `eta_status` to `stuck` surfaces `run-stalled` in the overview.

### Comments, questions and answers

Every card has a thread of comments, kept apart from the card's own fields. A comment is only ever added: it is never edited or removed. A question is a comment of kind `question`; an answer is a comment of kind `answer` that names the one question it answers. Comments are allowed on a card in any lane and from any actor; nothing is checked against the board's workflow, and asking a question moves nothing.

Ask a question on `task-0001`, answer it, and list the card's comments:

```
curl -X POST localhost:4180/api/v1/boards/factory/cards/task-0001/comments -H 'Content-Type: application/json' -d '{"actor":"agent:writer","kind":"question","text":"Which store should it use?"}'
curl -X POST localhost:4180/api/v1/boards/factory/cards/task-0001/comments -H 'Content-Type: application/json' -d '{"actor":"owner","kind":"answer","answers":"c1","text":"Use files."}'
curl localhost:4180/api/v1/boards/factory/cards/task-0001/comments
```

Each answer is `201` with the comment, and the list is `{"comments": [...]}`, oldest first:

```
{"id":"c1","kind":"question","answers":null,"author":"agent:writer","created":"2026-11-28T10:00:00Z","text":"Which store should it use?"}
```

A comment without `kind` is a plain `comment`. Ids are `c1`, `c2`, ... per card, in the order added. `author` is the request's `actor` (with identity on, the token's actor) and `text` is kept exactly, with the card body's rules: tabs and line breaks are allowed, other control characters are not, and it must hold something other than white space. A comment does not change the card: its fields, `revision` and `updated` stay as they were, so a comment never makes someone's edit stale.

Every card the API returns carries `comment_count` and `open_questions`, the ids of its questions that have no answer yet, in the order they were asked:

```
curl localhost:4180/api/v1/boards/factory/cards/task-0001
{"id":"task-0001", ..., "comment_count":2,"open_questions":[],"body":"..."}
```

Each added comment emits one `card.commented` event naming the card, its lane, the new comment's id and kind (`comment_kind`), the question it `answers`, the card's new `comment_count` and `open_questions`, and the actor. It carries no text: read the comments for that.

Refusals: `404` for an unknown board or card; `400` for an invalid body or an answer that names no question of the card; `409` for a question that already has an answer or a card whose comments are full (500 comments, or 10,485,760 bytes of text in all). A refused comment writes nothing and emits nothing.

A card's comments are stored in the `comments` table of `kaban.db` (`id`, `kind`, `answers`, `author`, `created`, `text`), ordered by insertion without modifying the card's `revision` or `updated` timestamp.

### The event stream and its ping

`GET /api/v1/events/stream` (all boards, or one with `?board=`) opens with the comment line `: connected`. Every open stream then also gets a `stream.ping` message 5 seconds after it opens and every 5 seconds after that, quiet or busy: `event: stream.ping`, then `data: {"kind":"stream.ping","at":"<time>"}`, with no `id` line. A ping is not a card event: it takes no event id and never changes the ids or the order of events, and a client that does not know it ignores it (`kaban watch` prints nothing for it). Once a ping has arrived on its stream, the web board treats 15 seconds without any message there as a lost connection (it looks every second, so it notices within a second of that), closes it, shows the lost state and reconnects by itself; on a stream that has sent no ping, as from a server older than the ping, silence never counts, and a hidden page does not judge silence at all.

### Board workflows

Every board has one workflow: its lanes in board order (each with a `slug`, an optional `name` defaulting to `slug`, a `kind` of `queue`, `agent`, `gate`, `waiting` or `done`, an optional `display` of `column` or `rail` defaulting to `column`, and optional `skill`, `runner`, plus `skills_by_type` on `agent` lanes for per-card-`type` skill/runner routing by exact match or glob), the `start` lane new cards are created in, optional `transitions` (allowed moves for non-owners, defaulting to `[]`) and who may make each, and optional `actors` names that count as `owner` or `dispatcher` (defaulting to `owner: ["owner"]` and `dispatcher: ["dispatcher"]`). Every other actor name counts as `agent`. An `owner` may move a card between any two distinct lanes of the workflow regardless of `transitions`. A board created without a workflow has the default one, which allows every move to every actor, so it behaves as boards always have.

Eight examples are in `examples/workflows/`: `factory.yaml`, `document-review.yaml`, `amy.yaml`, `reviews.yaml`, `writing.yaml`, `incidents.yaml`, `projects.yaml`, and `personal.yaml`. With the command-line client (see "Command-line client") one command creates a board with one, and a later `kaban workflow show` and `kaban workflow replace` read and change it:

```
kaban board create docs "Design reviews" --example document-review --actor owner
```

Or through the API alone, converting the YAML to JSON first (from the repository root):

```
WORKFLOW=$(uv run --project server python -c 'import json, sys, yaml; print(json.dumps(yaml.safe_load(open(sys.argv[1]))))' examples/workflows/document-review.yaml)
curl -X POST localhost:4180/api/v1/boards -H 'Content-Type: application/json' -d "{\"key\":\"docs\",\"name\":\"Design reviews\",\"actor\":\"owner\",\"workflow\":$WORKFLOW}"
```

Read a board's workflow, always with every key (`name` defaults to `slug`, `display` defaults to `column`, an unset `skill`, `runner` or `skills_by_type` is `null`, `transitions` defaults to `[]`, and `actors` defaults to `{"owner": ["owner"], "dispatcher": ["dispatcher"]}`):

```
curl localhost:4180/api/v1/boards/docs/workflow
```

Replace it with a `PUT` holding `actor` and `workflow`. What `GET` returned can be sent back as it is:

```
curl -X PUT localhost:4180/api/v1/boards/docs/workflow -H 'Content-Type: application/json' -d "{\"actor\":\"owner\",\"workflow\":$WORKFLOW}"
```

A replacement that changes something emits one `workflow.replaced` event (it names the board and the actor, not the definition, so a client reads the workflow again). One that changes nothing answers 200 and writes nothing.

A transition is `{"from": <lane or "*">, "to": <lane, "*" or "@previous">, "by": [<kinds>]}`. `"*"` means every lane, and `"@previous"` means the lane the card was in before its current one, which every card carries as `previous_lane`. An `owner` may always move a card between any two distinct lanes of the workflow regardless of `transitions`, and any target listed under an `agent` lane's `outcomes` automatically implies an allowed `dispatcher` move from that lane. A move to the card's current lane is not a transition: it always answers 200 and changes nothing.

Refusals:

| Status | When |
| --- | --- |
| 400 | The definition breaks a rule, or a move or a `?lane=` filter names a lane the board does not have. |
| 403 | A move the workflow allows, but not to the actor's kind; or a replacement by an actor who does not count as `owner` under the board's current workflow. |
| 409 | For a `dispatcher` or `agent`, a move no transition (or `outcomes` entry for `dispatcher`) allows from the card's lane. A replacement that would remove lanes that still hold cards: the body is `{"error": ..., "lanes": [...]}`, with those lanes in board order. |

Actor kinds guard against mistakes, such as an agent moving its own card through a gate. With actor identity off, the default, they do not guard against a client that gives a false name: the `actor` is whatever the client sends. With identity on, the name the workflow judges is the one the access token proves (see "Actor identity").

Each board's workflow is stored in `kaban.db` (a board created without a custom workflow uses the default workflow) and updated via `PUT /api/v1/boards/<key>/workflow` or `kaban workflow replace`. When `KABAN_WORKFLOWS_DIR` or `[server].workflows_dir` is set (or `<config_dir>/workflows/` exists next to a loaded `config.toml`), `<key>.yaml` files in that folder act as a live two-way workflow source of truth: on startup and every second in the background, valid `<key>.yaml` files create missing boards, rename boards when top-level `name:` differs, and update workflows (preserving existing boards if a file disappears or holds an invalid edit/occupied lane); conversely, API/CLI/UI board creates, renames, workflow replacements, and deletes atomically write back or remove `<key>.yaml` with raw UTF-8 text. Missing `<key>.yaml` files for pre-existing database boards are bootstrapped on startup. When editing workflow YAML files for the CLI (`--workflow-file`), follow the strict scalar rules documented under "Workflows from the command line" (quote `"*"`, `"@previous"`, numbers, durations such as `"2d"`, and YAML booleans/nulls).

#### Outcomes

A workflow may name, for each lane of kind `agent`, the lane a card goes to after each outcome of a run (see "Runs"): `done`, `needs-input` and `failed`. Each target must be another lane of the workflow, and automatically implies an allowed `dispatcher` move from the `agent` lane to that target (no duplicate `transitions` row is needed). The server stores, checks and returns outcomes and never acts on them: the dispatcher reads them and makes the move. `GET .../workflow` always has `outcomes`, `{}` when there are none, and every listed lane with all three keys, `null` where unset. In a request or YAML file, `outcomes`, a lane's entry and each outcome may be left out.

The 9-lane `factory` example (`examples/workflows/factory.yaml` — `Backlog` rail, `Inbox`, `Propose`, `Approve`, `Implement`, `Verify`, `Land`, `Needs input`, `Archive` rail) defines outcomes for its three agent lanes (`propose`, `implement`, and `land`); `document-review.yaml` has none:

```yaml
outcomes:
  propose:
    done: approve
    needs-input: needs-input
    failed: needs-input
  implement:
    done: verify
    needs-input: needs-input
    failed: needs-input
  land:
    done: archive
    needs-input: needs-input
    failed: needs-input
```

It also shows the way round for another attempt. A card has at most one run per visit to a lane, so a failed run is retried in a new visit: the dispatcher moves the card to `needs-input` (the `failed` outcome), the owner moves it back with `"@previous"`, which starts a new visit to the lane, and a dispatcher claims it again there. Create a board with it as shown above, with `examples/workflows/factory.yaml` and the key `build`:

```
WORKFLOW=$(uv run --project server python -c 'import json, sys, yaml; print(json.dumps(yaml.safe_load(open(sys.argv[1]))))' examples/workflows/factory.yaml)
curl -X POST localhost:4180/api/v1/boards -H 'Content-Type: application/json' -d "{\"key\":\"build\",\"name\":\"Build\",\"actor\":\"owner\",\"workflow\":$WORKFLOW}"
curl localhost:4180/api/v1/boards/build/workflow
```

A board that adopted the `factory` example before outcomes existed keeps the workflow it has, without outcomes, until the owner replaces it again (one `PUT` with an `outcomes` block).

#### Aging limits

A workflow may name, per lane, how long a card may stay there before the overview (see "The overview") counts it as stuck, `stuck_after`, and, for a lane of kind `agent`, how long a run may stay open there, `run_stuck_after`, measured from the run's `claimed`:

```
"aging": {"approve": {"stuck_after": "2d"}, "implement": {"stuck_after": "3d", "run_stuck_after": "4h"}}
```

A duration is a whole number from 1, without leading zeros, followed by `m` (minutes), `h` (hours) or `d` (days), at most 365 days (`525600m`, `8760h`, `365d`), and is returned exactly as given. The lane must be a lane of the workflow; `stuck_after` is not allowed on a lane of kind `done`, and `run_stuck_after` only on a lane of kind `agent`. Anything else is refused with 400 naming the place, such as `workflow.aging.approve.stuck_after`. `GET .../workflow` always has `aging`, `{}` when there are none, and every listed lane with both keys, `null` where unset; a lane with neither is left out. In a request, `aging` and each limit may be left out or `null`, and a lane's entry may be left out; a lane's entry given as `null` is refused with 400. Limits are changed by replacing the workflow, and nothing but the overview uses them: no card is moved, no run is ended and no event is emitted because of them.

In a workflow YAML file, aging limits are kept under `aging`, and durations must be quoted because they start with a digit:

```yaml
aging:
  approve:
    stuck_after: "2d"
```

### Actor identity

With identity off, the default, every write names its `actor` and the server believes it. With identity on, every write must carry an access token, and the write is made as that token's actor, whatever the body says. A board's workflow then judges the proven name, so the dispatcher's token cannot make a move the workflow keeps for the owner, and only an owner's token can replace a workflow.

Reads stay open: board and card lists, cards, workflows, runs, the event stream and the web app need no token, with identity on or off. The one exception is `GET /api/v1/whoami` (below). The server listens on `127.0.0.1` only, so other machines cannot reach it, and its `Host` and `Origin` checks keep other sites' pages from writing through your browser. A web page you open can still make your browser send it requests the Origin check lets through, such as reads, so tokens keep nothing private: they decide who may change the board, not who may see it.

With identity on, any valid token may create a board, and so name itself an owner of that new board: rights come from each board's own workflow, which says which names are owners and dispatchers. A token is not limited to the boards that exist when it is made.

What identity does not stop: a program that runs as your own user, with your file access, can still read your token from your shell's file or environment or from the browser's profile, add its own token for `owner` with `kaban-server token add`, modify `kaban.db` in the data directory directly, or restart the server without `KABAN_TOKENS_FILE`. Identity separates actors only when they run without your file access, such as an agent in a sandbox or a container that is handed only its own token.

A token is `kaban_` followed by 64 lowercase hexadecimal characters, for example `kaban_0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef` (made up; a real one is random). The tokens file is JSON and holds, for each token, an `id`, the `actor`, the time it was `created` and the `sha256` of the token, never the token itself. It must be a regular file (not a symbolic link) that neither group nor others may read or write, and it must lie outside the data directory and the web app folder. Keep it in a private folder of its own; the commands do not create folders:

```
mkdir -m 700 ~/.config/kaban
export KABAN_TOKENS_FILE=~/.config/kaban/tokens.json
```

Manage tokens with the server's own command, run from the repository root with the same `KABAN_TOKENS_FILE` (or `[server].tokens_file` in `config.toml`), whether or not the server is running:

```
(umask 077; uv run --project server kaban-server token add owner > ~/.config/kaban/owner-cli-token)
uv run --project server kaban-server token add owner --save-keychain
uv run --project server kaban-server token add dispatcher
uv run --project server kaban-server token list
uv run --project server kaban-server token remove 0a1b2c3d
```

- `token add <actor> [--save-keychain [--keychain-service NAME] [--keychain-account NAME]]` creates the tokens file if needed (mode 600), prints the new token alone on standard output, and its `id` on standard error. With `--save-keychain` on macOS, it stores the token in macOS Keychain via `security -i` stdin (`service` defaults to `databeets.kaban`, `account` to `<actor>`) and prints only `keychain:<service>/<account>` to stdout. Without `--save-keychain`, the token is shown only then, so save it at once: `>` writes exactly the token and a line break to a file, and `umask 077` in the same subshell makes that file private from the moment it exists. Concurrent `token add` and `token remove` commands take turns, through a lock file beside the tokens file (`tokens.json.lock`); it holds no data, and a command that cannot get it within 10 seconds changes nothing and exits 2. An actor name is at most 100 characters. An actor may have several tokens, each with its own `id`.
- `token list` prints one line per token: `id`, `actor` and `created`, separated by tabs. It never prints a token or a hash.
- `token remove <id>` removes one token; exit code 1 when no token has that `id`.
- Exit code 2 for a usage error, an unset `KABAN_TOKENS_FILE`, a folder that does not exist, or a tokens file that cannot be used. `kaban-server` with any argument other than `token ...` is a usage error and starts nothing.

A token added or removed takes effect at the next write, without a restart: the server reads the tokens file again for every write. Prefer the commands to editing the file by hand.

Over plain HTTP a token goes only to `127.0.0.1`: the client connects there for `localhost`, and the web board takes a token only at `127.0.0.1`. HTTPS to `localhost` is not pinned to `127.0.0.1`; there the certificate check is what protects the token.

With identity on:

| Status | When |
| --- | --- |
| 401 | A POST, PATCH or PUT in the API space has no valid token: no `Authorization` header, a malformed one, two of them, or a token the file does not hold. The answer is always the same, with `WWW-Authenticate: Bearer realm="kaban"`. Send the token as `Authorization: Bearer <token>`; one in the address is never accepted. This check comes after `Host` and `Origin` and before everything else. |
| 403 | The body's `actor` is not the token's actor (letter case counts). This check comes after body validation (400) and before the workflow's rules. |
| 503 | The tokens file is missing, unreadable, open to group or others, or invalid while the server runs. Writes are refused until it is fixed; reads go on, and no restart is needed. |

`actor` may be left out of a write body, or be `null`: the token's actor stands in for it, and events carry that name. With identity off, `actor` is still required.

Switching identity on, before anything runs unattended:

1. Create the private folder and set `KABAN_TOKENS_FILE` in your shell, as above.
2. `(umask 077; kaban-server token add owner > ~/.config/kaban/owner-cli-token)`, and set `KABAN_TOKEN_FILE` to that file in your shell profile (see "Command-line client").
3. `kaban-server token add owner` again for the web board, and keep the printed token at hand for the first change you make there.
4. `kaban-server token add <name>` for each agent or dispatcher name, and hand each token to that actor only.
5. Start the server with `KABAN_TOKENS_FILE` set. It names the actors it found in one line on standard error. A start with a bad tokens file, or one inside the data directory or the web app folder, prints one line naming the setting or the file and exits 2.
6. In the web board, make one change; when the `Access token` dialog opens, paste the web token, then make the change again.

Switching it off: start the server without `KABAN_TOKENS_FILE`. The tokens and the file stay for later. The server never writes a token it receives into a response, an event, a card, the tokens file or its log, and it hides any token-shaped text (64 hexadecimal characters) in its log.

Ask which actor a token acts as with `GET /api/v1/whoami`. With identity off it answers `{"identity":false,"actor":null}` whatever it is sent. With identity on it is the one read that needs a token: it answers `{"identity":true,"actor":"dispatcher"}` for the dispatcher's token, and refuses a missing or unknown token as a write is refused (401 with the same `WWW-Authenticate` header and one error text for every refused token, or 503 while the tokens file cannot be used; the log line says `request refused` where a write's says `write refused`), so a program can check its token before its first write:

```
curl localhost:4180/api/v1/whoami -H "Authorization: Bearer $(cat ~/.config/kaban/owner-cli-token)"
```

### Runs

A run is the record of one agent attempt on a card while it sits in a lane of kind `agent`. Kaban stays passive: it records runs and emits events, and never starts an agent or moves a card for an outcome. A dispatcher (a separate program, acting as an actor of kind `dispatcher`) claims a card's run, the agent (or the dispatcher) marks it running and reports how it ended, and the dispatcher then moves the card as the workflow's `outcomes` say.

The examples use a board `runs` with the default workflow, whose `agent` lanes are `propose` and `implement`. Create it and a card, and move the card to `propose` (from the repository root; `CARD` keeps the new card's id):

```
curl -X POST localhost:4180/api/v1/boards -H 'Content-Type: application/json' -d '{"key":"runs","name":"Runs","actor":"owner"}'
CARD=$(curl -s -X POST localhost:4180/api/v1/boards/runs/cards -H 'Content-Type: application/json' -d '{"title":"Write the parser","actor":"owner"}' | uv run --project server python -c 'import json, sys; print(json.load(sys.stdin)["id"])')
curl -X POST localhost:4180/api/v1/boards/runs/cards/$CARD/move -H 'Content-Type: application/json' -d '{"lane":"propose","actor":"owner"}'
```

The move answers the card with `lane_revision` 2: the revision at which it entered `propose`, which names this visit to the lane (the `revision` of the `card.moved` event is the same number). Claim the visit, naming the agent that will report; then start the run and report `done` with a note and a cost in US dollars:

```
curl -X POST localhost:4180/api/v1/boards/runs/cards/$CARD/runs -H 'Content-Type: application/json' -d '{"actor":"dispatcher","lane_revision":2,"reporter":"agent:planner"}'
curl -X POST localhost:4180/api/v1/boards/runs/cards/$CARD/runs/r1/report -H 'Content-Type: application/json' -d '{"actor":"agent:planner","state":"running"}'
curl -X POST localhost:4180/api/v1/boards/runs/cards/$CARD/runs/r1/report -H 'Content-Type: application/json' -d '{"actor":"agent:planner","state":"done","note":"Proposal written.\nSee the comments.","cost_usd":0.42}'
```

A run has exactly the keys `id` (`r1`, `r2`, ... per card), `board`, `card`, `lane`, `lane_revision`, `state`, `skill` and `runner` (the lane's, as they were at the claim), `claimed_by`, `reporter`, `claimed`, `started`, `ended`, `end_reason` (`reported`, or `card-moved`), `ended_by`, `cost_usd`, `question` and `note`; an unset value is `null`. Its state goes `claimed`, then `running`, then `done`, `needs-input` or `failed`, which end it. An outcome may also be reported straight from `claimed`. A run is never reopened, and a repeated `running` answers the run unchanged and emits nothing. A report never moves the card, and a claim or report never changes the card or its revision.

Every card object has `run`, the run of the card's current visit to its lane, open or ended, as `id`, `state`, `runner`, `claimed_by`, `claimed`, `started` and `ended`; `null` when this visit has none. An agent is working on the card when `run.state` is `claimed` or `running`:

```
curl localhost:4180/api/v1/boards/runs/cards
```

A card has at most one run per visit to a lane. A second claim of the same visit, whatever the first run's state, is refused with 409, and its body carries that run, so a dispatcher whose claim answer was lost sees whether the run is its own:

```
curl -X POST localhost:4180/api/v1/boards/runs/cards/$CARD/runs -H 'Content-Type: application/json' -d '{"actor":"dispatcher","lane_revision":2}'
# 409 {"error":"...","reason":"run-exists","run":{"id":"r1","state":"done",...}}
```

Another attempt is a new run in a new visit: the card leaves the lane and enters it again (on the `factory` example, through `needs-input` and the owner's move back; see "Outcomes"). That is also how a failed run, or a stuck run cleared as `failed`, is retried.

After the outcome, the dispatcher reads `outcomes` from the board's workflow and moves the card with the `lane_revision` it acted on, so the move is refused (409, with the card as it is now, exactly like a stale `revision`) if the card has left that visit meanwhile. An edit of the card raises `revision` but not `lane_revision`, so it does not make this move stale:

```
curl -X POST localhost:4180/api/v1/boards/runs/cards/$CARD/move -H 'Content-Type: application/json' -d '{"lane":"approve","actor":"dispatcher","lane_revision":2}'
```

A move that takes a card with an open run out of its lane ends that run as `failed` with `end_reason` `card-moved` and `ended_by` the mover, in the same SQLite transaction; a move within the lane, an edit and a workflow replacement leave runs alone. The server never ends a run because of its age.

Read a card's runs (newest first), one run, and a board's open runs (by card number, so a restarting dispatcher finds what it had claimed):

```
curl localhost:4180/api/v1/boards/runs/cards/$CARD/runs
curl localhost:4180/api/v1/boards/runs/cards/$CARD/runs/r1
curl localhost:4180/api/v1/boards/runs/open-runs
```

Who may do what:

- Only an actor of kind `dispatcher` under the board's workflow may claim (403 otherwise).
- `running`, `done` and `needs-input` may be reported by the run's claimer or its `reporter`, names compared exactly; `failed` also by any actor of kind `owner` or `dispatcher`, which is how a stuck run is cleared. Anyone else gets 403.
- With identity off this guards against mistakes, such as an agent reporting under another run's id; any client can give any name. With identity on the names are the tokens' actors: an agent's token can report only runs that name it as `reporter` and cannot claim, and the owner's token can only end an open run as `failed`.

A report body is `{"actor", "state", "note"?, "cost_usd"?, "question"?}`. `note` is 1 to 4,000 characters, not blank, with the card body's character rules (tabs and line breaks allowed); `cost_usd` is a JSON number from 0 to 100,000; both come only with an outcome. `question`, only with `needs-input`, names a question comment of the card (`c1`, ...). A claim body is `{"actor", "lane_revision", "reporter"?}`. Unknown keys are 400, and `null` for an optional key means not given.

A claim refused by the state of the card answers 409 with `{"error", "reason"}`, checked in this order:

| `reason` | When |
| --- | --- |
| `not-agent-lane` | The card's lane is not of kind `agent`. |
| `lane-revision` | The `lane_revision` sent is not the card's. |
| `run-exists` | This visit already has a run, open or ended; the body also holds `run`. |
| `blocked` | The card depends on a card that is not in a lane of kind `done`. Moves are never refused for dependencies. |
| `runs-full` | The card holds 200 runs, the most. |

A report is refused with 409 and `reason` `run-ended` for a run that has ended. An unknown run is 404, like an unknown card, before the body is looked at. Each claim, start and end of a run emits one `run.changed` event on the stream, with the run's values and never its note; a move that ends a run emits its `run.changed` and then its `card.moved`.

A card's runs are stored in the `runs` table of `kaban.db`, ordered by id (`r1`, `r2`, ...), without changing the card's revision. Runs open when the server stops remain open after a restart.

One data directory is served by one server process, and the server makes sure of it: at start, before it reads any board, it locks the file `.kaban.lock` in the data directory (created empty if missing, never written to or deleted, and not part of any board) and holds the lock until it exits. A second server on a directory in use stops at once, with one line on standard error naming the data directory, and listens on nothing; the lock goes away with the first process, also when it is killed.

### Deleting a board

An owner of a board deletes it with a `POST` to its `delete` path, repeating the board's key in `confirm` (exactly: letter case counts and nothing is trimmed), so a request sent to the wrong address deletes nothing:

```
curl -X POST localhost:4180/api/v1/boards/runs/delete -H 'Content-Type: application/json' -d '{"actor":"owner","confirm":"runs"}'
# 200 {"board":{"key":"runs","name":"Runs","created":"..."},"cards":1,"deleted_at":"2026-11-28T09:30:05Z"}
```

The answer holds the board as it was, the number of cards its card list held, and `deleted_at` (matching the event's `at`). The board then leaves every read at once: `GET /api/v1/boards` no longer lists it, everything under `/api/v1/boards/<key>/` answers 404 (its cards, workflow, comments, runs and open runs), and it leaves `/api/v1/overview`. The stream carries one `board.deleted` event (`id`, `at`, `source`, `kind`, `board`, `actor`) and none for the board's cards. A stream filtered to the deleted board ends right after that event; connecting again with that filter answers 404 until a board with that key is created again, and then carries only the new board's events. Other boards are untouched and card numbers continue without reuse.

Who may delete, and what is refused, in the order of checks: an unknown board is 404 before the body is read; a body that is not exactly `actor` and `confirm`, or a `confirm` that is not the key, is 400; an actor that does not count as `owner` under the board's workflow (with identity on, the token's actor) is 403; while any card of the board has a run in state `claimed` or `running`, the delete is 409 with `{"error", "cards"}`, `cards` naming those cards by card number. End such a run first (an owner may report it `failed`), then delete again. A board whose workflow names no owner cannot be deleted through the API. Every refusal changes nothing and emits nothing.

Nothing is erased: boards are soft-deleted in SQLite (`kaban.db`) by setting `boards.deleted_at` (existing v1/v2 databases auto-migrate to v3 on startup). All board, card, dependency, comment and run rows stay intact in SQLite, hidden from active reads and the overview. The key is free at once: creating a new board with the same key archives the old soft-deleted board and its rows under `<key>-<YYYYMMDDTHHMMSSZ>` inside SQLite and creates a fresh empty board with the default (or given) workflow.

### The overview

`GET /api/v1/overview` answers, in one read across all boards, what waits on the owner, which cards agents work on, what waits on the outside, what is stuck and what was recently done. It is a query, not a board: it writes, stores and emits nothing, and needs no token with identity on.

```
curl localhost:4180/api/v1/overview
{"at":"2026-11-28T10:00:00Z","last_event":"1764324000000-000003","groups":[
 {"group":"waiting-on-me","count":1,"entries":[{"card":{"id":"task-0004","board":"build","lane":"approve", ...},
   "board_name":"Build","lane_name":"Approve","lane_entered":"2026-11-26T09:12:00Z","reasons":["lane-aged"]}]},
 {"group":"agents-working","count":0,"entries":[]}, ...]}
```

`at` is the server's time of the answer, in whole seconds; every rule compares with it, and a time after it counts as no time passed. `groups` holds the five groups in this order, each with its `count` and its `entries`:

| Group | Holds every card | Ordered by |
| --- | --- | --- |
| `waiting-on-me` | in a lane of kind `gate` | `lane_entered`, oldest first |
| `agents-working` | whose `run` is `claimed` or `running`, in any lane | the run's `claimed`, oldest first |
| `waiting-outside` | in a lane of kind `waiting` | `lane_entered`, oldest first |
| `stuck` | with at least one stuck reason | `lane_entered`, oldest first |
| `recently-done` | in a lane of kind `done` it entered within the last 7 days | `lane_entered`, newest first |

Ties are ordered by board key, then card number. A card is in every group whose rule it meets, so a card that waits on the owner for too long is in both `waiting-on-me` and `stuck`, and each `count` counts its own group: do not add them up. A card in a `queue` lane, or in an `agent` lane with no open run, is in no group unless it is stuck. The stuck reasons, listed in `reasons` of every entry in this order (`[]` when there are none):

- `run-failed`: the card's `run` (the run of its current visit to its lane) ended `failed`; it clears when the card leaves the lane;
- `run-stalled`: the card's `eta_status` is `stuck`;
- `run-aged`: its run is still open, and the lane's `run_stuck_after` has passed since the run's `claimed`;
- `outcome-not-moved`: its run ended `done` or `needs-input` at least 60 seconds ago and the card is still in the lane, so no dispatcher made the workflow's move;
- `lane-aged`: the lane's `stuck_after` has passed since the card entered the lane.

Each entry holds exactly `card` (the card as the card list returns it, never the body: `run`, `open_questions` and the rest are there), `board_name`, `lane_name`, `lane_entered` (when the card entered its lane) and `reasons`. `?limit=<n>`, 0 to 500 (default 100), caps the entries of each group while `count` stays the true number, so `?limit=0` answers counts only; `?group=<id>` answers that one group. A bad value, or either parameter given twice, is 400.

The macOS app's Dock badge and its list of cards come from one read:

```
curl 'localhost:4180/api/v1/overview?group=waiting-on-me'
curl 'localhost:4180/api/v1/overview?group=waiting-on-me&limit=0'
```

`last_event` is the id of the latest event the server emitted before the answer, or `null` when it has emitted none since it started (creating a board emits none); the answer reflects every event up to it and none after. A client that shows the overview connects to `GET /api/v1/events/stream` first, then reads the overview, and reads it again after any event whose id sorts after `last_event` (every event when it is `null`), after every reconnect, and at least once a minute: a card becomes stuck, or leaves `recently-done`, by time alone, and no event says so.

The server records when each card entered its lane (`lane_entered` in `kaban.db`): its `created` time, then the time of each move that changes its lane. Edits, ETA updates, comments, runs and workflow replacements leave it alone. It is not a key of the card object itself, and is returned on each overview entry.

### Serving the web app

Build the app, then start the server with the built folder, from the repository root:

```
(cd web && npm run build)
KABAN_WEB_DIR=web/dist uv run --project server kaban-server
```

Open `http://127.0.0.1:4180/`. The app's own addresses such as `/boards/factory` answer with `index.html`, so a reload works. A missing file under `/assets/` answers 404. Files are read on each request, so a rebuild is served without a restart. Files under `assets/` are sent with `Cache-Control: public, max-age=31536000, immutable`, so every file there must have a fingerprinted name (Vite does this); a file whose bytes change under the same name would stay stale in browsers for a year.

Quality gate, run from `server/`:

```
uv run ruff format --check .
uv run ruff check .
uv run mypy
uv run pytest
```

## Command-line client

`kaban` works a board from any shell, through the server's HTTP API alone. It is a separate `uv` project in `cli/` that imports nothing from the server. Its one dependency beyond the Python standard library is PyYAML, pinned to an exact version, which reads workflow files; everything else is the standard library.

Run it from the repository root without installing anything:

```
uv run --project cli kaban board list
```

Or install it once, so `kaban` is on your `PATH` (`--editable` makes it follow the checkout; after a change to `cli/pyproject.toml` add `--reinstall`):

```
uv tool install --editable ./cli
```

The workflow commands brought the dependency with them, so a client installed before them needs `uv tool install --editable --reinstall ./cli` once.

If the server was ever installed as a `uv` tool before it was renamed, that tool also owns the command `kaban` and the install above refuses. Run `uv tool uninstall kaban` first, then check that the remaining `kaban` is the client: `uv tool list` shows `kaban-cli`, and `command -v kaban` points into `uv`'s tool directory. An old checkout environment that is still activated can shadow the client until `uv sync --project server` is run again.

Settings follow strict precedence: CLI flag > `KABAN_*` environment variable > `[client]` in `~/.config/databeets/config.toml` > top-level `url` in `config.toml` > default (skipped when `KABAN_NO_CONFIG=1`):

| What | Flag | Environment / `config.toml` | Default |
| --- | --- | --- | --- |
| Server address | `--url` | `KABAN_URL`, `KABAN_PORT`, `[client].url`, `[client].port`, top-level `url` | `http://127.0.0.1:4180` |
| Board | `--board`, `-b` | `KABAN_BOARD`, `[client].board` | none: card commands refuse |
| Actor | `--actor` | `KABAN_ACTOR`, `[client].actor` | `owner` (when `--actor`, `KABAN_ACTOR`, `[client].actor`, and token are all unset) |
| Access token | none | `KABAN_TOKEN`, `KABAN_TOKEN_FILE`, `KABAN_TOKEN_REF`, `[client].token_ref` | none |
| Output | `--json` | none | readable text |

An address is `http://` or `https://`, a host and an optional port, with no path. The settings flags may come before or after the command. Proxy variables are ignored.

For a server with actor identity on (see "Actor identity"), provide your token via `KABAN_TOKEN`, `KABAN_TOKEN_FILE`, `KABAN_TOKEN_REF`, or `[client].token_ref` in `~/.config/databeets/config.toml` (never put a plaintext `token` key in `config.toml`; other Databeets top-level keys/sections in the shared `config.toml` are preserved). Secret references support `keychain:<service>/<account>` (macOS Keychain), `file:<path>` (enforces regular file and mode `0600`), and `env:<VAR>`. Manage macOS Keychain credentials and `[client].token_ref` with `kaban auth`:

```
kaban auth login --token-stdin --write-config   # stores in Keychain via security -i stdin, sets [client].token_ref
kaban auth status [--json]                      # shows config path, resolved URL, token source, and keychain presence
kaban auth logout                               # deletes the Keychain entry
```

Or use a private token file (`chmod 600`), handing an agent only its own token:

```
export KABAN_TOKEN_FILE=~/.config/kaban/owner-cli-token
```

Prefer `kaban auth login` / `KABAN_TOKEN_REF` or `KABAN_TOKEN_FILE`. Do not type a real token into an `export KABAN_TOKEN=...` line: the shell keeps it in its history file. `KABAN_TOKEN` is meant for a harness that sets the environment itself.

The token is sent as `Authorization: Bearer <token>` on writes only (`board create`, `board delete`, `card add`, `card edit`, `card eta`, `card move`, `card comment`, `workflow replace`, `run claim`, `run start`, `run report`) and on `whoami`; reads, `watch` and `card wait` never send it and never look at the settings. With a token set, `--actor`, `KABAN_ACTOR`, and `[client].actor` are optional: without them no `actor` is sent and the server uses the token's, and with them the server refuses a name that is not the token's (403). Without a token, `--actor`, `KABAN_ACTOR`, and `[client].actor` also default to `owner`. A token that is not `kaban_` and 64 lowercase hexadecimal characters, an unreadable token file, or plain `http://` to a host other than `127.0.0.1` or `localhost` is a usage error (exit 2) before any request; so is `http://[::1]`, because the server does not listen there and any local program could. For `http://localhost` with a token, the client connects to `127.0.0.1` alone, whatever the name resolves to. The client never prints the token. A write refused with 401 keeps exit code 1, and its text line ends with which setting to look at: `(this server needs an access token: set KABAN_TOKEN or KABAN_TOKEN_FILE)`, or `(the access token from KABAN_TOKEN was refused)`. With `--json` the error object is as for any refusal, with `status` 401.

Commands, with the board and actor taken from the settings above (examples are for a server on port 4180):

```
export KABAN_ACTOR=owner KABAN_BOARD=factory
kaban board create factory "The factory"       # one line: key and name
kaban board list                               # one line per board, ordered by key
kaban board delete factory --confirm factory   # soft-delete a board (never prompts; --board refused)
kaban card add "Fix the login page" --body "The button does nothing."
kaban card add "Write tests" --type duty:triage --impact 2 --urgency 3 --depends-on task-0001
echo "A longer text" | kaban card add "From a pipe" --body-file -
kaban card list --lane inbox                   # id, lane and title per card
kaban card show task-0001                      # every field, then the body
kaban card edit task-0001 --title "Fix the login form" --latest
kaban card edit task-0001 --body-file - --revision 1 < notes.md
kaban card edit task-0001 --clear goal --clear depends-on --revision 2
kaban card eta task-0001 --eta 2026-12-01T18:00:00Z --status on-track --note "Tests running"
kaban card eta task-0001 --clear
kaban card move task-0001 needs_input          # id, lane and revision
kaban card move task-0001 approve --revision 3 # refused (exit 5) if the card has changed since
kaban card wait task-0001 approve --timeout 600  # returns once the card is in the lane
kaban card comment task-0001 --question --text "Which store should it use?"
kaban card comment task-0001 --answers c1 --text "Use files."
kaban card comment task-0001 --text-file - < notes.md
kaban card comments task-0001                  # every comment, oldest first
kaban watch                                    # one line per card move, edit, comment, run change or board delete
kaban board create docs "Design reviews" --example document-review   # a board with a workflow
kaban workflow show --board docs > docs.yaml   # the board's workflow as an editable file
kaban workflow replace --board docs --workflow-file docs.yaml   # board and lane slugs
```

`card show` prints one `name: value` line for each of the 21 card fields (`-` for one that is not set; plus a `children:` line when child cards exist), then an empty line and the whole body. Line feeds and tabs in the body are kept, other control characters are escaped as everywhere in text output; a card with no body prints the field lines only:

```
id: task-0001
board: factory
title: Fix the login form
lane: needs-input
type: -
goal: -
impact: 2
urgency: -
source: -
repo: -
change: -
depends_on: -
ai_budget_usd: -
external_ref: -
start_date: -
due_date: -
parent_id: -
revision: 4
lane_revision: 3
created: 2026-11-28T09:00:00Z
updated: 2026-11-28T10:12:03Z

The button does nothing.
```

`card comment` adds a comment to a card: a plain one, a question with `--question`, or with `--answers <comment id>` the answer to that question of the same card (not both). The text comes from exactly one of `--text` and `--text-file` (a path, or `-` for standard input), and is sent as it is; empty contents from `--text-file` are refused. It prints one line: the card's id, the new comment's id and its kind (such as `task-0001`, `c2` and `answer`, separated by tabs); with `--json`, the comment as the server answered it. Exit code 4 means no such card, 5 a question that already has its answer or a card whose comments are full, 1 any other refusal (such as an answer naming no question of the card). `card comments` needs no actor and prints each comment, oldest first: a header line with its id, time, author and kind, then `answers <id>` for an answer or `open` for a question without an answer, separated by tabs, then its whole text with each line indented by two spaces (line feeds and tabs kept, other control characters escaped as elsewhere), and an empty line between comments (the tabs are shown as spaces here):

```
c1  2026-11-28T10:00:00Z  agent:writer  question
  Which store should it use?

c2  2026-11-28T10:12:03Z  owner  answer  answers c1
  Use files.
```

`card edit` changes only the fields it is given: `--title`, the field options of `card add`, `--body` or `--body-file` (a path, or `-` for standard input), and `--clear <field>`, repeatable, which empties an optional field (`goal`, `depends-on`, `ai-budget-usd`, `external-ref`, `start-date`, `due-date`, `parent-id`, and the others of the field options; `_` may stand for `-`). Title and body cannot be cleared, and a field cannot be set and cleared in one command. Empty contents from `--body-file` are refused (an empty pipe would otherwise wipe a card's text); to empty a body on purpose, use `--body ""`. An edit may specify `--revision N` (refused with exit code 5 if the card is no longer at revision N) or `--latest` (cannot be combined with `--revision`; the client reads the card and then writes); when neither `--revision` nor `--latest` is given, it behaves like `--latest` and applies to the latest revision. **Omitting `--revision` (or passing `--latest`) is checked only against a change between the client's own read and its write**, so an agent that read a card, decided, and then edits should pass the revision it read with `--revision`. An edit that changes nothing succeeds and says `unchanged`; the text line otherwise is the id, the lane and `revision <n>`. `card move` takes an optional `--revision N` in the same way, and `--lane-revision N` (see the `run` commands below).

A conflict (exit code 5) from a stale revision carries the card as it is now: with `--json` the error object on standard error has a third key, `card`, holding the card as the server sent it, so a script can merge and retry; in text the line ends with `(the card is now at revision 4)`.

```
$ kaban card edit task-0001 --title "Late" --revision 1 --json
{"error":"...","status":409,"card":{"id":"task-0001","title":"Fix the login form","revision":4, ...}}
```

`card add` also takes `--goal`, `--source`, `--repo`, `--change`, `--external-ref`, `--ai-budget-usd`, `--start-date`, `--due-date`, `--parent-id` and a repeatable `--depends-on`. Lane names are accepted in any letter case with `_` or a space for `-`, so `needs_input` and `"Needs input"` both mean `needs-input`; the server judges the result. `watch` prints a line for each edit too: the same first three columns as a move (time, board, card), then `updated` where a move has its old lane, then the lane, the actor and the changed field names joined by `,`; `cut -f5` is the lane for both. With `--json` it prints each event as received, so a script that read only moves must now branch on `kind` (`card.moved` or `card.updated`). `watch` prints a comment as the time, board and card, `commented` where a move has its old lane, the comment's id and kind, `answers <id>` for an answer (`-` otherwise) and the actor; with `--json`, `kind` is `card.commented`. `card wait` still ends only on a move. `watch` follows one board (`--board` or `KABAN_BOARD`) unless `--all-boards` is given, and ends with exit code 3 when the connection is lost, because the stream has no replay: restart it and read the card list again.

#### Workflows from the command line

`kaban board create KEY NAME` takes at most one of `--workflow-file PATH` (`-` is standard input) and `--example NAME`, and sends the definition with the new board. `kaban workflow replace` takes exactly one of the same two and replaces the workflow of the board named by `--board` or `KABAN_BOARD`; it needs an actor like every write, and the server refuses one who is not an owner of the board (exit 1). `kaban workflow show` prints the board's workflow and needs no actor. The eight shipped examples (`factory`, `document-review`, `amy`, `reviews`, `writing`, `incidents`, `projects`, and `personal`) are the files in `examples/workflows/`, copied into the client, so `--example` works wherever the client is installed. The loop for changing a workflow is show, edit the text, replace:

```
kaban workflow show > docs.yaml
# edit docs.yaml: rename a lane, add a transition
kaban workflow replace --workflow-file docs.yaml
```

(with `KABAN_BOARD=docs` set, or `--board docs` on both commands).

The text of `workflow show` is YAML in the canonical workflow format, and `workflow replace` takes it back unchanged. A key whose value is `null` (an unset `skill` or `runner`) is left out of that text, and the server reads a missing key and a `null` as the same. Keys the client does not know are passed through whole in both directions. A workflow that holds a number, `true`, `false` or a `null` inside a list cannot be written as YAML: `workflow show` then exits 6 and says to use `--json`, which prints the API's answer exactly. A file for `--workflow-file` is YAML in that form, or JSON of the same shape (a file whose first character other than white space is `{` is read as JSON and never as YAML, and may hold any JSON value, so `workflow show --json` output can be sent back; JSON that is not valid is refused, a top-level YAML flow mapping included). The client refuses a file it cannot read, before any request, with exit 2 and a message that names the line (`line 4`) and, for a word, its place (`lanes[0].name`). It refuses: more than 262,144 bytes, text that is not UTF-8, an empty file, a top that is not one mapping, more than one YAML document, anchors, aliases, tags, merge keys (`<<`), blocks of text (`|` and `>`), a key given twice in one mapping, JSON with a repeated key, `NaN` or an infinity, and an unquoted word that some readers take for something other than text (`no`, `off`, `y`, `null`, a number, `*`, `@previous`: write them in quotes). Everything else is the server's to judge, and its message is shown as it is, with the usual exit codes: 400 and 403 exit 1, an unknown board exits 4.

A replacement that would drop lanes that still hold cards is a conflict (exit 5) that names them: with `--json` the error object has a third key, `lanes`, as the server sent it, and in text the line ends with `(lanes that hold cards: implement, verify)`.

A value follows its option after a space or `=` (a short option glued to its value, `-balpha`, is refused), and is always taken as it is, also when it starts with `-` (`--body "-v"`). Any other argument that starts with `-` must be an option (`-WIP`, `-5` and `-` are refused with exit code 2); text that starts with `-` goes after `--`, which comes after the command and its options (a `--` before the command is refused): `kaban card add --board factory -- "-WIP"`. With `--json`, standard output is only ever the API's JSON, so `--help` together with `--json` is a usage error (exit code 2). Text that cannot be encoded as UTF-8 in an argument is also a usage error.

Text output is for people and may change; control characters, direction marks and overrides, the line and paragraph separators and invisible format characters (zero-width spaces and joiners, U+2060 to U+2064, U+FEFF) in what the server sends are written as `\u001b`, `\u202e` or `\u200d` in it and in error lines (a tab inside a title too); an emoji built with a zero-width joiner shows the joiner as `\u200d`. With `--json`, a command prints exactly the API's JSON response on one line (`watch` prints one event per line), and errors go to standard error as `{"error": "...", "status": 404}` with `status` `null` when there was no HTTP answer. **Agents should use `--json`, and `--timeout` on `card wait`** (a harness may cut off a long call; exit code 7 tells "still waiting" apart from failure).

Exit codes:

| Code | Meaning |
| --- | --- |
| 0 | success |
| 1 | refused: the server answered 4xx other than 404 and 409; its own message is on standard error |
| 2 | usage error, found before any request |
| 3 | server unreachable (nothing listens, no complete answer in 10 seconds, `watch` lost its connection, or `card wait` could not reach the server at its start) |
| 4 | not found (404) |
| 5 | conflict (409) |
| 6 | unexpected answer: a 3xx or 5xx, or something that is not the Kaban API (often a wrong `--url`) |
| 7 | `card wait` ran out of time (the limit is on the whole call; after the server has once answered, `card wait` reconnects until then) |

The `run` commands record agent attempts (see "Runs" for the rules); they act on the board from `--board` or `KABAN_BOARD`. `run claim`, `run start` and `run report` need an actor (or a token); `run list`, `run show` and `run open` do not. Examples for the board `runs` of "Runs", where `$CARD` is in `propose` at `lane_revision` 2:

```
kaban run claim $CARD --lane-revision 2 --reporter agent:planner --board runs --actor dispatcher
kaban run start $CARD r1 --board runs --actor agent:planner      # card, run and state
echo "Proposal written." | kaban run report $CARD r1 done --note-file - --cost-usd 0.42 --board runs --actor agent:planner
kaban run list $CARD --board runs        # id, state, lane, runner, claimed_by, claimed; newest first
kaban run show $CARD r1 --board runs     # one key: value line per key, then the note
kaban run open --board runs              # card, run, state, lane, runner, claimed_by of each open run
kaban card move $CARD approve --lane-revision 2 --board runs --actor dispatcher
kaban whoami                             # identity off, or identity on and the token's actor
```

A dispatcher takes the `lane_revision` from the `card.moved` event it acts on (its `revision`) or from the card, and passes it both to `run claim` and to the outcome's `card move --lane-revision`, which is refused (exit 5, with the card) once the card has left that visit; an edit does not make it stale. `--lane-revision` on `run claim` is required, a positive whole number. The outcome of `run report` is `done`, `needs-input` or `failed`, written in any letter case with `_` or a space for `-`. `--note` or `--note-file` (a path, or `-` for standard input; empty contents are refused) gives the note, `--cost-usd` the cost as a decimal number (sent with the digits as written; `1e3` is refused), and `--question` the id of the question comment, for `needs-input`. A claim refused because the visit already has a run exits 5 and names that run: in text the line ends with `(run r1 is failed, claimed by dispatcher)`, and with `--json` the error object has a third key, `run`. Other refusals keep the usual exit codes: 409 is 5, 404 (an unknown card or run) is 4, and 400 or 403 is 1. `run show` keeps the line feeds and tabs of the note and escapes other control characters. `whoami` needs no board or actor; it takes the token as a write does, so a bad token setting is exit 2 and a refused token exit 1 with the hint above.

`watch` prints a run change as one line too: time, board, card, `run`, the run's id, its state, the run's lane and the actor. A move that ends a run prints the run's line (`failed`) before the move's. With `--json` the event is printed as received (`kind` `run.changed`). `card wait` ignores run events.

#### The overview from the command line

`kaban overview` prints the overview across every board (see "The overview"). It needs no board and no actor, and ignores `--board` and `KABAN_BOARD`:

```
kaban overview                    # all five groups
kaban overview waiting-on-me      # one group: waiting-on-me, agents-working,
                                  # waiting-outside, stuck or recently-done
kaban overview --counts           # the header lines only (sends limit=0)
kaban overview stuck --json       # the API's answer, on one line
```

The group is read as a lane name is, so `Waiting_On_Me` and `"Recently done"` work; anything else, or two groups, is exit code 2 before any request. The text has one header line per group, its id and count, and under it one line per entry, starting with two spaces: the board key, the card id, the lane, then for `agents-working` the run's state, its runner (`-` when unset) and its `claimed`, for `stuck` the reasons joined by `,`, and for the other groups the time the card entered its lane; then `question` when the card has an open question, and the title. When the server sent fewer entries than the count (it sends at most 100 per group), a last line says `and <n> more`.

```
waiting-on-me  2
  build  task-0004  approve  2026-11-26T09:12:00Z  Fix the login page
  docs  task-0009  awaiting-decision  2026-11-28T08:00:00Z  question  Pick a store
agents-working  1
  build  task-0011  propose  running  planner  2026-11-28T09:30:00Z  Plan it
waiting-outside  0
stuck  1
  build  task-0004  approve  lane-aged  Fix the login page
recently-done  0
```

### MCP server

`kaban mcp` lets an agent harness with no shell work a board through the Model Context Protocol (MCP). The harness starts it as a child process and speaks MCP over its standard input and output: one JSON-RPC message per line, until the harness closes its input (exit 0). It is a client of the HTTP API like every other `kaban` command, with no listener of its own, and it sends no request before the first tool call, so it starts even when the server is not up yet. Standard output carries protocol messages only; standard error gets one line at the start (`kaban mcp: serving board alpha as agent:writer`) and nothing else in normal operation. A start-up refusal is exit 2 with one line on standard error.

An MCP server entry for a harness, for one agent's run (the exact form is the harness's own):

```
{
  "command": "kaban",
  "args": ["mcp"],
  "env": {
    "KABAN_URL": "http://127.0.0.1:4180",
    "KABAN_BOARD": "factory",
    "KABAN_TOKEN_FILE": "/run/secrets/kaban-token",
    "KABAN_CARD": "task-0042",
    "KABAN_RUN": "r1"
  }
}
```

Without installing, the command is `uv run --project <checkout>/cli kaban mcp`.

| What | Option (after `mcp`) | Environment | Rule |
| --- | --- | --- | --- |
| Address | `--url` | `KABAN_URL`, `KABAN_PORT` | as for every command |
| Board | `--board`, `-b` | `KABAN_BOARD` | needed, unless `--all-boards` |
| All boards | `--all-boards` | none | not with `--board`; `KABAN_BOARD` is ignored |
| Card | `--card` | `KABAN_CARD` | the default card; one board only |
| Run | `--run` | `KABAN_RUN` | the default run; needs a card |
| Actor | `--actor` | `KABAN_ACTOR`, `[client].actor` | defaults to `owner` when unset and no token is set |
| Token | none | `KABAN_TOKEN`, `KABAN_TOKEN_FILE`, `KABAN_TOKEN_REF` | read and checked at start; sent on writes and on `whoami` only |

Scope: a session started with a board reaches that board only, and its tools take no board argument. With `--all-boards` every card tool takes a required `board`, and `list_boards` and `overview` are offered too. A card and run setting are defaults, not limits: the tools' `card` and `run` arguments become optional, and a card the model names wins. No tool takes an actor: every write is made as the session's actor, or with only a token as the token's actor.

The tools, in this order: `whoami`, `list_boards` (all boards), `list_cards`, `show_card`, `create_card`, `edit_card` (takes optional `revision` for optimistic concurrency; omitting it applies to the latest revision), `move_card`, `allowed_moves`, `list_comments`, `add_comment`, `ask_question`, `answer_question`, `list_runs`, `show_run`, `start_run`, `report_run` and `overview` (all boards). A success carries the API's answer as `structuredContent` and the same JSON as text. Every refusal, by the server or by the program's own check of the arguments, is a tool result with `isError` true and `{"error", "status", "hint"}` (plus `card` for a conflict that carries one), never a protocol error; `status` is `null` when there was no HTTP answer or the program refused the arguments. Text from the board reaches the model only inside JSON strings, with the escaped set (control, direction and invisible format characters) written as `\uXXXX` escapes, and a lone surrogate from the server replaced by U+FFFD. All the requests of one tool call share one 10-second limit, and an answer of the server larger than 4 MiB is not read (a tool error). At most 10 tool calls a second are started; more are tool errors that say to wait.

The protocol: revision `2026-07-28` (no handshake; every request carries its version in `_meta`, and `server/discover` answers what the program offers), and the `initialize` handshake of `2025-11-25` and `2025-06-18` for harnesses that open with it. Only tools are offered: no resources, prompts or logging, and `subscriptions/listen` is acknowledged with nothing to deliver.

The CLI test suite drives `kaban mcp` over real pipes against a real server, and `e2e/test_mcp_sdk_e2e.py` exercises it end-to-end with the official Python MCP SDK (see "End-to-end tests").

To try it by hand, against a server you started:

```
printf '%s\n' '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-11-25","capabilities":{},"clientInfo":{"name":"try","version":"1"}}}' '{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"list_cards","arguments":{}}}' \
  | KABAN_BOARD=alpha KABAN_ACTOR=agent:try kaban mcp
```

What it does not do: claim runs, list a board's open runs, create or delete boards, replace workflows, manage tokens, wait for a card to reach a lane, or stream events. Those stay with the owner's and the dispatcher's own tools.

Quality gate, run from `cli/`:

```
uv run ruff format --check .
uv run ruff check .
uv run mypy
uv run pytest
```

The tests include a contract check against `cli/tests/openapi.snapshot.json`, a saved copy of the server's OpenAPI document. After any change to the server's API, start the server and run `uv run python scripts/snapshot_openapi.py [address]` from `cli/` to refresh it. Save a second copy from a server with actor identity on (`KABAN_TOKENS_FILE` set; a file with no tokens will do) with `uv run python scripts/snapshot_openapi.py <address> openapi.identity.snapshot.json`: the contract tests read both. An end-to-end test starts the real server with `uv run --project ../server kaban-server`.

## Web app

The board is a single-page app in `web/` (React, TypeScript and Vite). Node 26 and npm 11 are needed for development only; the built app is static files. Everything below runs from `web/`.

The board draws the lanes of each board's own workflow, read from `GET /api/v1/boards/<key>/workflow`, in the workflow's order and with its names. A board is drawn only once its workflow and its cards have been read; a failed read says so and offers `Retry`. A lane whose display is `rail` shows as a narrow rail with its name and card count, closed each time the board is shown, and opens on demand; a lane of kind `done` counts `<recent>/<total>` and hides cards older than a week. Such a lane lists its cards newest first by `updated` (highest card number first for equal times), also the older cards once shown; every other lane lists by card number. This order is the page's only: the API still lists cards by ascending card number. The app acts as the actor name `owner` and counts as the kind its workflow gives that name (`actors.owner` and `actors.dispatcher`; any other name is an agent), and it offers only the moves the workflow allows that kind: in each card's move control, as drop targets, and for Shift with an arrow key. A card with no allowed move has its move control disabled. Moving a card out of a `gate` lane asks first, except out of the lane `needs-input`. The waiting count on other boards counts each board's own `gate` lanes. When a board's workflow is replaced while it is open (the `workflow.replaced` event), the board redraws without a reload and keeps an open card panel, the composer's text (a start lane drawn as a rail is opened for it) and open rails. New cards land in the workflow's start lane. A server without `add-board-workflows` is not drawn.

A card opens in a panel over the board: click it, or press Enter while it has keyboard focus. The panel shows all of the card, including its text, as plain text, and edits and saves it (`Save`, or Control or Command with Enter). The open card is part of the address, `/boards/<key>/cards/<id>`, so a reload or a pasted address shows the same card, and the browser's back button closes the panel. The panel needs a server with the change `add-card-read-and-edit` (reading and editing one card, the `revision` of a move, and `card.updated` events); an older server cannot read a card for it.

Under the card's fields the panel shows its comments, oldest first, as plain text, and lets you add one (`Add comment`, or Control or Command with Enter in `New comment`). Each open question has an `Answer <id>` control; when the card is in a lane of kind `gate` and the board lets you move it back to the lane it came from, the answer can be sent together with that move (`Send answer and send back to <lane>`): the answer is saved first, then the move follows the panel's usual rules, including the confirmation for leaving a gate. A card with an open question shows `Question` on the board. Comments need a server with the change `add-card-comments`.

To delete the shown board, open `More` and choose `Delete this board`, the last entry, set apart from the boards and `New board`; no other control of the page deletes a board. The dialog names the board, says how many cards go with it and that its data is kept in the database (see "Deleting a board"), and enables `Delete board` only once you have typed the board's key exactly. `Cancel` or Escape closes it and deletes nothing. A refusal (an agent still working on one of its cards, say) is shown in the dialog with the server's words, and the dialog stays open. While the connection is down, `Delete board` waits until it is back. After the delete the page shows the board that `/` would show (or `No boards yet` when none is left), and going back does not return to the deleted board. Other pages open on the same server follow at once: one showing the deleted board closes its card panel and any open confirmation without sending, and shows `Board <key> not found`; the others drop the board from their top bar.

A card with an agent working on it shows `Claimed` or `Running`, the runner's name when the lane has one, and since when, in both densities; a card whose run of its current visit to the lane ended shows `Run failed`, or `Waiting to be moved` after an outcome (`done`, `needs-input`), with the time it ended. All of it comes from each card's `run` in the card list, and a `run.changed` event reads that one card again, so the marker follows without a reload. A move clears it: the next visit has no run yet. The marker needs a server with the change `add-runs`.

The overview, at `/overview` and behind the `Overview` link at the start of the top bar, shows every board at once in five groups, read with `GET /api/v1/overview`: `Waiting on me` (cards in a `gate` lane), `Agents working` (an open run: `Claimed` or `Running`, the runner or `No runner`, and since when), `Waiting on the outside` (cards in a `waiting` lane), `Stuck` (why, in words: `Run failed`, `Run stalled`, `Run open too long`, `Waiting to be moved`, `In <lane> too long`) and `Recently done` (when it was done). Each group shows its count; each entry its card's id, title, board, lane, `Question` for an open question, `Stuck` when it is also stuck, and how long it has waited. A group the server cut short says `<n> more not shown`, an empty one `Nothing here`. The page reads the overview once the live connection is up, again within a second or two of every change on the stream, on every reconnect, when the page is shown again, and every 60 seconds while it is visible and live (aging has no event). Each entry in `Waiting on me` has one button per move its board's workflow allows, named `Move <id> to <lane>`; a button asks the same confirmation as on the board for leaving a gate (`Approve`, `Send back`, `Accept`, ...), then sends the move with the revision the page showed, and the list follows. Activating an entry (a click outside its buttons, or Enter) opens the card in the same panel as on its board, at `/overview/boards/<key>/cards/<id>`; closing it returns to `/overview` and to the entry. The top bar on the overview shows the three boards opened most recently, none as current, each with its waiting count; opening the overview does not change which board `/` opens. The overview needs a server with the changes `add-overview` and `add-runs`; an older server answers 404, which the page shows with `Retry`.

```
npm ci
```

Start a Kaban server first (see above), then either of:

| Command | Address | Use |
| --- | --- | --- |
| `npm run dev` | `http://127.0.0.1:5173/` | Day-to-day work, with live reload. |
| `npm run build && npm run preview` | `http://127.0.0.1:4173/` | The built app, as the server will serve it. |

Both forward `/api` to the Kaban server at `http://127.0.0.1:${KABAN_PORT:-4180}`; set `KABAN_PORT` when the server listens on another port, for example `KABAN_PORT=4111 npm run dev`.

Open the app at `http://127.0.0.1:<port>` or `http://localhost:<port>`, never over `https`, a LAN address or another host name: the Kaban server refuses any other `Host` or `Origin` (421 and 403), and the app then tells you which address to use.

Against a server with actor identity on, the board asks for an access token the first time a change is refused for the lack of one: the change is undone, a notice explains why, and the `Access token` dialog opens. Paste a token made with `kaban-server token add owner` (it must belong to `owner`, the name the board sends), choose `Save token`, then make the change again; the board does not repeat it by itself. Open the board at `http://127.0.0.1:<port>` when you use a token: over plain HTTP the page takes, keeps and sends a token only at that address (or over HTTPS). At `localhost` or any other host the dialog offers no field, only a link to the same page at `127.0.0.1`, and changes go without a token. The token is kept in this browser's local storage under `kaban.accessToken`; if the browser refuses to store it, it lasts until the page is reloaded, and the dialog says so before you save. It is sent on changes only, never on reads, and never shown again: the top bar's `Access token` control opens the dialog to replace it (`Save token`) or remove it (`Forget token`). Against a server with identity off, none of this appears.

The preview server sends the same `Content-Security-Policy` and `X-Content-Type-Options: nosniff` as `kaban-server` sends when serving the built app (the policy allows no inline scripts or styles, no `eval` and no form submission). The development server does not, because its live-reload code is injected inline, so check policy problems on the preview server or against `kaban-server` with `KABAN_WEB_DIR=web/dist` (see "Serving the web app").

The app's API types are written by hand in `src/api/types.ts` and checked against the server's OpenAPI document. With a server running, `npm run api:snapshot` saves that document to `src/api/openapi.snapshot.json` (it uses `KABAN_PORT` too); the contract test reads the saved file. Save the copy from a server with actor identity on with `npm run api:snapshot openapi.identity.snapshot.json`; the contract test reads both.

Quality gate, all of which must exit 0 (`npm run check` runs them in this order, then `npm run check:contrast`):

```
npm ci
npm run typecheck
npm run lint
npm run format:check
npm test
npm run build
```

`npm run build` also runs `npm run check:dist`, which fails when the build refers to another origin, holds inline code or a `data:` URL, or contains a file type the server does not serve. `npm run check:contrast` checks the colour pairs the app draws against WCAG AA in both themes.

Dependencies are pinned to exact versions in `package.json` and `package-lock.json`, and `.npmrc` sets `min-release-age=14` (only versions published more than 14 days ago are resolved), `strict-allow-scripts=true` (a dependency install script nobody approved fails the install), `save-exact=true` and `engine-strict=true`. After any dependency change, check that `npm approve-scripts --allow-scripts-pending` lists nothing and that `npm audit signatures` passes. Install scripts are approved or denied with `npm approve-scripts`, recorded in `allowScripts` in `package.json`.

## End-to-end tests

`e2e/` runs Playwright browser smoke tests (`test_web_smoke.py`) and official Python MCP SDK checks (`test_mcp_sdk_e2e.py`) against the real `kaban-server`, `kaban mcp`, and built `web/dist/` app. See `e2e/README.md` for prerequisites and options:

```
cd e2e && uv sync && uv run pytest
```

## License

MIT — see [LICENSE](LICENSE).
