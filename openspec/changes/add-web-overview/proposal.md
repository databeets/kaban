# Proposal

## Why

`add-overview` gives the server one query that groups every board's cards by what they wait on. The owner works in the web board, which still shows one board at a time: to see what waits on him across boards, which agents are working and what is stuck, he opens each board in turn. And nothing on a board shows that an agent is working on a card, although every card object now says so.

This change is the page half of the brief's item 3: "One read-only view across all boards with five groups [...] The owner can act on a card from the view." It adds an overview page to the web app, lets the owner open a card there in the same card panel as on a board and decide on it, offers the gate decisions directly in the list, and shows on the board which cards have an agent working on them.

The change is done when, in a browser pointed at the app and a running Kaban server with two boards of different workflows, the owner can:

- open one page, from any board, and see everything that waits on him across boards, with each card's board, title, lane and how long it has waited;
- decide on a card there, either with a decision button in the list or in the card panel, and see the list follow;
- see which cards have agents working and since when, which are stuck and why, and what was recently done, without opening each board;
- see on a board which cards have an agent working on them, kept current as runs change.

## What Changes

- **An overview page at `/overview`.**
  - A link named `Overview` in the top bar, on every board and on the overview itself, where it is marked as the current page.
  - The page reads `GET /api/v1/overview` and shows the five groups in the server's order, as regions named `Waiting on me`, `Agents working`, `Waiting on the outside`, `Stuck` and `Recently done`, each with its count and its entries.
  - `/` still opens a board, as today. Opening the overview does not change which board `/` opens.
- **What an entry shows.** Every entry shows its card's id, title, board name and lane name (the answer's `board_name` and `lane_name`, so no board-list lookup), and `Question` when the card has an open question. Then, per group:
  - waiting on me and waiting on the outside: since when the card is in its lane;
  - agents working: the run's state (`Claimed` or `Running`), its runner (or `No runner`) and since when;
  - stuck: why, in words (`Run failed`, `Run open too long`, `Waiting to be moved`, `In <lane> too long`);
  - recently done: when it was done.
  - An entry in another group that is also stuck shows `Stuck`.
  - Every time shown carries the API's timestamp as its machine-readable value.
- **Empty and long groups.** An empty group shows count 0 and `Nothing here`. A group with more cards than the server sent shows `<n> more not shown`.
- **Kept current.**
  - On the app's one event stream, any event after the answer's `last_event` makes the page read the overview again, within two seconds of the change.
  - It also reads again every 60 seconds while the page is visible, because aging has no event, and when the stream reconnects or the page becomes visible again.
  - An older answer never replaces a newer one.
- **Deciding from the list.** Each entry in `Waiting on me` has one button per move the board's workflow allows the owner from the card's lane, named `Move <id> to <lane>`. A button asks the board's gate confirmation, with the same names (`Approve`, `Send back`, `Accept`, ...), then sends the move with the revision the page showed.
  - A refused or unreachable move is shown as on the board: a notice with the card's id and the server's message.
  - The entry follows the new state at once.
  - The buttons are disabled while the connection is down or while that card's move waits.
- **Acting in the card panel.** Activating an entry opens the card in the same card panel as on a board, over the overview, at `/overview/boards/<key>/cards/<id>`. There the owner can read and edit the card, answer a question (and send it back), and make the moves the workflow allows. Back, reload, `Close` and Escape behave as on a board, returning to `/overview` and to the entry.
- **Failures.**
  - An overview read without a usable answer shows `Could not reach the Kaban server` and `Retry`, as the board's workflow read does.
  - A refused read shows the server's message and `Retry`.
  - A lost stream shows what the board shows today (indicator, banner, writes disabled) and keeps the last answer on the page.
  - A board that is no longer listed, or a workflow replaced while the page is open, show in the next answer; an open confirmation closes without sending, as on a board.
