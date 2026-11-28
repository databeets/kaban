# Design

## Context

See `proposal.md` for why and what, and the six delta specs for behaviour. The web board was built from `add-web-board` (archived as `2026-11-28-add-web-board`). Its design decisions still hold, and "board design, decision N" below points to them. The ones this change builds on:

- the API client and its result kinds (7);
- the board reducer and its never-go-backwards rule (8);
- routing without a library (9);
- live updates over one `EventSource` (11);
- styling and the mock-up (12);
- the quality gate (16);
- accessibility and the gate confirmation (17);
- the composer and its dependency picker (19);
- the content security policy (20).

The server side is `add-card-read-and-edit`. It is being built now and will be archived before this change is built; its deltas are this change's base:

- `GET /api/v1/boards/<board>/cards/<id>` answers the card with `body` and `lane_revision`.
- `PATCH` on the same path edits own fields. It needs `revision` and `actor`, and `null` clears an optional field.
- A stale revision answers 409 with `{"error", "card"}`.
- A card file changed by hand answers 409 with `{"error"}` only.
- A move may carry `revision`, with the same 409.
- Each changing edit emits one `card.updated` event (SSE type `card.updated`) naming the changed fields without values.
- The list stays without bodies.
- `PATCH` passes the same request-safety checks as POST.

The code as it stands (`web/src`), in the parts this change touches:

- `app/App.tsx` holds the route, the board list, the stream (`useLive`) and the global `N` key, and renders `TopBar`, `OfflineBanner` and `Board` inside `<div class="app">`.
- `FeedbackProvider` (`ui/notices.tsx`) renders the Notices region and the polite status region after its children, outside `.app`.
- `board/Board.tsx` owns the reducer of the shown board and the `BoardContext` (`requestMove`, `locked`, `pending`, `view`, `jumpTo`). It renders `GateConfirm`.
- `board/CardTile.tsx`: Enter on a focused card opens its `MoveMenu`; the card's description says so.
- `compose/DependencyPicker.tsx` and `compose/build.ts` (field rules), plus `api/text.ts` (`textProblem`, single-line).
- `live/stream.ts` listens to `card.moved` only, and `parseEvent` drops anything else.

## Goals / Non-Goals

**Goals:**

- Meet every scenario of the six delta specs with the existing stack, and add no dependency.
- Keep the edit logic (draft, diff, checks, merge after a stale save) in pure modules without React, tested without a DOM, as `board/state.ts` and `board/derive.ts` are.
- Reuse the board's move control, gate confirmation, dependency picker and field rules, rather than copies of them.
- Keep the API contract the only coupling: nothing here may depend on the wording of the server's `error` texts.

**Non-Goals:**

- Markdown rendering, comments, questions, agent runs, per-board lanes, deleting cards (proposal, "What is left to later changes").
- Keeping drafts across a reload (proposal, Remaining assumptions 15).
- Any change to `server/`.
- A merge inside the text: a stale save compares whole field values.

## Decisions

### 1. Where the panel lives

There is a new folder `web/src/panel/`:

```
panel/
  draft.ts         pure: values from a card, the diff to a PATCH body, the checks, the merge after a stale save
  draft.test.ts
  CardPanel.tsx    the dialog: loading, failures, read-only values, the form, conflicts, the unsaved question
  PanelFields.tsx  the field rows, sharing the composer's Row and controls
  usePanelCard.ts  reading the card, re-reading on change, saving; the panel's state machine
  panel.test.tsx   component tests
```

The rest of the app changes in these places:

- **`Board` renders `CardPanel`.** The panel needs the board's cards (for dependencies and lane names), `requestMove`, `pending` and `locked`, and its saves must update the board's reducer. It is rendered through a React portal into a `<div id="panel-root">` placed after `.app` in `index.html`, so the inert background (decision 6) does not include it. The `GateConfirm` of a move started from the panel is rendered into the same root, above the panel.
- **The route** (decision 5) is parsed in `App`, which passes `openCardId` to `Board` and offers `openCard(id)` and `closeCard()` through `BoardContext`.
- **`CardTile`** calls `openCard` on click and on Enter (decision 7).
- **The global `N` handler in `App`** returns early while a panel is open.

What is reused, not copied:

- **Field rules.** `compose/build.ts` and `api/text.ts` move their per-field checks into small shared functions: `titleProblem`, `dutyNameProblem` and the existing `textProblem`. `panel/draft.ts` calls them, so the composer and the panel give the same messages. `api/text.ts` gains `bodyProblem` for `Text`, which allows U+0009, U+000A and U+000D and refuses other control characters and unpaired surrogates (the server's rule for `body`).
- **The form rows.** `Composer.tsx`'s `Row` (label, cell, message) moves to `ui/Field.tsx` and is used by both forms.
- **The dependency picker.** `DependencyPicker` is used unchanged, with the candidate list filtered by the caller (decision 10), plus one optional prop to show each chip's lane name.
- **The move control.** `MoveMenu` is used unchanged, behind a button named `Move <id>`, as on the tile. `requestMove` gains an optional `revision` argument: the tile never passes it, the panel always does (decision 9).
- **The gate confirmation.** `GateConfirm` and its decision names are used unchanged.

### 2. The panel's state

`usePanelCard` holds one state object, changed by a pure reducer in `panel/draft.ts`:

- `phase`: `loading`, `failed` (with the failure, offering `Retry`), `notFound`, `ready` or `gone`.
- `base`: the card as last read, with `body`. Every diff and `revision` is taken from it.
- `draft`: the field values as the person sees them, in form shape (strings for selects and text, a list for dependencies), built from `base` by `valuesFromCard`.
- `saving`: true while a `PATCH` waits.
- `conflict`: after a stale save, the fields where both sides changed, each with the current value.
- `notice`: the panel's current message: changed elsewhere, refused with text, unreachable, file changed by hand, no longer exists, or saved.

Rules:

- **Dirty** means `diff(base, draft)` is not empty. That one function drives `Unsaved changes`, the enabled `Save`, the unsaved question and the PATCH body. There is no separate "touched" flag that could disagree with it.
- **`diff` compares normalized values.**
  - Single-line text is compared after trimming.
  - `Text` is compared after turning CR LF and lone CR into LF on both sides. A browser's text area reports line breaks as LF, so a body stored with CR LF would otherwise look changed on opening (proposal, Remaining assumptions 8).
  - The budget is compared as a number when it parses, and as text otherwise.
  - `Type` and `Duty name` are compared as the one `type` value they make.
  - `depends_on` is compared as an ordered list.
- **The PATCH body** is `{revision: base.revision, actor: "owner"}` plus each differing field in API form: trimmed text, `null` for emptied optional fields, integers for impact and urgency, a number for the budget, `[]` for no dependencies, and `Text` exactly as typed.
- **Size check.** Before sending, `new TextEncoder().encode(JSON.stringify(body)).length` is compared with 1,048,576. Over it, the message goes to `Text`, the only field that can be that large.
- **While `saving`,** the fields are `readOnly` (the selects are disabled), so the draft is exactly what was sent. The request has the client's 10-second timeout.
- **On 200,** `base` and `draft` both become the returned card. `Board` gets the card through a `cardSaved` reducer action, which applies it under the never-go-backwards rule (board design, decision 8) and stamps it as the page's own change.

Why this shape: one `base` and one `draft`, with a pure `diff`, make "nothing typed is lost" checkable in unit tests. Every path that would change `draft` without the person's action is one reducer action, and its tests pin it.

### 3. Stale saves: a three-way merge per field

On 409 with `card`, the reducer calls `rebase(oldBase, draft, current)`, for each editable field:

- the person did not change it (`draft` equals `oldBase`): take `current`;
- the person changed it and `current` equals `oldBase` (only he changed it): keep `draft`;
- the person changed it and `current` equals `draft` (both made the same change): keep it, with nothing to compare;
- otherwise (both changed it differently): keep `draft`, and record `{field, currentValue}` in `conflict`.

Then `base = current`. `Save` sends the diff against the new base, which holds only the person's real changes (spec "Saving again after a stale save"). `Use current <label>` copies `currentValue` into `draft` and drops that entry. Once no entries remain and the diff is empty, the panel is clean.

Body conflicts show the current text in a read-only, scrollable block under `Text`, labelled `Current text`. The control is named `Use current Text`, following the `Use current <label>` pattern.

Rejected:

- Replacing the draft with the current card and listing the person's lost values: that loses typing without his choice.
- An automatic line merge of the text: it is surprising for decisions, and it is the hard part of merging (server design, decision 3).

### 4. How changes reach the board and the open panel

**Stream.** `live/stream.ts` adds a listener for SSE type `card.updated`, and `parseEvent` accepts either kind:

- `card.updated` requires `board`, `card` (id pattern), `lane`, `revision` (integer), `at` and `fields` (a list of strings).
- Malformed data is still dropped.
- The event type in `api/types.ts` becomes a union, `CardMovedEvent | CardUpdatedEvent`.

**Board, on `card.updated` for the shown board:**

- **A known card with a higher revision:** the board reads that one card (`GET .../cards/<id>`), through one coalescer per card id (the existing `createCoalescer`), and applies it with `cardRead`. That sets every list field, under the never-go-backwards rule, and adds the `updated` marker unless the change is the page's own.
- **An unknown card:** the board re-reads the list, as for unknown `card.moved` events today.
- **Other boards:** the waiting index raises the stored revision only. Edits do not change lanes, so badges stay as they are.

**What counts as the page's own edit.** While a `PATCH` for a card is in flight, its id is in `saving`. An event that arrives then is applied without a marker, as an own move is while `pending` (board design, decision 8). After the 200 answer, the revision is already known, so the event is no newer and changes nothing.

**Open panel.** `usePanelCard` subscribes to the board's card state for its id. When the board's revision for that card rises above `base.revision`, whether from a `card.moved`, a `cardRead`, a list read or a reconnect catch-up:

- **Clean panel:** it reads the card (`GET`) and replaces `base` and `draft` (spec "Changes elsewhere without unsaved changes"). If the person starts typing before that answer arrives, the answer only sets the "changed elsewhere" notice, so nothing typed is overwritten.
- **Dirty panel:** it sets the "changed elsewhere" notice and reads nothing into the fields. The next save gets the 409 and the merge of decision 3. One merge path, not two (proposal, Remaining assumptions 12).

**Card gone.** When a list read applied by the board no longer has the card, the panel enters `gone`: fields stay as they are, and `Save` and the move control are disabled.

### 5. The address of an open card

`app/router.ts` gains a route: `{kind: "card", key, id}` for `/^\/boards\/([^/]+)\/cards\/([^/]+)\/?$/`, and `cardPath(key, id)`. Any other path under `/boards/<key>/` stays `other` (`Page not found`). An id that does not match `CARD_ID` still parses as `card`; the panel then shows `Card <id> not found` without a read.

History:

- **Opening from the board** calls `pushPath(cardPath(...))` and records `openedByPush = true` in `App` state.
- **Opening by address** (load, reload, or forward in history) records `openedByPush = false`.
- **Closing by `Close`, Escape or `Discard`** calls `history.back()` when `openedByPush`, so no entry for the card is left ahead of a later back. Otherwise it calls `replacePath(boardPath(key))`. Either way, going back afterwards does not reopen the panel (spec "Back closes the panel").
- **`popstate` to the board path while the panel is open:**
  - clean: the panel closes;
  - dirty: the app pushes the card path again, sets `openedByPush = true`, and shows the unsaved question (spec "Closing with unsaved changes asks first"). After `Discard`, the close runs as above.

The recency list and `kaban.recentBoards` treat a card address as opening its board. The server already answers `/boards/<key>/cards/<id>` with `index.html` (`web-app-serving`, "Page addresses answer index.html"). Ids hold only lowercase letters, digits and a hyphen, so no path the app builds is one the server refuses.

Rejected: a query (`?card=<id>`), because it breaks the app's one-path-per-view rule and the board's path equality in `web-boards`; a hash, for the same reason.

### 6. Dialog semantics, focus and the inert background

The panel is a `<div role="dialog" aria-modal="true" aria-labelledby=... aria-describedby=...>` in `#panel-root`. While it is open, `App` sets the `inert` attribute on `.app` (the top bar, the banner and the board). The Notices region and the status region, rendered by `FeedbackProvider` outside `.app`, stay live and reachable. The result:

- Tab cycles through the panel and any notice's close control, with no focus trap code to maintain.
- Clicks, drags and hover on the board do nothing.
- The `N` handler also checks for an open panel (decision 1), because a key event still reaches `document`.

Rejected: `<dialog>.showModal()`. It makes everything outside the top layer inert, including the Notices and status regions, so a move refused from the panel could not be announced or dismissed, and the existing status-region checks would not find saved announcements.

Focus:

- On open, focus goes to the heading (`<h2 tabindex="-1">`, holding the id and the title). Reading never changes a field by accident.
- On close, `App` focuses the tile (`cardSelector(id)`) if it is rendered, and `New card` otherwise. This runs after `inert` is removed, since focus cannot land in an inert subtree.
- Closing a notice while the panel is open would put focus on a tile in the inert board, which fails. `FeedbackProvider`'s close handler falls back to `#panel-root`'s heading when the target is inside an inert ancestor.

Escape, innermost first:

- a list of suggestions (the picker already stops propagation);
- the move list (`MoveMenu` already stops propagation);
- the gate confirmation (its document listener stops propagation, and the panel's listener ignores events whose `defaultPrevented` is set);
- the unsaved question (Escape means `Keep editing`);
- the panel.

The unsaved question is an in-panel `role="alertdialog"` with `Discard` and `Keep editing`. Focus goes to `Keep editing`, so a stray Enter keeps the draft.

Announcements and names:

- A successful save adds `<id> saved.` to the page's status region (`useFeedback().announce`).
- The panel's own messages sit in one region at the top of the form: `role="status"` for "changed elsewhere" and "saved", `role="alert"` for refusals, failures and "no longer exists".
- Each field's message is linked by `aria-describedby`, and the field gets `aria-invalid="true"`, as in the composer.
- `Use current <label>`, `Remove <id>`, `Move <id>`, `Save`, `Close` and `Retry` are text buttons named by their text.
- The read-only values are a `<dl>`, and the times are `<time dateTime>` elements.

### 7. Opening from the board

- **Click.** `CardTile` gets an `onClick` that ignores clicks whose target is inside a `button`, `a` or `[role=menu]`. The move control, dependency markers and blockers are all buttons. The handler also ignores clicks that end a text selection inside the card. Browsers do not fire `click` after a completed HTML drag, so drags never open the panel.
- **Enter.** The tile's `onKeyDown` maps Enter to `openCard(card.id)` instead of opening `MoveMenu`. The move button stays in the Tab order right after its card, and Enter or Space on it still opens the menu.
- **Description.** The card's description changes its last sentence to: "Enter opens the card. Shift with the left or right arrow moves it to the neighbouring lane, or use its move control."
- **Locked or moving cards.** These still open: reading is never locked.

### 8. The form

The fields, in order: `Title`; `Type` and `Duty name`; `Goal`, `Impact`, `Urgency`; `Source`, `Repo`, `Change`, `External reference`, `AI budget`; `Depends on`; `Text`.

- **Native controls.** These are the composer's controls (board design, decision 19), including the `<datalist>` suggestions for `Goal`, `Repo` and `Source`. There is no `More fields` disclosure: the panel is for reading everything.
- **`AI budget`** is `<input type="text" inputmode="decimal">` with a visible `$` before it, checked against `^[0-9]+(\.[0-9]+)?$` after trimming. A number field was rejected: its value is empty for invalid input, so `-1` and `abc` could not be told from an empty field and given the message.
- **`Text`** is a `<textarea>` with `rows=12` that the person can resize vertically. The panel body scrolls, while the header (id, title, `Close`) and the footer (`Unsaved changes`, `Save`, the move control) stay fixed. So a text of any length scrolls inside its field or the panel, and `Save` and `Close` stay visible.
- **Submitting.** The form is a `<form>` whose `submit` handler calls `preventDefault()` first (board design, decision 20). Enter in a single-line input submits it. A `keydown` handler on the form maps Meta+Enter and Ctrl+Enter to submit from any field, `Text` included.
- **Read-only values** sit in a `<dl>` above the form: `Id`, `Lane`, `Revision`, `Created`, `Updated`. The times show local date and time (`YYYY-MM-DD HH:MM`) with the relative time as a tooltip.

### 9. Moves from the panel

The panel's `Move <id>` opens `MoveMenu`, and choosing a lane calls `requestMove(id, lane, keyboard, base.revision)`. Everything else is the board's existing move path:

- the optimistic display;
- the gate confirmation, which holds the card's revision and closes if it changes;
- the snap-back, the notice and the re-read on refusal.

`client.moveCard` gains an optional `revision` that is added to the body only when given. A 409 is an ordinary refusal there.

After a successful move, the board's card has the new revision and lane. The panel then sets `base = {...base, lane, revision, lane_revision, updated}` from the move response, with the body unchanged, since a move never changes own fields. The draft stays, so a later save is based on the move's revision (spec "Unsaved changes survive a move"). This is the one place where `base` moves forward without a read, and it is safe because a move changes no field the draft holds.

### 10. Dependencies

`Depends on` passes the picker a candidate list: the shown board's cards, minus the card itself, minus every card from which the edited card can be reached by following `depends_on` (a walk over the board's cards, linear in cards and edges). Picking such a card would make a cycle, which the server refuses. Chips show the id and the lane name from `view.laneOf(id)`, `unknown lane` when the card is not held, and `unreadable dependency` for an entry that is not an id. If the person leaves such an entry and saves `depends_on`, the server refuses it with 400 and the panel shows the refusal; removing it is one click.

### 11. Content security policy

Nothing new is needed from the policy (board design, decision 20):

- The text is rendered only as the value of a `<textarea>` and as text nodes, never as HTML. Lint already forbids `dangerouslySetInnerHTML`. That is also what keeps `<img>` in a body from loading.
- The panel's size and position come from CSS classes and a `data-density` attribute.
- No `style` attributes. The textarea's resize is CSS.
- The form never submits natively.
- The portal root is a plain `<div>` in `index.html`, which `check:dist` accepts.
- No new file types are added to `dist/`.

### 12. API types and the contract test

`api/types.ts` gains:

- `CardDetail` (the list fields plus `body`);
- `CardEdit` (all own fields optional, `revision` and `actor`);
- the optional `revision` in `CardMove`;
- `CardUpdatedEvent`.

`lane_revision` is read as optional and not required by the card shape check, so an old server cannot make every card malformed; the panel does not use it.

`client.ts` gains `getCard(board, id)` and `editCard(board, id, body)`. `editCard` has one more failure kind, `{kind: "conflict", error, card: CardDetail | null}` for 409: `card` when the body holds a valid card, `null` otherwise (the hand-edit refusal). `request` accepts `PATCH` and sets `Content-Type` as for POST.

The OpenAPI snapshot is refreshed with `npm run api:snapshot` from a server running `add-card-read-and-edit`. The contract test then also checks the `PATCH` request body (its property names and JSON types, and that `revision` and `actor` are required), the move body's optional `revision`, and that both new paths exist.

### 13. Narrow windows and the look

- At 1440 pixels the panel is a 480-pixel column on the right, below the top bar, over the board, following the mock-up's drawer (`design/board-mockup/index.html`, the "detail" demo), without its "Later" placeholders and dashed border.
- Below 760 pixels it takes the full width with a 12-pixel margin.
- From 600 pixels everything fits without sideways scrolling: field rows stack into one column, and long values wrap (`overflow-wrap: anywhere`).
- Both themes use the existing tokens. Any new colour pair is added to `scripts/check-contrast.mjs`.

### 14. No new dependencies

None are added. A dialog or focus-trap library (for example, the one in React Aria) was rejected: the `inert` attribute plus `role="dialog"` covers modality in both test browsers, with a few lines of code.

### 15. Quality gate

From `web/`, each must exit 0, in this order (`npm run check` runs them all):

```
npm ci
npm run typecheck
npm run lint
npm run format:check
npm test
npm run build
npm run check:contrast
```

`npm run build` includes `npm run check:dist`. No dependency changes, so `npm approve-scripts --allow-scripts-pending` and `npm audit signatures` are not needed, but running them is harmless.

### 16. Deliberately simple in this slice

- No draft is saved anywhere: a reload loses it (proposal, Remaining assumptions 15).
- No merge inside the text, only whole-field comparison.
- A change elsewhere during editing is only reported; the merge waits for the save.
- One panel at a time, and only for the shown board.
- Fields are read-only while a save waits (at most 10 seconds).
- The tile follows other clients' edits by reading the one card; there is no event replay.

## Risks / Trade-offs

- [Enter on a card used to open its move menu (as built, not as specified). An existing black-box check may press Enter on a card to reach the menu.] → The verifier should look for such checks before the build. The move control is still one Tab away, and the description says how to use it.
- [A reload or closing the window with unsaved changes loses them without asking.] → Browser dialogs are ruled out for the WebView, and nothing is saved without `Save`. Keeping drafts in `sessionStorage` per card is a small later change if it bites.
- [The inert background depends on the `inert` attribute.] → It is supported in current Chromium and WebKit, the two test browsers. A unit test checks the attribute, and the Tab scenario checks the effect.
- [A text with CR LF line breaks is saved with LF once edited.] → Only when the person edits the text; untouched texts are never sent.
- [A card stays unsaveable after a hand edit of its file until the server restarts.] → The panel shows the server's message and keeps the draft, so the person can copy it. Picking up hand edits is the server's own later change.
- [A move from the panel is refused when anything on the card changed, even only its text.] → Intended: a gate decision should be made on the card as it is. The notice says so, and the person retries after reading.
- [Reading one card per `card.updated` event costs a request per edit.] → Edits come at the factory's rate of tens per minute, and the per-card coalescer bounds bursts to one request in flight and one queued per card.
- [`fields` in `card.updated` is not used.] → The panel re-reads the card anyway; using `fields` to skip reads is an optimisation for later.
- [This change cannot be checked before `add-card-read-and-edit` is built.] → Build order: the server change first, then the snapshot refresh (task 1.1), then the rest.

## Migration Plan

None: there is no data, and the server is unchanged. Rolling back is reverting `web/` to the previous build. The server change it relies on stays compatible with the previous board.
