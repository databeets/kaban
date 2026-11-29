# Design

## Context

See `proposal.md` for why. The web app (`web/`, React, TypeScript, Vite, no router library) is a single page: `app/router.ts` parses the path into a route; `app/App.tsx` holds the board list, the one event stream (`live/stream.ts`, `live/useLive.ts`, `live/bus.ts`), the recent boards and the waiting badges; `board/` draws one board, its move menu (`MoveMenu.tsx`), its gate confirmation (`GateConfirm.tsx`, `gates.ts` for the decision names) and its re-reads (`reread.ts`, `createCoalescer`); `panel/` holds the card panel (`PanelHost.tsx`, `usePanelCard.ts`, `CardPanel.tsx`), which `add-card-comments` extends with comments and `add-web-board-lanes` with the board's own workflow (`moves the page offers`). API types are hand-written in `api/types.ts` and checked against `api/openapi.snapshot.json`; answers are shape-checked in `api/client.ts`, and unknown keys are ignored.

By the time this change is built, `add-overview` gives the server `GET /api/v1/overview` (design decision 1 there), and `add-runs` (as amended) gives every card object `run`, the run of its current visit to its lane, open or ended, with `id`, `state`, `runner`, `claimed_by`, `claimed`, `started` and `ended`, and the stream `run.changed`.

## Goals / Non-Goals

**Goals:**

- One overview page that reuses the board's move rules, confirmation and card panel instead of copying them.
- Re-reads that are correct (never miss a change, never show an older answer) and bounded (one at a time, at least a second apart).
- The run marker on the board from data the page already reads.

**Non-Goals:**

