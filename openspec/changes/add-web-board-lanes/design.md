# Design

## Context

See `proposal.md` for why and what, and the delta specs for behaviour. References of the form "board design, decision N" point to the archived `2026-11-28-add-web-board`. "Workflow design, decision N" points to `add-board-workflows`, and "panel design, decision N" to `add-web-card-panel`. All three earlier changes are archived before this one is built.

The web app today, as far as lanes go:

- **`src/lanes.ts`** holds the seven lanes as a literal: slug, name, the navigator's short name, a `gate` flag, a visual `kind` (`plain`, `gate`, `ask`, `archive`), the header tag and the Comfortable sub line. It also holds `LaneSlug` (a union of the seven slugs), `laneDef`, `laneName`, `isLaneSlug` and `WAITING_LANES`.
- **Names are wired in throughout.** `Board.tsx` draws the six lanes, then `ArchiveRail`, and picks `ImplementLane` by slug. Other places that name lanes:
  - `Lane.tsx` keeps an empty-text table by slug;
  - `derive.ts` splits `implement` and ages `archive`;
  - `state.ts` computes the unblocked set from `implement`;
  - `gates.ts` asks before leaving `approve` and `verify`;
  - `MoveMenu.tsx` lists every other lane;
  - `CardTile.tsx` finds the next lane by index in `LANES`;
  - `waiting.ts` counts `WAITING_LANES`;
  - `client.ts` and `stream.ts` drop any card or event whose lane is not one of the seven.
- **`LaneSlug` is used in 15 modules,** including the test harness and factories.
- **The board.** `Board` is keyed by the board key in `App`, so switching boards remounts it. It holds the Archive open state and the "show older" toggle.
- **Reads and the stream.** `App` reads every board's cards for the waiting index (board design, decision 22) and holds the one stream. After the panel change, the stream also parses `card.updated`.

From the server (workflow design, decisions 1 to 3), this change relies on these, and on nothing else:

- `GET /api/v1/boards/<key>/workflow` answers the full form: `start`, `lanes` (each with `slug`, `name`, `kind`, `display`, `skill`, `runner`), `transitions` (`from`, `to`, `by`) and `actors` (`owner`, `dispatcher`).
- The matching rule for a move, the default workflow, `previous_lane` on every card, the `from` of `card.moved`, the `workflow.replaced` event (`board`, no definition), and 409 (no transition) or 403 (wrong kind) on a move.

## Goals / Non-Goals

**Goals:**

- No lane slug or lane name is built into the app's behaviour. Drawing, moves, gates, dependencies, waiting counts and wording all come from the board's workflow.
- A board with the default workflow renders and behaves exactly as before. Where kinds would change that, the seven default slugs keep their behaviour (proposal, assumptions 9 and 10). Today's tests keep passing against a fixture of the default workflow.
- The page never offers a move the server would refuse for the workflow it holds. When the two disagree (a race), the server's refusal is the safety net.
- One rail component for any lane, one agent-lane body, one done-lane body.

**Non-Goals:**

- Editing a workflow, showing skills or runners, runs, an overview, identity (proposal, "Not in this change").
- Caching workflows across page loads.
- Teaching the page lane kinds beyond the five the server knows.

## Decisions

### 1. The fixed lane list goes; a workflow module replaces it

`src/lanes.ts` is deleted. A new folder `src/workflow/` holds pure modules, with no React:

- **`types.ts`.**
  - `LaneSlug` becomes a plain `string`. It is checked against the slug pattern where data comes in, never against a fixed set.
  - `LaneKind = "queue" | "agent" | "gate" | "waiting" | "done"` and `LaneDisplay = "column" | "rail"`.
  - `Lane {slug, name, kind, display}`, `Transition {from, to, by}` and `Workflow {start, lanes, transitions, actors}`.
  - `skill` and `runner` are read and ignored.
