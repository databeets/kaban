# Design

## Context

See `proposal.md` for why and what, and the delta specs for behaviour (`board-deletion` and `web-board-delete` hold most of it). This change is built after the planned changes listed in the proposal ("Order with the changes in flight"), so it starts from code that has identity, comments, runs, the overview, pings, tolerant card files, the client's workflow commands and the MCP program. Where this design names a module of one of those changes, it names the place that change's own design gives; the builder checks it against the code as built (task 1.1).

The server today (as far as this change cares):

- `MarkdownStore` loads every board folder under `boards/` at start and serves reads from memory: `_boards`, `_cards`, `_fingerprints` keyed by `(board, card)`, `_workflows`, `_workflow_prints`, and `_last_number`, the one card counter. The planned changes add per-card comments and runs (with their own fingerprints) and, with tolerant card files, unavailable cards, kept frontmatter entries and a problems list per board.
- `BoardService` runs every write under one `asyncio.Lock`, on the one event loop thread, which is also the only thread that touches the store. Reads are synchronous calls on that thread. The tolerant change adds a scan every second that takes up hand edits; it runs on the same loop.
- `EventHub.publish` puts each event on every matching subscriber's queue (a subscriber has an optional `board` filter, compared by key). `EventStream` writes queued events and comments until the client goes or the hub drops it.
- The web app holds one unfiltered stream, the board list, and per board its cards and workflow. The client is a standard-library program with a parser, commands, a core client and stream reader.

## Goals / Non-Goals

**Goals:**

- A delete is one atomic step on disk (one `rename`) and one synchronous step in memory, with no `await` between them, so every reader sees the board whole or gone, and a crash leaves it whole or gone.
- Nothing is lost: the folder moves byte for byte, hand edits and foreign files included.
- After a delete, nothing in memory remembers the board, so a board created with the same key starts empty.
- No standing requirement text changes, and no standing check needs updating.

**Non-Goals:**

- Restoring through the API or the client, emptying the deleted place, renaming or archiving boards (proposal, "Not in this change").
- Undo within the page.
- Any right to delete beyond the workflow's `owner` kind (rights per board are a later change of `add-actor-identity`'s list).
- Stopping a person from changing the deleted place by hand.

## Decisions

### 1. The contract boundary

These become part of the contract; a rewrite must keep them:

- **The request:** `POST /api/v1/boards/<key>/delete`, body exactly `actor` and `confirm` (with identity on, `actor` optional or `null`), `confirm` equal to the key exactly.
- **The answers:** 200 with exactly `board`, `cards` and `moved_to`; 400 for a body that is not valid, a wrong `confirm` included; 403 for an actor that is not an owner; 409 with exactly `error` and `cards` while an agent is working; 404 for an unknown board; 500 when the folder cannot be moved; their place in the order of checks (request-safety delta).
- **The deleted place:** `deleted-boards/` beside `boards/` in the data directory; each folder named `<key>-<YYYYMMDDTHHMMSSZ>`, with `-2`, `-3` and so on when taken; the time equal to the event's `at`; the folder holding exactly what `boards/<key>/` held; `moved_to` relative to the data directory with `/`.
- **What the server reads there:** card file names under `deleted-boards/*/cards/` at start, for their numbers, and nothing else, ever.
- **The event:** `board.deleted`, exactly `id`, `at`, `source`, `kind`, `board`, `actor`, SSE event type `board.deleted`, one id sequence, the board filter, and the end of a filtered stream after it.
- **Restoring by hand:** moving a folder back to `boards/<key>` while stopped serves the board as it was.
- **The client:** `kaban board delete <key> --confirm <key>`, `--board` refused for it, the JSON passthrough, the exit codes, and `watch` and `card wait` ending with 4 on a deleted board.
- **The page:** `Delete this board` as the last control of `More`; the dialog's name, wordings, field name and controls; where the page goes afterwards.

