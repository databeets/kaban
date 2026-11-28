# Spec Delta

## MODIFIED Requirements

### Requirement: Open the composer
Activating the control named `New card`, or pressing the `N` key while keyboard focus is not in a text field and no gate confirmation, move menu or card panel is open, SHALL open the add-card composer at the top of the board's start lane (`Inbox` on a board with the default workflow), opening that lane first if it is a closed rail, with keyboard focus in its `Title` field. Pressing Escape in the composer SHALL close it without sending anything.

#### Scenario: Open with the button
- **GIVEN** the user is on `/boards/alpha`
- **WHEN** the user activates `New card`
- **THEN** a composer is shown in lane `Inbox` and its `Title` field has keyboard focus

#### Scenario: Open with the N key
- **GIVEN** the user is on `/boards/alpha` and focus is on a card
- **WHEN** the user presses `N`
- **THEN** the composer is shown in lane `Inbox` and its `Title` field has keyboard focus

#### Scenario: N typed in a text field
- **GIVEN** the create-board form from `More` is open with focus in its `Name` field
- **WHEN** the user types `N`
- **THEN** the `Name` field contains `N` and no composer opens

#### Scenario: Escape closes
- **GIVEN** the composer is open with the title `Draft`
- **WHEN** the user presses Escape
- **THEN** the composer is closed and the API receives no card create

#### Scenario: N while a confirmation is open
- **GIVEN** the confirmation for moving a card out of `Approve` is open and the composer is closed
- **WHEN** the user presses `N`
- **THEN** no composer opens and the confirmation is still open

#### Scenario: N while a move menu is open
- **GIVEN** a card's move control is open and the composer is closed
- **WHEN** the user presses `N`
- **THEN** no composer opens

#### Scenario: N while a card panel is open
- **GIVEN** the card panel for card `<a>` is open with keyboard focus on its heading, and the composer is closed
- **WHEN** the user presses `N`
- **THEN** no composer opens and the card panel is still open

#### Scenario: Composer in the start lane
- **GIVEN** the user is on `/boards/docs` (see `web-board-workflow`)
- **WHEN** the user activates `New card`
- **THEN** a composer is shown in lane `Drafted` and its `Title` field has keyboard focus

#### Scenario: Start lane shown as a rail
- **GIVEN** board `queue1` was created with the `document-review` example in which the lane `drafted` has the display `rail`, and the user is on `/boards/queue1` with the `Drafted` rail closed
- **WHEN** the user activates `New card`
- **THEN** the `Drafted` rail is open and shows the composer, and its `Title` field has keyboard focus

### Requirement: New card shown
When the create is sent, the composer SHALL stay open with its fields cleared and focus in `Title`, and keep whatever is typed while the create is waiting. On a 201 answer the app SHALL show the returned card once in the lane the answer names (the board's start lane), in its place by card number, increase that lane's count by one, and not mark that card `updated`.

#### Scenario: Card appears and the composer is ready again
- **GIVEN** lane `Inbox` on `/boards/alpha` shows count 2 and the composer is open
- **WHEN** the user adds a card titled `Write the release notes` with impact 2, and the API answers 201 with id `<n>`
- **THEN** lane `Inbox` shows a card with id `<n>` and title `Write the release notes`, exactly once, and count 3
- **AND** the composer is open, `Title` is empty and has keyboard focus, and `Impact` is none

#### Scenario: Two cards in a row
- **GIVEN** the composer is open on `/boards/alpha`
- **WHEN** the user types `First`, presses Enter, then types `Second` and presses Enter
- **THEN** lane `Inbox` shows `First` before `Second`, each exactly once

#### Scenario: Typing while the create is waiting
- **GIVEN** the API takes 3 seconds to answer the next card create
- **WHEN** the user adds a card titled `First` and at once types `Sec` into `Title`
- **THEN** after the 201 answer lane `Inbox` shows `First`, and `Title` contains `Sec`

#### Scenario: Only the app's own new card is unmarked
- **GIVEN** the live connection is up on `/boards/alpha`
- **WHEN** the user adds a card titled `Mine` and, at the same moment, a client outside the page creates a card titled `Theirs` on `alpha`
- **THEN** within two seconds both are in `Inbox`, `Theirs` is marked `updated` and `Mine` is not

#### Scenario: New card on a document review board
- **GIVEN** the composer is open on `/boards/docs` and lane `Drafted` shows count 0
- **WHEN** the user adds a card titled `Storage design review` and the API answers 201
- **THEN** the API received a create with body `{"title": "Storage design review", "actor": "owner"}`, and lane `Drafted` shows that card exactly once and count 1

## ADDED Requirements

### Requirement: Composer in a start lane shown as a rail
When the composer opens, and when a replacement of the board's workflow changes the start lane or how it is drawn while the composer is open, a start lane shown as a rail SHALL be open and SHALL show the composer with what was typed in it. Keyboard focus that was in the composer SHALL stay in the same field; focus that was elsewhere SHALL NOT be moved into the composer.

#### Scenario: Start lane becomes a rail while typing
- **GIVEN** the composer is open on `/boards/docs` with the title `Half typed`, and keyboard focus is in its `Title` field
- **WHEN** a client replaces the workflow of `docs` with the `document-review` example in which the lane `drafted` has the display `rail`
- **THEN** within two seconds of the API's response, the `Drafted` rail is open and shows the composer, whose `Title` contains `Half typed` and has keyboard focus

#### Scenario: New start lane shown as a rail
- **GIVEN** the composer is open on `/boards/docs` with the title `Half typed`, and keyboard focus is in its `Title` field
- **WHEN** a client replaces the workflow of `docs` with the `document-review` example in which `start` is `"open-for-comment"` and the lane `open-for-comment` has the display `rail`
- **THEN** within two seconds of the API's response, the `Open for comment` rail is open and shows the composer, whose `Title` contains `Half typed` and has keyboard focus

#### Scenario: Focus elsewhere is not taken
- **GIVEN** the composer is open on `/boards/docs` with the title `Half typed`, and the user has then moved keyboard focus to card `<a>` in `drafted`
- **WHEN** a client replaces the workflow of `docs` with the `document-review` example in which `start` is `"open-for-comment"`
- **THEN** within two seconds of the API's response, lane `Open for comment` shows the composer, whose `Title` contains `Half typed`, and `<a>` still has keyboard focus

### Requirement: Closing the start rail closes the composer
When the user activates the close control of a start lane shown as a rail while the composer is open, the composer SHALL close as it does on Escape, without sending a request, the rail SHALL close, and keyboard focus SHALL be on that rail's open control.

#### Scenario: Close the rail that holds the composer
- **GIVEN** board `docs` was created with the `document-review` example in which the lane `drafted` has the display `rail`, and the user on `/boards/docs` has opened the composer, which opened the `Drafted` rail, and typed the title `Half typed`
- **WHEN** the user activates the control `Close Drafted`
- **THEN** no composer is shown, the `Drafted` rail is closed, and the control named `Open Drafted, 0` has keyboard focus
- **AND** the API has received no request to create a card
