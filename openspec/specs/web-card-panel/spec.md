# web-card-panel Specification

## Purpose

Lets the owner open any card of the shown board in a panel over the board, read all of it including its text, change its fields and save, with no edit of his silently lost and no save silently overwriting a change made elsewhere. In the scenarios, "the panel" is the card panel, `<a>`, `<b>` and `<c>` are cards of board `alpha` shown on `/boards/alpha`, the live connection is up, and "the API answers the next ..." means the checker intercepts that request, as in the other web specs.

## Requirements

### Requirement: Open a card with a click
Clicking a card on the board anywhere except on one of its own controls (its move control, a dependency marker or a blocker) SHALL open the panel for that card when it is closed, close the panel when that same card is already open, or switch the open panel directly to the newly clicked card when a different card is open. Dragging a card SHALL NOT open, close, or switch the panel.

#### Scenario: Click opens the panel
- **GIVEN** card `<a>` titled `Pick a store` is in `Inbox`
- **WHEN** the user clicks the title of `<a>`
- **THEN** a dialog whose accessible name starts with `<a>` and contains `Pick a store` is shown
- **AND** `<a>`'s tile is marked open

#### Scenario: Clicking the open card again hides the panel
- **GIVEN** the panel for `<a>` is open with no unsaved changes
- **WHEN** the user clicks `<a>` again on the board
- **THEN** the dialog is gone, the path is `/boards/alpha`, and focus returns to `<a>`

#### Scenario: Clicking a different card switches the panel directly
- **GIVEN** the panel for `<a>` is open with no unsaved changes and card `<b>` is shown on the board
- **WHEN** the user clicks `<b>`
- **THEN** the dialog for `<a>` is gone, a dialog whose accessible name starts with `<b>` is shown, the path is `/boards/alpha/cards/<b>`, and focus moves to `<b>`'s panel heading

#### Scenario: Click on the move control does not open the panel
- **GIVEN** card `<a>` is in `Inbox`
- **WHEN** the user clicks `<a>`'s control `Move <a>`
- **THEN** the move control's list of lanes is shown and no dialog for `<a>` is shown

#### Scenario: Dragging does not open the panel
- **GIVEN** card `<a>` is in `Inbox`
- **WHEN** the user drags `<a>` onto lane `Propose`
- **THEN** `<a>` is moved as in `web-card-moves` and no dialog for `<a>` is shown

### Requirement: Open a card with the keyboard
With keyboard focus on a card, Enter SHALL open the panel for that card when it is closed, close the panel when that same card is already open, or switch the panel to that card when a different card is open. The card's move control SHALL still open its list of lanes with the keyboard.

#### Scenario: Enter opens the panel
- **GIVEN** card `<a>` has keyboard focus
- **WHEN** the user presses Enter
- **THEN** a dialog whose accessible name starts with `<a>` is shown

#### Scenario: Enter on the open card closes the panel
- **GIVEN** the panel for `<a>` is open with no unsaved changes and card `<a>` has keyboard focus
- **WHEN** the user presses Enter
- **THEN** the dialog is gone and `<a>` keeps keyboard focus

#### Scenario: The move control still works by keyboard
- **GIVEN** card `<a>`'s control `Move <a>` has keyboard focus
- **WHEN** the user presses Enter
- **THEN** the list of lanes is shown and no dialog for `<a>` is shown

### Requirement: The panel is a non-modal side panel
The panel SHALL be exposed as a non-modal dialog (`role="dialog"`, without `aria-modal="true"`) whose accessible name starts with the card's id followed by its title. While it is open, the top bar, the lanes, their cards, the Notices region, and the status region SHALL remain interactive and reachable with Tab (not marked `inert`). Single-key shortcuts `N` (new card) and `/` (search focus) SHALL stay suppressed while a card panel is open. Shell modal dialogs (`AccessTokenDialog` and `WorkflowModal`) SHALL still mark both the app shell and the card panel `inert` while open.

#### Scenario: Board and panel stay interactive together
- **GIVEN** the panel for `<a>` is open and card `<b>` is shown on the board
- **WHEN** the user inspects the page and presses `N`
- **THEN** the dialog for `<a>` does not have `aria-modal="true"`, the app shell is not `inert`, and no composer opens
- **AND** clicking `<b>` replaces `<a>`'s panel with `<b>`'s panel

#### Scenario: Tab reaches controls across the panel and the board
- **GIVEN** the panel for `<a>` is open
- **WHEN** the user moves focus with Tab
- **THEN** every control of the panel is reachable and keyboard focus is not trapped inside the panel

### Requirement: Focus when the panel opens and closes
On opening or switching to another card, keyboard focus SHALL move to the panel's heading. When the panel closes, focus SHALL return to the closed card's tile if the board shows it, and otherwise to the control `New card`.