- **`parse.ts`.** `parseWorkflow(value: unknown): Workflow | null` checks the shape defensively, in the manner of `client.ts`:
  - `lanes` is a non-empty list of objects with a slug matching the server's pattern, a non-empty string `name`, a string `kind` and an optional `display`;
  - `start` names one of them; transitions are objects with string `from` and `to` and a list of strings `by`;
  - `actors` is an object of string lists, or absent.
  - Anything else is `null`, which the caller treats as "no usable answer" (spec `web-board-workflow`).
  - An unknown `kind` reads as `queue` and an unknown `display` as `column` (proposal, assumption 29). Unknown keys are ignored. So an older page draws a newer server's board instead of refusing it.
  - Duplicate slugs make the answer unusable, since cards could not be placed.
- **`rules.ts`.** Pure functions, mirroring workflow design, decisions 1 and 5:
  - `actorKind(workflow, "owner")` returns `owner`, `dispatcher` or `agent`, by exact match on `actors.owner`, then on `actors.dispatcher`.
  - `allowedTargets(workflow, lane, previousLane, kind)` returns the slugs, in workflow order, of every lane T other than `lane` for which a transition has `from` in `{lane, "*"}`, `to` in `{T, "*"}` or `"@previous"` with `T === previousLane`, and `kind` in `by`.
  - `neighbourTarget(workflow, allowed, lane, step)` scans from the lane's index in `step` direction and returns the first allowed slug, or nothing.
  - `lanesOfKind(workflow, kind)` returns a set of slugs. It is used for `gate`, `agent` and `done`.
- **`wording.ts`.** Today's visual copy, keyed by slug, applied only when both the slug and the kind match the default workflow's lane (proposal, assumption 12):
  - the sub line, the header tag, the navigator's short name, the empty-lane title and hint, and the visual tone (`gate` for Approve and Verify, `ask` for Needs input, `done` for Archive).
  - `wordingFor(lane)` returns that entry, or the generic one: no sub line; the tag `Your gate` and the `gate` tone for a gate lane; the `done` tone for a done lane; the full name as the short name; and the empty text `<name> is empty` with a hint by kind.
  - The hints by kind are: `queue` "Cards wait here until someone moves them."; `agent` "Cards here are for an agent to work on."; `gate` "Cards here wait for your decision."; `waiting` "Cards here wait on something outside the board."; `done` "Finished cards end up here."
- **`fixtures.ts`** (test only). The default workflow, `document-review` and `factory` as JSON, copied from the `board-workflows` spec and `examples/workflows/`. A unit test compares the two example fixtures with the YAML files at the repository root, read as text and parsed with a few lines of test code, so they cannot drift.

Rejected:

- **Keeping `LANES` as the default workflow built into the app.** The server always answers a workflow, and two sources of the default would drift.
- **Generating types from the OpenAPI snapshot.** Types stay hand-written (board design, decision 6).

### 2. Loading, caching and refreshing workflows

`App` gains a workflow store beside the waiting index, in `src/workflow/store.ts` (no React; `App` subscribes):

- **State.** Per board key it holds `{status: "loading" | "ready" | "failed", workflow?, failure?, seq}`.
- **Reads** go through `client.getWorkflow(key)`, coalesced per board: at most one in flight and one queued, as card re-reads are (board design, decision 8).
  - Each read records a sequence number at its start. An answer is applied only if no read that started later has already been applied, so an old answer never replaces a newer one. Workflows have no revision of their own.
  - A failed read keeps the last good workflow if there is one. A board then keeps working on what it had, and only a board with no workflow at all shows the failure.
- **When workflows are read:**
  - every board's, after the board list is read and after every stream open. Each board's workflow is read beside its cards in the existing `readAll`, at most four boards in flight. This is the catch-up of `web-live-updates`.
  - one board's, on a `workflow.replaced` event for it; after a move on it refused with 403 or 409; when a card list or event names a lane its held workflow lacks; on `Retry`; and for a board that `More` finds new.
