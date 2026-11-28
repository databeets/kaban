# Proposal

## Why

Kaban has no behaviour yet. The first slice gives the factory something it can run against end to end: boards of cards kept as Markdown files on disk, created, listed and moved over HTTP, and a live stream that announces each lane change exactly once, so a dispatcher can react to moves. Everything later (stale-write refusal, the event log, polling, hand edits, comments) builds on this.

Boards come in now rather than later because adding them afterwards would change every API path, the event shape, the card ids and the file layout.

The slice is done when, from outside the server, one can create a board, create a card on it, see it in a list, move it to another lane, and see exactly one `card.moved` event for each lane change on the stream, with the card file on disk matching.

## What Changes

- Boards: `POST /api/v1/boards` and `GET /api/v1/boards`. A board has a key (lowercase letters and digits) and a name. The owner's first board will be `factory`, created through the API like any other.
- A card store in one data directory: each board is `<data>/boards/<board>/board.md`, and each card is one file `<data>/boards/<board>/cards/<id>.md` with Obsidian-compatible frontmatter (flat keys, scalar or list values) and a Markdown body. Boards and cards written by the server are served again after a restart.
- An HTTP API with JSON bodies, namespaced by board:
  - `POST /api/v1/boards/<board>/cards` creates a card in `inbox`, with a server-assigned id `task-NNNN` (one counter for the whole server, zero-padded to at least four digits) and revision 1.
  - `GET /api/v1/boards/<board>/cards` lists the board's cards oldest first (frontmatter fields only), optionally filtered with `?lane=<slug>`.
  - `POST /api/v1/boards/<board>/cards/<id>/move` moves a card to another lane and increments its revision.
  - Refusals (missing title, unknown lane, unknown board or card, missing actor, invalid fields) answer 400, 404 or 409 and change nothing.
- Request safety for a server without authentication: JSON-only writes (415), a `Host` check (421), an `Origin` check on writes (403), a 1 MB body limit (413), strict rules for characters in text (400), a cap that drops a stream subscriber with 1000 undelivered events, and no redirects.
- Card fields: the draft's ten plus `board`, `depends_on` (ids of cards on the same board that this card depends on, stored and returned only), `ai_budget_usd` (optional, stored and returned only), `external_ref` (optional, reserved for a later sync with an outside tracker), `revision`, `created` and `updated`.
- A live server-sent events stream at `GET /api/v1/events/stream`, optionally filtered with `?board=<key>`. It delivers one `card.moved` event per lane change, including the creation of a card (entering `inbox`), within one second, with the idempotency key `<card>:<lane>:<revision>`.
- All endpoints live under the base path `/api/v1`. Every path outside `/api/` is reserved for the later web app and answers 404 with the JSON error body in this slice.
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
- `request-safety`: the checks every request passes before it is handled (host, origin, content type, size, characters in text), their order, and no redirects.
- `server-config`: where the server keeps its data, which storage backend it uses, which port it listens on, and that it listens on the loopback address only.

### Modified Capabilities

None. There are no existing specs.

## Impact