#### Scenario: Focus on opening
- **GIVEN** card `<a>` has keyboard focus
- **WHEN** the user presses Enter
- **THEN** keyboard focus is on the dialog's heading, which contains `<a>`

#### Scenario: Focus returns to the card
- **GIVEN** the user opened the panel for `<a>` with Enter
- **WHEN** the user presses Escape
- **THEN** the dialog is gone and `<a>` on the board has keyboard focus

#### Scenario: Card not shown on the board
- **GIVEN** card `<d>` is in `archive`, the Archive rail is closed, and the user opens `/boards/alpha/cards/<d>`
- **WHEN** the user activates `Close`
- **THEN** the control `New card` has keyboard focus

### Requirement: The open card is in the address
While the panel is open, the path SHALL be `/boards/<key>/cards/<id>`, opening the panel from the board SHALL add one history entry, and switching directly from one open card to another SHALL replace that entry without adding another. Opening or reloading that path SHALL show board `<key>` with the panel open for card `<id>`. When board `<key>` does not exist, the page SHALL show `Board <key> not found` as for an unknown board, and no panel.

#### Scenario: Path of an open card
- **GIVEN** the user is on `/boards/alpha`
- **WHEN** the user clicks card `<a>`
- **THEN** the path is `/boards/alpha/cards/<a>`

#### Scenario: Reload keeps the card open
- **GIVEN** the panel for `<a>` is open
- **WHEN** the user reloads the page
- **THEN** the page shows board `alpha` and a dialog whose accessible name starts with `<a>`

#### Scenario: Opened by its address
- **GIVEN** this browser has never opened the app
- **WHEN** the user opens `/boards/alpha/cards/<a>`
- **THEN** the page shows board `alpha`'s lanes behind a dialog whose accessible name starts with `<a>`
- **AND** the API receives `GET /api/v1/boards/alpha/cards/<a>`

#### Scenario: Card address on an unknown board
- **GIVEN** no board `nosuch` exists
- **WHEN** the user opens `/boards/nosuch/cards/task-0001`
- **THEN** the page shows `Board nosuch not found`, no lane and no dialog

### Requirement: Back closes the panel
Going back in the browser history while the panel is open and holds no unsaved changes SHALL close it and show `/boards/<key>`, even after switching between multiple cards. Closing the panel in any way (re-clicking the open card, `Close`, Escape, or Back) SHALL leave no history entry that opens it or any previously switched card again: going back afterwards SHALL NOT show a panel.

#### Scenario: Back closes the panel
- **GIVEN** the user is on `/boards/alpha` and opened the panel for `<a>` with a click
- **WHEN** the user goes back in the browser history
- **THEN** no dialog is shown and the path is `/boards/alpha`

#### Scenario: Back after switching cards returns directly to the board
- **GIVEN** the user is on `/boards/alpha`, clicked `<a>`, and then clicked `<b>`
- **WHEN** the user goes back in the browser history
- **THEN** no dialog is shown and the path is `/boards/alpha`

#### Scenario: Back after closing does not reopen
- **GIVEN** the user is on `/boards/alpha`, opened the panel for `<a>` with a click and closed it with `Close`
- **WHEN** the user goes back in the browser history
- **THEN** no dialog for `<a>` is shown

### Requirement: Close the panel
The panel SHALL have a control named `Close`. `Close`, re-clicking the open card, and Escape (whether focus is inside the panel, on the board, or in the Notices region) SHALL close the panel without sending any request while it holds no unsaved changes. Escape SHALL first close whatever higher-priority overlay or popup is open (shell modals, gate confirmation, move control menu, suggestion list, search input text, or unsaved-changes confirmation) and only then the panel.

#### Scenario: Close without changes
- **GIVEN** the panel for `<a>` is open and nothing was changed
- **WHEN** the user activates `Close`
- **THEN** the dialog is gone, the path is `/boards/alpha`, and the API received no `PATCH`

#### Scenario: Escape closes an open list first
- **GIVEN** the panel for `<a>` is open and the suggestion list of `Depends on` is shown
- **WHEN** the user presses Escape once
- **THEN** the suggestion list is gone and the dialog is still shown
- **AND** after a second Escape the dialog is gone

### Requirement: Closing with unsaved changes asks first
Closing or switching away from the panel by `Close`, Escape, going back, clicking the open card again, clicking a different card, or navigating to another board or Overview while it holds unsaved changes SHALL instead show, within the page, a question containing `unsaved changes` with the controls `Discard` and `Keep editing`. `Discard` SHALL discard the edits without sending anything and complete the requested close or switch. `Keep editing`, or Escape, SHALL keep the current panel open with every field as typed and the card's path.

#### Scenario: Close asks in the page
- **GIVEN** the panel for `<a>` is open and the user typed `Draft` into `Goal`
- **WHEN** the user activates `Close`
- **THEN** the page shows text containing `unsaved changes` and controls `Discard` and `Keep editing`, and no browser dialog opens

