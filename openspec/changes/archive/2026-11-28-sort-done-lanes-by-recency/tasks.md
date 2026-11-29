# Tasks

A separate verifier writes the external browser checks from the scenarios in `specs/`. They are not part of these tasks, and the builder does not write, edit or delete them. "The quality gate" below means the commands in design decision 7, run from `web/`, all exiting 0. This change can be built before or after `add-web-overview`.

## 1. Order of lanes of kind `done` (no UI)

- [x] 1.1 Add `byRecency` to `src/board/derive.ts` and sort each lane of kind `done` with it after the card-number sort, before `recent` and `older` are filtered (design decision 1); verify unit tests in `src/board/derive.test.ts` show a `done` lane newest first by `updated`, equal `updated` by highest card number, an unparseable `updated` last, a pending card first even when another card's `updated` is later than `now`, and `recent` and `older` each newest first
- [x] 1.2 Verify, in `src/board/derive.test.ts` and `src/board/workflowDerive.test.ts`, that a `queue` lane, an `agent` lane and its `blocked` list stay in ascending card number when `updated` times differ, and that `decided` of the `document-review` fixture and a `done` lane with display `column` are newest first

## 2. Lanes in the page

- [x] 2.1 In `DoneBody` (`src/board/LaneBodies.tsx`), show `[...recent, ...older]` without sorting while older cards are shown, and drop the `compareCardIds` import there (design decision 2); change the one test in `src/board/archive.test.tsx` that expects card-number order ("are shown in their place by number, and hidden again") to expect the recent card and then the older one; verify `npm test` passes and that no other existing test's assertions changed
- [x] 2.2 Add component tests for the `web-archive` delta (design decision 6): the order on opening the Archive and `Decided` rails, a `done` lane shown as a column, three cards with the older two shown after the recent one, equal `updated` by highest number, a drop onto the open Archive listed first while the move waits and after its answer; verify they pass
- [x] 2.3 Add component tests that the lane re-orders after a `card.moved` event into the Archive, after a `card.updated` event and the card read that follows, and after the panel's own save of an archived card, each without a list read (design decision 3); verify they pass, and if one fails, fix the state path it shows rather than adding a re-sort in the view
- [x] 2.4 Add component tests for the `web-board-view` delta: an edit of a card in Propose leaves the lane in card-number order, and the open Backlog rail of the `factory` fixture lists by card number; verify they pass

## 3. Keyboard

- [x] 3.1 Add the focus guard to `CardList` for lanes of kind `done` (design decision 4); verify a component test where the second tile of the Archive holds focus and a `card.updated` event for the first card moves it below: the lane lists the edited card first and the same tile still holds focus, and a test where focus is in the card panel shows the guard does not take it
- [x] 3.2 Add component tests for "Keyboard order in a done lane" with `user-event`: Tab from the first tile reaches the next tiles in the shown order, Tab from the last recent tile reaches the first shown older tile, and Shift with the right arrow key from `Needs input` lists the moved card first in the open Archive with focus on it; verify they pass

## 4. Documentation

- [x] 4.1 In the "Web app" section of `README.md`, after the sentence about lanes of kind `done`, say that such a lane lists its cards newest first by `updated` (highest card number first for equal times), that every other lane lists by card number, and that the API's order is unchanged; verify the section says so and names no other client

## 5. Integration

- [x] 5.1 Run the quality gate; verify every command exits 0
- [x] 5.2 With `npm run build` and a running server, by hand in a browser: on a board with the default workflow, move three cards to Archive through the API with `curl`, a second or more apart and not in card-number order, and open the Archive rail; verify they are listed newest first; edit the last one listed through the API and verify it moves to the top within two seconds and that a focused card keeps focus; verify Propose still lists by card number
- [x] 5.3 With the same server, create a board with the `document-review` example, bring two cards to `decided` a second or more apart, and verify the `Decided` rail lists the later one first; send `GET /api/v1/boards/<board>/cards?lane=decided` and verify it lists them by ascending card number

## 6. Review follow-up

- [x] 6.1 Parse each card's `updated` once per derivation, and show a card whose `updated` cannot be read last in the recent part of a done lane; verify derive and rendered-lane tests pass
