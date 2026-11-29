# Proposal

## Why

The owner: "we should also have a way to delete boards". Today nothing deletes a board: not the API, not the command-line client, not the web board. A board made for a trial, a finished piece of work or a typo in a key stays on every list, in the top bar, in the overview and on the disk, and the only way out is to stop the server and remove its folder by hand, which the server does not expect and which loses the files for good.

This change lets an owner of a board delete it, through the API, from the client and from the web board. Nothing is erased: the board's whole folder is moved, as it is, into a place for deleted boards inside the data directory, from which a person can restore it by hand. Every client of the server sees the board go, and the key is free for a new board at once.

The change is done when, from outside the server, one can:

- delete a board as its owner with `kaban board delete` and from the web board, and see it gone from every read, from the overview and from the board list, in the same step for every reader;
- find the board's folder afterwards, byte for byte as it was, in the deleted place under a name that holds the key and the time, and nowhere under `boards/`;
- see one `board.deleted` event on the stream, and a stream filtered to that board end after it;
- create a new board with the same key at once, and see none of the old board's cards on it;
- see each refusal change nothing: a confirmation that does not repeat the key, an actor who is not an owner, a board with an agent at work, a folder that cannot be moved;
- restart the server and see the board still gone, its card numbers still not reused, and the deleted place untouched;
- stop the server, move the folder back by hand, start it, and see the board as it was.

## What Changes

- **Delete a board.** `POST /api/v1/boards/<key>/delete` with `{"actor": <string>, "confirm": <the board's key>}` answers 200 with `{"board": <the board as it was>, "cards": <how many cards it listed>, "moved_to": "deleted-boards/<key>-<time>"}`.
  - A `POST` to an action path, as a move is, not `DELETE` with a body: every write rule of the server (JSON only, the Origin check, the token with identity on) already covers `POST`, and a body on `DELETE` has no defined meaning in HTTP and is dropped by some clients.
  - `confirm` must equal the key in the address exactly, or the request is refused with 400. A request sent to the wrong address by mistake deletes nothing.
  - Only an actor that counts as `owner` under the board's workflow may delete it (with identity on, the token's actor); anyone else gets 403.
  - While any card of the board has a run in state `claimed` or `running`, the delete is refused with 409 and `{"error": ..., "cards": [...]}`, naming those cards. An owner ends those runs first (a `failed` report).
  - The last board may be deleted.
- **Nothing is erased.** The board's folder `boards/<key>/`, with every file in it (board file, workflow file, card files, comments and runs files, and anything a person put there), is moved whole into `deleted-boards/<key>-<YYYYMMDDTHHMMSSZ>/` in the data directory, the time being the delete's own, written in the basic form of the event's `at`. A name already taken gets `-2`, `-3` and so on.
  - The server never reads that place as boards, never serves it, never changes it and never empties it. The one thing it reads there, at start, is the names of card files, so that their numbers are never given to new cards.
  - A person restores a board by stopping the server and moving its folder back to `boards/<key>`.
- **One step.** The move of the folder and the board leaving the server's memory happen together: a request racing the delete sees the board whole or gone, never in part. When the folder cannot be moved, the board stays whole, nothing changes and the answer is 500.
- **Everything of the board goes with it.** Its cards, workflow, comments, runs, open runs and card file problems leave every read (404 under `/api/v1/boards/<key>/`) and the overview. There are no dependencies across boards (a card depends only on cards of its own board), so no card of another board changes.
- **Events.** One new event, `board.deleted`, with exactly `id`, `at`, `source`, `kind`, `board` and `actor`, in the one id sequence, on the unfiltered stream and on a stream filtered to that board; no event per card. A stream filtered to the deleted board ends right after that event; connecting again with that filter answers 404 until a board with that key exists again, and then carries only the new board's events.
- **The key is free at once.** A board created afterwards with the same key is a new board: no cards, and the default workflow unless it is given one.
- **The command-line client** gains `kaban board delete <key> --confirm <key>`. It never asks a question at a terminal: without `--confirm`, or with one that differs from the key, it is a usage error and sends nothing. It prints the key, the number of cards and where the folder went, or with `--json` the API's answer, and follows the existing exit codes (1 for not an owner, 5 while an agent is working, 4 for an unknown board). `kaban watch` prints `board.deleted`, and `watch` following one board, and `card wait`, end with exit code 4 when their board is deleted.
- **The web board** gains `Delete this board` in `More`, set apart from the boards and `New board`. It opens a dialog that names the board, says how many cards go with it and that its files are kept in the deleted place, and enables `Delete board` only once the user has typed the board's key. A refusal is shown with the server's words. After success the board leaves the top bar and the page shows the board `/` would show, or `No boards yet`. A page open on that board elsewhere shows `Board <key> not found` when the event arrives; other pages drop the board from their top bar.
- **Agents get no tool for this.** The MCP program of `add-mcp-server` already leaves out creating and deleting boards; this change adds nothing to it.