#### Scenario: Switching cards with unsaved changes asks first
- **GIVEN** the panel for `<a>` is open and the user typed `Draft` into `Goal`
- **WHEN** the user clicks card `<b>`
- **THEN** the page shows text containing `unsaved changes` and `<b>` with controls `Discard` and `Keep editing`, and `<a>` remains open
- **AND** activating `Discard` closes `<a>` without sending a `PATCH` and opens the panel for `<b>` at `/boards/alpha/cards/<b>`

#### Scenario: Keep editing
- **GIVEN** the question about unsaved changes is shown for `<a>` after the user typed `Draft` into `Goal`
- **WHEN** the user activates `Keep editing`
- **THEN** the question is gone, the dialog for `<a>` is shown and `Goal` contains `Draft`

#### Scenario: Discard
- **GIVEN** the question about unsaved changes is shown for `<a>`
- **WHEN** the user activates `Discard`
- **THEN** the dialog is gone, the path is `/boards/alpha`, and the API received no `PATCH`

#### Scenario: Back with unsaved changes asks
- **GIVEN** the user opened the panel for `<a>` with a click and typed `Draft` into `Goal`
- **WHEN** the user goes back in the browser history
- **THEN** the question about unsaved changes is shown, the path is `/boards/alpha/cards/<a>`, and `Goal` contains `Draft`

### Requirement: Unsaved changes are shown
While any field differs from the card the panel last read, the panel SHALL show the text `Unsaved changes` and `Save` SHALL be enabled. While no field differs, it SHALL NOT show that text and `Save` SHALL be disabled.

#### Scenario: Nothing to save
- **GIVEN** the panel for `<a>` has loaded
- **WHEN** the user has changed nothing
- **THEN** `Save` is disabled and the panel does not show `Unsaved changes`

#### Scenario: A change enables Save
- **GIVEN** the panel for `<a>` has loaded with title `Pick a store`
- **WHEN** the user types ` now` at the end of `Title`
- **THEN** the panel shows `Unsaved changes` and `Save` is enabled
- **AND** after the user removes ` now` again, `Save` is disabled and `Unsaved changes` is not shown

### Requirement: Reading the card
Opening the panel SHALL send `GET /api/v1/boards/<key>/cards/<id>`. Until it answers, the panel SHALL show the card's id, text containing `Loading` and no fields.

#### Scenario: Slow read
- **GIVEN** the API takes 3 seconds to answer the next `GET /api/v1/boards/alpha/cards/<a>`
- **WHEN** the user opens the panel for `<a>`
- **THEN** within 0.5 seconds the dialog shows `<a>` and `Loading`, and no field named `Title`
- **AND** after the answer it shows `Title` with `<a>`'s title and no longer shows `Loading`

### Requirement: Card not found
When the read answers 404, or the id in the address does not match `^[a-z]{4}-[0-9]{4,}$` (then no read is sent), the panel SHALL show `Card <id> not found`, no fields, and `Close`.

#### Scenario: No such card
- **GIVEN** board `alpha` has no card `task-9999`
- **WHEN** the user opens `/boards/alpha/cards/task-9999`
- **THEN** the dialog shows `Card task-9999 not found`, no field named `Title`, and the control `Close`

#### Scenario: Not a card id
- **WHEN** the user opens `/boards/alpha/cards/nonsense`
- **THEN** the dialog shows `Card nonsense not found`
- **AND** the API receives no `GET /api/v1/boards/alpha/cards/nonsense`

### Requirement: Card read fails
When the read gets no usable answer (as defined for moves in `web-card-moves`), the panel SHALL show `Could not reach the Kaban server`. When it is refused with another status, the panel SHALL show the API's `error` text. In both cases it SHALL show no fields and a control named `Retry`, which reads the card again.

#### Scenario: Server unreachable on reading
- **GIVEN** the API refuses connections for the next `GET /api/v1/boards/alpha/cards/<a>`
- **WHEN** the user opens the panel for `<a>`
- **THEN** the dialog shows `Could not reach the Kaban server` and a control `Retry`, and no field named `Title`

#### Scenario: Read refused
- **GIVEN** the API answers the next `GET /api/v1/boards/alpha/cards/<a>` with 500 and `{"error": "store failed"}`
- **WHEN** the user opens the panel for `<a>`
- **THEN** the dialog shows `store failed` and a control `Retry`

#### Scenario: Retry reads again
- **GIVEN** the dialog for `<a>` shows `Could not reach the Kaban server` and the API now answers normally
- **WHEN** the user activates `Retry`
- **THEN** the API receives another `GET /api/v1/boards/alpha/cards/<a>` and the dialog shows `Title` with `<a>`'s title