- **Agents working on the board.** A card with an open run shows on its face, in both densities, `Claimed` or `Running`, its runner when set, and since when; its accessible description contains `agent working`. A card whose run of the current visit ended shows `Run failed` (for `failed`) or `Waiting to be moved` (for `done` or `needs-input`), with the time it ended; the descriptions contain `run failed` and `waiting to be moved`. The board takes all of it from the card's `run` in the card list, and on a `run.changed` event reads that card again, so the marker follows within two seconds.

## Capabilities

### New Capabilities

- `web-overview`: the overview page: its address and top-bar link, the groups and what each entry shows, empty and cut groups, keeping current (events, interval, reconnect, order of answers), failures, deciding from the list, the card panel over the overview, and keyboard and assistive-technology use.

### Modified Capabilities

- `web-app-shell`: changed "Page not found" (the overview's two addresses are the app's); added "The top bar at every width" (item 27).
- `web-board-view`: added the agent-working marker on a card, the ended-run marker (`Run failed`, `Waiting to be moved`), their descriptions, the markers taken from the card list, and "Which copy of a card's run wins" (item 23).
- `web-live-updates`: added "Run changes made elsewhere" (a `run.changed` event re-reads that card).

`web-boards`, `web-card-panel`, `web-card-comments`, `web-card-moves`, `web-board-workflow`, `web-access-token` and the other `web-*` capabilities keep their texts. The overview uses their rules by reference, and its own spec says where they apply over the overview. No server or client capability changes.

## Order with the changes in flight

This change is written against the specs as they will stand once these changes are built and archived, all before this one is built. No delta of those changes is edited here.

- `add-overview`: the query, its shape, its groups and `last_event`. It must be built and archived first.
- `add-web-card-panel`: the panel, its address rules and the text of "Page not found", which this change modifies further. This change's delta for it must be archived after that change's.
- `add-web-board-lanes`: the board's own lanes, "Moves the page offers", the app's kind of actor, the gate confirmation and its names, "Refused move", and "Workflow replaced while the board is shown".
- `add-card-comments`: `open_questions` on every card, the `Question` marker, and the comments section of the panel with "Send answer and send back".
- `add-runs`, as amended: one run per visit to a lane, and the card's `run` is the run of its current visit, open or ended, with exactly `id`, `state`, `runner`, `claimed_by`, `claimed`, `started` and `ended` (`null` after a move); and `run.changed`.
- `add-overview`, as amended with it: no `failed_run` in an entry, and the stuck reason `outcome-not-moved`.
- `add-actor-identity`: the page's writes carry the owner's token and ask for it on a 401 (`web-access-token`). Moves from the overview are writes like any other, so nothing is restated here.
- `add-stream-ping` (planned): its rule "any message the page listens for counts as activity" covers `run.changed`, which this change starts listening to. Built in either order.

The MODIFIED "Page not found" is copied in full from `add-web-card-panel`'s delta. If that change is amended before it is archived, it is re-checked against the archived spec before the build starts (task 1.1).

## Impact

- **Code:** `web/` only:
  - an overview route and page;
  - an overview reader with the re-read rules;
  - entry and decision components reusing the move menu's rules, the gate confirmation and the panel host;
  - the top-bar link;
  - the run marker on the card face;
  - `run.changed` on the stream.
  - Nothing in `server/` or `cli/` changes.
- **API used:** `GET /api/v1/overview` (new), `GET /api/v1/boards/<key>/workflow`, `GET /api/v1/boards/<key>/cards`, `GET` and `PATCH` of one card, the move with `revision`, comments, and the events `card.moved`, `card.updated`, `card.commented`, `run.changed` and `workflow.replaced`. The API types gain the overview answer and the card's `run`; the saved OpenAPI snapshot is refreshed.
- **Dependencies:** none added.
- **Writes** keep `"actor": "owner"`.
- **Black-box checks:** new ones from this change. No standing check should change: the board's face gains a marker only on cards with a run in their current visit, which no standing scenario sets up. A check that counted every request the page sends while a board is shown now also sees `GET /api/v1/overview` only on the overview page, never on a board page.
- **Not in this change, each a later change:**
  - the macOS app using the query (its own repo);
  - notifications;
  - a dispatcher;
  - triage or ranking;
  - editing aging limits in the page;
  - watchers that move cards out of `waiting` lanes;
  - a waiting count on the `Overview` link.