- **Kept in memory only,** for the page's life (proposal, assumption 28).

`Board` receives `workflow` and `workflowFailure` props. It renders the loading text (`Loading the board…`) until it has both a workflow and its first card list. With no workflow and a failure, it renders the failure: `Could not reach the Kaban server…` or the refusal's `error`, the address advice for 421 as today, and a `Retry` button that asks the store to read again. A 403 is not rendered as a refusal: it shows the address advice, as a 403 on any other read does (proposal, assumption 35). The existing refused-cards path stays as it is.

The reducer gains `workflowLoaded {workflow}`. It stores the workflow in `BoardState`, so that derivations, the unblock comparison and the confirmation's validity all use the same workflow as the render. `Board` dispatches it whenever the prop changes.

Rejected:

- **Reading the workflow only for the shown board.** The waiting badge counts each board's `gate` lanes, so every board's workflow is needed (proposal, assumption 27).
- **Re-reading the cards on `workflow.replaced`.** A replacement never moves a card (workflow design, decision 6).

### 3. Allowed moves in the page

- **`previous_lane`.**
  - `client.ts` reads `previous_lane` as an optional string or `null`; absent means `null`, so a server without it does not make every card malformed.
  - The reducer sets it from list reads and move answers. On `card.moved` with a higher revision and a lane change, it sets `previous_lane = event.from`. The event's `from` is exactly the lane left (workflow design, decision 8).
  - A move in flight leaves it as it was. The card is not movable until the answer, which carries the true value.
- **The rule.** `BoardView` gains `allowedOf(id): LaneSlug[]`, memoized per card from `rules.allowedTargets` with the board's workflow and the app's kind. The app's kind is computed once per workflow.
  - Every way of moving reads it: the move menu lists it; `dnd.laneProps(slug)` only marks and accepts a lane in it; Shift with an arrow uses `neighbourTarget`; the panel's move control lists it.
  - **One guard that cannot be forgotten:** `requestMove` does nothing when the target is not in `allowedOf(id)`, whatever asked for it. The same pattern is used for `locked` today.
- **No allowed move.**
  - The tile's move button is `disabled`, and the card's description gains the sentence "No moves allowed from <lane name>." (spec `web-card-moves`, "A card with no allowed move").
  - The card stays draggable, since the native drag gives the feedback that nothing takes it.
  - The panel's `Move <id>` is disabled the same way.
- **Refusals.** In `Board.startMove`, a refusal with status 403 or 409 also calls `workflowStore.read(board.key)`. The status is carried on the `refused` and `address` failures, which today hold only the text. The 403 keeps the address advice (proposal, assumption 19).

Rejected:

- **Asking the server which moves are allowed** (a new endpoint). The workflow's answer suffices, and the rule is small and part of the contract.
- **Greying out disallowed lanes in the move menu.** Listing only allowed lanes is what the orchestrator decided, and it keeps the menu short.

### 4. Lanes drawn from the workflow

`Board` maps `workflow.lanes` to one `LaneView` per lane, keyed by slug, so lanes keep their state across a redraw.

- **The shell.** `LaneView` is a column or a rail (decision 5).
- **The body is chosen by kind:**
  - `AgentBody` for `agent`: workable cards and the Blocked section with its fold state, which is today's `ImplementLane` made generic. The section is always rendered in a lane with the slug `implement`, and in any other agent lane only while `blocked[slug]` is non-empty or a card with open dependencies that may move there is dragged over the lane, so that the `Lands in Blocked` hint has a section to point to (proposal, assumption 37); the header's blocked pill and the navigator's `, <n> blocked` follow the section (proposal, assumption 10);
  - `DoneBody` for `done`: recent cards and the `Show <n> older than a week` toggle, which is today's open-Archive body;
  - `PlainBody` for every other kind.