**Not in this change:** restoring a deleted board by a command or through the API; emptying the deleted place, or any limit on its size; renaming a board; archiving a board without deleting it (keeping it listed but read-only or hidden).

## Capabilities

### New Capabilities

- `board-deletion`: deleting a board through the API: the request and its confirmation, who may delete, the refusal while an agent is working, the deleted place and its names, the folder moved whole, the board gone from every read in one step, a failed move, the key free again, other boards untouched, the deleted place never read or served, after a restart, and restoring by hand.
- `web-board-delete`: the web board's way to delete the shown board: the `More` entry, the confirmation dialog and its wording, typing the key, the request, success, the last board, refusals, no answer, offline, the token, and keyboard use.

### Modified Capabilities

Every delta below is ADDED requirements only, except `card-files`.

- `card-files`: changed requirement "Hidden entries are ignored", copied in full from the standing spec (as `add-runs` left it, with the lock file as its exception), with the hidden entries in a deleted board's folder as a second exception, since they move with the folder. No scenario changes.

- `card-events`: added the `board.deleted` event, its shape, its message format, its board filter and place in the one id order, and a filtered stream ending after its board is deleted.
- `cards`: added "Numbers of deleted cards" (never given again, also after a restart).
- `request-safety`: added where the delete's refusals sit in the order of checks.
- `cli-basics`: added `board delete` in the help and its actor setting.
- `cli-boards-and-cards`: added the `board delete` command, its confirmation option, its output, its board argument and its refusals.
- `cli-events`: added `board.deleted` in `watch` and the end of a one-board `watch`, and `card wait` ending when its board is deleted.
- `web-live-updates`: added the shown board deleted elsewhere, another board deleted elsewhere, and a key used again.

`boards`, `board-workflows`, `server-config`, `web-app-serving`, the capabilities of the planned changes (`actor-identity`, `access-tokens`, `card-comments`, `card-runs`, `overview`, `mcp-server`, `mcp-tools`, the `web-*` ones) and every other standing capability keep their texts.

## Order with the changes in flight

This change is archived after `add-web-board-lanes`, `add-actor-identity`, `add-cli-workflow-commands`, `add-card-comments`, `add-runs` (as amended), `add-stream-ping`, `sort-done-lanes-by-recency`, `add-overview` and `add-web-overview`, and before `add-mcp-server` and `add-tolerant-card-files`, which take it into account. No delta of theirs is edited here.

The one MODIFIED requirement is copied from the standing spec as it stands before this change is archived. What it takes from each:

- `add-actor-identity`: with identity on, the delete is a write like any other (token, 401, the token's actor); the owner check judges the token's actor.
- `add-runs`: run states and the board's open runs, which decide the 409; an owner's `failed` report to end a stuck run.
- `add-card-comments`, `add-runs`: the comments and runs files that move with the folder.
- `add-overview`, `add-web-overview`: the overview, which is derived from the held boards and so loses the board's cards with it; its clients re-read on any event after `last_event`, `board.deleted` included.
- `add-tolerant-card-files`: unavailable cards and the per-board problems listing, which go with the board; an unavailable card's number is kept like any other (it stays in the deleted place's file names).
- `add-stream-ping`: pings stop with the filtered stream that ends.
- `add-web-board-lanes`: the waiting badge, which goes with the board.
- `add-cli-workflow-commands`: `board create` with a workflow, used to recreate a board; its help requirement is not touched (this change adds its own).
- `add-mcp-server`: no tool for this; nothing changes there.

