# Proposal

## Why

Each card file already holds a Markdown body: the first slice stores it and accepts `body` on create. But nothing can read one card back, and nothing can change a card except moving it. Using the board for real work showed the gap at once.

- The owner cannot read a card that is waiting on his decision, or write the decision onto it.
- Agents have the same problem from the other side. An orchestrator, and later a dispatcher, needs to write what happened onto the card.

This change gives the server what a card panel in the web board, a command-line client and the dispatcher all need: read one card with its body, edit its own fields safely when several clients edit at once, and tell listeners that a card changed.

The change is done when, from outside the server, one can:

- read a card with its body;
- edit its title, body or other own fields with the revision it was read at;
- see a stale edit refused with the current card;
- see exactly one `card.updated` event for each edit that changed something;
- find the card file on disk matching the response.

## What Changes

- **Read one card:** `GET /api/v1/boards/<board>/cards/<id>` answers the card with `body`, or 404.
- **Edit a card:** `PATCH /api/v1/boards/<board>/cards/<id>` with a JSON body.
  - Required: `revision` (the revision the edit is based on), `actor`, and at least one own field.
  - The own fields are `title`, `body`, `type`, `goal`, `impact`, `urgency`, `source`, `repo`, `change`, `depends_on`, `ai_budget_usd` and `external_ref`.
  - Named fields are replaced, unnamed fields keep their values, and `null` clears an optional field.
  - The lane still changes only through a move. `id`, `board`, `created`, `revision`, `lane_revision` and `updated` are never set by a client.
  - An edit that changes something increases `revision` by one. An edit that changes nothing is answered unchanged, writes nothing and emits no event.
- **Safe concurrent edits:**
  - An edit whose `revision` is not the card's current revision is refused with 409. The body holds `error` and `card`, the card as it is now, so the client can show it, merge and retry.
  - A move may name `revision` too, with the same refusal. A move without it behaves as today.
- **Dependencies in an edit** follow the create rules. An edit may not make a card depend on itself or create a cycle.
- **A new event, `card.updated`,** for each edit that changed a value.
  - It carries the board, card, current lane, new revision, the names of the changed fields (not their values), a key `<card>:updated:<revision>` and the actor.
  - It is sent as SSE event type `card.updated`, in the same id order as `card.moved`, and honours the board filter.
  - Listeners that know only `card.moved` ignore it.
- **A new read-only card field, `lane_revision`:** the revision at which the card entered its current lane. A move sets it; an edit does not. It is stored in the card file. A file written before this change, without the key, reads as `lane_revision` equal to `revision`.
  - It lets a client tell "moved again" from "edited" after missing events. The macOS app's outage rule for question banners needs exactly that (see `design.md`).
- **Create never overwrites a file.** A create skips any number whose card file already exists on disk and takes the next free one.
- **Hand edits are protected.** If a card's file on disk was changed by hand since the server last read or wrote it, a move or an edit of that card is refused with 409 and the file is left as it is. The server still does not pick up hand edits; that stays with its own card.
- **The card list stays without bodies,** as today, so a board of many long cards stays light. A body is read with the single-card endpoint.
- **Request safety covers `PATCH`:** the JSON-only and Origin checks now apply to POST and PATCH, on every path, including outside the API space. A conflict (409) comes after body validation in the order of checks.

Everything else the first slice settled applies unchanged and is not restated: Host, size, character and repeated-key rules, strict refusal of unknown fields, UTC timestamps, the file format, and dependencies only within one board.

**BREAKING, for exact-key checks only:** card objects gain the key `lane_revision`, and card files gain the frontmatter key `lane_revision`. Both stream clients ignore unknown keys. Black-box checks that assert the exact key set of a card or a file must be updated with this change.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `cards`:
  - Changed requirements: "Card numbers are never reused" (a create skips numbers whose file exists), "Card fields" (adds `lane_revision`, and `body` on read and edit), "Move a card" (sets `lane_revision`) and "Invalid move is refused without effect" (optional `revision`).
  - Added requirements: read one card, edit a card, what an edit changes, stale edits, invalid edits, `null` in an edit, editing dependencies, lane revision, optional revision on a move.
