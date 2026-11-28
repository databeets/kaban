# Proposal

## Why

Kaban has no behaviour yet. The first slice gives the factory something it can run against end to end: boards of cards kept as Markdown files on disk, created, listed and moved over HTTP, and a live stream that announces each lane change exactly once, so a dispatcher can react to moves. Everything later (stale-write refusal, the event log, polling, hand edits, comments) builds on this.

Boards come in now rather than later because adding them afterwards would change every API path, the event shape, the card ids and the file layout.

The slice is done when, from outside the server, one can create a board, create a card on it, see it in a list, move it to another lane, and see exactly one `card.moved` event for each lane change on the stream, with the card file on disk matching.

## What Changes

- Boards: `POST /boards` and `GET /boards`. A board has a key (lowercase letters and digits) and a name. The owner's first board will be `factory`, created through the API like any other.
- A card store in one data directory: each board is `boards/<board>/board.md`, and each card is one file `boards/<board>/cards/<id>.md` with Obsidian-compatible frontmatter (flat keys, scalar or list values) and a Markdown body. Boards and cards written by the server are served again after a restart.
- An HTTP API with JSON bodies, namespaced by board:
  - `POST /boards/<board>/cards` creates a card in `inbox`, with a server-assigned id `task-NNNN` (one counter for the whole server, zero-padded to at least four digits) and revision 1.
  - `GET /boards/<board>/cards` lists the board's cards oldest first (frontmatter fields only), optionally filtered with `?lane=<slug>`.
  - `POST /boards/<board>/cards/<id>/move` moves a card to another lane and increments its revision.
  - Refusals (missing title, unknown lane, unknown board or card, missing actor, invalid fields) answer 400, 404 or 409 and change nothing.
- Card fields: the draft's ten plus `board`, `depends_on` (ids of cards on the same board that this card depends on, stored and returned only), `ai_budget_usd` (optional, stored and returned only), `external_ref` (optional, reserved for a later sync with an outside tracker), `revision`, `created` and `updated`.
- A live server-sent events stream at `GET /events/stream`, optionally filtered with `?board=<key>`. It delivers one `card.moved` event per lane change, including the creation of a card (entering `inbox`), within one second, with the idempotency key `<card>:<lane>:<revision>`.
- Three configuration settings: the data directory, the storage backend (`markdown` is the only one for now) and the port (default 4100). The server listens on the loopback address only.

Requirements carried from the draft (labels only): K-1, K-2, K-3, K-5, K-7, K-12 (list, create, move only), K-14, K-15 (API create and move only), K-17 (live delivery only), K-24, and the data-directory and port parts of K-26 and K-27. Added from review: K-31 (boards), K-32 (storage setting), K-33 (Obsidian-compatible files), K-35 (stored dependencies), K-37 (AI budget), K-38 (reserved external reference), K-40 (card ids `task-NNNN`).

Deliberately not in this slice: get one card and update fields, stale-write refusal with revisions (K-9), atomic writes (K-8), the persistent event log, polling and reconnect replay (K-16 to K-18), hand edits, file watching and rescans (K-10, K-11, K-30), comments (K-13), Needs input with `return_lane` (K-4), the waiting count (K-20), health and JSON logs (K-28, K-29), lane permissions (K-6), renaming or deleting boards, per-board lanes, a computed `blocked` flag or move refusal for blocked cards, enforcing the AI budget, any sync with an outside tracker, and running as a background service.

Boundary adjustments against the draft's slice list:

