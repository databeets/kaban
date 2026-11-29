# Design

## Context

See `proposal.md` for why and what, and the five delta specs for behaviour. References of the form "edit design, decision N" point to the archived `2026-11-28-add-card-read-and-edit/design.md`; "first design, decision N" to `2026-11-27-add-card-store-and-move-events/design.md`.

What exists:

- **`server/src/kaban/frontmatter.py`** splits a file on `\n`, requires the first line to be exactly `---`, loads the frontmatter with the YAML library's safe loader, pops each known key and refuses leftovers ("unknown keys: ..."). It writes cards with the safe dumper in a fixed key order. A `\r` before a line feed makes the first line `---\r`, so a Windows file fails at once. An unquoted timestamp loads as a date object and fails "must be a string".
- **`server/src/kaban/markdown_store.py`** loads every board and card at start; any `FileFormatError` propagates to `__main__`, which prints one line and exits 2. While running it serves from memory. Per card it keeps a fingerprint (length and SHA-256) of the bytes last read or written; `check_card_file` compares it with the disk before a write and raises `CardFileChanged` (409) when it differs, the file is gone, or it is not a regular file (edit design, decision 7). `next_card_id` skips numbers whose file exists on any board (edit design, decision 7a).
- **`server/src/kaban/board_service.py`** runs every write under one `asyncio.Lock` (first design, decision 9), builds cards through the domain constructors (decision 21), and publishes `card.moved` and `card.updated` events.
- **`server/src/kaban/api.py`** has the `known_board` and `known_card` dependencies (404 before the body is read) and maps `ConflictError` to 409 and `StaleRevisionError` to 409 with `card`.
- **`web/src/app/App.tsx`** reads every board's cards on each open of the stream; **`web/src/board/Board.tsx`** reads the shown board's cards when it is opened.
- **Board workflows (archived, standing `board-workflows` spec):** cards have `previous_lane`, a key only the server sets; a card file naming a lane its board's workflow lacks stops the start today ("Invalid workflow data stops the start"); a replacement may not drop a lane that holds cards ("Lanes that hold cards stay").
- **Changes to be built before this one:** `add-card-comments` adds comments files beside card files, strict at start and never overwritten; `add-runs` and `add-actor-identity` also touch `card-files` and `cards`. The MODIFIED blocks are re-based on the standing specs right before the build (task 0.1).

## Goals / Non-Goals

**Goals:**

- Reading a card file accepts what editors and note-taking tools actually write, and loses nothing they add.
- A valid hand edit becomes an ordinary edit, seen by every client through the API and the stream, within seconds.
- An invalid card file costs one card, not the server, and tells a person which file and why.
- Nothing the server writes ever replaces a person's text it has not taken up.

**Non-Goals:**

- Tolerant comments files and workflow files; they keep their strict rules (proposal).
- Picking up new card files, or fixed unavailable ones, while running.
- Watching the folder with operating-system notifications.
- Keeping kept keys and comment lines at their exact position among the server's keys (they are kept, after the server's keys: decision 1).
- A three-way merge of a hand edit with a concurrent API edit. The hand edit is taken up whole; a client's stale edit is refused and merges, as for any edit.

## Decisions

### 1. One reader for start and for hand edits: entries, not a re-dumped mapping

`frontmatter.py` gets a reader that returns, for a card file, the card's values plus its **kept entries**: the raw text of each top-level entry whose key is not one of the server's.

