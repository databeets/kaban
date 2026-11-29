# web-card-create Specification

## Purpose

Lets the user add a card to the shown board's start lane with its title and key fields, closing and resetting the composer once the card is created while staying quick to reopen, checking input the server would refuse before sending it, and without losing what was typed when the server refuses or cannot be reached.

## Requirements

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

### Requirement: Composer fields
The composer SHALL show the fields `Title`, `Type` (none, `change`, `note` or `duty`, with a `Duty name` field for `duty`), `Goal`, `Impact` and `Urgency` (each none, 1, 2 or 3), and hold `Repo`, `Source` and `Depends on` behind `More fields` (next requirement). `Depends on` SHALL let the user pick cards of the shown board by id or title, each at most once, and remove a picked card.

#### Scenario: Fields are present
- **GIVEN** the user is on `/boards/alpha`
- **WHEN** the user activates `New card`
- **THEN** the composer has fields named `Title`, `Type`, `Goal`, `Impact` and `Urgency`, and a control named `More fields`
- **AND** after the user activates `More fields`, it also has fields named `Repo`, `Source` and `Depends on`

#### Scenario: Pick a dependency by title
- **GIVEN** card `<a>` titled `Card store` is on `alpha` and the composer is open with `More fields` opened
- **WHEN** the user types `Card st` into `Depends on` and picks the offered `<a>`
- **THEN** `<a>` is shown as a picked dependency, and `<a>` is not offered again in `Depends on`

### Requirement: Optional fields behind More fields
`Repo`, `Source` and `Depends on` SHALL sit behind a disclosure control named `More fields`, closed whenever the composer opens. While closed, those fields SHALL be neither shown nor reachable with Tab, and their values SHALL be kept and sent. It SHALL work by keyboard, expose whether it is open, and read `More fields (<n>)` while closed with `<n>` of the three set.

#### Scenario: Closed when the composer opens
- **GIVEN** the user is on `/boards/alpha`
- **WHEN** the user activates `New card` and then presses Tab repeatedly through the composer
- **THEN** `More fields` is exposed as collapsed, `Repo`, `Source` and `Depends on` are not shown, and focus never lands on any of them

#### Scenario: Opened and closed by keyboard
- **GIVEN** the composer is open and `More fields` has keyboard focus
- **WHEN** the user presses Enter, and then presses Space
- **THEN** after Enter `Repo`, `Source` and `Depends on` are shown and `More fields` is exposed as expanded
- **AND** after Space they are hidden again and `More fields` is exposed as collapsed

#### Scenario: Values sent from a closed disclosure
- **GIVEN** the composer is open with title `Deploy notes` and with `More fields` opened
- **WHEN** the user enters repo `kaban` and source `chat`, closes `More fields`, and submits
- **THEN** while it was closed the control read `More fields (2)`
- **AND** the API receives a create with `"repo": "kaban"` and `"source": "chat"`

### Requirement: More fields opens and closes by itself
`More fields` SHALL open when a check before sending flags one of its fields, or when a refused or failed create leaves a value in one of them, and SHALL be collapsed and empty when the composer reopens after a successful create.

#### Scenario: A problem in a hidden field opens it
- **GIVEN** the composer is open with title `Something` and with `More fields` opened
- **WHEN** the user pastes `chat` followed by a tab character into `Source`, closes `More fields`, and submits
- **THEN** `More fields` is open, the page shows a message at `Source`, and the API receives no card create

#### Scenario: A refused create with hidden values opens it
- **GIVEN** card `<a>` is on `alpha`, the API answers the next card create with 400 and `{"error": "depends_on: unknown card"}`, and the composer is open with title `Something` and with `More fields` opened
- **WHEN** the user picks `<a>` in `Depends on`, closes `More fields`, and submits
- **THEN** `More fields` is open, `<a>` is shown as a picked dependency, and a notice containing `depends_on: unknown card` is shown

#### Scenario: Closed again after a successful create
- **GIVEN** the composer is open with title `Deploy notes`, `More fields` opened and repo `kaban` entered
- **WHEN** the user submits and the API answers 201
- **THEN** the composer is closed
- **AND** when the user opens the composer again, `Title` is empty, `More fields` reads `More fields` and is exposed as collapsed, and after opening it `Repo` is empty

### Requirement: Dependency suggestions close after a pick
After a card is picked in `Depends on`, its list of suggestions SHALL close. The list SHALL never cover the `Add card` control.

#### Scenario: List closes after a pick
- **GIVEN** card `<a>` titled `Card store` is on `alpha` and the composer is open with a title and with `More fields` opened
- **WHEN** the user types `Card st` into `Depends on` and picks the offered `<a>`
- **THEN** no suggestion list is shown, and clicking `Add card` without first leaving the field sends the create with `"depends_on": ["<a>"]`

