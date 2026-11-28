# Tasks

The black-box checks are written by a separate verifier from the delta specs. The builder does not write or edit them. "The quality gate" is the four commands of the first design's decision 6, run from `server/`, all exiting 0.

## 1. Lane revision

- [x] 1.1 Add `lane_revision` to the `Card` dataclass and its JSON, set it to 1 on create and to the new revision on a lane-changing move, and validate it in the domain constructor (a positive integer, not above `revision`); verify unit tests for "Lane revision" and the changed "Card fields" and "Move a card" requirements
- [x] 1.2 Write `lane_revision` in the frontmatter after `revision`, and read a file without it as `lane_revision = revision` without rewriting the file; verify unit tests for "File format" and "Files without a lane revision", including an old file whose bytes stay unchanged after start and a read

## 2. Reading one card

- [x] 2.1 Add `GET /api/v1/boards/{board}/cards/{id}` returning the card with `body`, and 404 for a missing card or a card on another board; verify `TestClient` tests for every scenario of "Read one card" and that `/api/openapi.json` describes the route

## 3. Editing a card

- [x] 3.1 Add the strict edit model in `requests.py`: every own field optional, `revision` (positive integer, not a boolean) and `actor` required, at least one own field, any other key refused, and present keys tracked so that `null` means "clear"; verify unit tests for "Invalid edit is refused without effect" and "Null in an edit clears a field"
- [x] 3.2 Add `BoardService.edit_card` under the writer lock, in the order of design decision 4 (404 by the route, 400 body and dependencies, 409 stale revision, 409 changed file, no-op, write, publish); verify unit tests with an in-memory store for each path, including that refusals and no-ops leave the store and the hub untouched
- [x] 3.3 Add the dependency rules of design decision 5 (same board, exists, no repeats, not itself, no cycle) to edits; verify unit tests for "Editing dependencies", including a three-card cycle
- [x] 3.4 Add `PATCH /api/v1/boards/{board}/cards/{id}` with 200 and the card with `body`, and 409 with `{"error", "card"}` for a stale revision; verify `TestClient` tests for "Edit a card", "What an edit changes" and "Stale edits are refused", and that the OpenAPI description shows the request body and the 409 response
- [x] 3.5 Accept an optional `revision` in the move body with the same 409; verify unit tests for "Optional revision on a move" and that a move without `revision` behaves exactly as before

## 4. Events

- [x] 4.1 Add the `card.updated` event (eleven keys, sorted `fields` of changed names, key `<card>:updated:<revision>`) and publish it once per changing edit; verify unit tests for "Edit emits card.updated" and "card.updated shape"
- [x] 4.2 Send each event with SSE event type equal to its `kind`, keeping the board filter and one id sequence for both kinds; verify a real-socket test in `test_stream.py` receiving a move and then an edit in order, a filtered connection that gets only its board's edits, and delivery within one second

## 5. Hand edits are not overwritten

- [x] 5.1 Keep a fingerprint (length and SHA-256) of each card file's bytes as last read or written, and before each card write compare it with the file on disk, refusing with a 409-class store error and writing nothing when it differs or the file is gone (design decision 7); verify unit tests for a changed body, a changed title, a deleted file, and that a restart loads the hand edit and allows writes again
- [x] 5.2 Map that error to 409 with the JSON error body for moves and edits, with no event; verify `TestClient` tests for both scenarios of "Hand-edited file is not overwritten"
- [x] 5.3 Treat a card file that is missing, unreadable or not a regular file as changed on disk, so a move or an edit gets 409 and writes nothing (never 500); verify tests for "Missing or unreadable card file counts as changed", with the file replaced by a directory and with it deleted
- [x] 5.4 Make a create skip every number whose card file already exists in any board's cards directory (design decision 7a), leaving that file unchanged; verify tests for the three new "Card numbers are never reused" scenarios

## 6. Request safety for PATCH

- [x] 6.1 Treat POST and PATCH as the write methods in `safety.py` for the Origin and content-type checks; verify unit tests for "Plain text edit is refused", "Foreign origin on an edit" and "Unknown card before an invalid edit", and that every earlier POST test still passes

## 7. Documentation and integration

- [x] 7.1 Document reading and editing in `README.md` (a `curl` read, then an edit with the revision read, and what a 409 looks like); verify the documented commands work when copied as written
- [x] 7.2 Run the quality gate; verify all four commands exit 0
- [x] 7.3 Start the server on a copy of a first-slice data directory, read and edit a card with `curl`, and watch the stream; verify one `card.updated` event, the file gaining `lane_revision`, and untouched cards' files byte-for-byte unchanged

## Workflow follow-up

- Hand the running server to the verifier's black-box checks, which must also update exact-key checks for `lane_revision`.
- Raise the macOS app's banner rule change (design decision 8) in `kaban-mac`.
- Archive the change once the owner has accepted the checks' results.
