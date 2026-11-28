# Tasks

The black-box checks are written by a separate verifier from the delta specs. The builder does not write or edit them. "The quality gate" is the commands of `design.md`, decision 15, run from `web/`, all exiting 0. Build this change only after `add-card-read-and-edit` is built and archived.

## 1. API layer

- [x] 1.1 With a server running `add-card-read-and-edit`, refresh `src/api/openapi.snapshot.json` with `npm run api:snapshot`; verify the snapshot lists `GET` and `PATCH` on `/api/v1/boards/{board}/cards/{id}` and `revision` in the move body
- [x] 1.2 Add `CardDetail`, `CardEdit`, the optional `revision` of `CardMove` and `CardUpdatedEvent` to `src/api/types.ts`, with `lane_revision` optional and not required by the card shape check (design decision 12); verify the contract test checks the `PATCH` body's properties, JSON types and required `revision` and `actor`, the move's optional `revision`, and both paths
- [x] 1.3 Add `getCard` and `editCard` to `src/api/client.ts`, `PATCH` in `request` with the JSON content type, the `conflict` failure kind (with `card` or `null`), and an optional `revision` on `moveCard` that is sent only when given; verify client unit tests for 200, 404, 409 with and without a card, 400, 500 without JSON, 502, a broken success body and the 10-second timeout, and that a move without `revision` sends exactly `{"lane", "actor"}`
- [x] 1.4 Add `bodyProblem` to `src/api/text.ts` (tabs, LF and CR allowed; other control characters and unpaired surrogates refused), and move the title and duty-name checks out of `compose/build.ts` into shared functions; verify unit tests for each message, and that every existing composer test still passes

## 2. Address

- [x] 2.1 Add the `card` route and `cardPath` to `src/app/router.ts` (design decision 5), keeping every other path under `/boards/<key>/` as `other`; verify router unit tests for `/boards/alpha/cards/task-0001`, a trailing slash, a non-id such as `nonsense`, and `/boards/alpha/settings`
- [x] 2.2 In `App`, keep `openCardId` and `openedByPush`, push on opening from the board, use `history.back()` or `replacePath` on closing, handle `popstate` (closing when clean, re-pushing and asking when dirty), and count a card address as opening its board in the recency list; verify component tests for "The open card is in the address", "Back closes the panel" and "A card address opens its board"

## 3. Draft model

- [x] 3.1 Write `src/panel/draft.ts`: `valuesFromCard`, `diff` with the normalisation of design decision 2 (trimmed text, LF line breaks, numeric budget, combined type), and `patchBody` in API form; verify unit tests for "Values in a save", "Only the changed field is sent", "Text left alone is not sent" and clearing to `null` and `[]`
- [x] 3.2 Add the checks (the messages of "Checks of single-line fields" and "Checks of the text and the budget") and the 1,048,576-byte size check measured on the encoded body; verify unit tests for each message, a body just under and just over the limit, and accents and emoji counted as their UTF-8 bytes
- [x] 3.3 Add `rebase` (the three-way merge of design decision 3) and the panel reducer (phases, `saving`, `conflict`, `notice`, move-forward after a successful move); verify unit tests for each merge case, "Use current" clearing a conflict, a re-read answer arriving after typing started (draft untouched), and that no action other than the person's edits, `Use current` or `Discard` changes a dirty draft

## 4. Live edits on the board