### Requirement: Read-only values
The panel SHALL show the card's `Id`, `Lane` (the lane's name), `Revision`, `Created` and `Updated`, each labelled with that name and not editable. `Created` and `Updated` SHALL show a date and a time, and SHALL carry the API's timestamp as their machine-readable value.

#### Scenario: Read-only values of a card
- **GIVEN** card `<c>` is in `needs-input` at revision 3
- **WHEN** the user opens the panel for `<c>`
- **THEN** the dialog shows `Id` with `<c>`, `Lane` with `Needs input` and `Revision` with `3`, none of them in an editable field
- **AND** its `Created` and `Updated` times carry machine-readable values equal to the API's `created` and `updated`

### Requirement: Editable fields
The panel SHALL show the fields `Title`, `Type` (none, `change`, `note` or `duty`, with `Duty name` for `duty`), `Goal`, `Impact` and `Urgency` (each none, 1, 2 or 3), `Source`, `Repo`, `Change`, `Depends on`, `AI budget`, `External reference` and `Text`, each named by its label and holding the card's current value, or empty or none when unset.

#### Scenario: Every field holds its value
- **GIVEN** card `<c>` has `title` `Export times out`, `type` `duty:triage`, `goal` `g1`, `impact` 2, `urgency` 3, `source` `chat`, `repo` `someone/kaban`, `change` `add-web-board`, `depends_on` `["<a>"]`, `ai_budget_usd` 2.5, `external_ref` `ABC-123` and `body` `Steps`
- **WHEN** the user opens the panel for `<c>`
- **THEN** `Title` holds `Export times out`, `Type` `duty`, `Duty name` `triage`, `Goal` `g1`, `Impact` `2`, `Urgency` `3`, `Source` `chat`, `Repo` `someone/kaban`, `Change` `add-web-board`, `AI budget` `2.5`, `External reference` `ABC-123` and `Text` `Steps`
- **AND** `Depends on` shows `<a>` as picked

#### Scenario: Unset fields are empty
- **GIVEN** card `<a>` was created with only the title `Plain`
- **WHEN** the user opens the panel for `<a>`
- **THEN** `Type`, `Impact` and `Urgency` are none, no field named `Duty name` is shown, `Goal`, `Source`, `Repo`, `Change`, `AI budget`, `External reference` and `Text` are empty, and `Depends on` shows no picked card

### Requirement: The text is plain text
`Text` SHALL hold the card's `body` exactly as the API returns it, line breaks included, as plain text. Markdown and markup in it SHALL NOT be rendered or interpreted.

#### Scenario: Line breaks are kept
- **GIVEN** card `<a>` has `body` `Steps:\n1. Look\n\n2. Decide`
- **WHEN** the user opens the panel for `<a>`
- **THEN** the value of `Text` is exactly `Steps:\n1. Look\n\n2. Decide`

#### Scenario: Markup is shown as text
- **GIVEN** card `<a>` has `body` `**Decision** <img src="/x.png"> [link](http://example.com)`
- **WHEN** the user opens the panel for `<a>`
- **THEN** the value of `Text` is exactly that body, the dialog contains no image and no link, and the page requests no `/x.png`

### Requirement: Long text
A `Text` of any length the API returns SHALL be shown in full and scroll within the panel, with `Save` and `Close` staying visible.

#### Scenario: Very long text
- **GIVEN** card `<a>` has a `body` of 2,000 lines, the last of which is `The end`, 200,000 characters in all
- **WHEN** the user opens the panel for `<a>` in a window 1440 by 900 pixels and scrolls `Text` to its end
- **THEN** `The end` is within the visible area, the value of `Text` equals the body, and `Save` and `Close` are within the visible area

### Requirement: Problems at the field
When a field fails a check before saving, the panel SHALL send nothing, show the field's message next to it, expose the field as invalid with the message in its accessible description, and move keyboard focus to the first such field.

#### Scenario: Blank title
- **GIVEN** the panel for `<a>` has loaded
- **WHEN** the user replaces `Title` with three spaces and activates `Save`
- **THEN** `Title` is exposed as invalid, its accessible description contains `A title is required.`, it has keyboard focus, and the API receives no `PATCH`

### Requirement: Checks of single-line fields
`Title` SHALL NOT be empty or only whitespace (`A title is required.`). `Duty name` SHALL NOT be empty (`A duty needs a name.`) or contain whitespace (`A duty name cannot contain spaces.`). No single-line field SHALL contain a control character or a line or paragraph separator (`Contains a control character or a line break, which cannot be sent.`) or a broken character (`Contains a broken character, which cannot be sent.`).

#### Scenario: Tab pasted into a single-line field
- **GIVEN** the panel for `<a>` has loaded
- **WHEN** the user pastes `ABC` followed by a tab character and `123` into `External reference` and activates `Save`
- **THEN** `External reference` shows `Contains a control character or a line break, which cannot be sent.` and the API receives no `PATCH`