- The revision counter (K-3) moves into this slice from slice 2, because the event key `card:lane:revision` needs it. Only the counter comes in; refusing stale writes stays in slice 2.
- A move in this slice does not carry the revision it was based on (the draft's `If-Match`), because stale-write refusal is slice 2. Slice 2 will add that requirement to the move.
- Data directory, storage and port configuration (part of K-27, slice 6) come in now, because an outside check cannot start the server or inspect its files without them.
- Serving existing boards and cards after a restart (part of K-26) comes in now, because otherwise the files on disk are only a copy. It covers only files the server wrote itself; reading hand-edited or broken files is slice 4.
- Dependencies are only stored in this slice. With create and move but no update endpoint, a card's list is fixed when it is created, and every id must already exist on the board, so a card cannot depend on itself and no cycle can form. Cycle refusal, a `blocked` flag and any move rule wait until the blocking rule below is confirmed and an update endpoint exists.

## Capabilities

### New Capabilities

- `boards`: creating and listing boards, board keys, the board file, and 404 for unknown boards.
- `cards`: creating, listing and moving cards on a board over HTTP; card fields, lanes, ids, revisions, dependencies and the refusals that leave state unchanged.
- `card-files`: how each card is kept on disk, as Obsidian-compatible Markdown, and what its file contains after each write.
- `card-events`: the `card.moved` event, its shape and key, and its live delivery to subscribers, with an optional board filter.
- `server-config`: where the server keeps its data, which storage backend it uses, which port it listens on, and that it listens on the loopback address only.

### Modified Capabilities

None. There are no existing specs.

## Impact

- New HTTP API surface: `POST /boards`, `GET /boards`, `POST /boards/<board>/cards`, `GET /boards/<board>/cards`, `POST /boards/<board>/cards/<id>/move`, `GET /events/stream`.
- New on-disk format: `boards/<board>/board.md` and `boards/<board>/cards/<id>.md` under the data directory.
- New configuration: `KABAN_DATA_DIR`, `KABAN_STORAGE`, `KABAN_PORT`.
- Stack: Python managed with `uv` (see `design.md`). The specs stay language-neutral, so another implementation could pass the same checks.

## Confirmed at review

1. The server owns one data directory, set by configuration, which can point anywhere and holds every board's folder. Kaban never runs Git.
2. Cards are changed through the API and apps only. Editing the files by hand stays out of scope, and the slice order is unchanged.
3. Card ids are `task-` plus a number zero-padded to at least four digits (`task-0001`, `task-9999`, `task-10000`), from one counter shared by every board on the server and never reused. The prefix is a four-letter workstream code; only `task` exists in this slice, and there is no way to choose another.
4. One server holds many boards (replacing "one process serves one board"). Boards are created through the API; the owner creates `factory` once. Home and work still run separate servers.
5. `created` and `updated` stay RFC 3339 UTC strings with `Z` (for example `2026-11-27T18:02:11Z`). Obsidian shows them as text; see `design.md`.
6. A card depends only on cards on its own board.
7. Blocking rule, decided for a later slice: a card is blocked while any card it depends on has not reached `archive`. This slice only stores the list.
8. The AI budget is in US dollars, as `ai_budget_usd`, a non-negative number. Kaban stores it and enforces nothing.
9. `impact` and `urgency` are JSON integers from 1 to 3.
10. An event reaches every connected subscriber within one second of the response to the change.
11. No authentication; the server listens on localhost only; every write names an `actor`.
12. Creating a card counts as entering Inbox and emits `card.moved` with `from: null`. Creating a board emits no event.
13. Moving a card to the lane it is already in succeeds, changes nothing and emits no event.
14. A create request may contain only the documented keys; anything else, including `id`, `lane` or `revision`, is refused with 400.
15. Unset optional fields are `null` in API responses (an empty list for `depends_on`) and absent from the card file.
16. The port defaults to 4100; an invalid `KABAN_PORT` makes the server exit without listening.
17. Card lists are ordered by ascending card number, oldest first.

## Remaining assumptions

These were not raised at review. The specs assume them; correct any at approval.

1. Card fields are the draft's ten (`id`, `title`, `lane`, `type`, `goal`, `impact`, `urgency`, `source`, `repo`, `change`) plus `board`, `depends_on`, `ai_budget_usd`, `external_ref`, `revision`, `created` and `updated`. `return_lane` comes with its own slice.
2. A board key is 2 to 20 characters: a lowercase letter, then lowercase letters or digits, with no hyphen. A board has a key and a name, and nothing else in this slice.
3. `external_ref` is the one field reserved for an outside tracker (for example a Jira issue key on a synced card). Nothing else is added for a sync.
4. `type` is `change`, `note` or `duty:<name>`; `goal`, `source`, `repo`, `change` and `external_ref` are any string.
5. The order of `GET /boards` is not specified.
6. Configuration is by the environment variables `KABAN_DATA_DIR` (default `./data`), `KABAN_STORAGE` (default `markdown`) and `KABAN_PORT` (default 4100).
7. Each stream message carries the event type `card.moved`, the event `id` as its SSE id, and the event as a JSON object in its data; the stream may send comment lines as keep-alives.
8. A refused card create does not use up a card number, so numbers stay consecutive.