- **Decoding first:** strip a leading byte order mark; if the first line ends with `\r\n`, replace every `\r\n` with `\n`. Otherwise the text is taken as it is, so a body with `\r` sent through the API survives a restart (the server always writes `---\n` first).
- **Splitting the frontmatter into entries** uses the YAML library's composer (`yaml.compose` with a loader class, no new dependency): the root node must be a block-style mapping; each key node's start line marks the start of an entry, which runs to the line before the next key, or to the closing `---`. Lines before the first key, and full-line comments, are kept entries of their own (decision 7a). A top-level key does not always start in column 0: YAML allows the root mapping to be indented, and an explicit key entry (`? `) or a merge key (`<<`) also start entries the splitter cannot keep apart safely. So the reader refuses a root mapping whose keys do not start in column 0, any explicit key entry and any merge key, and the file is not a card file (`card-files`, "Shapes that are not a card file"; proposal, item 21).
- **Refused shapes** (file not valid): an indented root mapping, an explicit key entry, a merge key, a flow mapping at the root (`{...}`), a key that occurs twice (compare key scalars among the root mapping's keys; the safe loader keeps the last one silently), any anchor or alias anywhere in the frontmatter (scan the token stream for anchor and alias tokens). Kept entries are moved behind the server's keys on rewrite, and an alias to an anchor in another entry could then point forwards and stop the file from loading; refusing them keeps the promise "the server can always read what it wrote" (first design, decision 21).
- **Kept values are not interpreted:** only the server's own keys are loaded as values; a kept entry is split off by its key's line and copied as text, so a custom tag (`!foo`) or any other form in its value keeps the file valid (proposal, item 22).
- **Values** come from loading the same text with a loader class derived from the safe loader whose implicit resolver for timestamps is removed, so `2026-11-28T09:00:00Z` without quotes is the string written. This matches the core schema of YAML 1.2, which a rewrite in another language would use. Other YAML 1.1 resolutions (`yes`, `on`) stay as they are; see proposal, assumption 4.
- **Known optional keys** whose value is `null` (written `goal:` or `goal: null`) read as not set; `depends_on` that is `null` reads as `[]`.
- **Body** is everything after the closing `---` line, with one leading line feed and one trailing line feed removed, as today.

The writer, `card_to_text(card, kept)`, dumps the server's keys exactly as today and then appends each kept entry's text before the closing `---`. The writer never parses or re-dumps a kept entry; its bytes are copied (with `\n` line endings, since the reader normalised them).

Rejected:

- A round-trip YAML library that keeps comments and order in place: a new dependency, and a rewrite in another language would need the same library's behaviour to pass the same checks.
- Re-dumping kept keys from their loaded values: loses quoting and comments, and turns nested values into whatever the dumper writes. The owner's scope says "loses nothing".
- Splitting entries by "a line that starts at column 0 with a non-space, non-`-`, non-`#` character": close, but wrong for block scalars and plain multi-line keys; the composer knows the grammar.

### 2. What the store holds per card

`MarkdownStore` keeps, per held card: the `Card`, its kept entries (a tuple of strings), and the fingerprint of the bytes last read or written. New, per board:

- **Unavailable cards:** `dict[str, CardProblem]` keyed by card id (or by file name for a name that is not a card id), filled at start and never changed while running.
- **Problems of held cards:** `dict[str, CardProblem]`, set when a hand edit cannot be taken up, cleared when it is taken up or the file again matches what was last read or written.

`CardProblem` is `(card: str | None, file: str, error: str)`, where `file` is the path relative to the data directory with `/`, and `error` a single line (newlines and control characters in a parser message are replaced by spaces, and the text is cut at 300 characters).

`list_cards` and `get_card` keep answering held cards only. `get_problems(board)` returns both dictionaries' values sorted by file name. `is_unavailable(board, card_id)` serves the 409.

### 3. Start: card files are judged one by one

`_load_board` keeps reading `board.md` strictly (a failure still raises and stops the start; the new `boards` requirement states this). Then, for each non-hidden `*.md` in `cards/`:

- a name that is not `<card id>.md` becomes an unavailable entry with `card` `None`;
- a file that fails the reader, or whose `id` or `board` does not match its name or folder, becomes an unavailable entry, and a warning line `kaban-server: <file>: <reason>, the card is unavailable` goes to standard error;
- otherwise the card is held.

`_last_number` is taken from held cards as today; the skip rule in `next_card_id` already refuses any number whose file exists, so an unavailable card's number is never reused, even when it is the highest (the scenario in `cards`, "Numbers of unavailable cards").

Dependencies are not checked at load, as today, so a stored dependency on an unavailable card stays. `BoardService._check_dependencies` looks up held cards only, so a new dependency on an unavailable card is a 400.

### 4. Noticing hand edits: a one-second scan, and a look at each read, edit or move

- **The scan.** `BoardService.scan_hand_edits()` runs every second in a task started by the app's lifespan (`create_app(..., scan_seconds=1.0)`; tests pass `None` and call the method directly). Under the writer lock it asks the store, for every held card of every board, whether the file changed. The store first compares a cheap `stat` signature (size, modification time in nanoseconds, inode, change time) kept beside the fingerprint, and only reads and hashes a file whose signature differs. With hundreds of cards that is hundreds of `stat` calls a second.
- **At a request.** `get_card` for the single-card read, `edit_card` and `move_card` call `take_up(board, card_id)` first, under the lock, which reads and hashes that one file (no signature shortcut), so a request right after a save sees it deterministically. The single-card read becomes `async` and takes the lock; card lists do not look at files (proposal, assumption 6).
- **Settling.** A changed file is taken up, or counted as damage, only when its `stat` signature is the same before and after the read and its content has not changed for at least 0.5 seconds; a missing file counts only after 0.5 seconds of being missing. A request that touches such a card waits for it to settle, at most 2 seconds, and then uses the held card (a write then meets the changed-file 409 as before). An editor's save in two steps is therefore never taken as an edit or as damage. Known limit: an editor that pauses for more than half a second in the middle of a save (proposal, item 20).
- **Within 3 seconds:** the scan interval is 1 second, the settling half second comes on top, a scan of a few hundred files takes milliseconds, and an editor's save may land just after a scan, so the specs' 3 seconds still hold (about 1.5 seconds in the worst case).

Rejected:

- Operating-system file notifications: a new dependency (or platform-specific code), and still needs the fingerprint to tell the server's own writes apart.
- Taking up at requests only (the request's baseline): the board would not follow a hand edit until someone touched that card, which misses the owner's scope ("see the board follow").
- Scanning card lists too: reading every file on each list read, for a second's gain.

### 5. Taking up a hand edit

`take_up` compares the file with the fingerprint. If equal, nothing happens. Otherwise it reads the file (decision 1) and decides:

1. **File missing, unreadable, not regular, or not a valid card file, or own fields that break the edit rules** (built through the domain constructor with the held card's bookkeeping, then `_check_dependencies` with `edited_card`, as an API edit of the changed fields would be): record a problem for that card, keep the held card and its fingerprint. Moves and edits keep failing `check_card_file` with 409, as today (decision 7 of the edit design, still the guard right before every write).
2. **Valid:** clear the card's problem. Build the candidate card from the file's **own fields** (`title`, `body`, and the optional fields) and the held card's `id`, `board`, `lane`, `revision`, `lane_revision`, `previous_lane`, `created`, `updated`. Compute the changed own fields.
   - **Older copy first:** when the file's `revision` is lower than the revision the server last wrote to that file (kept per card) and some own field differs, nothing is taken up: the card stays as held, the file is left alone, and a problem `saved from an older copy (revision <file>, the server last wrote <last>)` is recorded (proposal, item 29). A file whose `revision` equals the last written one or the card's current one goes on below.
   - **Some changed:** revision + 1, `updated` = now, update memory, store the file's fingerprint and kept entries as what was last read, publish `card.updated` with actor `hand-edit` and the sorted changed names, and mark the card's file **pending**. The file is not written now.
   - **None changed, but the file's bookkeeping, read as at start (a missing `lane_revision` reads as `revision`), differs from the held card's, or is missing or invalid:** mark the file pending, to be written with the held values and the file's kept entries; no revision, no event.

**Pending write-back** (proposal, item 28): the scan writes a pending file once its content has been unchanged for 5 seconds, by the safe write of decision 7a; a change before that is a new take-up and keeps it pending. An API write of the card writes at once and clears the pending mark. A clean stop (the app's lifespan end) writes every pending file. After a crash nothing is lost: the file holds the person's content, read at the next start with its own `revision`. The specs check the file's new `revision` between 4 and 10 seconds after the last change.
   - **Nothing differs:** keep the file as it is; store its kept entries and fingerprint.

Every write goes through `save_card` and the safe write of decision 7a, which closes the millisecond window of the edit design's decision 7. `HAND_EDIT_ACTOR = "hand-edit"` is a constant in `board_service.py`, not validated as a client actor.

A take-up triggered by a request runs before that request's own checks and is not undone when the request is refused (`card-files`, "Taking up is not part of the request"). The order of checks inside an edit becomes: 404 (route), take up, 400 body and dependencies, 409 stale revision, 409 changed file, no-op, write, publish; a move likewise. The unavailable 409 (decision 6) sits where the stale-revision 409 sits.

Rejected:

- Refusing a hand edit that changes `lane`, `revision` or other bookkeeping: an editor that saves an old buffer after the server rewrote the file would put the card in the problem list for a number nobody meant to change (proposal, assumption 8).
- Taking up a hand-changed `lane` as a move: needs the workflow's transitions and actor kinds (`board-workflows`) for an actor that is a file.

### 6. Unavailable cards in the API

- `known_card` answers 404 only when the board has neither a held nor an unavailable card of that id, so the body is still validated (400) for an unavailable card, as the order of checks requires.
- `get_card`, `edit_card` and `move_card` raise `UnavailableCardError(ConflictError)` with "the file boards/alpha/cards/task-0003.md cannot be read as a card (<reason>); fix it and restart the server", after body validation. It maps to 409 with `{"error"}` only, through the existing `ConflictError` handler.
- The new route `GET /api/v1/boards/{board}/card-problems` returns `{"problems": [{"card", "file", "error"}]}`, with a response model so the OpenAPI document describes it; unknown board 404 through `known_board`.

### 7. Rewrites keep kept entries everywhere

Every path that writes a card (create, move, edit, take-up) passes the held kept entries to `card_to_text`. A create has none. So a property a tool added survives every later write (`card-files`, "Kept keys on rewrite").

### 7a. A write never replaces bytes it did not expect

`save_card` (proposal, item 26):

1. builds the text, reads it back with the reader of decision 1 and refuses (problem, 409 as for a hand-edited file) if it would not read back as the same card with the same kept entries (items 24, 33);
2. writes it to a hidden temporary file beside the card's file (`.<id>.md.<random>.tmp`), flushes and `fsync`s it;
3. exchanges it with the card's file atomically: `renameat2(..., RENAME_EXCHANGE)` on Linux, `renamex_np(..., RENAME_SWAP)` on macOS;
4. reads the file that came out of the exchange (now at the temporary name) and compares it, byte for byte, with what the server last read or wrote; if it differs, exchanges back at once, removes nothing of the person's, and refuses as for a hand-edited file;
5. removes the temporary name and `fsync`s the folder.

Where the system offers no exchange, it compares the card's file with the last read or written bytes immediately before an ordinary `rename`, a window of microseconds instead of the old one. The temporary name is hidden and exists only during the write; "Hidden entries are ignored" lets the server create no hidden entry that stays, and none does (a crash may leave one, which the start ignores as hidden).

**Size:** a card file over 4,194,304 bytes is not read (its size is checked before it is opened for reading): unavailable at start or a problem while running, `too large (<n> bytes)` (item 27).

**Settling and waiting:** a request waits for an unsettled file at most 2 seconds in all, counted once per request; then a read answers the held card and a write answers 409 `the card's file is being written; try again in a moment` (item 30).

**Line ends and duplicates:** before splitting, the frontmatter is refused when it holds a carriage return not followed by a line feed (after the CR LF decoding of decision 1), U+0085, U+2028 or U+2029; after splitting, a kept key whose scalar value, whatever its tag or quoting, equals one of the server's keys is a duplicate (item 33).

**Comment lines:** full-line comments and the lines before the first key are kept entries too, in their original order, written after the server's keys; a comment at the end of a server key's line is dropped with the line it sits on (item 31).

### 7b. The `card.problem` event

`events.py` gains `CardProblem(id, at, board, card, file, state)` with exactly the keys `id`, `at`, `source` (`"board"`), `kind` (`"card.problem"`), `board`, `card`, `file`, `state`, published by the store's problem bookkeeping whenever an entry is added (`listed`) or removed (`cleared`) while the server runs; entries found at start are not published (no subscriber can be connected yet). It is on the board filter and in the one id order. The client's `watch` prints it as one line, `<at>\t<board>\t<card or ->\tproblem\t<state>\t<file>`, escaped like every other line; `card wait` ignores it. The web stream listens for `card.problem`, and the board page re-reads the shown board's problems on one for that board (item 32). The overview counts it as an event after `last_event` and re-reads, which changes nothing in its answer.

### 8. Web: one more read beside the shown board's card read

- `api/types.ts` gains `CardProblem { card: string | null; file: string; error: string }` and `CardProblems { problems: CardProblem[] }`, checked against the OpenAPI snapshot by the existing contract test (refresh with `npm run api:snapshot`).
- `api/client.ts` gains `listCardProblems(board)`, answering `null` on any failure or malformed answer (no refusal is shown).
- Wherever the shown board's cards are read (`App.tsx` on each stream open, `Board.tsx` on open), the app also reads the shown board's problems and shows the section from the latest answer only: a read that fails or is malformed shows no section, as `web-board-view` "Card file problems are shown" says (proposal, item 23).
- A new `board/CardFileProblems.tsx` renders, above the lanes and only when the list is not empty, a `section` with the heading `Card files with problems` and one list item per entry: the file in `<code>` and the error as text. No inline styles (the content security policy); styles in `styles/app.css` with existing tokens, so `check:contrast` covers them.

Rejected: putting problems into the notices region (they are not transient), or into the card list answer (changes in flight modify "List cards"; a separate read is independent of them).

### 9. Quality gates and snapshots

- Server, from `server/`: `uv run ruff format --check .`, `uv run ruff check .`, `uv run mypy`, `uv run pytest`.
- Web, from `web/`: `npm ci`, `npm run typecheck`, `npm run lint`, `npm run format:check`, `npm test`, `npm run build` (or `npm run check`, which adds `npm run check:contrast`); snapshot with `npm run api:snapshot` against a running server.
- Command-line client, from `cli/`: refresh `tests/openapi.snapshot.json` with `uv run python scripts/snapshot_openapi.py`, then `uv run ruff format --check .`, `uv run ruff check .`, `uv run mypy`, `uv run pytest`.
- No new dependency in any project.

### 10. The board following a hand edit

A taken-up hand edit emits `card.updated`. The standing web board does not handle `card.updated` (edit design, decision 8): it shows the new title on its next list read (a create event, a reconnect, a return to the page). `add-web-card-panel` adds "Edits made elsewhere", which reads the card on `card.updated` and shows it within two seconds; with it built, a hand edit shows on the board within about 5 seconds of the save, with no request from the person. This change adds no web requirement for it, to avoid a second requirement for the same behaviour.

### 11. Fit with board workflows and the changes built before this one

- **A card in a lane its board lacks is unavailable.** The membership check moves from the start (where it stops the server today) into the card reader of decision 1: "Valid card file" requires `lane` to be a lane of the board's workflow, so the file becomes an unavailable card whose `error` names the lane. "Invalid workflow data stops the start" is modified to leave only the workflow file's own faults there, and its scenario "Card in a lane the board does not have" now shows the start succeeding. The workflow must therefore be loaded before the board's cards, which `_load_board` already does.
- **Replacing a workflow while a card is unavailable.** "Lanes that hold cards stay" counts an unavailable card in the lane its file names. At start the store keeps, beside each unavailable entry, the `lane` value when the frontmatter loads as a mapping with a string `lane` (any slug, valid or not), and `None` otherwise; the replacement check adds those lanes to the held cards' lanes. Safe reading: a lane a person still refers to is not removed under them; a file with no readable lane holds nothing.
- **`previous_lane`** is one of the fields a hand edit cannot change, put back like `lane`; a hand-added one on a card that has none is removed at the write-back (`card-files`, "Fields a hand edit cannot change", two scenarios).
- **"File format" and "Obsidian-compatible properties"** are modified so that each is true read alone: the first allows no other keys but those kept from the file, the second binds the keys the server writes of its own. "Keys the server does not know" keeps only what is new (read, not shown, kept).
- **`add-card-comments` and `add-runs`:** a comments or runs file belongs to a card when a card file with the same id exists in the same folder; an unavailable card has its file, so its comments and runs files still belong to it and are judged at start as those changes say, except that the runs' agreement with the card cannot be judged without the card. Listing or adding comments, a claim, a report and reading its runs answer 409 like a read; its runs are in no open-runs list (`cards`, "Comments and runs of an unavailable card"). A comment is refused for a card file that is missing or not a valid hand edit, not for a valid hand edit, which is taken up like any other (`card-comments`, "Card file changed by hand"). Comments files, runs files and workflow files stay strict.
- **Scenarios elsewhere that used a valid hand edit to get a 409** (`cli-basics` "Conflict without a card", `web-card-panel` "Hand-edited file", `request-safety` "Stale lane revision before a hand-edited file") now replace the whole file with `oops`, which is not a valid hand edit, so they keep testing what they tested.
- **`add-overview`:** `lane_entered` is one of the server's own keys, written after `updated`, and one of the fields a hand edit cannot change (put back like `updated`; a hand edit that raises `updated` writes it as that change says). A card file whose `lane_entered` is not a timestamp is an invalid card file, so at start that card is unavailable and in no overview group.
- **`add-board-delete`:** an unavailable card's file moves with its board's folder like any other file; a deleted board's card file problems answer 404 with the board.

### 12. Deliberately simple

- One scan, every second, over held cards only; no notifications. A changed file is taken up only once it has settled for half a second (decision 4), so a save in two steps is never seen half-written, and it is written back only after 5 quiet seconds (decision 5).
- Unavailable cards stay unavailable until a restart, with the reason found at start.
- Kept entries are copied text, never interpreted.
- The hand-edit actor is a fixed name, with no identity behind it.

## Risks / Trade-offs

- [The server rewrites a file seconds after the person saved it, while it is open in an editor (new `revision` and `updated`)] → editors reload an unchanged buffer; a buffer saved again later is taken up as a further hand edit (its stale bookkeeping is ignored). An API edit made between the take-up and that later save would be reverted by it, field by field, as a hand edit: the same lost-update risk as two people editing one file, made visible by the `card.updated` events and the revisions.
- [A hand change of `lane` is silently put back] → stated in the README; the card's lane changes only through a move.
- [A hand save in the milliseconds between the check and the write is lost] → unchanged from the edit design, decision 7.
- [Obsidian's property editor may rewrite a date property in its own form (for example without seconds)] → for `created` and `updated` of a held card it does not matter (they are ignored and written back); at start such a file is unavailable and named. To be checked with a real vault after the build.
- [A file fixed after being unavailable at start still needs a restart] → the problem entry and the 409 say so; picking it up live is a later change.
- [Checks written from the old "Hand-edited file is not overwritten" scenarios, with a valid hand edit, now fail] → they are updated with this change (proposal, BREAKING).
- [Automatic rollback] → an older server refuses to start on a card file with a kept key or CR LF line endings, as it does today; rolling back after such files exist means removing those keys or converting the files first.

## Migration Plan

- No data migration: every file the old server read is read the same way. Files gain nothing until a person adds keys; the server only ever moves kept keys behind its own at a rewrite.
- Deploy order: server first (the web board's new read answers 404 on an old server, which it treats as "no problems").
- Rollback: see the last risk.