If any of them is amended before it is archived in a way that touches the items above, the scenarios here are re-checked against the archived specs before the build starts (task 1.1).

## Impact

- **New API surface:** `POST /api/v1/boards/<key>/delete`, its 200 body, the 409 body with `cards`, and the `board.deleted` event. The OpenAPI document describes them; the client's and the web app's saved snapshots are refreshed.
- **Data directory:** a new folder `deleted-boards/` beside `boards/`, created at the first delete. Existing data directories load unchanged.
- **Server (`server/`):** a delete in the Markdown store (one rename), memory dropped per board in the store and the service, the event and the end of filtered streams in the event hub and the stream writer, one route, card numbers taken from the deleted place at start. No new dependency.
- **Client (`cli/`):** one command, one event kind in `watch`, and the end of `watch` and `card wait` on a deleted board. No new dependency.
- **Web (`web/`):** the `More` entry, the dialog, the client call, `board.deleted` on the stream, and what the page shows after a delete. No new dependency.
- **macOS app, dispatcher and other clients of the stream:** they see a new event kind, and a stream filtered to a deleted board ends. Clients that ignore unknown event kinds are unaffected until their board is deleted; after that, reconnecting with the same filter answers 404 (see design, Risks).
- **`README.md`:** deleting a board through the API, the client and the page; the deleted place; restoring a board by hand.
- **For the verifier** (the checks repository, not edited here): new checks for the two new capabilities and the added requirements. No standing check changes: no standing scenario deletes a board, and the new event appears only after a delete. They need to read and write the data directory while the server is stopped, as other checks do.

## Remaining assumptions

The owner reviews this change once, at the end. Everything below was settled without asking him. Items 1 to 11 were decided by the orchestrator in his place and told to him; items 12 onward by the planner. Each says why.