## Remaining assumptions

The owner reviews this change once, at the end. Everything below was settled without asking him. Items 1 to 5 were decided by the orchestrator in his place; items 6 onward by the planner. Each says why.

1. **Orchestrator: a view at its own address** that shows the five groups across all boards, each entry with its board, title, lane and what the group needs, with the counts, kept current from the event stream and re-read on a stated interval for aging. It is reachable from every board and is not the start address unless the shell makes that simpler (item 6).
2. **Orchestrator: acting from the view.** An entry opens the card in the card panel over the overview, with the same panel and adapted address rules. Entries in "waiting on me" also offer, in the list, the moves the workflow allows the owner from that lane. A refused move is shown as the board shows it. After an action the entry follows the new state.
3. **Orchestrator: runs on the board.** A card with an open run shows that an agent is working on it (state, runner name, since when), from the card list and kept current by run events. A failed latest run is shown only if the card list makes it known (item 18).
4. **Orchestrator: empty groups, an unreachable server, a lost stream, a board deleted or a workflow replaced** while the view is open fit what the board page does today.
5. **Orchestrator: accessible names, roles and keyboard use** are specified wherever a check must find or operate something.
6. **The address is `/overview`, and `/` stays the default board.** Reason: the shell's default-board rule is settled and remembered per browser; making `/` the overview would change "Default board" and its scenarios for no gain. The top-bar link puts the overview one activation away from every board.
7. **The card address over the overview is `/overview/boards/<key>/cards/<id>`.** Reason: it keeps the board's card address whole after a prefix, so the page parses one form, and the panel's own rules (reload, back, opened by address) carry over word for word.
8. **The top bar on the overview** shows the `Overview` link marked current, and up to three boards: those opened most recently, topped up in key order, with none marked current. Every board shows its waiting badge there. Reason: the standing rule with "the current board" left out; the overview is not a board.
9. **Group names on the page:** `Waiting on me`, `Agents working`, `Waiting on the outside`, `Stuck`, `Recently done`, in the server's order. Each is a region named by its heading, which holds the name and the count. Reason: the brief's words, findable by role and name.
10. **An entry is a list item named like a board card,** its id followed by its title, focusable, and opens the panel on a click or on Enter. Reason: the same model as a card on the board, so the panel's focus rules (return to the item) carry over.
11. **Times:** every time is shown in an element carrying the API's timestamp as its machine-readable value; its visible form is the board's existing one. "Since when" for an agent is the run's `started` when set, else its `claimed`. Reason: exact for a check, readable for a person, and the same rule as the Comfortable card face.
12. **Stuck reasons in words:** `Run failed`, `Run open too long`, `Waiting to be moved` and `In <lane name> too long`, in the server's order; an entry in another group that has reasons shows `Stuck`. Reason: plain words naming what the server said.
13. **Decision buttons:** one per allowed target lane, in the workflow's order, visible text the lane name, accessible name `Move <id> to <lane name>`. They follow the board's move rules: the gate confirmation with its decision names, `revision` sent, the refused and unreachable handling, disabled while disconnected. A card with no allowed move shows `No moves allowed`. Reason: the orchestrator asked for the moves the workflow allows "directly in the list"; the confirmation is kept because a gate decision from the board asks first too, and one rule for gate decisions is easier to trust. **Risky; see the report.**
14. **The page reads the workflow of every board that has an entry in `Waiting on me`,** once, and again on its `workflow.replaced` event or after a 403 or 409 move. Until it holds a board's workflow, that board's entries show no buttons. Reason: the allowed moves depend on the workflow and the card's `previous_lane`, which the entry carries.
15. **Re-reading:** on every event whose `id` sorts after the shown answer's `last_event` (any event when it is `null`), with at most one read running and one waiting; every 60 seconds while the page is visible; after the stream reconnects; when the page becomes visible. An answer whose `last_event` sorts before the shown one's is dropped. Reason: `add-overview`'s client rule, with the board's own bound on concurrent reads.
16. **After an action of its own** (a decision button, or a save, move or answer in the panel) the page reads the overview again at once, not waiting for the event. Reason: the entry must follow at once, also when the stream is slow.
17. **The panel over the overview** reads the card's board's cards and workflow when it opens, so dependencies, the move control, "Card gone while open" and "Send back" work as on the board. Closing it returns to `/overview` with focus on the entry, or on the heading `Overview` when the entry is gone. Reason: the panel's rules speak of "the board"; over the overview that is the card's own board.
18. **Ended runs on the board** (after the `add-runs` amendment, decided by the orchestrator): `Run failed` for a run of the current visit that ended `failed`, `Waiting to be moved` for one that ended `done` or `needs-input`, each with the time it ended; the descriptions contain `run failed` and `waiting to be moved`. The board shows `Waiting to be moved` at once, while the overview counts the card as stuck only after 60 seconds. Reason: the card's `run` now carries the ended run of the visit, and the same two words name the same states on the board and in the overview.
19. **The run marker on the board** shows `Claimed` or `Running`, the runner name when set, and since when, in both densities; the card's accessible description contains `agent working`. A `run.changed` event for a card the page holds makes it read that card again, as edits made elsewhere do, and the card is not marked `updated`. Reason: the event carries no times, the card read does, and a run is not a change to the card.
20. **No overview without boards is different:** with no boards, `/overview` shows the five empty groups and the top bar without boards. Reason: nothing waits anywhere; the create-board form stays at `/`.
21. **`Nothing here` and `<n> more not shown`** are the texts for an empty group and a cut group. Reason: short, and the same for every group.