- **The header** shows the workflow's name, the count (decision 6) and the wording's tag. Comfortable shows the sub line. The tone class comes from the wording, so the default board keeps its colours.
- **`derive.ts`** becomes workflow-aware. It returns:
  - `lanes: Record<slug, Card[]>`, built from the workflow's lanes;
  - `work` and `blocked` per agent lane;
  - `recent` and `older` per done lane;
  - `allowedOf`.
- **Kind-driven rules:**
  - A dependency is open when its lane is not in `lanesOfKind(done)`.
  - The unblock comparison in `state.ts` runs over cards in agent lanes.
  - A blocker's or marker's lane name comes from the workflow.
- **Cards in an unknown lane.** A card in a lane the held workflow lacks is kept in the reducer but left out of every lane and count. The reducer raises `workflowRereadSeq`, which `Board` turns into a store read (decision 2).
- **The composer** renders at the top of the start lane. The empty-board hint (`This board is empty`) shows in the start lane.
- **The gate confirmation** asks when the card's current lane is in `lanesOfKind(gate)` and its slug is not `needs-input` (proposal, assumption 9).
  - `decisionName(from, to)` keeps today's table for the slugs `approve` and `verify` and returns `Move` otherwise (proposal, assumption 11).
  - `decisionText` keeps today's sentences for those two slugs. For other gates it says "Leaves <from> for <to>." Its Blocked clause names the target lane and "a done lane" instead of Archive.
- **The lane navigator** takes the workflow's lanes and the per-lane count texts. Its entries are named `<name> <count>`, plus `, <n> blocked` for agent lanes with blocked cards. The `IntersectionObserver` effect also depends on the list of lane slugs, so it re-observes after a redraw.
- **The waiting index** (`boards/waiting.ts`) keeps storing slugs. `waitingCount(index, key, gateLanes)` takes the board's gate set from the workflow store, and `App` passes `undefined` for a board without a known workflow, which shows no badge.

### 5. Rails: one component for any lane

`Rail` wraps the shell of any lane whose display is `rail`:

- **Closed,** it is the existing 40-pixel strip: a `button` named `Open <name>, <count>` with the vertical name and the count. It is the drop target for the lane.
- **Open,** it is a column with the header's close button (visible text `Close`, accessible name `Close <name>`), the lane's body by kind, and the "Move to <name>" slot while dragging.

`Board` keeps `openRails: ReadonlySet<slug>`. It starts empty, and since `Board` remounts per board key, every rail is closed whenever the board is shown (spec `web-lane-rails`, "Rails start closed").

- On `workflowLoaded`, slugs that are no longer rails are dropped from the set. A lane that becomes a rail is therefore closed, and rails that stay rails keep their state (proposal, assumption 21).
- `goToLane` and `jumpTo` add the rail's slug before scrolling. `jumpTo` also sets the done lane's "show older" flag when the card is among its older cards.
- "Show older" becomes `showOlder: ReadonlySet<slug>`, per done lane, empty on load.
- `New card` adds the start lane to `openRails` when it is a rail (proposal, assumption 32). While the composer is open, a `workflowLoaded` that makes the start lane a rail, or moves the start to a rail, adds it too, so the composer stays shown (proposal, assumption 33).
- **Focus** (proposal, assumption 34):
  - activating the open control moves focus to the close control, and the close control back to the open control;
  - after a move from the move menu or Shift with an arrow key whose target is a closed rail, the rail stays closed and focus goes to its open control, not to the moved card, which is not shown.

CSS: the `.lane.archive` and `.lane.collapsed` rules are renamed to `.lane.rail-lane` and `.lane.rail-lane.collapsed`. The done tone moves to a `.tone-done` class, so a done column and a done rail look alike. No new colours, so `npm run check:contrast` is unaffected.

### 6. Counts

- A lane's count text is `<recent>/<total>` for a done lane, and the total for every other lane, the total including blocked cards for an agent lane.
- One function, `countText(view, lane)`, feeds the header, the rail, the navigator and the rail's accessible name, so the four cannot differ.
- The page title stays `Kaban`. It has never carried a count.

