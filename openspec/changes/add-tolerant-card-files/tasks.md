# Tasks

The black-box checks are written by a separate verifier from the delta specs. The builder does not write or edit them. Each group's quality gate is the one its project documents in `README.md` (listed in design decision 9), all commands exiting 0. The builder's existing tests pass unmodified, except those written for the old "Hand-edited file is not overwritten" scenarios with a valid hand edit, which change with that requirement.

## 0. Before the build

- [ ] 0.1 Immediately before the build starts, re-base every MODIFIED block in `specs/` (`card-files`: "Hand-edited file is not overwritten", "File format", "Obsidian-compatible properties"; `board-workflows`: "Invalid workflow data stops the start", "Lanes that hold cards stay") on the standing specs as `add-card-comments`, `add-runs` and `add-actor-identity` left them, and check the ADDED requirements against them; verify `openspec validate add-tolerant-card-files --strict` passes and each MODIFIED block equals its standing text apart from this change's edits

## 1. Server: the tolerant reader and writer

- [ ] 1.1 Add the decoding step to `frontmatter.py` (leading byte order mark dropped; CR LF read as LF only when the first line ends with CR LF); verify unit tests for a CR LF file, a file with a byte order mark, and a server-written file whose body holds `\r\n` reading back unchanged
- [ ] 1.2 Add the loader class without the timestamp resolver, and read `null` optional keys as unset; verify unit tests for `goal:`, `goal: null`, `depends_on:` and an unquoted `created`
- [ ] 1.3 Split the frontmatter into top-level entries with the composer, refusing a flow mapping, a key written twice and any anchor or alias, and return the kept entries of keys the server does not know (design decision 1); verify unit tests for kept entries with quoting, an inline comment, a block list, a nested mapping, a comment line after a kept key, a comment line among the server's keys, a key twice, an alias, a flow mapping
- [ ] 1.4 Make `card_to_text(card, kept)` append kept entries after the server's keys; verify unit tests that a file read and written back keeps each kept entry byte-for-byte in order, that the result reads back to the same card and kept entries, and that the server's own output is unchanged when nothing is kept
- [ ] 1.5 Run the server quality gate from `server/`; verify all four commands exit 0

## 2. Server: start with unavailable cards

- [ ] 2.1 Change `MarkdownStore._load_board` to judge each card file on its own (design decision 3): hold valid cards with their kept entries and fingerprints, record unavailable ones (including names that are not card ids) with their reason, write one warning line per file to standard error, and keep `board.md` strict; move the check that a card's lane is in its board's workflow from the start into the card reader; verify unit tests with a corrupt file, a lane the default workflow lacks (`drafted`), a lane missing from a board's own workflow, an id that does not match the name, `notes.md`, and a corrupt `board.md` that still raises
- [ ] 2.2 Add `CardProblem`, `get_problems(board)` and `is_unavailable(board, card_id)` to the store and its protocol in `store.py`; verify unit tests that problems are per board, ordered by file name, with a relative `/` path and a single-line `error`
- [ ] 2.3 Pass kept entries through every write (create, move, edit) in `save_card`; verify unit tests that a move and an edit keep a hand-added key and that a create writes none
- [ ] 2.4 Verify a test that a create after a start with the highest-numbered file corrupt skips that number, and that the corrupt file stays byte-for-byte unchanged
- [ ] 2.5 Verify `test_main.py` tests: a server started on a data directory with one corrupt card file listens and prints the file's name on standard error; one with a corrupt `board.md`, or a `board.md` with an unknown key, exits non-zero without listening and names `board.md`
- [ ] 2.6 Keep, for each unavailable card, the `lane` its frontmatter names when it loads as a mapping with a string `lane`, and count those lanes in the workflow replacement's "lanes that hold cards" check (design decision 11); verify tests for both new scenarios of "Lanes that hold cards stay" and the changed scenario "Card in a lane the board does not have"

## 3. Server: unavailable cards and problems in the API

- [ ] 3.1 Let `known_card` pass an unavailable card, and raise `UnavailableCardError` (a `ConflictError`) from the single-card read, `edit_card` and `move_card` after body validation; verify `TestClient` tests for every scenario of "Unavailable card", including 400 before 409 and 404 through another board
- [ ] 3.2 Refuse a new dependency on an unavailable card in create and edit, keeping stored ones; verify tests for both scenarios of "Dependencies on an unavailable card"
- [ ] 3.3 Add `GET /api/v1/boards/{board}/card-problems` with a response model; verify `TestClient` tests for every scenario of "Card file problems" and that `/api/openapi.json` describes the route and its response