A rewrite may change freely: the error messages (as long as the 409's `error` names the cards), the client's text layout, how the server finds open runs, and the module layout.

### 2. The request: `POST` to an action path

`POST /api/v1/boards/<key>/delete`, in the style of `/cards/<id>/move` and `/runs/<run>/report`.

Considered: `DELETE /api/v1/boards/<key>` with the confirmation in the body. Rejected:

- The write rules are written for POST, PATCH and PUT: "JSON content type only", "Origin check on writes" and "Accepted requests" (`request-safety`), "Writes need a valid token" (`actor-identity`) and the method rules of `web-app-serving`. `DELETE` would need each of them modified, and several changes in flight already modify those texts.
- A body on `DELETE` has no defined meaning in HTTP; some clients and proxies drop it, so the confirmation would be unreliable.
- `DELETE` with the confirmation in the query instead would put it in logs and the browser's history, and still needs the write rules widened.

Considered: a confirmation header. Rejected: every other write carries its data in a JSON body checked by the strict body rules; a header would need its own rules.

**Order inside the delete** (all under the writer lock, in the service):

1. 404 for an unknown board, by the route's `known_board` dependency, before the body is read.
2. 400 for the body (the strict request model `BoardDelete`: exactly `actor` and `confirm`, then `confirm == key`). The comparison is in the route, after the model, so its message can say "confirm must repeat the board's key".
3. 403 for a body `actor` that is not the token's (identity's shared actor resolver).
4. 403 when `workflow.actor_kind(actor) != "owner"` (`ForbiddenError`).
5. 409 `BoardBusyError` when any card's current-visit run is `claimed` or `running`, with the card ids in ascending card number. The source is the same data that `GET .../open-runs` lists.
6. The move on disk (decision 4); on `OSError`, 500 and nothing else happens.
7. Memory dropped (decision 5), then the event published (decision 6), then the answer.

Hand-edited card, comments, runs or workflow files are not checked: nothing is overwritten (proposal, assumption 22). Steps 6 and 7 run with no `await` between the rename and the end of the memory drop.

### 3. The answer

`{"board": {"key", "name", "created"}, "cards": <int>, "moved_to": "deleted-boards/<name>"}`.

- `cards` is `len(store.list_cards(key))` taken just before the move: the cards the card list held. Unavailable cards of the tolerant change are not counted, as the card list does not show them; they move with the folder all the same.
- `moved_to` is built from the folder name with `/`, never from an OS path, so it is the same on every system and holds nothing of the machine.
- The OpenAPI document describes the request body, the 200 body, and the 409 body (`BoardBusyBody`, `error` and `cards`), like `LanesInUseBody`.

### 4. The deleted place on disk, and safety against a crash

`MarkdownStore.delete_board(key, at) -> str`:

1. `deleted = data_dir / "deleted-boards"`: when it exists, `os.lstat` must show a real folder; a symbolic link (also to a folder) or any other entry fails the delete with `DeleteFailedError` (500) before anything is touched (proposal, item 34). When it is missing, `deleted.mkdir()`.
2. `name = f"{key}-{at:%Y%m%dT%H%M%SZ}"`; `os.mkdir(deleted / name)`, which fails when the name exists (as anything, a link included); on `FileExistsError` try `-2`, `-3`, ... The folder is the server's own, made exclusively (item 35).
3. `os.rename(boards_dir / key, deleted / name)`, which replaces only that empty folder. If something appeared in it since step 2, the rename fails (`ENOTEMPTY` or `EEXIST`): the delete answers 500, the board stays whole, and the server leaves the new folder and what is in it as they are.
4. `fsync` both parent folders (`boards/` and `deleted-boards/`) so that the rename survives a power cut; a failure here is logged and ignored, since the rename already happened.
5. Return `"deleted-boards/" + name`.

Why this is safe:

- `rename` of a folder within one file system is atomic: after a crash at any point the folder is either at `boards/<key>` (the board is whole at the next start) or at `deleted-boards/<name>` (the board is gone). No file inside is opened, copied or rewritten.
- A `deleted-boards` that is a link is refused in step 1. When it is a real folder on another file system (a mount point), `rename` fails with `EXDEV` and the delete answers 500 with the board whole. The server never falls back to copying, which could not be atomic.
- On POSIX, `rename` onto an existing empty folder replaces it. That is why step 2 makes the folder itself, exclusively: the only folder a rename can replace is one the server has just made, and a non-empty one makes the rename fail, so nothing a person put there is lost.
- The time is the same `at` the event will carry (decision 6), taken once from the service's clock.

