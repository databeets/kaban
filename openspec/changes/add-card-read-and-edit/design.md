# Design

## Context

See `proposal.md` for why and what, and the four delta specs for behaviour. The first slice (archived as `2026-11-27-add-card-store-and-move-events`) settled the parts this change builds on, and its design decisions still hold. References below of the form "first design, decision N" point to that archived design. The ones that matter here:

- the contract boundary (decision 1);
- one writer lock (9);
- event fan-out and the one-second delivery (10);
- the file format (13);
- request safety and the order of checks (19);
- every SHALL has a scenario (20);
- every entry point validates through the same rules (21).

Two clients already read the event stream and the card list, both specified in open changes:

- the web board: `openspec/changes/add-web-board/`, mainly `web-live-updates` and its design decisions on state;
- the macOS app: sibling repository `kaban-mac`, change `add-waiting-badge-and-board-window`, mainly `server-connection`, `waiting-cards` and `question-banners`.

## Goals / Non-Goals

**Goals:**

- Read one card with its body, and edit a card's own fields, with refusal of stale edits that any client can handle the same way.
- Tell listeners about edits without disturbing listeners that know only `card.moved`.
- Keep both existing stream clients correct as specified, and name the one rule that should change.
- Never silently lose a hand edit made in Obsidian.

**Non-Goals:**

- The card panel in the web board, comments, questions and answers, the way back from Needs input, real actor identity, a ping event, per-board lanes. Each has its own card.
- Picking up hand edits (file watching, rescans): still its own card. This change only refuses to overwrite them.
- Field-level merging of concurrent edits. A stale edit is refused whole; the client merges.

## Decisions

### 1. Read one card: `GET /api/v1/boards/<board>/cards/<id>`

The answer is the card with `body`, the same shape as the create and edit responses. A card on another board, reached through this board's path, is a 404, as for moves.

Rejected: a `?include=body` option on the list. It is still possible later, but a card panel, a command-line `kaban show` and an agent all want one card, and a separate address gives them a stable URL for it.

### 2. Edit: `PATCH` on the card's address, with replace-per-field semantics

The body names the fields to change. Each named field is replaced whole, and `body` and `depends_on` are replaced, not appended to. `null` clears an optional field, which matches "null means unset" for creates. Unnamed fields are untouched. At least one own field must be named, so a mistaken empty edit is a 400, not a silent success. An edit whose values all equal the current ones is a no-op: 200, nothing written, no event. This mirrors the same-lane move.

The request is ordinary `application/json`. JSON Merge Patch (`application/merge-patch+json`) has the same semantics for flat objects, but accepting a second media type would loosen the JSON-only rule for no gain.

Rejected:

- `PUT` with the full card: a client would have to resend fields it never meant to touch, which reintroduces lost updates through the client.
- `POST .../cards/<id>/edit`: consistent with `/move`, and it would leave request safety untouched. But `PATCH` is the standard method for a partial change and costs only extending two checks to it (decision 9).

### 3. Stale edits: a required `revision` in the body, 409 with the current card

Every edit names the revision it was based on. When that is not the current revision, the server answers 409 with `{"error": ..., "card": <current card with body>}` and changes nothing. The client then shows the current card, merges its change by hand or by rule, and retries with the new revision.

The check runs under the writer lock (first design, decision 9), so two edits of the same revision cannot both pass. A revision from the future is just "not current" and also gets 409.

Rejected:

- An `If-Match` header with an ETag. It is the HTTP-idiomatic choice, but harder to send from a command line, invisible in the generated API documentation's body schema, and it would need the revision exposed twice (header and body).
- An optional revision ("last write wins" without it): every careless client would become a lost-update risk, and that is the failure this change exists to prevent.
- Field-level merging on the server: it is hard to define for `body`, and surprising for agents.

The same 409 rule is offered, optionally, on a move (`revision` in the move body), so a gate decision does not apply to a card that changed after it was read. A move without `revision` behaves as before, so the web board and agents need no change.

### 4. Validation and order inside an edit

