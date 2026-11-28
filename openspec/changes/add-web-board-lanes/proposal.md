# Proposal

## Why

After `add-board-workflows`, every board has its own workflow on the server: its lanes in order, with names, kinds and display hints, a start lane, and the moves each kind of actor may make. The web board still draws seven fixed lanes and offers every move, so on a board with its own workflow it shows the wrong lanes, hides cards and offers moves the server refuses. The owner wants one board per kind of work, with the same board, gates and later the same agent help for work that is not software, so the web board must draw any workflow. This is the web half of "a workflow per board".

The change is done when, in a browser pointed at the app and a running Kaban server, one can:

- open a board created with the `document-review` example and see its five lanes, with Decided as a rail, and walk a card through exactly the moves that workflow allows the app;
- open a board created with the `factory` example and see Backlog as a closed rail before Inbox and Archive as a closed rail at the end, each with its count;
- open a board without a workflow and see it look and behave as today;
- replace a board's workflow through the API while the board is open and see the board redraw itself within seconds.

## What Changes

- **The board draws its workflow.** The page reads `GET /api/v1/boards/<key>/workflow` for each board and draws the shown board's lanes in the workflow's order, with their names. A lane whose display hint is `rail` shows as a narrow rail with its name and card count, closed each time the board opens, and opens on demand; any number of lanes can be rails, anywhere in the order. The board is not drawn until its workflow has been read; a failed or refused read says so and offers `Retry`, except a 403, which shows the address advice as for any other read.
- **Rails for any lane.** The present Archive rail becomes one rail behaviour for every lane with the `rail` hint. Lanes of kind `done` keep Archive's `<recent>/<total>` count and hide cards older than a week behind a toggle; a rail of any other kind (such as Backlog) shows its total count and all its cards when open.
- **Lane kinds replace lane names.**
  - The cards that count as waiting on the owner (the badge on other boards) are those in `gate` lanes.
  - The confirmation before a move applies to moves out of `gate` lanes, except the lane with the slug `needs-input`, which never asked.
  - Every `agent` lane keeps its blocked cards in a Blocked section: always shown in `implement`, as today, and in any other agent lane only while it holds a blocked card or a blocked card is dragged over it.
  - A dependency counts as finished when its card is in a `done` lane.
- **Only allowed moves are offered.** The move control, drag and drop and Shift with an arrow key offer only the moves the workflow allows from the card's lane to the kind of actor the app counts as; a lane that cannot be reached is not a drop target. A move back to "the lane it came from" is offered by that lane's name. A card with no allowed move has its move control disabled, and its description says so. A move the server still refuses (409 or 403) is shown like other refusals, the card stays where it was, and the page re-reads the workflow.
- **The app's actor kind comes from the workflow.** The app keeps sending `"actor": "owner"`. Which kind that name has (owner, dispatcher or agent) is read from the workflow's `actors`, so no new endpoint is needed.
- **New cards land in the start lane,** where the composer now opens.
- **Live workflow changes.** On a `workflow.replaced` event the page re-reads that board's workflow. The shown board redraws with the new lanes without a reload, keeping an open card panel open and the composer's text and focus. An open gate confirmation closes only when the replacement changes what the page draws or allows, and keyboard focus is never left on the page's body. Other boards' waiting badges follow. After a reconnect, every board's workflow is read again along with its cards.
- **Wording for any lane.** Lane names, the lane navigator, the move control, the confirmation, blockers, announcements and the card panel's `Lane` all use the workflow's lane names. An empty lane the app has no wording of its own for shows `<name> is empty`. The seven lanes of the default workflow keep today's texts. A name from the server shown inside a sentence or beside other text is isolated for text direction.
- **Many lanes.** A board with more lanes than fit scrolls sideways inside the board, as today at narrow widths. Closed rails stay narrow in their place. The lane navigator lists every lane, rails included, and opens a rail when its entry is activated.

### A board with the default workflow