- `card-events`:
  - Changed requirement: "Live stream" (event type equals the event's kind).
  - Added requirements: `card.updated` emission and shape, board filter for edits, one id order for both kinds.
- `card-files`:
  - Changed requirements: "File format" (adds `lane_revision`) and "File is current when the response is sent" (covers edits).
  - Added requirements: files without `lane_revision`, hand-edited files are not overwritten, a missing or unreadable file counts as changed.
- `web-app-serving`: changed requirements "Request safety still applies" (Origin and content type on POST and PATCH) and "Only GET and HEAD outside the API" (its PATCH example now carries a JSON content type, so it reaches the 405).
- `request-safety`: changed requirements "Accepted requests", "JSON content type only", "Origin check on writes" (POST and PATCH) and "Order of checks" (409 last).

## Impact

- **New API surface:** `GET` and `PATCH` on `/api/v1/boards/<board>/cards/<id>`, `revision` accepted in a move body, and the `card.updated` event.
- **Card JSON and card files** gain `lane_revision`. Existing data directories load unchanged; files are rewritten only when a card next changes.
- **Clients:**
  - The web board (`add-web-board`) is compatible as specified.
  - The macOS app (`kaban-mac`, `add-waiting-badge-and-board-window`) is compatible except one rule, which should switch from `revision` to `lane_revision`. See `design.md`, decision 8.
- **Not in this change:**
  - the card panel in the web board;
  - comments, questions from agents and a way back from Needs input;
  - real actor identity;
  - a ping event;
  - boards with their own lanes;
  - picking up hand edits;
  - the first slice's known gaps.

## Confirmed at review (2026-11-28)

1. A card file edited by hand while the server runs: the next move or edit of that card is refused with 409 and the file is left alone; a restart picks the edit up if the file is still a valid card file. The server still does not ingest hand edits while running.
2. An edit must state the revision it was based on, as a required `revision` in the JSON body. A stale or future revision is refused with 409 and the current card.
3. A move may state `revision` too, so a gate decision is refused if the card changed meanwhile. A move without it behaves as before.
4. An edit that changes something emits one `card.updated` event naming the changed fields, without their values.
5. Every card carries a read-only `lane_revision`, the revision at which it entered its current lane.
6. Edits use `PATCH` on the card's own address. The JSON-only and Origin checks extend from POST to PATCH.
7. An edit that would make a card depend on itself or create a dependency cycle is refused.
8. The card list stays without bodies; a body is read with the single-card endpoint.
9. A hand-edited file blocks every move and edit of that card, including one that would change nothing (approved as remaining assumption 6, 2026-11-28, "0009 approved"). Two scenarios in `card-files` were added after the builder asked whether a same-lane move could answer 200.
10. A create never overwrites an existing file. Owner's choice (2026-11-28): "Skip to the next free id (Recommended)". When the file for the number the server would use next already exists (a person made it by hand while the server ran), the create takes the next number whose file does not exist; the existing file is left byte-for-byte unchanged and is read at the next start, like any other hand edit. Numbers still only increase and are never reused. Before this, the create overwrote the file and the person's text was lost.
11. The hand-edit refusal stays as specified, and its advice becomes honest. Owner's choice (2026-11-28): "Honest message now, fix later (Recommended)". No behaviour changes. The refusal's message and the README say that a restart picks the hand edit up only if the file is still a valid card file, and that an invalid card file (for example one with a frontmatter key the server does not know) stops the server from starting. A tolerant loader and picking up hand edits without a restart are a later change.

## Remaining assumptions

These are precision points settled while writing the specs. Correct any at approval.

1. An edit must name at least one own field; `{"revision", "actor"}` alone is refused with 400.
2. An edit whose values all equal the current ones answers 200 unchanged, writes nothing and emits no event, like a same-lane move.
3. When an edit is both malformed and stale, the 400 for the body comes before the 409, so a client can fix a malformed edit without refreshing first.
4. `card.updated` lists changed field names in alphabetical order, and its key is `<card>:updated:<revision>`.
5. A file written before this change, without `lane_revision`, reads as `lane_revision` equal to `revision`, and is not rewritten until the card next changes.
6. How the server detects a changed file is not part of the contract.
7. A card file that cannot be read, is missing, or is no longer a regular file counts as changed on disk: a move or an edit of that card is refused with 409 and nothing is written.
8. The service that carries out edits checks the names of the fields it is given, so every entry point gets the same refusals. No contract change.
9. Card files are written by writing a new file and replacing the old one in one step, so a crash cannot leave half a file. No contract change.
10. The safety checks are the same on every path: a PATCH outside the API space goes through the Origin and content-type checks exactly as a POST does, before its method is refused (415 or 403, else 405). `web-app-serving` follows.