#### Scenario: Duty name with a space
- **GIVEN** the panel for `<a>` has loaded
- **WHEN** the user chooses type `duty`, enters `night check` as `Duty name` and activates `Save`
- **THEN** `Duty name` shows `A duty name cannot contain spaces.` and the API receives no `PATCH`

### Requirement: Checks of the text and the budget
`Text` SHALL accept tabs and line breaks, and SHALL NOT contain any other control character (`Contains a control character, which cannot be sent.`) or a broken character (`Contains a broken character, which cannot be sent.`). `AI budget` SHALL be empty, or digits with at most one decimal point, meaning US dollars (`Enter an amount of 0 or more, or leave it empty.`).

#### Scenario: Control character in the text
- **GIVEN** the panel for `<a>` has loaded
- **WHEN** the user pastes `Ring` followed by U+0007 into `Text` and activates `Save`
- **THEN** `Text` shows `Contains a control character, which cannot be sent.` and the API receives no `PATCH`

#### Scenario: Negative budget
- **GIVEN** the panel for `<a>` has loaded
- **WHEN** the user enters `-1` into `AI budget` and activates `Save`
- **THEN** `AI budget` shows `Enter an amount of 0 or more, or leave it empty.` and the API receives no `PATCH`

### Requirement: Edit size limit
When the edit as sent would be larger than 1,048,576 bytes, the panel SHALL send nothing and show at `Text` the message `Too long to save: a card edit can be at most 1 MB.`

#### Scenario: Text over the limit
- **GIVEN** the panel for `<a>` has loaded
- **WHEN** the user pastes 1,100,000 characters `a` into `Text` and activates `Save`
- **THEN** `Text` shows `Too long to save: a card edit can be at most 1 MB.` and the API receives no `PATCH`

### Requirement: Save request
Activating `Save`, pressing Enter in a single-line text field, or pressing Command or Control with Enter in any field SHALL send one `PATCH /api/v1/boards/<key>/cards/<id>` with `revision` set to the revision the panel last read, `actor` `"owner"`, and exactly the fields whose value differs from that card. Enter in `Text` SHALL start a new line.

#### Scenario: Only the changed field is sent
- **GIVEN** card `<a>` is at revision 1 with title `Pick a store`, goal `g1` and body `Steps`, and its panel has loaded
- **WHEN** the user replaces `Title` with `Pick the store` and activates `Save`
- **THEN** the API receives exactly one `PATCH /api/v1/boards/alpha/cards/<a>` with body `{"revision": 1, "actor": "owner", "title": "Pick the store"}` (key order aside)

#### Scenario: Control and Enter in the text
- **GIVEN** card `<a>` is at revision 1 with an empty body, and its panel has loaded
- **WHEN** the user types `Yes` into `Text`, presses Enter, types `Go ahead`, and presses Control with Enter
- **THEN** the API receives one `PATCH` with body `{"revision": 1, "actor": "owner", "body": "Yes\nGo ahead"}` (key order aside)

#### Scenario: Text left alone is not sent
- **GIVEN** card `<a>` at revision 1 has `body` `one\r\ntwo`, and its panel has loaded
- **WHEN** the user replaces `Goal` with `g2` and activates `Save`
- **THEN** the `PATCH` body is `{"revision": 1, "actor": "owner", "goal": "g2"}` (key order aside), with no `body` key

### Requirement: Values in a save
In a save, single-line text SHALL be trimmed of leading and trailing whitespace and `Text` sent as typed. An optional field emptied or set to none SHALL be sent as `null`. `impact` and `urgency` SHALL be JSON integers, `type` `change`, `note` or `duty:<name>`, `ai_budget_usd` a JSON number, and `depends_on` the whole list in order, `[]` when emptied.

#### Scenario: Clearing fields
- **GIVEN** card `<c>` at revision 2 has `goal` `g1`, `impact` 2 and `type` `note`, and its panel has loaded
- **WHEN** the user empties `Goal`, sets `Impact` and `Type` to none, and activates `Save`
- **THEN** the `PATCH` body is `{"revision": 2, "actor": "owner", "goal": null, "impact": null, "type": null}` (key order aside)

#### Scenario: Every field changed
- **GIVEN** card `<a>` and card `<c>` at revision 1 with only the title `Old` are on `alpha`, and the panel for `<c>` has loaded
- **WHEN** the user enters title `  New  `, type `duty` with name `triage`, goal `g2`, impact 2, urgency 3, source `chat`, repo `ledger-sync`, change `add-x`, picks `<a>` in `Depends on`, enters AI budget `2.5`, external reference `ABC-1` and text `Why\nnow`, and activates `Save`
- **THEN** the `PATCH` body is `{"revision": 1, "actor": "owner", "title": "New", "type": "duty:triage", "goal": "g2", "impact": 2, "urgency": 3, "source": "chat", "repo": "ledger-sync", "change": "add-x", "depends_on": ["<a>"], "ai_budget_usd": 2.5, "external_ref": "ABC-1", "body": "Why\nnow"}` (key order aside)