**At start:** `_load` reads `boards/` as today and does not look at `deleted-boards/` as boards. After all boards are loaded it lists `deleted-boards/*/cards/*.md` names only (`os.scandir`, no file opened), and raises `_last_number` to the highest number among names that are card ids. A `deleted-boards` that is itself a symbolic link is not read at all; a board folder or a `cards` folder inside it that is a symbolic link is followed, names only, so a board whose folder was a link keeps its numbers apart (proposal, item 36). Entries that are not folders, unreadable folders and names that are not card ids are skipped silently; an error listing the deleted place is ignored, so it never stops the start. Leftover temporary files are only looked for under `boards/`, so nothing in the deleted place is ever removed.

**Serving:** nothing serves the data directory; the web app folder must not overlap it (standing `server-config`).

### 5. What leaves the server's memory

In `MarkdownStore`, one synchronous `_forget_board(key)`, called right after the rename succeeds:

- `_boards[key]`, `_cards[key]`, `_workflows[key]`, `_workflow_prints[key]`;
- every `(key, card)` entry of `_fingerprints`;
- from the planned changes, wherever the build put them: comments and their fingerprints, runs and their fingerprints (open runs included), the tolerant change's unavailable cards, their problems list and kept frontmatter entries, and any per-board index (for example of open runs or `lane_entered`) that a change added;
- `_last_number` is **not** lowered: card numbers are never reused.