### 7. What becomes of the existing Archive and Implement code

- **`ArchiveRail`** splits into `Rail` (decision 5) and `DoneBody`.
- **`ImplementLane`** becomes `AgentBody`, used for every agent lane.
- **`EmptyNote`** reads `wordingFor(lane)`.
- **`derive.ts`'s** `archiveRecent`, `archiveOlder`, `work` and `blocked` become per-lane maps.
- The age rule, the minute re-check and the "Lands in Blocked" hint are unchanged apart from being per lane. The existing `archive.test.tsx` and `dependencies.test.tsx` keep their cases and run against the default fixture.

Rejected: keeping `ArchiveRail` and adding a second `BacklogRail`. That would be two components for one behaviour, and the next workflow would need a third.

### 8. Live workflow changes

- **The stream.** `parseEvent` in `stream.ts` accepts three kinds:
  - `card.moved`, with `lane` and `from` checked against the slug pattern instead of the seven slugs;
  - `card.updated`, as the panel change parses it;
  - `workflow.replaced`, which needs `board` only.
  - The bus carries a union type.
- **`App`** turns `workflow.replaced` into `workflowStore.read(event.board)`, for any board. The shown board redraws when its prop changes.
- **A `card.moved` for a lane the held workflow lacks** is applied to the waiting index but not to the shown board's lanes. It triggers a workflow read for that board, and for the shown board also a card re-read, as for an unknown card today.
- **What a redraw keeps** (spec `web-board-workflow`, "What a replacement keeps"):
  - **Lanes** are keyed by slug, so a lane whose slug survives keeps its scroll position and fold state.
  - **Rails:** see decision 5.
  - **The card panel** is rendered through its own portal root (panel design, decision 6) and reads its card's lane name and allowed moves from the board's view. It stays open and shows the new name and moves; its draft is untouched.
  - **An open move menu** re-renders with the new list. If the list is now empty, the menu closes and focus goes to the card.
  - **An open gate confirmation** is closed by the reducer on a `workflowLoaded` that changes what the page draws or allows: the lanes (slug, name, kind, display and order), the start lane, or the targets allowed to the app's kind (compared by value; `skill` and `runner` are ignored). It sets `voided`, which already produces the "not sent" notice and the focus rule (proposal, assumptions 20 and 36). Any other replacement leaves it open.
  - **The composer.** Its draft state (fields, `More fields` open, the pending create) moves out of `Composer` into a small reducer owned by `Board` (`compose/draft.ts`). `Composer` becomes a view of it. Moving the composer to a new start lane remounts the view but keeps the draft. This also keeps the draft when the start lane's rail is opened. The field that had focus before the remount gets it back.
- **Focus after a redraw** (proposal, assumption 34). When focus was on a card, or a control of a card, in a lane that is gone or now a closed rail, it moves to that rail's open control, or else to the first lane's heading (its open control when that lane is a closed rail). Lane headings take focus programmatically (`tabindex="-1"`). Focus in lanes that stay, in the panel and in the composer is left alone.
- **No `unblocked` mark from a replacement.** A replacement can change which lanes are agent or done lanes. The blocked sets are recomputed, but the comparison that marks `unblocked` runs only for card changes, so a replacement never announces cards as unblocked.

### 9. Accessibility