- New HTTP API surface: `POST /api/v1/boards`, `GET /api/v1/boards`, `POST /api/v1/boards/<board>/cards`, `GET /api/v1/boards/<board>/cards`, `POST /api/v1/boards/<board>/cards/<id>/move`, `GET /api/v1/events/stream`.
- New on-disk format: `<data>/boards/<board>/board.md` and `<data>/boards/<board>/cards/<id>.md` under the data directory.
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
11. No authentication; the server listens on localhost only; every write names an `actor`. This still holds: items 19 to 25 are the protections that stand in for authentication on the owner's machine.
12. Creating a card counts as entering Inbox and emits `card.moved` with `from: null`. Creating a board emits no event.
13. Moving a card to the lane it is already in succeeds, changes nothing and emits no event.
14. A create request may contain only the documented keys; anything else, including `id`, `lane` or `revision`, is refused with 400.
15. Unset optional fields are `null` in API responses (an empty list for `depends_on`) and absent from the card file.
16. The port defaults to 4100; an invalid `KABAN_PORT` makes the server exit without listening.
17. Card lists are ordered by ascending card number, oldest first.
18. The API lives under `/api/v1`, and the web app will later be served from `/` on the same address. Paths outside `/api/` are reserved for it and answer 404 with the JSON error body in this slice. Reason: the web app's own page addresses (for example `/boards/factory`) would collide with API paths at the root, and a version in the path lets the contract evolve without breaking clients.
19. JSON requests only: a POST whose content type is not `application/json` (parameters such as a charset allowed) is refused with 415 and changes nothing, including a missing content type, `text/plain` and form types. Reason: browsers send those types cross-site without a preflight, so accepting them let any web page create and move cards.
20. Host check: any request, including reads and the stream, whose `Host` names anything but `127.0.0.1` or `localhost` (any port) is refused with 421. Reason: DNS rebinding.
21. Origin check on writes: a POST with an `Origin` other than `http://127.0.0.1` or `http://localhost` (any port) is refused with 403 and changes nothing. A request without `Origin` (command-line tools, agents) is accepted. Any loopback port is allowed because the web app's development server runs on another loopback port.
22. A request body larger than 1,048,576 bytes is refused with 413.
23. When 1000 events wait undelivered for one stream subscriber, the server closes that subscriber's stream; other subscribers and the API are unaffected.
24. Every string in a request is refused (400) if it has invalid Unicode (lone surrogates) or control characters; only the card `body` may contain tabs and line breaks. Single-line strings may not contain any line break, including U+0085, U+2028 and U+2029.
25. In a card create, a documented optional field given as JSON `null` is unset (`depends_on: null` is an empty list). A required field given as `null` is refused, and so is a key not documented for the request, whatever its value, in a board create, a card create or a move.
26. Files and folders whose name starts with a dot, anywhere under the data directory, are ignored at start, never treated as boards or cards, and never written, so a board folder can be opened in Obsidian.
27. A dropped slow subscriber's connection is closed by the server within one second, without waiting for the subscriber to read.
28. The event stream writes a comment line as soon as it opens, before any event, so clients that see a stream as open only once body bytes arrive (such as the macOS system HTTP client) see it open at once. The comment's text is not part of the contract.

## Remaining assumptions

These were not raised at review. The specs assume them; correct any at approval.

1. Card fields are the draft's ten (`id`, `title`, `lane`, `type`, `goal`, `impact`, `urgency`, `source`, `repo`, `change`) plus `board`, `depends_on`, `ai_budget_usd`, `external_ref`, `revision`, `created` and `updated`. `return_lane` comes with its own slice.
2. A board key is 2 to 20 characters: a lowercase letter, then lowercase letters or digits, with no hyphen. A board has a key and a name, and nothing else in this slice.
3. `external_ref` is the one field reserved for an outside tracker (for example a Jira issue key on a synced card). Nothing else is added for a sync.
4. `type` is `change`, `note` or `duty:<name>`; `goal`, `source`, `repo`, `change` and `external_ref` are any string.
5. The order of `GET /api/v1/boards` is not specified.
6. Configuration is by the environment variables `KABAN_DATA_DIR` (default `./data`), `KABAN_STORAGE` (default `markdown`) and `KABAN_PORT` (default 4100).
7. Each stream message carries the event type `card.moved`, the event `id` as its SSE id, and the event as a JSON object in its data; the stream opens with a comment line and may send further comment lines as keep-alives.
8. A refused card create does not use up a card number, so numbers stay consecutive.
9. When a request fails several checks, the first in this order answers: Host (421), Origin (403), content type (415), size (413), unknown path, method, board or card (404 or 405), body validation (400). An unknown board, or an unknown card on a known board, answers 404 before the body is examined.
10. A trailing slash gets no special treatment: a path that is not a defined endpoint answers 404, never a redirect.
11. A move response, like each card in a list, has exactly the card field keys, without `body`.
12. An `actor` that is only whitespace is refused, like a title, in a board create, a card create and a move.
13. In `type: duty:<name>`, the name is one or more characters, none with the Unicode White_Space property.
14. A JSON object with a repeated key is refused with 400. This was chosen over "the last value wins" because JSON parsers differ on repeated keys (some keep the first value, some the last), so refusing is the only rule a rewrite in another language reproduces without special code. It is also easy to check.