#### Scenario: Open list does not cover Add card
- **GIVEN** several cards on `alpha` match `task` and the composer is open with a title and with `More fields` opened
- **WHEN** the user types `task` into `Depends on` and the suggestion list is shown
- **THEN** the topmost element at the centre of `Add card` is `Add card` itself

### Requirement: Suggestions from the board
`Goal`, `Repo` and `Source` SHALL offer as suggestions the distinct values those fields already have on the shown board's cards, while still accepting any other text.

#### Scenario: Goal suggestions
- **GIVEN** cards on `alpha` have goals `g1` and `g2`
- **WHEN** the user focuses `Goal` in the composer
- **THEN** `g1` and `g2` are offered, and typing `g9` and adding the card sends `"goal": "g9"`

### Requirement: Create request
Submitting the composer, with Enter in a text field or the control named `Add card`, SHALL send one `POST /api/v1/boards/<board>/cards` with `title` and every set field trimmed of leading and trailing whitespace, `actor` `"owner"`, `impact` and `urgency` as JSON integers, `type` as `change`, `note` or `duty:<name>`, `depends_on` as the picked ids in the order picked, and no key for a field left empty or none.

#### Scenario: Title only
- **GIVEN** the user is on `/boards/alpha`
- **WHEN** the user types `  Write the release notes  ` into `Title` and presses Enter
- **THEN** the API receives exactly one `POST /api/v1/boards/alpha/cards` with body `{"title": "Write the release notes", "actor": "owner"}`

#### Scenario: Every field
- **GIVEN** card `<a>` exists on `alpha` and the composer is open
- **WHEN** the user enters title `Export times out`, type `duty` with name `triage`, goal `g2`, impact 2 and urgency 3, opens `More fields`, enters repo `ledger-sync`, source `chat`, picks `<a>` in `Depends on`, and submits
- **THEN** the API receives a create with body `{"title": "Export times out", "actor": "owner", "type": "duty:triage", "goal": "g2", "impact": 2, "urgency": 3, "repo": "ledger-sync", "source": "chat", "depends_on": ["<a>"]}` (key order aside)

### Requirement: Input checked before sending
The composer SHALL send nothing and show a message at the field when the title is empty or only whitespace, `duty` is chosen with a name that is empty or contains whitespace, or any text field contains a control character, a line separator (U+2028), a paragraph separator (U+2029) or a broken character (an unpaired surrogate).

#### Scenario: Blank title
- **GIVEN** the composer is open
- **WHEN** the user types three spaces into `Title` and presses Enter
- **THEN** the page shows a message at `Title` and the API receives no card create

#### Scenario: Duty without a name
- **GIVEN** the composer is open with title `Nightly check`
- **WHEN** the user chooses type `duty`, leaves `Duty name` empty and submits
- **THEN** the page shows a message at `Duty name` and the API receives no card create

#### Scenario: Pasted tab in a title
- **GIVEN** the composer is open
- **WHEN** the user pastes `First` followed by a tab character and `Second` into `Title` and submits
- **THEN** the page shows a message at `Title` and the API receives no card create

#### Scenario: Line separator in the source
- **GIVEN** the composer is open with title `Something` and with `More fields` opened
- **WHEN** the user pastes `chat` followed by U+2028 and `log` into `Source` and submits
- **THEN** the page shows a message at `Source` and the API receives no card create

#### Scenario: Accents and emoji are fine
- **GIVEN** the composer is open
- **WHEN** the user enters the title `Café déjà vu 👩‍💻` and submits
- **THEN** the API receives a create with `"title": "Café déjà vu 👩‍💻"` and answers 201

#### Scenario: Duty name with a space
- **GIVEN** the composer is open with title `Nightly check`
- **WHEN** the user chooses type `duty`, enters `night check` as `Duty name` and submits
- **THEN** the page shows a message at `Duty name` and the API receives no card create