- **Groups.** Each lane, column or rail, is a `role="group"` named by the workflow's lane name, holding a list. Each agent lane's Blocked section is a group named `Blocked` inside its lane. Within each lane, it is the only one.
- **Rails.** Closed: the `button` named `Open <name>, <count>`. Open: `Close <name>`, whose visible text `Close` is contained in its name (spec `web-archive`). Opening and closing move focus between the two (decision 5).
- **Text direction** (proposal, assumption 38). A server name (lane, board, card title) shown inside a sentence or beside other text is wrapped in a `bdi` element: in confirmations, notices, status announcements, navigator entries and a rail control's visible text. Accessible names (`aria-label`) stay plain strings, with no isolation characters added.
- **Move control.** The menu (`role="menu"`, named `Move <id> to`) lists only allowed lanes, each a `menuitem` named by the lane's name. When none is allowed, the button is disabled and the card's description explains why.
- **Navigator entries** are named `<name> <count>`, with the blocked count for agent lanes. The short name is visual only.
- **Announcements** name lanes by the workflow's name. A redraw on `workflow.replaced` is not announced. The lanes appearing is the change, and an announcement on every replacement by a script would be noise. A closed confirmation produces its notice as before.
- **Duplicate lane names** produce duplicate group names. They are allowed (proposal, assumption 30).

### 10. Many lanes and narrow windows

- The board (`main.board`) is already the horizontal scroll container, and the page body does not scroll sideways. This is kept, and checked by the `Boards with many lanes` scenario.
- Closed rails keep their fixed 40-pixel width, and columns keep `--lane-w`. Nothing shrinks to fit, so every lane stays readable.
- The navigator shows whenever any lane is outside the visible area (as today). At 20 lanes it wraps or scrolls in its own row, as its CSS allows today for seven at 900 pixels. The builder checks it at 900 and 1440 pixels with the 12-lane workflow of the spec.

### 11. API client and contract test

- **`client.ts`:**
  - gains `getWorkflow(board): Promise<ApiResult<Workflow>>`, which maps a 200 whose body `parseWorkflow` rejects to `unreachable` (the rule for a broken success body);
  - `isCard` checks `lane` against the slug pattern, and `previous_lane` as optional `string | null`;
  - `moveCard` takes a `string` lane;
  - failures carry their HTTP status.
- **Contract test.** The OpenAPI snapshot is refreshed with `npm run api:snapshot` from a server built with `add-board-workflows`. The test then checks:
  - that the path `/api/v1/boards/{board}/workflow` exists with `GET`;
  - the workflow request schemas' property names, which the server describes (`WorkflowIn`, `LaneIn`, `TransitionIn`, `ActorsIn`), against the hand-written types;
  - that the move body's `lane` is a string.
  - Responses stay unchecked by schema, as before (board design, decision 23), because the server's response schemas are untyped.

### 12. No new dependencies

None. Everything here is the app's own state, rendering and a few pure functions.

### 13. Tests the builder writes

These are unit and component tests in `web/`, with Vitest and Testing Library as today. They are not the external checks.

- **`rules`:**
  - every ordered pair of distinct default lanes is allowed for `owner`;
  - the `document-review` table for each kind;
  - `factory`'s `"@previous"` with and without `previous_lane`, its `"*"` to Archive, and Backlog's two ways out;
  - `actorKind` for listed, unlisted and differently cased names;
  - `neighbourTarget` skipping in both directions.
- **`parse`:** valid examples; missing keys; a duplicate slug; an unknown kind and display read as `queue` and `column`; a non-object answer.
- **`wording`:** each default lane gets today's text; the same slug with another kind gets generic text.
- **Components,** with the default fixture, cover every existing case. With the two example fixtures, they cover each new scenario's behaviour at component level: lanes and rails, counts, the navigator, allowed menus, drops and keys, gate confirmations by kind, blocked sections per agent lane, done-lane ageing, waiting counts by gate lanes, the workflow load, failure and `Retry`, and the redraw keeping the panel, the composer draft and rails.
- **The existing tests** keep their assertions. Only their setup changes: the harness serves the default workflow fixture. No assertion is expected to change. Any assertion change is a sign of a regression and goes back to the planner.

### 14. Quality gate

From `web/`, as the README documents (board design, decision 16), each must exit 0:

```
npm ci
npm run typecheck
npm run lint
npm run format:check
npm test
npm run build
```