### Requirement: While a save waits
While a save waits for its answer, `Save` SHALL be disabled and read `Saving`, the fields SHALL NOT accept changes, and no second save SHALL be sent.

#### Scenario: Slow save
- **GIVEN** the API takes 3 seconds to answer the next `PATCH`, and the user changed `Goal` in the panel for `<a>`
- **WHEN** the user activates `Save` and at once presses Control with Enter and types `x` into `Goal`
- **THEN** until the answer, `Save` is disabled and reads `Saving`, `Goal` does not contain the typed `x`, and the API receives exactly one `PATCH`

### Requirement: Saved
On a 200 answer to a save, the panel SHALL stay open, show the returned card with its new `Revision` and no unsaved changes, and add an entry containing the card's id and `saved` to the page's status region.

#### Scenario: Saved and still open
- **GIVEN** card `<a>` is at revision 1 and its panel has loaded
- **WHEN** the user replaces `Goal` with `g2`, activates `Save`, and the API answers 200
- **THEN** the dialog is still shown, `Revision` shows `2`, `Goal` holds `g2`, `Save` is disabled and `Unsaved changes` is not shown
- **AND** the status region holds an entry containing `<a>` and `saved`

### Requirement: The board follows a save
After a successful save, the card's tile on the board SHALL show the saved title and fields at once, and SHALL NOT be marked `updated`.

#### Scenario: Tile shows the new title
- **GIVEN** card `<a>` titled `Pick a store` is in `Inbox` and its panel is open
- **WHEN** the user replaces `Title` with `Pick the store`, saves, gets a 200 answer and closes the panel
- **THEN** lane `Inbox` shows `<a>` with the title `Pick the store` and does not show `Pick a store`
- **AND** two seconds later `<a>` is not marked `updated`

### Requirement: A stale save keeps the draft
When a save is refused with 409 and a `card`, the panel SHALL take that card as the one it last read, keep the user's value in every field they had changed, take that card's value in every other field, and show a message containing `changed elsewhere`.

#### Scenario: Draft kept over a stale save
- **GIVEN** the panel for `<a>` at revision 1 has loaded, the user replaced `Title` with `Mine`, and a client then edits `<a>` through the API with `"title": "Theirs"` and `"goal": "g9"`
- **WHEN** the user activates `Save` and the API answers 409
- **THEN** the dialog shows a message containing `changed elsewhere` and `Revision` shows `2`
- **AND** `Title` holds `Mine` and `Goal` holds `g9`

### Requirement: Comparing with the current card
After a stale save, for each field that both the user and the current card changed to different values, the panel SHALL show the current card's value next to the field, and a control named `Use current <label>` that puts that value into the field.

#### Scenario: Current value shown beside the draft
- **GIVEN** a stale save as in "Draft kept over a stale save"
- **WHEN** the panel shows the result
- **THEN** the dialog shows `Theirs` next to `Title` and a control `Use current Title`, and no `Use current Goal`

#### Scenario: Taking the current value
- **GIVEN** the panel shows `Theirs` next to `Title` with `Use current Title`
- **WHEN** the user activates `Use current Title`
- **THEN** `Title` holds `Theirs`, `Use current Title` is gone, `Save` is disabled and `Unsaved changes` is not shown

### Requirement: Saving again after a stale save
After a stale save, `Save` SHALL send an edit based on the current card's revision with only the fields that still differ from that card.

#### Scenario: Save on top of the current card
- **GIVEN** a stale save as in "Draft kept over a stale save", leaving `Title` with `Mine` on revision 2
- **WHEN** the user activates `Save`
- **THEN** the API receives a `PATCH` with body `{"revision": 2, "actor": "owner", "title": "Mine"}` (key order aside) and answers 200
- **AND** `GET /api/v1/boards/alpha/cards/<a>` has `title` `Mine` and `goal` `g9`

### Requirement: Card file changed by hand
When a save is refused with 409 and no `card`, the panel SHALL show the API's `error` text, keep every field as typed, and keep `Save` enabled.

#### Scenario: Hand-edited file
- **GIVEN** the panel for `<a>` has loaded, the user replaced `Goal` with `g2`, and a person then changes the body in `<a>`'s card file on disk
- **WHEN** the user activates `Save`
- **THEN** the API answers 409, the dialog shows that answer's `error` text, `Goal` holds `g2`, and `Save` is enabled

### Requirement: Other refused saves
When a save is refused with any other status, the panel SHALL keep every field as typed, stay open, and show the API's `error` text, or text containing `no longer exists` for 404, in which case `Save` SHALL be disabled.

