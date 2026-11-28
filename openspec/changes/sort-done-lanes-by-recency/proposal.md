# Proposal

## Why

The owner's words: "archive should sort by closed/updated date from most recent sorted back". Today every lane, Archive included, lists its cards in the order the API gives them, ascending card number. So the Archive shows the oldest card first, and the card he closed a minute ago comes last, often out of sight in a long lane.

The change is done when, in a browser pointed at the app and a running Kaban server, one can:

- move three cards to Archive through the API, a second or more apart, open the Archive rail and see them newest first;
- edit an archived card through the API while the Archive is open and see it go to the top without a reload;
- show the cards older than a week and see them after the recent ones, newest first among themselves;
- see the same on the `Decided` rail of a board with the `document-review` workflow;
- see every other lane, Backlog included, keep ascending card number.

## What Changes

- **Lanes of kind `done` list cards newest first.** In a lane of kind `done` (Archive on the default workflow, `Decided` on `document-review`, any `done` lane of a board's own workflow), cards are listed by their `updated` time, most recent first. Cards with the same `updated` are listed by card number, highest first. A move into the lane sets `updated`, and a later edit sets it again, so a card edited in the Archive goes back to the top. This fits "closed/updated".
- **The older part follows the recent part.** The split behind `Show <n> older than a week` stays as it is. When the older cards are shown, they follow the recent ones, in the same newest-first order. Since every older card was updated before every recent one, the lane reads as one list, newest first.
- **A card being moved in counts as now.** While the page's own move into a `done` lane waits for its answer, the card is listed first, as the age rule already counts it as finished now.
- **Live updates re-order the lane.** A card that arrives in the lane, or is edited there, from elsewhere or from the page, takes its place without a reload.
- **Keyboard order follows the shown order.** Tab steps through the lane's cards in the order shown. A card that holds keyboard focus keeps it when the lane is re-ordered around it.
- **Every other lane keeps today's order**, ascending card number, rails such as Backlog included, and so does every Blocked section.
- **Page only.** The API's order does not change: `GET /api/v1/boards/<board>/cards` still lists by ascending card number. The command-line client and the macOS app do not change.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `web-board-view`: "Order within a lane" applies to every lane of a kind other than `done` and to the Blocked section. It points to `web-archive` for lanes of kind `done` and gains three scenarios for lanes that keep ascending card number.
- `web-archive`: "Older archived cards hidden" says how the shown older cards follow the recent ones; its scenario "Show older cards" no longer says "in its place by card number". Added: "Done lanes newest first", "A card being moved into a done lane", "Order follows changes", "Keyboard order in a done lane", "Focus kept when a done lane is re-ordered" and "The API's order is unchanged".

`web-lane-rails` does not change: "Open and close a rail" says an open rail's cards are "ordered as in any lane", which now reads through `web-board-view` and `web-archive`. `web-live-updates`, `web-card-moves`, `web-board-workflow` and `cards` do not change.

## Order with the changes in flight

`add-web-overview` adds requirements to `web-board-view` and `web-live-updates` and modifies none that this change touches. This change modifies two standing requirements that `add-web-overview` leaves alone, and adds the rest. The two can be built and archived in either order. No file of `add-web-overview` is edited here.

## Impact

- **Code:** `web/` only.
  - `src/board/derive.ts` sorts each lane of kind `done` newest first.
  - `DoneBody` in `src/board/LaneBodies.tsx` stops re-sorting by card number when older cards are shown.
  - The lane keeps keyboard focus on a card that the re-ordering moved.
  - Nothing in `server/` changes.
- **API:** no change. The page uses the `updated` field it already reads with every card.
- **Requests:** none added.
- **Dependencies:** none added.
- **Existing unit tests:** one component test in `src/board/archive.test.tsx` asserts "shown in their place by number". It asserts the behaviour this change replaces and is changed to the new order. No other assertion is expected to change.
- **Black-box checks:** the standing check for "Show older cards" in `web-archive` expects card-number order and is replaced by the scenario in this change's delta. Every other standing web check stays valid as far as the planner can see: the other scenarios with more than one card in a `done` lane do not check their order.
- **The command-line client and the macOS app** are not affected.

## Decided by the owner

1. "archive should sort by closed/updated date from most recent sorted back".

## Remaining assumptions

The owner has suspended per-change approval for this project. Everything below was settled without asking him. Items 1 to 5 were decided by the orchestrator in his place, items 6 to 14 by the planner. Each says why.

1. **Orchestrator: newest first by `updated`.** In a lane of kind `done`, cards are listed by `updated`, most recent first; cards with the same `updated` by card number, highest first. Reason: `updated` is already in the card list, a move into the lane sets it and a later edit sets it again, which fits "closed/updated".
2. **Orchestrator: every other lane keeps today's order,** ascending card number. Reason: the owner asked only about the Archive.
3. **Orchestrator: everywhere the page lists a `done` lane's cards:** an open rail or a column, the recent part and the part behind `Show <n> older than a week`, and after live updates, without a reload. Reason: one rule for the whole lane.
4. **Orchestrator: keyboard order follows the shown order.** Reason: Tab order that differs from what is seen is confusing and fails accessibility.
5. **Orchestrator: page only.** The API's order, the command-line client and the macOS app do not change. Reason: the request is about what the owner sees on the board, and other clients rely on ascending card number.
6. **The two parts are one list.** Shown older cards follow the recent ones, newest first among themselves. Reason: every older card was updated before every recent one, so this is the same rule over the whole lane; the toggle stays where it is, below the cards.
7. **A card the page is moving into a `done` lane is listed first until the answer.** Reason: the page already counts such a card as finished now when it checks its age, and after the answer its `updated` is the move's time, so it stays first; the card does not jump twice.
8. **"Card number, highest first" for ties,** as the orchestrator set it, compares the number after the dash, as the page's card number comparison does today. Reason: the higher number is the newer card, which fits "most recent first".
9. **A card whose `updated` cannot be read as a time is listed last** in its lane, by card number. Reason: the page already leaves out malformed cards, so this only guards against a value the checks never send; listing it last keeps the newest cards on top.
10. **Within one second, ties follow card number.** The API gives `updated` in whole seconds, so two cards moved in the same second tie. Reason: a fixed rule keeps the order stable between renders; scenarios that need an order wait a second between moves.
11. **A card holding keyboard focus keeps it** when the lane is re-ordered around it, by a change from elsewhere or by the page. Reason: without it, re-ordering a list can drop focus to the page's body, which the standing specs never allow after a change the user did not make.
12. **No new control or setting** to choose the order, and no text saying how the lane is ordered. Reason: the owner asked for one order; the simplest change shows it.
13. **Blocked sections keep card-number order.** Reason: they are in `agent` lanes, never in `done` lanes, and item 2 covers them.
14. **The re-check of age once a minute does not change the order rule.** A card that ages out moves behind the toggle and, when shown, sits where its `updated` puts it. Reason: the order depends only on `updated`, not on the part a card is in.