- No new server field or endpoint, no client-side computation of groups or aging (the server's answer is the truth; the page only draws it).
- No drag and drop on the overview; decisions are buttons.
- No per-group collapse, sorting or filters; no settings for the interval.
- No new dependency.

## Decisions

### 1. Routes

`parsePath` gains two kinds:

- `{kind: "overview"}` for `/overview` (a trailing `/` accepted, as for boards);
- `{kind: "overviewCard", key, id}` for `/overview/boards/<key>/cards/<id>`.

Anything else under `/overview/` is `other` (Page not found). `routeBoardKey` returns `null` for both, so the recent-boards list and "the board last shown" are untouched by the overview; `/` keeps opening a board. `overviewPath()` and `overviewCardPath(key, id)` beside `boardPath` and `cardPath`. Opening a card from an entry pushes a history entry; closing replaces back to `/overview`, as the panel does on a board.

### 2. The top bar

`TopBar` gains a link `<a href="/overview">` named `Overview`, placed before the board tabs, with `aria-current="page"` on the overview routes. Activating it is intercepted like the board tabs (no full reload) and pushes `/overview`. On the overview, `current` is `null`: `shownBoards(recent, null)` gives the three most recent boards topped up by key, and every board shows its badge, since the badge rule excludes only the current board.

The top bar wraps rather than overlaps: from 360 px up, no control covers another and the brand `Kaban` stays in the first row (the controls go on further rows when they do not fit), checked at 360, 800 and 1280 px with four boards (proposal, item 27).

### 3. The overview reader

A hook `overview/useOverview.ts`, used only while an overview route is shown:

- **State:** the shown answer, its read status (`loading`, `shown`, `unreachable`, `refused`), and `pending`: whether an event newer than the shown `last_event` has arrived.
- **First read:** once the stream reports connected (at once if it already is). Reading before the stream connects could miss an event between the two; reading after it lets `last_event` say which events are already in the answer.
- **On each message with an `id`**, of any kind, one the page listens to or not (only `stream.ping` carries no `id`): if there is no answer yet, or `last_event` is `null`, or `event.id > last_event` as strings, mark `pending` and schedule a read.
- **Scheduling:** one read at a time; the next starts no sooner than 1,000 ms after the previous started, by the page's monotonic clock (`ui/clock.ts`). Events during a read only keep `pending` set; when the read returns, if an event newer than its `last_event` arrived meanwhile, another read is scheduled.
- **Accepting an answer:** a well-formed answer replaces the shown one unless both have a non-null `last_event` and the new one sorts before the shown one. Equal ids are accepted (the newer read may carry later aging). A `null` new `last_event` is accepted only when the shown one is `null` too, or after a reconnect (the server may have restarted).
- **Aging timer:** on the app's existing 5-second tick, if the page is visible, the stream is `Live` and 60 seconds have passed since the last read started, schedule a read. A hidden page does nothing; becoming visible schedules a read (the shell already opens a fresh stream then, whose connect also schedules one; the 1-second spacing merges them).
- **Reconnect:** on every stream connect after a loss, schedule a read and accept its answer whatever its `last_event`.
- **Own actions:** after a decision, or a save, move, comment or answer in the panel over the overview, schedule a read at once (still spaced).
- **Failures:** as the workflow read of `add-web-board-lanes`: no usable answer (network error, 10-second timeout, 502, 504, or a success body that fails `isOverview`) is `unreachable`; any other non-success is `refused` with the `error` text or the status. With an answer already shown, it is kept and the message is shown above it. `Retry` schedules a read.

`api/client.ts` gains `getOverview()` and `isOverview` (the shape of `add-overview`'s answer, as far as the page uses it); `api/types.ts` gains `Overview`, `OverviewGroup`, `OverviewEntry`, and `run` on `Card` (`CardRun | null`, the seven keys above).

The stream reader therefore must see every message with an `id`, not only the kinds it has listeners for. A platform `EventSource` delivers a named event only to a listener for that name, so the reader either keeps a list of every kind the server sends or reads the stream itself (`fetch` and a line parser); no checker can produce an unknown kind through today's server (`board.deleted` comes with `add-board-delete`), so this is a clause without its own scenario (proposal, item 26).

Alternative considered: re-reading on every event without `last_event`. It would double-read on the first event after every read and could not tell a late answer from a new one.

### 4. The page

`overview/OverviewPage.tsx`:

- `<h1 tabIndex={-1}>Overview</h1>`;
- the read status message with `Retry`;
- one `<section aria-labelledby>` per group, in the answer's order, with `<h2>` holding the page name of the group and its count;
- a `<ul>` of entries, then `Nothing here` or `<n> more not shown`.

The names come from one table keyed by group id. An answer holding an unknown id is not an overview (shape check), so every region always has a name.

`overview/Entry.tsx`, an `<li tabIndex={0}>` with `aria-label` `<id> <title>`:

- **Always:** the title, `board_name` and `lane_name`, both from the answer (no lookup in the board list, no fallback for a board the list does not hold yet).
- **Markers:** `Question` when `open_questions` is not empty; `Stuck` when `reasons` is not empty outside the `Stuck` group.
- **Waiting on me and waiting on the outside:** a `<time dateTime>` of `lane_entered`.
- **Agents working:** the run's state word, the runner or `No runner`, and a `<time>` of `started ?? claimed`.
- **Stuck:** the reasons in words, with `In <lane_name> too long` and, for `run-failed` (`Run failed`) and `outcome-not-moved` (`Waiting to be moved`), a `<time>` of `card.run.ended`.
- **Recently done:** `Done` and a `<time>` of `lane_entered`.

Every name from the server in an entry's text (title, board name, lane name), the text its `aria-describedby` points to included, is wrapped in `<bdi>` as the board does (`web-board-view`, "Names isolated for text direction"); `aria-label` stays plain (proposal, item 28).

The visible form of a time is the board's existing `formatStamp` and `relativeTime`. A click on the item outside its buttons, or Enter while the item itself has focus, opens the panel.

### 5. Decisions in the list

`overview/Decisions.tsx`, shown only in the `waiting-on-me` group:

- **Targets** come from the same function the board's move menu uses (`add-web-board-lanes`), given the card's `lane` and `previous_lane` from the entry and the board's workflow and app kind.
- **Workflows:** `useOverview` keeps a map from board key to workflow and reads the workflow of each board with a `waiting-on-me` entry once. It reads again on that board's `workflow.replaced` event, and after a 403 or 409 decision. While a board's workflow is unknown, its entries show no buttons; a failed workflow read is retried on the next overview answer.
- **A button** is named `Move <id> to <lane name>`. It runs the board's move path with the entry's card:
  - the gate check (`leavesGate`), with `GateConfirm` using `decisionName`;
  - the request with `revision` (as the panel sends it);
  - the refused and unreachable handling with notices;
  - the status announcement.

  The board-specific parts of that path (putting the tile back, re-reading the board's cards) are passed in as callbacks. On the overview they become "schedule an overview read" and, for 403 and 409, "read that board's workflow".
- **The confirmation** applies to the entry's card as it was: a newer answer in which the card's revision or lane differs, or in which it is gone, closes it with the `not sent` notice, as on a board. A `workflow.replaced` for its board closes it the same way.
- **Disabled** while the stream is not connected, while that card's move waits, and after it has succeeded until an overview answer shows the card with another `revision` or `lane`, or without it (proposal, item 24).
- **A blocked card's confirmation** uses the board's sentence (`decisionParts` with the open dependencies): a move into an `agent` lane of a card with open dependencies says it waits in `Blocked` until they reach a done lane, naming each id. Which dependencies are open needs their lanes, which the entry does not carry, so the page reads that board's cards (once per board, as for the workflow, and again on its `card.moved` events) before it shows that confirmation (proposal, item 25).
- **Focus when an entry goes away:** the page moves focus only when the element that had it was removed while it had it. The entry that leaves its group hands focus to the next entry of that group, or the previous one, or the group's `<h2>` (made focusable with `tabIndex={-1}`) when the group is empty. A removal while focus is elsewhere, or on the page body, moves nothing. Closing the panel keeps decision 6 (proposal, item 29).

To make this possible without copying, the move logic in `board/` is split into a pure part (targets, gate, body, outcome handling) and the board's own effects; the board keeps behaving exactly as its specs say. The split is the main refactoring risk of this change (risk 1).

### 6. The panel over the overview

`PanelHost` takes `board`, `boardCard`, `cards`, `laneOf` and the move callbacks. Over the overview, a small `overview/PanelBoard.tsx` provides them for the card's board:

- it reads `GET /api/v1/boards/<key>/cards` and the board's workflow when the panel opens;
- it follows that board's events from the bus while the panel is open, with the board's own reducer (`board/state.ts`), so dependencies, "Card gone while open", the move control and "Send back" work unchanged;
- unknown board (not in the board list): no panel, and the text `Board <key> not found` above the groups;
- closing replaces the path with `/overview` and moves focus to the card's first entry, found by `data-card` and the group order, or else to the `Overview` heading;
- the background is made inert exactly as on a board (the same panel root).

After any successful write in the panel, the overview reader schedules a read (decision 3).

### 7. Runs on the board

- `board/state.ts` keeps `run` from the card list, the card read, and the answers to the page's own moves and saves. One merge rule serves every path that replaces a held card: the higher `revision` wins; at equal `revision` and equal `lane_revision`, the copy whose `run` is further along wins (none, `claimed`, `running`, ended), so a move answer that left before a claim does not hide the claim the card read showed (proposal, item 23).
- `live/stream.ts` parses `run.changed` (it carries `board` and `card`). For a card of a board whose cards the page holds, the board reads that one card, through the existing "edits made elsewhere" read, without the `updated` mark. A `run.changed` for another board does nothing on a board page; on the overview it counts as an event (decision 3).
- `board/CardTile.tsx` shows, when `run` is not `null`:
  - `Claimed` or `Running`;
  - the runner when set;
  - a `<time>` of `started ?? claimed`.

  It shows them in both densities, and adds `agent working` to the description. For an ended run it shows `Run failed` (state `failed`) or `Waiting to be moved` (`done`, `needs-input`) with a `<time>` of `ended`, and adds `run failed` or `waiting to be moved` to the description. A card whose `run` is `null` shows nothing.

### 8. Contract and snapshot

`npm run api:snapshot` against a server with `add-overview` and `add-runs` refreshes `src/api/openapi.snapshot.json`. The contract test gains the overview path, the answer's and the entry's keys, the card's `run` keys, and keeps ignoring `aging` on the workflow (the page reads no aging).

### 9. Quality gates

From `web/`, all exiting 0, in this order (`npm run check` runs them, then `npm run check:contrast`):

```
npm ci
npm run typecheck
npm run lint
npm run format:check
npm test
npm run build
npm run check:contrast
```

`npm run build` includes `npm run check:dist`. New colours (the run and stuck markers) are added to the pairs `check:contrast` checks, in both themes. No dependency changes, so `npm approve-scripts --allow-scripts-pending` and `npm audit signatures` stay as they are.

### 10. Deliberately simple in this slice

The builder must not build these:

- No count badge on the `Overview` link and no overview data on board pages (no `GET /api/v1/overview` there).
- No drag and drop between groups, no keyboard shortcuts beyond Tab, Enter and Escape.
- No client-side ageing, sorting or grouping; the server's answer is drawn as it is.
- No collapse, filter or per-group paging; the server's cap of 100 per group stands.
- No run details in the card panel, and no run history on the board (only the current visit's run).
- No saving of the overview between reloads.

## Risks / Trade-offs

1. [Splitting the board's move logic to reuse it could change board behaviour] → the split keeps the board's effects as callbacks; the board's existing unit tests and the standing black-box checks must pass unchanged (task 2.1 runs them before any overview code).
2. [The gate confirmation before a decision from the list adds a step the owner may find slow] → it is the board's rule for every gate decision, and its control names the decision (`Approve`, `Accept`), so Enter on the button then Enter on the confirmation decides. Flagged in the proposal (assumption 13) for the owner's review; dropping the confirmation in the list later is a small change.
3. [The 60-second re-read misses an aging change by up to 65 seconds (the 5-second tick)] → aging limits are minutes to days; the spec states the bound.
4. [The first read waits for the stream, so a page whose stream cannot connect shows `Loading` while the API would answer] → the indicator shows `Connecting` and then `Offline`, as on a board, and the shell's own reachability messages apply; a page that cannot follow changes should not pretend to be current.
5. [Reading a workflow per board with gate cards costs a request per board] → a handful of boards; read once and on change only.
6. [The panel over the overview needs the board's card list, a request the overview otherwise avoids] → only while a panel is open, and it is what makes the panel's dependency and "card gone" rules hold.
7. [A board removed from disk while the server is stopped] → the next answer simply lacks its cards; an open panel for it shows the panel's existing `Card <id> not found` after its read fails.

## Migration Plan

- **Deploy:** build the app (`npm run build`) and serve it as today, after the server with `add-overview` and `add-runs` is running. Older servers answer `GET /api/v1/overview` with 404, which the page shows as a refused read with `Retry`; boards work as before.
- **Rollback:** serve the previous build; nothing is stored by this change.