#### Scenario: Save refused with 400
- **GIVEN** the API answers the next `PATCH` with 400 and `{"error": "depends_on: cycle"}`, and the user replaced `Goal` with `g2`
- **WHEN** the user activates `Save`
- **THEN** the dialog shows `depends_on: cycle` and `Goal` holds `g2`

#### Scenario: Card deleted meanwhile
- **GIVEN** the API answers the next `PATCH` with 404 and `{"error": "card not found"}`, and the user replaced `Goal` with `g2`
- **WHEN** the user activates `Save`
- **THEN** the dialog shows text containing `no longer exists`, `Goal` holds `g2`, and `Save` is disabled

### Requirement: Save without an answer
When a save gets no usable answer (a failed connection, no answer within 10 seconds, a 502 or 504, or a success whose body is not a card), the panel SHALL show `Could not reach the Kaban server`, keep every field as typed, and let the user save again.

#### Scenario: Server unreachable on save
- **GIVEN** the API refuses connections for the next `PATCH` while the live connection still shows `Live`, and the user replaced `Goal` with `g2`
- **WHEN** the user activates `Save`
- **THEN** the dialog shows `Could not reach the Kaban server`, `Goal` holds `g2`, and `Save` is enabled

#### Scenario: No answer within 10 seconds
- **GIVEN** the API holds the next `PATCH` without answering, and the user replaced `Goal` with `g2`
- **WHEN** the user activates `Save`
- **THEN** no later than 11 seconds after that, the dialog shows `Could not reach the Kaban server` and `Goal` holds `g2`

### Requirement: Saving waits for the connection
While the live connection is not up, the panel's `Save` and move control SHALL be disabled and the panel SHALL say that saving waits `until the connection is back`. The fields SHALL stay editable and keep what was typed.

#### Scenario: Connection lost while editing
- **GIVEN** the panel for `<a>` has loaded and the user replaced `Goal` with `g2`
- **WHEN** the Kaban server is stopped
- **THEN** within five seconds `Save` and `Move <a>` are disabled, the dialog contains `until the connection is back`, and `Goal` holds `g2`
- **AND** Control with Enter in `Goal` sends no `PATCH`

#### Scenario: Saving after the connection is back
- **GIVEN** the panel for `<a>` holds `g2` in `Goal` while the connection is down
- **WHEN** the Kaban server is started again and the indicator shows `Live`
- **THEN** `Save` is enabled, and activating it sends a `PATCH` with `"goal": "g2"`

### Requirement: Changes elsewhere without unsaved changes
When the open card's revision on the server rises above the one the panel last read, as seen by an event or a read of the board's cards, and the panel holds no unsaved changes, the panel SHALL read the card again and show it within two seconds of the API's response to that change.

#### Scenario: Text edited elsewhere
- **GIVEN** the panel for `<a>` has loaded and nothing was changed
- **WHEN** a client edits `<a>` through the API with `"body": "Decided: yes"`
- **THEN** within two seconds of the API's response, `Text` holds `Decided: yes` and `Revision` shows the new revision

#### Scenario: Moved elsewhere
- **GIVEN** the panel for `<a>`, which is in `inbox`, has loaded and nothing was changed
- **WHEN** a client moves `<a>` to `verify` through the API
- **THEN** within two seconds of the API's response, `Lane` shows `Verify`

### Requirement: Changes elsewhere while editing
When the open card's revision rises in that way while the panel holds unsaved changes, the panel SHALL keep every field as typed, read nothing into them, and show a message containing `changed elsewhere`.

#### Scenario: Edited elsewhere while typing
- **GIVEN** the panel for `<a>` has loaded and the user replaced `Goal` with `mine`
- **WHEN** a client edits `<a>` through the API with `"goal": "theirs"`
- **THEN** within two seconds of the API's response, the dialog shows a message containing `changed elsewhere` and `Goal` still holds `mine`

### Requirement: Card gone while open
When a read of the board's cards no longer lists the open card, the panel SHALL show text containing `no longer exists`, keep every field as it is, and disable `Save` and the move control.

#### Scenario: Card missing from a re-read
- **GIVEN** the panel for `<a>` has loaded and the user replaced `Goal` with `g2`
- **WHEN** a re-read of `alpha`'s cards answers without `<a>`
- **THEN** the dialog shows text containing `no longer exists`, `Goal` holds `g2`, and `Save` and `Move <a>` are disabled

### Requirement: Move from the panel
The panel SHALL have the board's move control for its card, named `Move <id>`, offering the lanes the board's workflow allows as targets for the card (see `web-board-workflow`), and disabled when it allows none. Choosing a lane SHALL move the card as a drop on that lane does, with the same gate confirmation, but the move SHALL send `{"lane": <slug>, "actor": "owner", "revision": <revision the panel last read>}`.