### Requirement: New card shown
While a create request is waiting for its answer, the composer SHALL stay open with its typed values visible and `Add card` disabled. On a 201 answer the app SHALL show the returned card once in the lane the answer names (the board's start lane), in its place by card number, increase that lane's count by one, not mark that card `updated`, and close and reset the composer (leaving an open start-lane rail open so the new card remains visible). If keyboard focus was inside the composer when the 201 answer arrives, focus SHALL move to the newly created card tile, or to `New card` if that card is hidden by an active filter; focus moved elsewhere while waiting SHALL be left untouched. If the user cancelled and reopened a fresh composer before an earlier create answered 201, the earlier answer SHALL still show its card on the board without closing or clearing the new draft.

#### Scenario: Card appears and the composer closes
- **GIVEN** lane `Inbox` on `/boards/alpha` shows count 2 and the composer is open
- **WHEN** the user adds a card titled `Write the release notes` with impact 2, and the API answers 201 with id `<n>`
- **THEN** lane `Inbox` shows a card with id `<n>` and title `Write the release notes`, exactly once, and count 3
- **AND** the composer is closed and keyboard focus is on card `<n>`
- **AND** reopening the composer (for example by pressing `N`) shows empty `Title` with keyboard focus and `Impact` set to none

#### Scenario: Two cards in a row
- **GIVEN** the composer is open on `/boards/alpha`
- **WHEN** the user types `First`, presses Enter, waits for the card to appear, presses `N`, types `Second` and presses Enter
- **THEN** lane `Inbox` shows `First` before `Second`, each exactly once, and the composer is closed

#### Scenario: Composer stays busy until 201
- **GIVEN** the API holds the next card create
- **WHEN** the user adds a card titled `First`
- **THEN** while waiting, the composer stays open with `Title` containing `First` and `Add card` disabled
- **AND** after the 201 answer, lane `Inbox` shows `First` and the composer is closed

#### Scenario: Cancel and reopen while a create is in flight
- **GIVEN** the API holds the next card create
- **WHEN** the user submits `First`, presses Escape, reopens the composer and types `Second`, and the earlier create then answers 201
- **THEN** lane `Inbox` shows `First`, and the open composer still contains `Second`

#### Scenario: Focus falls back to New card when filtered out
- **GIVEN** an active filter hides cards titled `First` and the composer is open with focus in `Title`
- **WHEN** the user adds a card titled `First` and the API answers 201
- **THEN** the composer is closed and keyboard focus is on `New card`

#### Scenario: Focus moved elsewhere while waiting is left untouched
- **GIVEN** card `<a>` is on `/boards/alpha`, the API holds the next card create, and the composer is open
- **WHEN** the user submits `First`, moves keyboard focus to card `<a>`, and the API answers 201
- **THEN** the composer is closed, lane `Inbox` shows `First`, and keyboard focus remains on `<a>`

#### Scenario: Only the app's own new card is unmarked
- **GIVEN** the live connection is up on `/boards/alpha`
- **WHEN** the user adds a card titled `Mine` and, at the same moment, a client outside the page creates a card titled `Theirs` on `alpha`
- **THEN** within two seconds both are in `Inbox`, `Theirs` is marked `updated` and `Mine` is not

#### Scenario: New card on a document review board
- **GIVEN** the composer is open on `/boards/docs` and lane `Drafted` shows count 0
- **WHEN** the user adds a card titled `Storage design review` and the API answers 201
- **THEN** the API received a create with body `{"title": "Storage design review", "actor": "owner"}`, lane `Drafted` shows that card exactly once and count 1, and the composer is closed

#### Scenario: New card in a start lane shown as a rail
- **GIVEN** board `queue1` has start lane `drafted` with display `rail` and the composer is open in the opened `Drafted` rail
- **WHEN** the user adds a card titled `Queued draft` and the API answers 201
- **THEN** the composer is closed, the `Drafted` rail stays open showing `Queued draft`, and keyboard focus is on that card

### Requirement: Refused or failed create
When the API refuses the create with any status, or gives no answer within 10 seconds, or the connection fails, the app SHALL add no card, keep the composer open with its typed values preserved (re-enabling `Add card` and opening `More fields` if any hidden optional field has a value), and show a notice that names the refused card by its title and contains the API's `error` text, or `Could not reach the Kaban server` when there was no answer.

#### Scenario: Create refused
- **GIVEN** the API answers the next card create with 400 and `{"error": "depends_on: unknown card"}`
- **WHEN** the user adds a card titled `Something` with goal `g1`
- **THEN** the composer stays open showing `Something` and `g1`, no card titled `Something` is shown, and a notice containing `depends_on: unknown card` is shown

#### Scenario: Body too large
- **GIVEN** the API answers the next card create with 413 and `{"error": "request too large"}`
- **WHEN** the user adds a card titled `Something`
- **THEN** the composer stays open showing `Something` and a notice containing `request too large` is shown

#### Scenario: Server unreachable on create
- **GIVEN** the API refuses connections for the next card create while the live connection still shows `Live`
- **WHEN** the user adds a card titled `Something`
- **THEN** the composer stays open showing `Something`, no card is added, and a notice containing `Could not reach the Kaban server` is shown

#### Scenario: Refused create names its card and offers only Close
- **GIVEN** the API answers the next card create after 3 seconds with 400 and `{"error": "title: invalid"}`
- **WHEN** the user adds a card titled `Something`
- **THEN** after the answer the composer stays open with `Title` containing `Something` and `Add card` enabled, no card titled `Something` is shown, and a notice containing `Something` and `title: invalid` is shown
- **AND** the notice offers no control other than its close control

#### Scenario: Unreachable create named on timeout
- **GIVEN** the API holds the next card create without answering
- **WHEN** the user adds a card titled `Something`
- **THEN** no later than 11 seconds after submitting, the composer stays open with `Title` containing `Something` and a notice containing `Something` and `Could not reach the Kaban server` is shown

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