It looks and behaves as today. Where following kinds would change that, the seven lanes it has always had keep their behaviour by slug, and kinds govern everything else (orchestrator's decisions, "Remaining assumptions" items 9 and 10):

- Leaving `needs-input` asks for no confirmation, although the default workflow makes it a `gate` lane.
- `implement` always shows its Blocked section. `propose`, also an `agent` lane, shows one only while it holds a blocked card, so a default board without a blocked card in Propose looks exactly as today. A blocked card is never shown as workable in any agent lane.

Every standing web scenario stays valid for such a board.

### Not in this change

| Not in this change | Left to |
| --- | --- |
| Runs and agent activity shown in `agent` lanes | `add-runs` and the dispatcher's changes |
| An overview across boards ("waiting on me", agents working, waiting on the outside, stuck, recently done) | `add-overview` |
| Editing a workflow in the page | A later web change; the owner replaces a workflow through the API or the command line |
| Real actor identity (tokens bound to names) | The identity change |
| Showing a lane's skill or runner | `add-runs` |
| Watchers that move cards out of `waiting` lanes | A later change |

## Capabilities

### New Capabilities

- `web-board-workflow`: reading each board's workflow and what the page does when the read waits, fails or is refused; the kind of actor the app counts as; which moves the page offers, including the way back to the previous lane; drawing each board with its own workflow when switching boards; redrawing when the workflow is replaced, and where keyboard focus goes then; a 403 on the workflow read; cards in a lane the page's workflow does not have; lane names from the workflow.
- `web-lane-rails`: any lane shown as a rail: closed when the board opens, its name and count, opening and closing it, focus when it opens or closes and after a keyboard move onto it while closed, dropping on a closed rail, what a rail of a kind other than `done` shows, and accessible names.

### Modified Capabilities

- `web-board-view`: "Lanes in fixed order" becomes "Lanes in the workflow's order"; "Lane counts", "Lane navigator when lanes are off screen", "Empty lanes", "Dense layout" and "Structure for assistive technology" speak of the board's own lanes. Added: "Boards with many lanes" and "Names isolated for text direction".
- `web-card-moves`: "Drag a card to another lane", "Confirm leaving a gate", "The confirm control names the decision", "Move with the keyboard" (with the exception for a move onto a closed rail), "Move to the next lane with Shift and an arrow key" and "Refused move" follow the workflow. Added: "Only allowed lanes take a drop", "A card with no allowed move" and "Confirmation when the workflow changes".
- `web-dependencies`: every requirement that named Implement or Archive now speaks of `agent` and `done` lanes, and an agent lane's Blocked section also shows while a blocked card is dragged over it. Four requirements are renamed: "Blocked section in Implement", "Implement header count", "Dependencies outside Implement" and "Dropping a blocked card on Implement".
- `web-archive`: "Archive rail", "Drop on the closed rail", "Older archived cards hidden" and "Age is re-checked while open" apply to every lane of kind `done`.
- `web-boards`: "Waiting badge" counts the cards in each board's `gate` lanes.
- `web-card-create`: "Open the composer" and "New card shown" use the start lane. Added: "Composer in a start lane shown as a rail".
- `web-live-updates`: "Catch up after reconnecting" also re-reads every board's workflow.
- `web-card-panel` (from `add-web-card-panel`): "Move from the panel" offers the lanes the workflow allows.

`web-app-shell` and `web-display-settings` do not change. Their scenarios name lanes of the default workflow and stay valid on such a board.

## Order with the changes in flight

This change is written against the specs as they will stand after three approved changes are built and archived, in this order: `add-card-read-and-edit`, `add-board-workflows` and `add-web-card-panel`. It is built after all three.

- From `add-board-workflows` it takes the workflow definition and its read at `GET /api/v1/boards/<key>/workflow`, the default workflow, the two examples, the matching rules for moves (including `"*"` and `"@previous"`), the 409 and 403 refusals, `previous_lane` on cards and the `workflow.replaced` event.
- From `add-web-card-panel` it takes the card panel, the card address, the `card.updated` handling and the requirement texts of "Open the composer" (`web-card-create`) and "Move from the panel" (`web-card-panel`), which this change modifies further. The delta for `web-card-panel` applies only once that change is archived.
- From `add-card-read-and-edit` it takes `lane_revision` and the optional `revision` on a move, used by the panel.

No delta of those three changes is edited here.

## Impact

- **Code:** `web/` only.
  - The fixed lane list in `src/lanes.ts` is removed. A workflow module takes its place: types, a defensive parser, allowed-move rules and wording for the seven default lanes.
  - The board, its lanes, the Archive code, the Implement lane, the move menu, the keyboard moves, the gate rules, the dependency rules, the waiting index, the stream parser and the client change to use it.
  - Nothing in `server/` changes.
- **API used:**
  - `GET /api/v1/boards/<key>/workflow`;
  - `previous_lane` on cards;
  - the `from` of `card.moved`;
  - the `workflow.replaced` event;
  - 409 and 403 on moves.
  - The OpenAPI snapshot used by the contract test is refreshed from a server with `add-board-workflows`.
- **Requests:** one workflow read per board at start and after every reconnect, one per `workflow.replaced` event, and one after a move refused with 403 or 409. A workflow is a few kilobytes.
- **Dependencies:** none added.
- **Writes** keep `"actor": "owner"`.
- **Page title:** no waiting count shows in the page title today, so nothing changes there. The waiting count shows in the top bar and in `More`.
- **Black-box checks:** every standing web check runs against a board with the default workflow and stays valid, as far as the planner can see. A board with the default workflow changes only when a card in Propose is blocked: it is then shown in a Blocked section of Propose instead of among Propose's workable cards. No standing scenario has a blocked card in Propose.
- **The macOS app** is not affected. Its badge still counts three lane names, which matches the gate lanes of the default workflow.

## Decided by the owner

1. One board per kind of work, with the same board, gates and agent help for work that is not software. So the board must draw any workflow, not just the software one.
2. The Backlog lane: "we should have backlog lane (on the left side, collapsible like archive) just a way to move out inbox items that are not ready to be worked on or lower priority". It shows as a narrow rail with its card count, at the left edge before Inbox, closed each time the board opens, like Archive. A card in Backlog never counts as waiting on him.

## Remaining assumptions

The owner reviews this change once, at the end. Everything below was settled without asking him. Items 1 to 10 were decided by the orchestrator in his place; items 11 to 32 by the planner; items 33 to 38 by the orchestrator after the independent code review of the build, which found edges the specs did not state. Each says why.

1. **Orchestrator: lanes and rails.** The board draws the lanes of the board's workflow, in the workflow's order, with their names. A lane whose display hint is `rail` shows as a narrow rail with its name and card count, closed each time the board opens, and opens on demand; any number of lanes can be rails, anywhere in the order. Archive's present rail behaviour (the recent-and-total count and the hiding of older cards) stays for lanes of kind `done`. Reason: the board must draw any workflow, and Backlog and Archive share one behaviour.
2. **Orchestrator: kinds instead of names.** Waiting on the owner means a `gate` lane. The confirmation before a move applies to `gate` lanes. The Blocked section shows in `agent` lanes. A dependency is finished when its card is in a `done` lane. Reason: the kind, not the name, drives behaviour (owner's decision in `add-board-workflows`).
3. **Orchestrator: only allowed moves.** The move control and drag and drop offer only the moves the workflow allows from the card's lane to the app's actor kind; a lane that cannot be reached is not a drop target. A refusal by the server is shown as other refusals are, and the card stays where it was. A move back to the lane a card came from is offered by that lane's name. Reason: offering moves the server refuses is noise.
4. **Orchestrator: a new card lands in the workflow's start lane.** Reason: that is where the server puts it.
5. **Orchestrator: live redraw.** On `workflow.replaced` the board redraws with the new lanes without a reload, keeping an open card panel open. Reason: the owner replaces workflows through the API while the board may be open.
6. **Orchestrator: the default workflow looks and behaves as today,** and every standing web scenario stays valid for such a board. Reason: existing boards must keep working. Items 9 and 10 settle the two places where this meets item 2.
7. **Orchestrator: Shift with an arrow key** follows the workflow's order and skips lanes the workflow does not allow as a target. Reason: the shortcut must never offer a refused move.
8. **Orchestrator: one actor name.** The app acts as one actor name, `owner`, as today; its kind comes from the workflow. Reason: real identity is a later change.
9. **Orchestrator: leaving `needs-input` asks for no confirmation,** on any board, as today. The confirmation before a move out of a gate applies to `approve` and `verify` with their named controls, and to every other `gate` lane with `Move`, except the slug `needs-input`. Reason: a board with the default workflow looks and behaves as today; where following kinds would change that, the seven lanes it has always had keep their behaviour by slug.
10. **Orchestrator: the Blocked section.** The lane `implement` always shows it, also when empty, as today. Any other `agent` lane, `propose` included, shows a Blocked section only while it holds at least one blocked card (or, by item 37, while a blocked card is dragged over it), and none otherwise; its header then shows its plain count. So a default board with no blocked card in Propose looks exactly as today, and a blocked card is never shown as workable in an agent lane. Reason: the same rule as item 9.
11. **The confirm control's names stay tied to the two lanes they were written for.** Out of a gate lane with the slug `approve` they are `Approve`, `Send back` and `Drop`. Out of one with the slug `verify` they are `Accept` and `Reject`. Out of every other gate lane the control is `Move`. Reason: the decision words cannot be derived from kinds alone (out of Approve, a move to Archive is `Drop`; out of Verify, it is `Accept`), and the standing scenarios need them. On the `factory` board the same slugs mean the same decisions.
12. **Today's wording for the seven default lanes stays,** keyed by slug and kind: the empty-lane texts, the line under each header in Comfortable, the header tags and the navigator's short names (`Input` for Needs input). A lane with another slug, or a known slug with another kind, gets generic wording: `<name> is empty`, no sub line, the tag `Your gate` on gate lanes, and its full name in the navigator. Reason: the default board stays as it looks today, and any other lane gets plain words that fit every workflow.
13. **The board is not drawn until both the workflow and the cards have been read.** Until then the page shows `Loading the board…`. Reason: lanes cannot be drawn without the workflow, and cards cannot be placed without lanes.
14. **A workflow read with no usable answer** (no connection, no answer within 10 seconds, 502 or 504, or a success whose body is not a workflow) shows `Could not reach the Kaban server` with `Retry`. A refusal shows the server's `error` text with `Retry`, except a 403 (item 35). Both are tried again by themselves when the stream connects again after having been lost (a connection already being made when the read fails does not count, so the message stays until `Retry` or a reconnect). Reason: the same rules as moves and card reads, plus `Retry`, since without a workflow nothing on the board works.
15. **The app's actor kind is read from the workflow's `actors`.** `owner` counts as `owner` if `actors.owner` lists it, as `dispatcher` if `actors.dispatcher` lists it, and as `agent` otherwise, with the server's exact-match rule. Reason: the workflow's answer suffices, so no new endpoint.
16. **Allowed moves are computed in the page with the server's matching rule,** using the card's `previous_lane`. The page keeps `previous_lane` from list reads, move answers and the `from` of `card.moved` events. Reason: one rule, and events already carry the lane left.
17. **A card with no allowed move** has its move control disabled. Its accessible description says `No moves allowed`, and dropping it anywhere sends nothing. Reason: a menu with no items is worse for keyboard and screen reader users than a disabled control with a reason.
18. **After a move refused with 403 or 409, the page re-reads the board's workflow** as well as its cards. Reason: such a refusal means the page's rules may be out of date.
19. **A 403 on a move still shows the address advice,** as the standing `web-card-moves` and `web-app-shell` requirements say, beside the server's `error` text. The page cannot tell an Origin refusal from a wrong actor kind by status alone, and error wording is not part of the API contract. Reason: keeps the standing scenarios. A wrong-kind 403 is rare, since the page offers only allowed moves.
20. **When the workflow is replaced while a gate confirmation is open,** and the replacement changes what the page draws or allows (item 36), the confirmation closes without sending, with the notice used when the card changed (`not sent`). Reason: the decision was offered under rules that no longer hold; one existing path covers it.
21. **On a replacement, rails that are still rails keep their open or closed state,** a lane that becomes a rail starts closed, and the composer keeps what was typed, moving to the new start lane if the start changed. Reason: the redraw should not throw away what the user is doing.
22. **A card whose lane the page's workflow does not have** (possible only in a race with a replacement) is left out of the board and its counts, and the page re-reads the workflow. Reason: it cannot be placed, and the re-read resolves the race.
23. **Every lane of kind `done`, rail or column,** shows `<recent>/<total>` and hides cards older than a week behind the toggle. Reason: item 1 ties this to the kind, not to the rail.
24. **A rail of a kind other than `done`** shows its total count and, when open, all its cards. Reason: the owner's decision for Backlog; hiding older cards is about finished work only.
25. **Rails start closed each time the board is shown:** on load, on switching to the board and on returning to it. Reason: "closed each time the board opens", like Archive today.
26. **Closed rail controls are named `Open <name>, <count>`, and the close control `Close <name>`,** as Archive's are today. Reason: one naming rule for every rail.
27. **Waiting badges need each board's workflow.** The page reads every board's workflow when it reads every board's cards, and shows no badge for a board whose workflow it has not read. Reason: the badge counts `gate` lanes, which differ per board.
28. **Workflow reads are not cached across page loads.** They are kept in memory for the page's life, and refreshed on reconnect, on `workflow.replaced` and after a 403 or 409 move. Reason: a workflow is small, and a stale cache would offer refused moves.
29. **Lane kinds or display hints the page does not know** (a newer server) are drawn as `queue` and `column`. Reason: an older page should still draw a newer board rather than refuse it. The server refuses unknown kinds today, so no scenario covers this.
30. **Two lanes with the same name** are drawn as given. The server allows it, and accessible names then repeat. Reason: not worth a rule; the owner names his lanes.
31. **Boards with many lanes:** the page itself never scrolls sideways; the board area does, closed rails stay narrow in their place, and the lane navigator shows. The `Dense layout` guarantee (everything visible at 1440 by 900 in Compact) holds for the default workflow only. Reason: 20 lanes cannot fit any window; the default board must keep fitting.
32. **The composer opens in the start lane even when that lane is a rail;** opening the composer then opens the rail. Reason: the composer must be visible. Neither example has a rail as its start lane. Item 33 extends this to a replacement while the composer is open.
33. **Orchestrator: the composer in a start lane drawn as a rail.** Whenever the composer is open (when it opens, and when a replacement changes the start lane or how it is drawn while the composer is open), a start lane drawn as a rail is open, shows the composer with its text kept, and keyboard focus stays in the composer. Reason: found by the code review; item 32 covered only the opening, so a replacement could hide the composer and the focus inside it.
34. **Orchestrator: focus and rails.** Activating a rail's open control moves focus to its close control, and the close control back to the open control. After a keyboard move (the move control or Shift with an arrow key) onto a closed rail, the rail stays closed and focus is on its open control, an exception to the standing rule that focus is on the moved card. When a replacement removes the lane holding the focused card, or turns it into a closed rail, focus goes to that rail's open control, or else to the heading of the board's first lane (the planner reads this as that lane's open control when it is a closed rail, since a closed rail has no heading); focus in lanes that stay, in the panel and in the composer stays where it is. Reason: found by the code review; focus could land on a control that had gone, or on the page's body.
35. **Orchestrator: a 403 on the workflow read** is handled as `web-app-shell` handles a refused address on other reads (the address advice), and is not a refused workflow read. Reason: found by the code review; "any other non-success status" also took in 403, against the standing address rule.
36. **Orchestrator: a confirmation open during a replacement** closes only when the replacement changes what the page draws or allows: the lanes, their names, kinds or display, the start lane, or the moves allowed to the app. A replacement that changes none of these (for example only a lane's `skill` or `runner`) leaves it open. Reason: found by the code review; closing on any replacement threw away a decision whose rules had not changed.
37. **Orchestrator: the Blocked section during a drag.** While a blocked card is dragged over an agent lane it may move to, that lane shows its Blocked section even if it holds no blocked card, so the drop hint has somewhere to point. Reason: found by the code review; "only while it holds a blocked card" and the `Lands in Blocked` hint read against each other.
38. **Orchestrator: names inside sentences keep the sentence's order.** A name from the server (a lane's, a board's, a card's title) shown inside a sentence or beside other text (confirmations, notices, announcements, navigator entries, a rail control's visible text) is isolated for text direction, so a direction-control character such as U+202E (RIGHT-TO-LEFT OVERRIDE) in it cannot reorder the text around it. Accessible names stay plain text. Reason: found by the code review; the server accepts such characters in names.