In `BoardService` and elsewhere: anything keyed by board (caches, the tolerant scan's list of files to look at). The overview is a pure function over the store at each read and keeps only the id of the last event, so it needs nothing. The builder lists every dictionary or set keyed by board in the store and the service as built, and a unit test creates a board with every kind of data, deletes it, creates it again with the same key, and checks every one of them holds nothing of the old board (task 2.4).

Readers see whole or gone: every read is a synchronous call on the event loop, and the rename and `_forget_board` run in one synchronous stretch, so no read runs between them. The tolerant scan runs on the same loop and looks only at boards it holds, so it can never read a file of a board that has just moved.

### 6. The event and the end of a filtered stream

`events.py` gains `BoardDeleted(id, at, board, actor)` with `to_json` giving exactly the six keys, `source` `"board"` and `kind` `"board.deleted"`, taking its id from the shared `EventIdGenerator`.

`EventHub.publish` for a `BoardDeleted`: each subscription filtered to that board gets the event on its queue (or is dropped if full, as now), and is then **removed from the hub at once** and marked `ending`. Removing it at publish time means no later event can reach it, also not one of a board created with the same key a moment later. Unfiltered subscriptions get the event as usual.

`EventStream._next_chunk` returns the message, and the loop ends the response after writing a `board.deleted` message on a stream marked `ending` (or when the queue is empty and the subscription is `ending`). It is an ordinary end of the response, not an abort. Pings (`add-stream-ping`) stop with it.

Considered: keeping a filtered stream open after its board is deleted. Rejected: it would carry the events of a new board with the same key under the same connection, and a subscriber could not tell the two apart.

Considered: one event per card (`card.moved` to nowhere). Rejected by the orchestrator (no per-card events) and because no lane would be honest.

### 7. Where the code goes on the server

- `store.py`: the `Store` protocol gains `delete_board(key, at) -> str` (raises `OSError`).
- `markdown_store.py`: `delete_board`, `_forget_board`, the deleted place's card numbers at start, the name `DELETED_DIR = "deleted-boards"`.
- `board_service.py`: `delete_board(key, actor) -> tuple[Board, int, str]` in the order of decision 2; `BoardBusyError(ConflictError)` with `cards`; `DeleteFailedError(ServiceError)` for the `OSError`.
- `events.py`: `BoardDeleted`, its place in `AnyEvent`, and the hub's handling of decision 6.
- `requests.py`: `BoardDelete` (`actor`, `confirm`), strict like every request model.
- `api.py`: the route `POST /boards/{board}/delete` (with `known_board`), the 409 handler with `cards`, a 500 handler for `DeleteFailedError` with the JSON error body, the stream's end after `board.deleted`, and the API description.

No new dependency: `os.rename`, `os.scandir` and `os.fsync` are in the standard library.

### 8. The client

- `kaban_client/client.py`: `delete_board(key, confirm, actor) -> JsonObject`, `POST /api/v1/boards/<key>/delete` with `{"actor", "confirm"}` (no `actor` key with a token and no actor, as other writes do); the answer checked by `shapes.check_deleted` (`board` a board object, `cards` an integer of at least 0, `moved_to` a string), else exit 6.
- `kaban_cli/parser.py`: `board delete KEY --confirm KEY` in the board group and the command list of `kaban --help`.
- `kaban_cli/commands.py`: `board_delete` checks, before any request, that `--confirm` was given and equals `KEY` exactly, and that `--board` was not given on the command line (the parser records which settings came from flags); then the actor as for `board create`. It never reads standard input.
- `kaban_cli/output.py`: the text line `deleted <key>: <n> cards, files kept in <moved_to>` (`1 card` for one), escaped like all text output.
- `watch` (`commands.watch` and `output`): a `board.deleted` line `<at>\t<board>\t-\tdeleted\t-\t<actor>`, keeping the column layout of the other lines (time, board, card, from or kind, lane, actor); with `--json` the event as received. `shapes.check_event` learns `board.deleted` (needs `board` and `actor` as strings). When following one board and the event's board is that board, `watch` prints the line, then exits 4 with `board <key> was deleted` on standard error (in the JSON error form with `status` `null` under `--json`).
- `card wait` (`wait.py`): a `board.deleted` event for its board ends it with exit 4; so does a 404 for the board on the card read after a reconnect (today that read's 404 is not specified while waiting).

The contract test against `cli/tests/openapi.snapshot.json` gains the delete path and its request properties, exactly `actor` and `confirm`.

### 9. The page

- `src/api/client.ts`: `deleteBoard(key)` sending `{"actor": "owner", "confirm": key}` with the token as other writes (`web-access-token`), and a `BoardDeleted` answer type (`board`, `cards`, `moved_to`); a 409, 403, 500 or any refusal returns the `error` text.
- `src/api/types.ts`: the request, the answer and `BoardDeletedEvent`; the contract test checks the path, the request's properties and the answer's keys against the refreshed snapshot.
- `src/live/stream.ts`: listen to SSE type `board.deleted` and parse it defensively (`board` a string, `kind` `"board.deleted"`); it counts as activity for the silence rule of `add-stream-ping`.
- `src/boards/MoreMenu.tsx`: `Delete this board` after `New board`, behind a separator, only when a board is shown.
- `src/boards/DeleteBoardDialog.tsx` (new): `role="dialog"`, `aria-modal`, the background made inert as the card panel does (`web-card-panel` design, decision 6), the heading `Delete board <name>` as its accessible name, the texts of the spec, the field `Type <key> to confirm`, `Delete board` and `Cancel`, Escape, focus back to `More`, the in-dialog error line, and `until the connection is back` while not live.
- `src/app/App.tsx`: one `forgetBoard(key)` that removes the board from the board list, its cards, its workflow, its waiting count and the recency list in storage; used after the page's own successful delete (then `replacePath` to the default board, as at `/`, or the `No boards yet` view) and on a `board.deleted` event (then, for the shown board, the `Board <key> not found` view, closing the panel, the gate confirmation and the delete dialog without sending). An event for a board the page has already forgotten, its own delete included, changes nothing. A board later listed under the same key is read afresh. The page keeps the keys it has forgotten, each with the moment it learned of the delete: an answer to a board-list read, or to that board's card read, started before that moment does not add the board or its cards back (proposal, item 37); a read started after it (a board created again with the same key) is taken as usual. Focus after the page's own delete, and when the shown board is deleted elsewhere while a dialog or the card panel is open, goes to `More`, or to the create-board form's field `Key` when no board is left (item 38).

The page's card count for the dialog is the number of cards it holds for the shown board, all lanes and rails, older archived cards included.

### 10. Quality gates

Each project's documented gate, all commands exiting 0:

- `server/`: `uv run ruff format --check .`, `uv run ruff check .`, `uv run mypy`, `uv run pytest`.
- `cli/`: the same four commands, run from `cli/`, and the OpenAPI snapshot refreshed with `uv run python scripts/snapshot_openapi.py [address]` against the built server.
- `web/`: `npm ci`, `npm run typecheck`, `npm run lint`, `npm run format:check`, `npm test`, `npm run build` (which runs `check:dist`), then `npm run check:contrast` (together, `npm run check`); the snapshot refreshed with `npm run api:snapshot`.

### 11. Every SHALL has a scenario

Each requirement in the deltas has at least one scenario a verifier can run from outside: the HTTP API, the stream, the data directory while the server is running or stopped, the client's output and exit code, and the page in a browser. Scenarios that need time (the taken name) pre-create folders for a range of seconds rather than relying on timing.

### 12. Deliberately simple

- No restore command, no listing of deleted boards through the API, no size limit or clean-up of the deleted place.
- No undo in the page, no "deleting" state shared between pages.
- `board.deleted` carries no card count and no folder name.
- The page always counts the cards it holds; it does not read the board again to count them.
- The open-runs check is the only conflict; hand-edited files never block.

## Risks / Trade-offs

- [A dispatcher or another program follows a stream filtered to a board that is then deleted] → The stream ends after `board.deleted`, and reconnecting answers 404. A client that retries any end of stream forever would loop on 404s. Mitigation: the event comes first, the 404 is the standing answer for an unknown board, and the proposal names the dispatcher and the macOS app for the orchestrator to amend.
- [Someone deletes a board while the dispatcher is about to claim on it] → The claim answers 404; nothing is left half-claimed, because the delete is refused while any run is open, and a claim after the delete finds no board.
- [A board whose workflow names no owner] → It cannot be deleted through the API, and its workflow cannot be replaced either. Mitigation: documented in the README; a person can move its folder into the deleted place by hand while the server is stopped.
- [The deleted place grows without bound] → Nothing empties it, by decision of the orchestrator. Its folders are plain files a person can remove; the README says so.
- [`rename` onto a folder replaces it when it is empty] → The target is made by the server itself, exclusively, just before the rename; a person's folder at that name only moves the delete to the next suffix, and anything put into the new folder makes the delete fail with nothing lost.
- [`deleted-boards` on another disk] → The rename fails and the delete answers 500 with the board whole; the README says the folder must be on the same disk as `boards/`.
- [Card numbers from names only] → A file in the deleted place named like a card but holding anything counts; at worst a number is skipped, which the never-reused rule allows.
- [A card panel with unsaved changes on a page where the board is deleted elsewhere] → The changes are lost with the board; the card no longer exists anywhere the server serves. Showing them would invite a save that can only fail.
- [Cross-board dependencies from hand-written files] → The API never accepts them, and the tolerant change's edit rules refuse them in hand edits. A card file written by hand before the server starts could still name another board's card (the start does not check dependency targets); after that board is deleted, the dependency names a card that no longer exists, kept as written, as for any missing card.
- [A data directory synced by a note-taking tool] → `deleted-boards/` shows up there as a folder of Markdown files. That is intended: the files are kept to be found.

## Migration Plan

1. Build after the planned changes named in the proposal are archived (task 1.1), in the order server, client, web; each group passes its gate alone.
2. Existing data directories need nothing: `deleted-boards/` is created at the first delete. A server of an older build ignores `deleted-boards/`, so rolling back is safe; the only thing an older build would not know is the card numbers of deleted cards after a restart, which it could give again (the README says not to roll back after deleting boards, or to restore them first).
3. The owner's own service: deploy after the merge as usual; nothing to configure.
4. Restoring a board by hand (README): stop the server; make sure no board under `boards/` has the key; move `deleted-boards/<key>-<time>` to `boards/<key>`; start the server. To restore under another key, the board's `board.md` and every card file's `board` would have to be edited too, which the README advises against.