### After the code review (2026-11-28)

The independent code review of the build raised the points below; the orchestrator decided them in the owner's place.

23. **Orchestrator (code review): which copy of a card's run wins.** One rule for every path by which the page replaces a card it holds (a list read, a card read, the answer to a move or a save, an event): the higher `revision` wins; at equal `revision`, of two copies with the same `lane_revision`, the one whose `run` is further along wins (no run, then `claimed`, then `running`, then an ended state). Reason: a claim does not raise the card's revision, so a late move answer would otherwise hide it.
24. **Orchestrator (code review): after a decision, the entry's buttons stay disabled until the list shows the change:** until an overview answer arrives in which the card's revision or lane differs from the entry's, or the entry is gone. Reason: a second click on a stale entry would send a move based on a revision the card no longer has.
25. **Orchestrator (code review): the confirmation on the overview says what the board's says,** the Blocked sentence included: a card with open dependencies moved into an `agent` lane waits in `Blocked` until they reach a done lane, each open dependency named. No standing requirement gives the exact words (they are the board's own confirmation text), so the scenario pins `Blocked` and the dependency's id. Reason: one decision, one wording, wherever it is made.
26. **Orchestrator (code review): "Read again after events" means every stream message that carries an id,** of any kind the page knows or not; only `stream.ping` does not count. No checker can produce a kind the page does not know through today's server (`board.deleted` comes with `add-board-delete`), so this is a clause without its own scenario. Reason: a new event kind must never leave the overview stale.
27. **Orchestrator (code review): the top bar at every width:** from 360 px up, no control of the top bar overlaps another, and the brand `Kaban` stays in the first row. Reason: the overview link added one more control to a bar that already held up to three boards and `More`.
28. **Orchestrator (code review): names in an entry's text are isolated for text direction,** the text its accessible description is read from included, by the standing rule for sentences that hold names. Reason: the same protection as on the board.
29. **Orchestrator (code review): focus when an entry goes away.** The page moves keyboard focus only when the element that had it was itself removed while it had it. After a decision or a change removes the focused entry from its group, focus goes to the next entry of that group (the previous one if it was the last), or to the group's heading if the group is now empty. Closing the panel keeps its own rule. Reason: a keyboard user keeps their place, and a change made elsewhere never pulls focus.