Request safety runs first, unchanged (first design, decision 19). Then, in this order:

1. 404 if the board or the card does not exist, before the body is read.
2. 400 for the body, with the same field rules as a create, built through the same domain constructors (first design, decision 21). This includes the dependency rules of decision 5.
3. 409 if `revision` is stale.
4. 409 if the card file changed on disk (decision 7).
5. A no-op check.
6. Write the file, update memory, publish the event.

This is the order the "Order of checks" requirement now states (400 before 409). It lets a client fix a malformed edit without first refreshing.

`BoardService.edit_card(board, card_id, changes, revision, actor)` takes a typed set of changes. It is the only path, and a later MCP tool calls it too. The HTTP model in `requests.py` is a strict model with every own field optional, plus required `revision` and `actor`. The "named versus not named" distinction comes from the set of keys present, not from `None`, so `null` can mean "clear".

### 5. Dependencies in an edit, and cycles

The create rules apply: the ids exist on the same board, and none repeats. In addition, an edit may not name the card itself, and may not create a cycle. The check is a depth-first walk from each new dependency over the stored `depends_on` lists, refused if it reaches the edited card. With hundreds of cards per board, this is trivially fast under the lock.

Rejected: allowing cycles until the blocking-rule card. A cycle created now would make the "blocked until archived" rule block both cards forever, and finding cycles later means cleaning data.

Blocking itself is still not computed or enforced.

### 6. `lane_revision`, and why the revision alone is not enough for listeners

Today every write is a create or a move, so `revision` counts lane changes. Edits break that: a card can reach a higher revision without moving.

The macOS app's question-banner rule ("Questions that arrived during an outage") posts a banner after a reconnect when a card in `needs-input` has a higher revision than the app held before the loss. With edits, an agent writing onto a waiting card during an outage would re-announce a question the owner already knows about.

`lane_revision` is the revision at which the card entered its current lane: 1 on create, the move's new revision on a lane change, unchanged by edits. A client compares `lane_revision` to tell "moved again" from "edited". It is stored in the frontmatter after `revision`.

Files written by the first slice have no such key. For them every write was a create or a move, so `lane_revision` equals `revision` exactly, and the loader reads it that way without rewriting the file.

Rejected:

- A `lane_entered` timestamp: it has whole-second precision, so it cannot tell two moves within one second apart, and clocks can step back.
- Leaving `revision` move-only and adding a separate edit counter: concurrency control needs one number covering every write.

### 7. A file edited by hand between a read and an edit

The server still reads card files only at start (first design, decision 15). Without this change, a hand edit made while it runs, for example a body changed in Obsidian, would be overwritten silently by the next move or edit, from the server's in-memory copy. Revisions do not help, because the server never saw the hand edit.

So `MarkdownStore` remembers, for each card, a fingerprint of the bytes it last read or wrote: their length and SHA-256. Before writing a card, it reads the file and compares.

- **If they differ, or the file is gone,** the write is refused with 409 (`error` says the file changed on disk and a restart picks the change up if the file is still a valid card file; an invalid one stops the server from starting), and nothing is written or published. The card stays refused for moves and edits until a restart loads the file as it now is. Reads keep answering the server's copy.
- **The remaining race:** between the comparison and the write, the window is a few milliseconds, and a hand save in it is lost. That is accepted until the hand-edits card brings watching and ingestion.
- **A missing, unreadable or non-regular file** counts as changed, the same refusal (409), never a 500.
- **Hidden files** are not involved (first slice, "Hidden entries are ignored").