## 4. Server: taking up hand edits

- [ ] 4.1 Add the store's per-card change check (stat signature for the scan, full read and hash at a request) and the reading of a changed held card's file into own fields, bookkeeping and kept entries, or a problem (design decisions 4 and 5); verify unit tests for each outcome: missing, not regular, invalid, own fields breaking a rule, valid with changes, valid with only bookkeeping changed (including `previous_lane` changed or added), valid with nothing changed
- [ ] 4.2 Add `BoardService.take_up(board, card_id)` under the writer lock with the three outcomes of design decision 5 and the `card.updated` event by `hand-edit`; verify unit tests with an in-memory store and hub for each outcome, including that a bookkeeping-only change writes without an event and that a missing `lane_revision` alone writes nothing
- [ ] 4.3 Call `take_up` first in the single-card read (now `async`), `edit_card` and `move_card`, keeping the rest of the order of checks; verify `TestClient` tests for "Writes after a hand edit", "Taking up is not part of the request" and the four new scenarios of "Hand-edited file is not overwritten"
- [ ] 4.4 Add `scan_hand_edits()` and run it every second from the app's lifespan (`scan_seconds`, `None` in tests that do not want it); verify a real-server test that a title saved by hand shows in the card list and as one `card.updated` event within 3 seconds with no request made, and that the task stops cleanly on shutdown
- [ ] 4.5 Clear a held card's problem when its file is taken up or matches again, and never look at files of ids the server does not hold; verify tests for "Invalid hand edit keeps the held card" and "Files the server does not hold"
- [ ] 4.6 Update the 409 message for a changed file to say the card is taken up again once its file is a valid card file; verify the tests that check the message
- [ ] 4.7 Run the server quality gate from `server/`; verify all four commands exit 0

## 5. Command-line client: snapshot only

- [ ] 5.1 With the new server running, refresh `cli/tests/openapi.snapshot.json` with `uv run python scripts/snapshot_openapi.py` from `cli/`, change no code, and run the client quality gate; verify all four commands exit 0 and that `kaban card show` of an unavailable card exits 5 with the server's message

## 6. Web: card file problems on the board

- [ ] 6.1 Add `CardProblem` and `CardProblems` to `src/api/types.ts` and `listCardProblems` to `src/api/client.ts` (and to the test harness), refresh `src/api/openapi.snapshot.json` with `npm run api:snapshot`; verify the contract test passes and client tests cover a good answer, a 500, a 404 and a malformed answer (the last three giving no problems)
- [ ] 6.2 Read the shown board's problems wherever its cards are read (`App.tsx` on each stream open, `Board.tsx` on open), and render `board/CardFileProblems.tsx` above the lanes; verify component and board tests for every scenario of "Card file problems are shown", and that the section has no inline style
- [ ] 6.3 Run the web quality gate from `web/` (`npm run check`); verify every command exits 0, including `check:contrast`

## 7. Documentation and integration

- [ ] 7.1 Rewrite the README's hand-edit paragraph in "Reading and editing a card": hand edits are taken up within 3 seconds as edits by `hand-edit`; `id`, `board`, `lane`, `previous_lane`, `revision`, `lane_revision`, `created` and `updated` are put back; extra properties are kept after the server's keys; CR LF files are read and written back with LF; an invalid file keeps the card as last read and is listed at `card-problems`; a corrupt file at start makes only that card unavailable; new files are read at the next start. Verify the documented commands work when copied as written
- [ ] 7.2 Start the server on a copy of a data directory, open a card file in a text editor, change its title and save; verify with `curl` that the card shows the new title at the next revision within 3 seconds, that `kaban watch` prints one `updated` line with actor `hand-edit`, and that the file now holds the new revision
- [ ] 7.3 Add a `tags` property to a card file as Obsidian writes it, then move that card; verify the property lines are still in the file after the move and the card JSON has no `tags`
- [ ] 7.4 Stop the server, write `oops` into one card file, start it, and open the board with `KABAN_WEB_DIR=web/dist`; verify the server starts, the board shows every other card, the section `Card files with problems` names the file, and `curl` of that card answers 409

## Workflow follow-up

- Hand the running server and the built app to the verifier's black-box checks, which must also update checks written from the old "Hand-edited file is not overwritten" scenarios.
- Archive the change once the owner has accepted the checks' results.
