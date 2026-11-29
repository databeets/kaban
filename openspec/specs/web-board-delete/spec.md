# web-board-delete Specification

## Purpose

Lets the user delete the board the web board shows, through a confirmation that names the board, says what goes with it and where its files are kept, and needs the board's key typed, away from the controls used every day. In the scenarios of this spec, boards `alpha` (name `Alpha project`) and `beta` (name `Beta work`) exist with the default workflow, `beta` holds three cards, and the user is on `/boards/beta` with the live connection up, unless a scenario says otherwise.

## Requirements

### Requirement: Delete control in More
While a board is shown, `More` SHALL end with a control named `Delete this board`, after `New board` and set apart from it. Activating it SHALL open the delete dialog for the shown board. No other control of the page SHALL delete a board. When no board is shown, `More` SHALL NOT offer it.

#### Scenario: The control is last in More
- **WHEN** the user opens `More`
- **THEN** its last control is named `Delete this board` and comes after `New board`

#### Scenario: Not offered without a shown board
- **GIVEN** no board `nosuch` exists
- **WHEN** the user opens `/boards/nosuch` and then opens `More`
- **THEN** `More` has no control named `Delete this board`

#### Scenario: Not on the board itself
- **WHEN** the page has loaded `/boards/beta`
- **THEN** outside `More` the page has no control whose accessible name contains `Delete`

### Requirement: The delete dialog
The dialog SHALL be a modal dialog named `Delete board <name>`. It SHALL show the board's key, say how many cards go with it as `It has no cards.`, `Its 1 card goes with it.` or `Its <n> cards go with it.`, counting the cards the page holds for the board, and say `Its files are kept in the folder deleted-boards in the data directory.` It SHALL hold a field, a `Delete board` control and `Cancel`, with focus in the field.

#### Scenario: Dialog for a board with three cards
- **WHEN** the user opens `More` and activates `Delete this board`
- **THEN** a dialog named `Delete board Beta work` is shown, holding `beta`, `Its 3 cards go with it.` and `Its files are kept in the folder deleted-boards in the data directory.`
- **AND** keyboard focus is in its field named `Type beta to confirm`

#### Scenario: Dialog for a board with one card
- **GIVEN** board `alpha` holds one card and the user is on `/boards/alpha`
- **WHEN** the user opens the delete dialog
- **THEN** the dialog holds `Its 1 card goes with it.`

#### Scenario: Dialog for a board without cards
- **GIVEN** board `empty` exists without cards and the user is on `/boards/empty`
- **WHEN** the user opens the delete dialog
- **THEN** the dialog holds `It has no cards.`

### Requirement: Typing the key enables the delete
The dialog's field SHALL be named `Type <key> to confirm`. `Delete board` SHALL be disabled until the field holds exactly the board's key, compared without trimming and with letter case, and disabled again when it no longer does. Enter in the field SHALL send the delete only while `Delete board` is enabled.

#### Scenario: Disabled until the key is typed
- **WHEN** the user opens the delete dialog and types `bet`
- **THEN** `Delete board` is disabled, and pressing Enter sends no request to `POST /api/v1/boards/beta/delete`

#### Scenario: Letter case and spaces count
- **WHEN** the user opens the delete dialog and types `Beta`, and then replaces it with `beta ` (with a trailing space)
- **THEN** `Delete board` is disabled both times

#### Scenario: Enabled by the exact key
- **WHEN** the user opens the delete dialog and types `beta`
- **THEN** `Delete board` is enabled

### Requirement: Cancel deletes nothing
`Cancel` and Escape SHALL close the dialog without a request and give focus back to the `More` control.

#### Scenario: Cancel after typing the key
- **WHEN** the user opens the delete dialog, types `beta` and activates `Cancel`
- **THEN** the dialog is closed, the API receives no `POST /api/v1/boards/beta/delete`, the page still shows `beta`, and focus is on `More`

#### Scenario: Escape
- **WHEN** the user opens the delete dialog and presses Escape
- **THEN** the dialog is closed and the API receives no delete request

### Requirement: The delete request
Activating the enabled `Delete board` SHALL send `POST /api/v1/boards/<key>/delete` with `{"actor": "owner", "confirm": <key>}` once, and keep the field and `Delete board` disabled until the answer arrives.

#### Scenario: Request body
- **WHEN** the user opens the delete dialog, types `beta` and activates `Delete board`
- **THEN** the API receives exactly one `POST /api/v1/boards/beta/delete`, with body `{"actor": "owner", "confirm": "beta"}`

#### Scenario: While the delete waits
- **GIVEN** the API holds the page's delete request without answering
- **WHEN** the user types `beta`, activates `Delete board`, and activates it again
- **THEN** `Delete board` is disabled and the API has received exactly one delete request

#### Scenario: With identity on
- **GIVEN** the server has identity on, the page is opened at `http://127.0.0.1:<port>`, and the owner's token is saved in this browser (`web-access-token`)
- **WHEN** the user deletes `beta` through the dialog
- **THEN** the delete request carries the header `Authorization: Bearer` followed by the saved token, and the answer is 200

### Requirement: After a delete
On a 200 answer the app SHALL close the dialog, drop the board from the top bar and `More`, show the board that `/` would show by "Default board" without adding a history entry, and announce `Board <key> deleted.` in the status region. It SHALL NOT show `Board <key> not found` for it.