**Honest advice (owner's decision, 2026-11-28).** The loader is strict (first design, decision 13): a file with a frontmatter key it does not know, or that is otherwise not a valid card file, stops the server from starting. So "restart" is only safe advice for a hand edit that keeps the file valid. The message and the README say so. A tolerant loader and picking up edits without a restart are a later change, with its own card. No behaviour changes here.

Rejected:

- Comparing modification times alone, because editors and sync tools can keep or reset them.
- Ingesting the hand edit as a new revision, which is the hand-edits card's whole design.

**Same service, same refusals.** `BoardService.edit_card` checks the names of the fields it is given (unknown, bookkeeping and lane names are refused), not only the HTTP model, so every entry point gets the same refusals. No contract change.

**Atomic writes.** A card file is written to a new file in the same folder and then renamed over the old one in one step, so a crash leaves either the old file or the new one, never half a file. The fingerprint is taken from the bytes written.

### 7a. A create never overwrites a file

Ids come from one counter (first design). Before using a number the create checks, under the writer lock, whether a card file for it exists in any board's cards directory, and if so takes the next number, repeating until none exists. The existing file is not touched and is read at the next start like any hand edit (valid files load; an invalid one stops the start, see decision 7). The counter moves past the skipped number, so numbers only increase. Rejected: refusing the create with 409 (a client can do nothing about it), and overwriting (the reviewer lost a person's text that way).

### 8. Telling listeners: `card.updated`, and compatibility with the two stream clients

An edit that changes a value emits one event of kind `card.updated`, sent with SSE event type `card.updated`. It has the keys `id`, `at`, `source`, `kind`, `board`, `card`, `lane`, `revision`, `fields`, `key` and `actor`.

- `fields` lists the names of the changed fields, sorted, without values. A listener that needs values reads the card (decision 1). This keeps bodies off the stream, and keeps the event small and identical in shape for every field.
- `key` is `<card>:updated:<revision>`. It is unique because revisions are, and it cannot collide with a `card.moved` key, since no lane is called `updated`.
- It shares the id sequence, the board filter, the one-second delivery and the slow-subscriber cap with `card.moved` (first design, decisions 10 and 12).

Rejected:

- Values in the event: bodies of up to a megabyte on every subscriber.
- No event: an agent waiting for an answer written onto a card would have to poll.
- Reusing `card.moved` with `from` equal to `lane`: that would break both clients, which treat every `card.moved` as a lane change.

**Web board, as specified in `add-web-board`: compatible, with no change required.**

- It listens with `addEventListener("card.moved")` and ignores any data without `kind: "card.moved"` (its design, events parsed defensively). So `card.updated` never reaches its reducer.
- Its rule "a card is replaced only by data with a higher or equal revision" accepts the higher revisions that edits produce when it next reads a list.
- One consequence, within its spec: after an edit made elsewhere, the board shows the old title and fields until its next list read. That happens on a create event, a reconnect or a return to the page. If a `card.moved` event arrives first, the board updates the lane and revision and keeps the stale title until that read.
- Its specs promise live updates only for moves and creates, so this is not a violation. Showing edits live is for the card-panel change, which should handle `card.updated` by re-reading the card.
- `lane_revision` is an unknown key and is ignored.

**macOS app, as specified in `kaban-mac`'s `add-waiting-badge-and-board-window`: compatible, except one rule that should change.**

- Compatible:
  - "Reading the stream" ignores other event types and unknown keys, so `card.updated` and `lane_revision` are ignored without losing the connection.
  - The waiting count depends only on lanes.
  - "Revisions never go backwards between events" and the full-read merge stay correct, because edits only raise revisions.
- The one rule to change: "Questions that arrived during an outage" (`question-banners`) compares `revision`.
  - With edits, a card in `needs-input` at revision 3 before an outage, edited during it (revision 4), is re-read at revision 4 and gets a second banner. That is exactly what its scenario "Question already known before the outage" forbids, but now for an edited card.
  - The rule should compare `lane_revision` instead: hold each waiting card's `lane_revision` before the loss, and post after a reconnect only when the re-read card is in `needs-input` with a higher `lane_revision`.
  - Its scenarios stay true as written, because in them every write is a move, so both numbers are equal. One scenario should be added: an edit during the outage posts no banner.
  - Until it changes, the effect is a repeated banner for an edited waiting card, never a missed one.

### 9. Request safety for `PATCH`

