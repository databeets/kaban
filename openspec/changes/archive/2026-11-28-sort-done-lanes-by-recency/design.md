# Design

## Context

See `proposal.md` for why. What the page does today, as far as this change needs it:

- `deriveBoard` in `web/src/board/derive.ts` groups the board's cards by the lane they are shown in (a card being moved is in its target lane) and sorts every lane with `compareCardIds`, ascending card number. For each lane of kind `done` it then splits the sorted list into `recent` and `older` by `updated`, counting a card being moved (`pending`) as finished at the page's `now`. Both filters keep the sorted order.
- `DoneBody` in `web/src/board/LaneBodies.tsx` shows `recent`, or, while older cards are shown, `[...recent, ...older]` sorted again by `compareCardIds`. The toggle button sits below the cards.
- `CardList` renders the cards as a keyed list of `CardTile`s. Each tile is focusable (`tabIndex` 0, `data-card-id`), so Tab order is the DOM order. There is no shortcut that steps from card to card. Shift with an arrow key moves a card to another lane, and focus then follows the moved card.
- The page's `now` comes from `useClock`. It is refreshed on a tick every 30 seconds and on some events, so it can be up to 30 seconds old at render time.
- Every source of card data already sets `updated`: list reads, the move answer, `card.moved` events (`updated` from the event's `at`), the card read after a `card.updated` event, and the panel's save answer.

## Goals / Non-Goals

**Goals:**

- One place decides the order of a `done` lane. Everything that lists the lane's cards uses it.
- No re-sort in the view, and no second order for the older part.
- Keyboard focus survives a re-order.

**Non-Goals:**

- No change to the order of any other lane, to the Blocked section, to counts or to the age split.
- No change to the API, the server, the command-line client or the macOS app.
- No setting or control for the order, and no text about it.
- No animation of cards changing place.

## Decisions

### 1. The order is decided in `deriveBoard`

After the lanes are grouped and sorted by card number, each lane of kind `done` is sorted again with a comparator `byRecency`, in `derive.ts`:

- a card in `pending` (being moved by the page) ranks above every other card;
- then a greater `Date.parse(card.updated)` ranks higher;
- a value that does not parse ranks below every value that does;
- ties, and cards that are both pending or both unparseable, go by card number, highest first: `compareCardIds(b.id, a.id)`.

`recent` and `older` are filtered from that sorted list, so each part keeps the order. `view.lanes[slug]` for a `done` lane is then in the same order. Its only other readers are counts and lookups, which do not depend on order.

Alternatives considered:

- **Sort in `DoneBody`.** Rejected: the order would be computed in render, twice (once per part), and anything else that later lists a lane's cards from the board view would get a different order from `view.lanes`.
- **Sort by `finishedAt`, the age rule's time (`now` for a pending card).** Rejected: `now` can be up to 30 seconds stale, and the server's clock is not the page's, so a card the page is moving could rank below a card archived in the last half minute and then jump to the top when the answer arrives. Ranking a pending card first avoids the jump: the answer's `updated` is the move's time, normally the latest in the lane.

### 2. `DoneBody` shows the two parts as they come

While older cards are shown, `DoneBody` renders `[...recent, ...older]` without sorting. Every older card has an earlier `updated` than every recent one, so the joined list is the lane's full newest-first order (spec `web-archive`, "Older archived cards hidden"). A pending card is always in `recent` (its age is counted from `now`), so it stays first. The `compareCardIds` import goes from `LaneBodies.tsx`.

### 3. Live updates need nothing new

The view is derived from the reducer's state on every state change. A `card.moved` event, the read after a `card.updated` event, a move answer and a save answer all replace the card in state with its new `updated`, so the lane re-orders on the next render. The builder confirms each path with a test (tasks 2.x) rather than adding code.

### 4. Keyboard focus kept on a re-order

React keeps a keyed tile's element when the list is re-ordered, but moves some elements with `insertBefore`. A browser takes focus away from an element that is removed from the document, even when it is put back at once, so a focused tile that React moves can lose focus to the page's body.

`CardList` gets a small guard, used for lanes of kind `done` only:

- Before each commit, it notes the id of the card whose tile holds focus inside this list. This is done with a class component's `getSnapshotBeforeUpdate`, which runs before the DOM changes, or an equivalent that reads `document.activeElement` before the commit.
- In the commit's layout phase, if that card is still in the list and its tile no longer holds focus, and focus is on nothing or on the page's body, it calls `focus({ preventScroll: true })` on the tile.
- It does nothing when focus has gone somewhere else on purpose, such as into the card panel, a move menu or another lane.

Alternatives considered:

- **Re-focus from `Board` after every state change.** Rejected: it is broader than needed and would compete with the existing focus rules (after a move, after a workflow replacement).
- **Avoid moving the focused element.** Not possible to control through React's keyed reconciliation.

Using it for every lane would be harmless, but other lanes never re-order on an edit, so it stays with `done` lanes to keep the change small.

### 5. Keyboard order is DOM order

Tab order follows the DOM, which follows the sorted list, so "Keyboard order in a done lane" needs no code beyond decisions 1 and 2. After a keyboard move into an open `done` lane, the existing rule puts focus on the moved card, which decision 1 lists first.

### 6. Tests the builder writes

Unit and component tests in `web/`, with Vitest and Testing Library as today. They are not the external checks.

- **`derive`:** a `done` lane newest first by `updated`; equal `updated` by highest card number; an unparseable `updated` last; a pending card first, also when another card's `updated` is later than `now`; `recent` and `older` each newest first; a `queue` lane, an `agent` lane and its `blocked` list still ascending; a `done` lane of the `document-review` fixture (`decided`) newest first.
- **`archive` component test:** the test "are shown in their place by number, and hidden again" changes to expect the recent card and then the older one. It is the one standing assertion this change replaces.
- **Component tests, new:** each scenario of the `web-archive` delta at component level: the order on opening the rail, the column `done` lane, the order after a `card.moved` event, after a `card.updated` event and the card read, after the panel's save, while a drop waits and after its answer, Tab order with older cards shown, and focus kept on a tile when another card moves above it.
- **`web-board-view` delta:** a component test that an edit to a card in Propose keeps number order, and that the open Backlog rail of the `factory` fixture lists by number.

Every other existing test keeps its assertions.

### 7. Quality gate

From `web/`, as the README documents, each must exit 0:

```
npm ci
npm run typecheck
npm run lint
npm run format:check
npm test
npm run build
```

`npm run check` runs them in this order and then `npm run check:contrast`. No dependency changes. The server is not changed.

## Risks / Trade-offs

1. **[Two cards moved within the same second tie, and fall back to card number]** → The API gives whole seconds. Card number is a fixed rule, and the scenarios wait a second between moves. The higher number is usually the newer card.
2. **[The server's clock and the page's clock differ]** → The order compares `updated` values with each other, all from the server, so skew does not matter. Only the pending card is ranked without a time, and it ranks first.
3. **[A standing check expects card-number order in the Archive]** → Only "Show older cards" did. Its scenario is replaced in this change's delta, and the verifier rewrites that one check from it.
4. **[The focus guard re-focuses a tile when the user had just clicked an empty part of the page]** → It acts only when focus left the tile during that same commit, so a click that had already blurred it is left alone.
5. **[A long Archive re-sorts on every render]** → It is sorted once per state change inside the memoized `deriveBoard`. Lanes hold hundreds of cards at most.

## Migration Plan

- **Build order.** Either before or after `add-web-overview`; neither edits the other's requirements.
- **Deploy.** Run `npm run build` in `web/`. The server serves `web/dist` and reads files on each request, so no restart is needed. The owner's background service picks it up as for any web change.
- **Data.** None: no card file, API or event changes.
- **Rollback.** Rebuild the previous `web/` and serve it. Lanes of kind `done` go back to card-number order.