- [x] 4.1 Listen to SSE type `card.updated` in `src/live/stream.ts`, and parse both kinds defensively in `parseEvent`; verify stream unit tests for a valid `card.updated`, one with a bad id or no `fields` (dropped), and that `card.moved` handling is unchanged
- [x] 4.2 In `Board`, read one card per `card.updated` event of the shown board with a higher revision through a per-card coalescer, apply it with a `cardRead` action (never going backwards, marked `updated` unless it is the page's own save), re-read the list for an unknown card, and only raise revisions in the waiting index for other boards; verify reducer and component tests for "Edits made elsewhere", including a burst of 10 edits of one card causing at most two reads
- [x] 4.3 Add the `cardSaved` action that applies a save's response to the board at once and marks the card as the page's own while its save is in flight; verify tests for "The board follows a save" and "Own save is not marked", including an event that arrives before the `PATCH` answer

## 5. The panel

- [x] 5.1 Build `CardPanel` as a `role="dialog"` with `aria-modal` in a portal root after `.app`, set `inert` on `.app` while it is open, focus its heading on opening, and give focus back to the tile or `New card` on closing (design decision 6); verify component tests for "The panel is a modal dialog" and "Focus when the panel opens and closes", and that the `index.html` portal root passes `check:dist`
- [x] 5.2 Add reading in `usePanelCard`: the `Loading` state, `Card <id> not found` for 404 and for a non-id (with no request), `Could not reach the Kaban server` or the `error` text with `Retry`; verify component tests for "Reading the card", "Card not found" and "Card read fails"
- [x] 5.3 Render the read-only values and the editable fields with the shared `Row`, the composer's controls and `<datalist>` suggestions, `AI budget` as text with `inputmode="decimal"`, and `Text` as a text area holding the body as plain text; verify component tests for "Read-only values", "Editable fields", "The text is plain text" (including markup that stays text) and "Long text" with a 200,000-character body
- [x] 5.4 Add saving: `Save`, Enter in single-line fields, Command or Control with Enter in any field, messages at the field with `aria-invalid` and focus on the first problem, `Unsaved changes`, the read-only `Saving` state, `Saved`, and the status entry `<id> saved.`; verify component tests for "Save request", "Problems at the field", "Unsaved changes are shown", "While a save waits" and "Saved"
- [x] 5.5 Add the outcomes of a save: the stale-save merge with `changed elsewhere`, the current values beside the draft, `Use current <label>` and `Current text`; the hand-edit refusal; other refusals and 404; and no answer; verify component tests for each requirement from "A stale save keeps the draft" to "Save without an answer"
- [x] 5.6 Add closing: `Close`, Escape innermost first, and the in-panel unsaved question with `Discard` and `Keep editing` (focus on `Keep editing`, Escape keeps editing); verify component tests for "Close the panel" and "Closing with unsaved changes asks first", including that no `window.confirm` is called
- [x] 5.7 Follow changes elsewhere: re-read when clean, the `changed elsewhere` notice when dirty, `gone` when a list read lacks the card, and `Save` and the move control disabled while the connection is not live, with `until the connection is back`; verify component tests for the four requirements "Saving waits for the connection", "Changes elsewhere without unsaved changes", "Changes elsewhere while editing" and "Card gone while open"
- [x] 5.8 Add the panel's move control (`MoveMenu` behind `Move <id>`), passing the base revision to `requestMove`, with the gate confirmation rendered above the panel and `base` moved forward after a successful move; verify component tests for "Move from the panel" and "Unsaved changes survive a move", including a 409 refusal shown as a notice with the fields kept
- [x] 5.9 Add `Depends on` with the candidate filter (no self, no already picked, no card that would close a cycle) and chips showing each dependency's lane; verify component tests for "Dependencies in the panel", including a three-card chain

## 6. Board integration

- [x] 6.1 In `CardTile`, open the panel on a click outside the card's own controls (not after a text selection) and on Enter, keep the move button opening its menu, and change the description to say that Enter opens the card; verify component tests for "Open a card with a click", "Open a card with the keyboard" and the changed "Card description for assistive technology", and update the existing keyboard tests that pressed Enter on a card for the menu
- [x] 6.2 Make the global `N` handler ignore key presses while a panel is open, and make closing a notice fall back to the panel's heading when its card is inside the inert board; verify component tests for "N while a card panel is open" and for closing a notice about a move refused from the panel

## 7. Look and narrow windows

- [x] 7.1 Style the panel after the mock-up's drawer, without its placeholders: a 480-pixel column at wide windows, full width below 760 pixels, one column of fields and wrapped values from 600 pixels, a fixed header and footer with a scrolling body, both themes and both densities; verify by eye in the preview at 1440, 900 and 600 pixels in light and dark, and that `npm run check:contrast` passes with any new colour pair added

## 8. Documentation and integration

- [x] 8.1 Update `README.md` (status line and the web app section) to say that a card opens in a panel from the board, at `/boards/<key>/cards/<id>`, and that the board needs a server with `add-card-read-and-edit`; verify the text matches the build
- [x] 8.2 Run the quality gate; verify all seven commands exit 0
- [x] 8.3 With a real server and the built app on the preview server, open a card, read a long text, edit and save, force a stale save by editing the same card with `curl` meanwhile, change a card file by hand and save, and move a card out of `Approve` from the panel, in a Chromium-based browser and in a WebKit-based one; verify each behaves as specified and the browser console shows no content security policy violation

## Workflow follow-up

- The verifier writes the black-box checks from the six delta specs, and looks first for existing checks that press Enter on a card to open its move menu (design, Risks).
- Archive the change once the owner has accepted the checks' results.