The JSON-only (415) and Origin (403) checks apply to POST and PATCH, as one set of write methods in `safety.py`. The checks are the same on every path, so a PATCH outside the API space (for example `PATCH /`) also meets the content-type and Origin checks before its method is refused, and the standing `web-app-serving` spec is amended to match. Everything else in request safety is method-independent. PATCH from another origin already needs a CORS preflight, which the server never grants, so the Origin check is defence in depth. The content-type check keeps one rule for every write.

### 10. The card list stays without bodies

`GET /api/v1/boards/<board>/cards` keeps answering cards without `body`, as today. The web board re-reads lists on every reconnect and new board, and the macOS app every five minutes. Both need lanes and titles, not bodies.

Rejected:

- Bodies in the list: a board with many long cards would make every re-read heavy.
- `?include=body`: not needed by any client yet, and addable later without breaking anyone.

### 11. Contract additions, for a rewrite

These become part of the contract (first design, decision 1):

- the two endpoints and their status codes, including 409 with `card`;
- `revision` in edit and move bodies;
- the `card.updated` event and its eleven keys;
- `lane_revision` in card JSON and card files, and its reading for files without it;
- the refusal to overwrite a file changed on disk.

The fingerprint method (length plus SHA-256) is not part of the contract. Any method that detects a changed file is acceptable.

### 12. Clients this API is written for

- **The card panel** (next web change): `GET` the card, `PATCH` with its `revision`, and on 409 show `card` beside the user's draft. On `card.updated` for the open card, re-read it.
- **A command-line client:** `kaban show <id>` is one GET. `kaban edit <id> --title ...` is GET then PATCH with that revision; on 409 it prints both versions and exits non-zero.
- **The dispatcher and agents:** append to a card's body by reading it, adding text and sending `PATCH` with the revision read. On 409, re-read and re-apply the append, which is safe because an append is easy to redo.

## Risks / Trade-offs

- [The macOS app re-announces a question for a waiting card edited during an outage] → until it switches to `lane_revision` (decision 8); the effect is an extra banner, never a missed one.
- [The web board shows stale titles and fields after edits made elsewhere, until its next list read] → within its current spec; the card-panel change handles `card.updated`.
- [A card stays unwritable after a hand edit until a restart] → deliberate (decision 7): losing the owner's text is worse. The 409 message says what to do, and the hand-edits card removes the need for a restart.
- [Advice to restart can end in a server that will not start, if the hand edit made the file invalid] → the message and README say a restart works only for a valid card file; a tolerant loader and edit pickup without restart are a later change (owner's decision, 2026-11-28).
- [A hand save in the milliseconds between the fingerprint check and the write is lost] → accepted until watching arrives.
- [Exact-key black-box checks fail on `lane_revision`] → they are updated with this change; both clients ignore unknown keys.
- [Required `revision` makes a one-line `curl` edit two steps] → intended; the command-line client wraps it.
- [Automatic rollback cannot cross this change] → a deployment that rolls back automatically when new code does not come up cannot roll back across this change once any card file carries `lane_revision`, because the older server refuses to start on that key. The deploy procedure must either stop rolling back after the first card write or strip the key first.
- [The macOS app's banner rule misfires on edited waiting cards] → the macOS app's banner rule should compare `lane_revision`: a task for that repository's change, to be routed by the orchestrator.

## Migration Plan

- No data migration: files without `lane_revision` are read as `lane_revision = revision` and gain the key when the card next changes.
- No client must change before this ships. The macOS app's banner rule should change afterwards (decision 8).
- Rollback: an older server reading a file with `lane_revision` would refuse to start, because its loader rejects unknown keys. Rolling back after cards have changed therefore needs the key removed from those files: one `sed` over `boards/*/cards/*.md`.
- Automatic rollback: a deployment that rolls back automatically when new code does not come up cannot roll back across this change once any card file carries `lane_revision`. The deploy procedure must either stop rolling back after the first card write or strip the key first.
- The macOS app's banner rule should compare `lane_revision`: a task for that repository's change, to be routed by the orchestrator.