`npm run check` runs them in this order and then `npm run check:contrast`. `npm run build` runs `npm run check:dist`. No dependency changes, so `npm approve-scripts --allow-scripts-pending` and `npm audit signatures` stay as they are, and are run once to confirm.

The server is not changed. Its gate is not part of this change, but the external checks run against a server built with the three earlier changes.

### 15. Deliberately simple in this slice

The builder must not build these:

- **No workflow editor and no workflow view.** Skills, runners and transitions are not shown.
- **No hint of why a lane is not allowed.** Disallowed lanes are simply absent from the menu and do not light up while dragging.
- **No persistence.** Workflows are not stored, and rail open state is not remembered across loads.
- **No colours by kind** beyond today's tones (gate, ask, done), and no new design tokens.
- **No announcement of a replaced workflow.**
- **No special handling for unknown kinds,** beyond drawing them as `queue`.
- **No reordering, hiding or collapsing of column lanes** by the user. Only `rail` lanes collapse.

## Risks / Trade-offs

1. **[Two exceptions by slug (`needs-input` asks for no confirmation; `implement` always shows its Blocked section) sit beside rules by kind]** → They keep the default board as it is (proposal, assumptions 9 and 10). They live in `gates.ts` and `AgentBody` only, each with a unit test, and apply to any board using those slugs.
2. **[Standing checks that locate "the" group named `Blocked` find two on a default board while a card in Propose is blocked]** → Scenarios now say "the `Blocked` section of `Implement`" where they meant it. The verifier should scope such locators to lane `Implement` before the build. This is worded in the `web-dependencies` delta.
3. **[The page's rule drifts from the server's]** → It mirrors the contract's matching rule (workflow design, decision 1) and is tested against the same examples. A drift shows as offered moves being refused, which the refusal path handles without harm, and the 409 or 403 makes the page re-read the workflow.
4. **[A replacement races a move in flight or a list read]** → The server decides the move. A list answer naming a lane the page does not know yet leaves the card out and triggers a workflow read (decision 4), so the card reappears within one round trip.
5. **[A 403 move shows the address advice even when the cause is the actor's kind]** → It is kept for the standing scenarios (proposal, assumption 19). Such a 403 is rare, because the page offers only moves its kind may make. The notice also carries the server's `error`, which names the cause.
6. **[Every board's workflow read at start and after each reconnect]** → One small request per board, run inside the existing four-at-a-time read of every board's cards. Its cost is far below that of the card lists.
7. **[Lifting the composer's draft state is a refactor of a well-tested component]** → The composer's tests stay as they are and must pass unchanged. The lift is its own task, done before the redraw work.
8. **[`LaneSlug` becoming `string` loses compile-time checks of lane names]** → Lane names in code were the problem this change removes. The tests use the workflow fixtures, so a misspelt slug fails a test.
9. **[Wording keyed by slug and kind could surprise a board that reuses `approve` as a gate with another meaning]** → The words (`Approve`, `Send back`) still fit a gate called that. Other words are generic. A board that needs other words can use another slug.

## Migration Plan

- **Build order.** Build after `add-card-read-and-edit`, `add-board-workflows` and `add-web-card-panel` are archived. Refresh the OpenAPI snapshot from that server.
- **Deploy.** Run `npm run build` in `web/`. The server serves `web/dist` and reads files on each request, so no restart is needed. The owner's background service picks it up as for any web change.
- **The owner's own board** has the default workflow and keeps working. It looks and behaves as before.
- **Adopting `factory` with Backlog** on the owner's board is the step the workflow design's Migration Plan defers to after this change. It is unchanged: `PUT` the example. With this change the open board redraws itself on the event.
- **Rollback.** Rebuild the previous `web/` and serve it. Boards with their own workflows are then drawn wrongly again, as before this change (workflow design, risk 2), so put back the default workflow on any such board first, if it is in use.