1. **Orchestrator: nothing is erased.** Deleting a board moves its whole folder, as it is, into a place for deleted boards inside the data directory, under a name that holds the key and the time, so that a person can restore it by hand while the server is stopped. The server never reads that place as boards, never serves it and never empties it. The key is free for a new board at once.
2. **Orchestrator: who.** An actor of kind `owner` on that board, as its workflow defines owners (with identity on, the token's actor). Anyone else is refused.
3. **Orchestrator: explicit.** The request states the board's key again in its body, so a request sent to the wrong address by mistake deletes nothing. Method, path, body and the place in the order of checks were left to the planner (items 12 to 14).
4. **Orchestrator: refused while an agent is working.** When any card of the board has a run in `claimed` or `running`, the delete is refused with a conflict naming those cards, and nothing changes. An owner ends those runs first.
5. **Orchestrator: events.** One `board.deleted` event, in the one id sequence, visible to a subscriber filtered to that board and to unfiltered ones; no per-card events. Its shape and the filtered stream's behaviour were left to the planner (items 17 and 18).
6. **Orchestrator: everything else of the board goes with it,** from every read, in the same step as the move of the folder; a racing request sees the board whole or gone; a failure half-way leaves the board whole and answers an error. There are no cross-board dependencies: the standing `cards` "Dependencies" requires each dependency to name a card on the same board, and refuses one on another board (its scenario "Dependency on another board is refused"); `add-tolerant-card-files` applies the edit rules, the same check, to hand edits.
7. **Orchestrator: the last board may be deleted;** the page then shows what it shows with no boards.
8. **Orchestrator: the client** gains `board delete`, which never asks at a terminal, requires an option that repeats the key, prints what was deleted and where the folder went, has `--json`, and keeps the exit codes.
9. **Orchestrator: the web board** gains a way to delete the shown board, away from everyday controls, through a dialog that names the board, counts its cards, says the files are kept, and enables `Delete board` only after the key is typed; a refusal shows the server's words; after success the page goes where a board that no longer exists would take it; with identity on it carries the token; a page open elsewhere follows the event.
10. **Orchestrator: agents get no tool** in the MCP program; that change already leaves board deletion out and is not edited.
11. **Orchestrator: not in this change:** restoring by command, emptying the deleted place, renaming a board, archiving a board without deleting it.
12. **`POST /api/v1/boards/<key>/delete`, not `DELETE /api/v1/boards/<key>` with a body.** Reason: the request-safety rules (JSON only, the Origin check), identity's token rule and the web app serving rules are written for POST, PATCH and PUT, and several changes in flight already modify those texts; a POST needs none of them changed. A body on `DELETE` has no defined meaning in HTTP and some clients and proxies drop it, which would make the confirmation unreliable. An action path is the API's style (`/move`, `/runs/<run>/report`).
13. **The body is exactly `actor` and `confirm`,** `confirm` a string equal to the key in the address, compared exactly (no trimming, letter case included). Anything else is 400. Reason: the smallest explicit confirmation; the strict body rules of every other write apply.
14. **Order of checks:** the unknown board (404) before the body, a missing or wrong `confirm` as body validation (400), the token's actor (403), the owner check as the workflow's rules (403), the agent at work as a conflict (409), and a folder that cannot be moved last (500). Reason: the standing order of checks, applied as it is; a non-owner learns nothing about the board's runs.
15. **The 200 body is exactly `board`, `cards` and `moved_to`.** `cards` is the number of cards the board's card list held at the delete; `moved_to` is the folder's path relative to the data directory, with `/`. Reason: the client and the page must say what was deleted and where the folder went without a second read, and a relative path tells nothing about the machine.
16. **The deleted place is `deleted-boards/` beside `boards/`, each folder named `<key>-<YYYYMMDDTHHMMSSZ>`**, the time equal to the event's `at` in basic form, with `-2`, `-3` and so on when that name is taken. Reason: visible, so a person finds it; outside `boards/`, so no start ever loads it; a board key has no hyphen, so the name splits without doubt; no colon, which some file systems and sync tools refuse.
17. **`board.deleted` has exactly six keys:** `id`, `at`, `source` (`"board"`), `kind`, `board` and `actor`, like `workflow.replaced`. It carries neither the card count nor the folder: a listener only needs to know the board is gone. Reason: the smallest event that says so.
18. **A stream filtered to the deleted board ends after sending `board.deleted`.** Connecting again with that filter answers 404 (the standing rule for an unknown board) until a board with that key is created, and a new connection then carries only the new board's events. Reason: a filtered subscriber must never receive a different board's events under the same key without knowing it; ending the stream after the event makes the boundary explicit.
19. **The open-runs refusal names the cards** in `cards`, in ascending card number as the board's open runs are listed, and in the `error` text. Reason: a script reads `cards`; a person reads the text, which the client prints as it is.
20. **Card numbers of deleted cards are never given again.** At start the server takes the highest card number also from the names of card files in the deleted place, reading nothing else there (through links: item 36). Reason: "Card numbers are never reused" holds across restarts, and a board restored by hand must not clash with cards created since.
21. **A failed move answers 500** with the JSON error body. Reason: nothing the client sent is wrong; the server could not do it. The client already maps 5xx to exit code 6.
22. **Hand-edited files do not block a delete.** The folder moves as it is, edits included. Reason: nothing is overwritten, so the never-overwrite rule is kept; refusing would keep a board alive for a file nobody needs.
23. **Restoring by hand is a stated, tested promise:** moving a folder back to `boards/<key>` while the server is stopped (and while no board has that key) serves the board as it was at the next start. Reason: "nothing is erased" is only true if the way back works.
24. **The client's command is `kaban board delete <key> --confirm <key>`.** The board is the argument; `KABAN_BOARD` does not choose it, and `--board` given with this command is a usage error. A missing or different `--confirm` is a usage error (exit 2) with no request, so the server's 400 for it is never reached from the client. Reason: a stray `KABAN_BOARD` must never pick the board to delete, and `--board beta` beside the argument `alpha` would leave it unclear which board was meant; one option in the style of `--revision`; no prompt, which an agent's harness could not answer.
25. **Text output:** one line holding `deleted`, the key, the number of cards and the `moved_to` path. Reason: the content the orchestrator asked for; the layout is the client's to change.
26. **`watch` prints `board.deleted`** as one line (time, board, `deleted`, actor), or as the event with `--json`. A `watch` following one board then exits 4 with a message naming the board; with `--all-boards` it keeps running. `card wait` exits 4 when its board is deleted, also when it learns it at a reconnect. Reason: "not found" is exit 4 everywhere else, and exit 3 ("connection lost, restart it") would send a script into a loop of 404s.
27. **The page's entry is `Delete this board`, the last item of `More`,** after `New board` and set apart from it, shown only while a board is shown. Reason: away from the board's everyday controls (no button on the board or in the top bar), in the one menu that already holds board-level actions; the name says which board.
28. **The dialog counts the cards the page holds for the shown board,** in the wording `It has no cards.`, `Its 1 card goes with it.` or `Its <n> cards go with it.`, and says `Its files are kept in the folder deleted-boards in the data directory.` Reason: the page already holds the card list; the words a checker can find.
29. **The key field compares exactly,** with no trimming, and Enter in it deletes only when `Delete board` is enabled. Reason: typing the key is the confirmation; a near match is not one.
30. **After its own delete, the page shows the default board** (the rule of "Default board": the board last shown in this browser if it still exists, else the first by key), replacing the address without a new history entry, or `No boards yet` with the create form when none remain, and announces `Board <key> deleted.` Reason: the rule "Shown board no longer exists" and "Default board" already define where the page goes when a board is gone; showing `not found` for a board the user just deleted would read as a failure.
31. **A page on which the shown board was deleted elsewhere shows `Board <key> not found`** (or `No boards yet` when none remain), closes the card panel and any open dialog or confirmation without sending, and announces `Board <key> was deleted.` Reason: the standing texts for a board that is gone ("Unknown board", "Board gone from the stream's view"); moving such a page to another board on its own could make its user act on the wrong board.
32. **The `Delete board` control is disabled while the connection is not live,** like every other write. Reason: "Writes disabled while disconnected".
33. **A board whose workflow names no owner cannot be deleted through the API.** Reason: the orchestrator's rule (item 2) taken as it is; such a board's workflow cannot be replaced either. A person can still remove it by hand while the server is stopped. Flagged in the design's risks.

### After the code review (2026-11-28)

The independent code review of the build raised the points below; the orchestrator decided them in the owner's place.

34. **Orchestrator (code review): the delete never leaves the data directory.** When `deleted-boards` exists and is not a real folder (a symbolic link, also one to a folder, or a file), the delete is refused with 500 and the JSON error body, nothing is moved or changed, and the board stays. At start the server does not read through a `deleted-boards` that is a symbolic link. Reason: a link would put a board's files outside the data directory, where "nothing is erased" can no longer be promised.
35. **Orchestrator (code review): the move never replaces anything.** The server creates the target folder itself, only under a free name (the suffix rule applies when it is taken), and then moves the board's folder onto it; if anything appears in the new folder before the move, the delete fails as a failed move does and nothing is lost. Reason: a folder rename onto an existing empty folder replaces it, so the folder must be the server's own.
36. **Orchestrator (code review): card numbers of deleted boards are counted through links.** At start, a board folder or a `cards` folder in the deleted place that is a symbolic link is followed to read card file names; nothing is written. Reason: a board whose folder was a link moves into the deleted place as that link, and its numbers must not be given again.
37. **Orchestrator (code review): the page never brings a deleted board back.** An answer to a read of the board list, or of a board's cards, started before the page learned of that board's deletion does not add the board or its cards again. Reason: "A list read never loses newer facts" covers cards that changed, not a board that is gone.
38. **Orchestrator (code review): focus after a delete goes to `More`,** after the page's own delete and when the shown board is deleted elsewhere while a dialog or the card panel is open, never to the page body; when no board is left and the page shows `No boards yet` without `More`, focus goes to the create-board form's field `Key`. Reason: keyboard users keep their place in the board menu, where the delete started.