#### Scenario: Move from the panel
- **GIVEN** card `<a>` is in `inbox` at revision 1 and its panel has loaded
- **WHEN** the user opens `Move <a>` in the panel and chooses `Propose`
- **THEN** the API receives one `POST /api/v1/boards/alpha/cards/<a>/move` with body `{"lane": "propose", "actor": "owner", "revision": 1}` (key order aside)
- **AND** after the 200 answer the dialog is still shown and `Lane` shows `Propose`

#### Scenario: Leaving a gate from the panel asks first
- **GIVEN** card `<a>` is in `approve` and its panel has loaded
- **WHEN** the user opens `Move <a>` in the panel and chooses `Implement`
- **THEN** the page shows the confirmation containing `<a>`, `Approve` and `Implement` with controls `Approve` and `Cancel`, and the API has received no move request

#### Scenario: Panel moves on a board's own workflow
- **GIVEN** card `<a>` on `docs` (see `web-board-workflow`) is in `drafted` and its panel has loaded
- **WHEN** the user opens `Move <a>` in the panel
- **THEN** it offers exactly `Open for comment`
- **AND** after the user chooses it and the API answers 200, `Lane` shows `Open for comment`

#### Scenario: No allowed move from the panel
- **GIVEN** card `<a>` on `docs` was moved to `open-for-comment` and then to `revising` by `owner` through the API, and its panel has loaded
- **WHEN** the dialog is read
- **THEN** its control `Move <a>` is disabled

### Requirement: Unsaved changes survive a move
After a successful move from the panel, the panel SHALL keep its unsaved changes, and a later save SHALL be based on the revision the move returned. A refused move SHALL be handled as in `web-card-moves`, leaving the fields as typed.

#### Scenario: Save after a move
- **GIVEN** card `<a>` is in `inbox` at revision 1, its panel has loaded, and the user replaced `Goal` with `g2`
- **WHEN** the user moves `<a>` to `Propose` from the panel, the move answers 200 with revision 2, and the user activates `Save`
- **THEN** `Goal` held `g2` throughout, and the `PATCH` body is `{"revision": 2, "actor": "owner", "goal": "g2"}` (key order aside)

#### Scenario: Move refused because the card changed
- **GIVEN** card `<a>` is in `approve` at revision 1, its panel has loaded, and a client then edits `<a>`'s body through the API while the user replaced `Goal` with `g2`
- **WHEN** the user moves `<a>` to `Implement` from the panel and confirms with `Approve`, and the API answers 409
- **THEN** a notice containing `<a>` is shown, `<a>` is in `Approve` on the board, and `Goal` holds `g2`

### Requirement: Dependencies in the panel
`Depends on` SHALL show each picked card's id and the name of its current lane, with a control `Remove <id>`, and SHALL offer the shown board's cards by id or title, except the card itself, cards already picked, and cards that depend on it directly or through other cards.

#### Scenario: Picked dependency with its lane
- **GIVEN** card `<c>` depends on `<a>`, which is in `approve`
- **WHEN** the user opens the panel for `<c>`
- **THEN** `Depends on` shows `<a>` with `Approve`, and a control `Remove <a>`

#### Scenario: The card itself and cycles are not offered
- **GIVEN** card `<b>` depends on `<c>`, and card `<a>` titled `Task A` depends on nothing
- **WHEN** the user opens the panel for `<c>` and types `task` into `Depends on`
- **THEN** the suggestions offer `<a>` and offer neither `<b>` nor `<c>`

#### Scenario: Removing the last dependency
- **GIVEN** card `<c>` at revision 1 depends only on `<a>`, and its panel has loaded
- **WHEN** the user activates `Remove <a>` and `Save`
- **THEN** the `PATCH` body is `{"revision": 1, "actor": "owner", "depends_on": []}` (key order aside)

### Requirement: Panel by keyboard alone
Every field and control of the panel SHALL be reachable with Tab and operable by keyboard alone.

#### Scenario: Keyboard-only edit
- **GIVEN** card `<a>` at revision 1 has keyboard focus on the board
- **WHEN** the user, using only the keyboard, presses Enter, moves with Tab to `Goal`, types `g2`, moves with Tab to `Save` and presses Enter, then presses Escape
- **THEN** the API receives a `PATCH` with `"goal": "g2"`, the dialog is gone, and `<a>` has keyboard focus

### Requirement: Panel in a narrow window
In a window at least 600 pixels wide, the panel SHALL lie within the window's width, the page SHALL NOT scroll sideways, and every field and control of the panel SHALL be reachable by scrolling within the panel.

#### Scenario: Window 600 pixels wide
- **GIVEN** a window 600 by 700 pixels
- **WHEN** the user opens the panel for `<c>`, which has every field set
- **THEN** the dialog's left and right edges are within the window, the page does not scroll sideways, and after scrolling the dialog, `Save` and `External reference` are each within the visible area
