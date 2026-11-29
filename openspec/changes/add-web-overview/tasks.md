# Tasks

A separate verifier writes the external black-box checks from the scenarios in `specs/`. They are not part of these tasks, and the builders do not write, edit or delete them. All work is in `web/`. "The web gate" is the command list of design decision 9, run from `web/`, all exiting 0. No dependency is added.

## 1. Base

- [ ] 1.1 Confirm that `add-overview`, `add-runs` (with its amendment: one run per visit, the card's `run` of the current visit), `add-card-comments`, `add-web-card-panel`, `add-web-board-lanes` and `add-actor-identity` are built and archived. Compare this change's MODIFIED "Page not found" with the archived `web-app-shell` spec and verify the text and scenarios are the same apart from this change's own edits (proposal, "Order with the changes in flight"), and that `openspec validate add-web-overview --strict` passes. If anything differs, stop and report to the orchestrator.
- [x] 1.2 With a server running those changes, run `npm run api:snapshot`, add `Overview`, `OverviewGroup`, `OverviewEntry` and `Card.run` (seven keys) to `src/api/types.ts`, and `getOverview` and `isOverview` to `src/api/client.ts` (design decisions 3 and 8). Verify the contract test covers the overview path, the answer's and entry's keys and `run`, and unit tests of `isOverview` accept a well-formed answer and refuse `{"boards": []}`, an unknown group id, and an entry without `card`.

## 2. Reusing the board's move rules

- [x] 2.1 Split the board's move path into a pure part (targets, gate check, request body, outcome handling) and the board's own effects passed as callbacks (design decision 5), with no change in behaviour. Verify the existing unit tests pass unchanged, and add unit tests of the pure part for a move with `revision`, a refused 409 asking for a workflow re-read, and an unreachable 502.

## 3. Runs on the board

- [x] 3.1 Keep `run` in `board/state.ts` from the list, card reads and the page's own move and save answers; parse `run.changed` in `live/stream.ts`; on it, read that one card of a held board without the `updated` mark (design decision 7). Verify reducer and stream tests: a claim, `running`, an outcome, the move that ends a run (`run.changed` then `card.moved`), and an event for another board.
- [x] 3.2 Show the run markers on `CardTile.tsx` in both densities: `Claimed` or `Running` with `agent working`, `Run failed` with `run failed`, `Waiting to be moved` with `waiting to be moved`, each with its time; add their colours to `check:contrast`. Verify component tests for `Claimed` with no runner, `Running` with a runner and the `started` time, `failed`, `done` and `needs-input` with the `ended` time, no marker for `run: null` or a missing `run`, and `npm run check:contrast`.

## 4. Routes and the top bar

- [x] 4.1 Add the `overview` and `overviewCard` routes, `overviewPath` and `overviewCardPath`, and keep `routeBoardKey` `null` for both (design decision 1). Verify router tests for `/overview`, `/overview/`, `/overview/boards/alpha/cards/task-0001`, `/overview/settings` and `/overview/boards/alpha` (the last two `other`), and that the remembered last board is unchanged by visiting the overview.
- [x] 4.2 Add the `Overview` link to `TopBar.tsx` with `aria-current="page"` on overview routes, and show recent boards with none current there (design decision 2). Verify component tests for the link's name and current state on each route, the boards shown on the overview, and their badges.

## 5. The overview reader

- [x] 5.1 Add `overview/useOverview.ts` (design decision 3): first read after the stream connects, re-read on events after `last_event`, one read at a time, starts at least 1,000 ms apart, the 60-second visible timer, reconnect and visibility reads, own-action reads, dropping an older answer, and the `unreachable` and `refused` states with `Retry`. Verify unit tests with a fake clock and a fake API for each rule, including an event during a read, a burst of 40 events, a late answer with an older `last_event`, a `null` `last_event` after a reconnect, and a hidden page over 10 minutes.

## 6. The overview page

- [x] 6.1 Add `overview/OverviewPage.tsx` and `overview/Entry.tsx` (design decision 4): the heading, `Loading`, the five regions with names and counts, entries named `<id> <title>` with board name, lane name, `Question`, `Stuck`, the group-specific details (all four stuck reasons in words) and `<time>` values, `Nothing here` and `<n> more not shown`. Verify component tests against fixture answers for every group, both stuck reasons together, an empty server, and a cut group.
- [x] 6.2 Add `overview/Decisions.tsx` with the workflow map and the reused move path (design decision 5): buttons named `Move <id> to <lane name>` in workflow order, `No moves allowed`, no buttons while a workflow is unknown, the gate confirmation, the request with `revision`, the announcement, refusals with notices and re-reads, closing the confirmation when the card or the workflow changes, and disabling while disconnected or moving. Verify component tests for the factory and document-review fixtures, the way back from Needs input, a 409 and a 502.
- [x] 6.3 Show the page in `App.tsx` for the two overview routes, with the stream, notices and status regions shared with boards, and the lost-stream state as on a board. Verify an app-level test that switching between `/boards/build` and `/overview` keeps one stream connection.

## 7. The panel over the overview

- [x] 7.1 Add `overview/PanelBoard.tsx` (design decision 6): read the card's board's cards and workflow when the panel opens, follow that board's events while it is open, show `Board <key> not found` for an unknown board, and close to `/overview` with focus on the first entry of the card or the `Overview` heading. Verify component tests for opening by click and by Enter, reload, back, Escape, a card that left every group, an unknown board, and a save that schedules an overview read.

## 8. Documentation

- [x] 8.1 Update `README.md` under "Web app": the overview page, its address, what each group shows, deciding from the list, and the run marker on the board. Verify the described addresses open as written in `npm run preview` against a running server, and run the web gate.

## Workflow follow-up

- The verifier writes the new checks; the orchestrator archives the change after review.