#### Scenario: The page goes to the default board
- **GIVEN** this browser last showed `alpha` before `beta`
- **WHEN** the user deletes `beta` through the dialog and the API answers 200
- **THEN** within two seconds the path is `/boards/alpha`, the page shows `alpha`'s lanes, neither the top bar nor `More` lists `beta`, and the status region holds an entry containing `Board beta deleted.`
- **AND** the page has not shown `Board beta not found`

#### Scenario: Back does not return to the deleted board
- **GIVEN** the user opened `/boards/alpha` and then `/boards/beta` in this tab
- **WHEN** the user deletes `beta` through the dialog and then goes back in the browser history
- **THEN** the path is `/boards/alpha` and the page shows `alpha`'s lanes

### Requirement: Focus after a delete
When the page's own delete has succeeded and its dialog closes, and when the shown board is deleted elsewhere while a dialog or the card panel is open, keyboard focus SHALL go to the board menu control `More`, never to the page body. When no board is left and the page shows `No boards yet` with the create-board form (`web-boards`) and no `More`, focus SHALL go to that form's field `Key`.

#### Scenario: Focus after the page's own delete
- **GIVEN** boards `alpha` and `beta` exist and the user is on `/boards/beta`
- **WHEN** the user deletes `beta` through the dialog and the API answers 200
- **THEN** within two seconds the dialog is closed and keyboard focus is on `More`

#### Scenario: Focus after a delete elsewhere with the panel open
- **GIVEN** boards `alpha` and `beta` exist and the user is on `/boards/alpha/cards/<a>` with the card panel open and focus inside it
- **WHEN** a client deletes `alpha` through the API
- **THEN** within two seconds of the API's response no card panel is shown and keyboard focus is on `More`

#### Scenario: Focus when the last board is deleted elsewhere
- **GIVEN** `alpha` is the only board and the user is on `/boards/alpha/cards/<a>` with the card panel open and focus inside it
- **WHEN** a client deletes `alpha` through the API
- **THEN** within two seconds of the API's response the page shows `No boards yet` and keyboard focus is on the field `Key`

### Requirement: Deleting the last board
When the deleted board was the last one, the app SHALL show `No boards yet` and the create-board form, no board in the top bar and no lanes.

#### Scenario: Last board deleted
- **GIVEN** `beta` is the only board and the user is on `/boards/beta`
- **WHEN** the user deletes `beta` through the dialog and the API answers 200
- **THEN** within two seconds the page shows `No boards yet` and the form with fields named `Key` and `Name`, the top bar shows no board, and no lane is shown

### Requirement: Refused delete
When the API refuses the delete, the dialog SHALL stay open with the typed key, show the API's `error` text, or the status when there is none, and the page SHALL keep showing the board as before.

#### Scenario: An agent is working
- **GIVEN** card `<c>` on `beta` is in `propose` with a claimed run
- **WHEN** the user deletes `beta` through the dialog and the API answers 409
- **THEN** the dialog is still open, its field holds `beta`, it shows text containing `<c>`, and the page shows `beta`'s lanes behind it

#### Scenario: Not an owner
- **GIVEN** the API answers the page's delete request with 403 and `{"error": "only an owner of board beta may delete it"}`
- **WHEN** the user deletes `beta` through the dialog
- **THEN** the dialog is still open and shows `only an owner of board beta may delete it`, and the top bar still lists `beta`

#### Scenario: The server failed
- **GIVEN** the API answers the page's delete request with 500 and `{"error": "could not move the folder"}`
- **WHEN** the user deletes `beta` through the dialog
- **THEN** the dialog is still open and shows `could not move the folder`

### Requirement: Delete without an answer
When the delete gets no usable answer, the dialog SHALL stay open, show `Could not reach the Kaban server`, and enable `Delete board` again. The page SHALL then follow what the server reports, as for any change made elsewhere.

#### Scenario: No answer
- **GIVEN** the API does not answer the page's delete request within the client's time limit
- **WHEN** the user deletes `beta` through the dialog
- **THEN** the dialog is still open, shows `Could not reach the Kaban server`, and `Delete board` is enabled again

### Requirement: Delete waits for the connection
While the stream is not connected, `Delete board` SHALL be disabled and the dialog SHALL say `until the connection is back`; the typed key SHALL be kept.

#### Scenario: Server stopped while the dialog is open
- **GIVEN** the user opened the delete dialog and typed `beta`
- **WHEN** the Kaban server is stopped and the page shows the connection as lost
- **THEN** `Delete board` is disabled, the dialog shows text containing `until the connection is back`, and its field still holds `beta`
- **AND** after the server is started again and the indicator shows `Live`, `Delete board` is enabled

### Requirement: Delete by keyboard alone
Opening `More`, reaching `Delete this board`, typing the key and deleting SHALL work with the keyboard alone, and focus SHALL stay inside the dialog while it is open.

#### Scenario: Keyboard only
- **WHEN** the user, with the keyboard only, opens `More`, activates `Delete this board`, types `beta`, presses Tab until `Delete board` has focus and presses Enter
- **THEN** the API receives `POST /api/v1/boards/beta/delete`, and while the dialog was open, Tab never moved focus outside it
