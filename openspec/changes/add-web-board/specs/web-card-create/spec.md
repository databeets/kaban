# Spec Delta

## Purpose

Lets the user add a card to the shown board's Inbox with its title and key fields, quickly enough to capture several items in a row, checking input the server would refuse before sending it, and without losing what was typed when the server refuses or cannot be reached.

## ADDED Requirements

### Requirement: Open the composer
Activating the control named `New card`, or pressing the `N` key while keyboard focus is not in a text field, SHALL open the add-card composer at the top of lane `Inbox` with keyboard focus in its `Title` field. Pressing Escape in the composer SHALL close it without sending anything.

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

### Requirement: Composer fields
The composer SHALL have the fields `Title`, `Type` (none, `change`, `note` or `duty`, with a `Duty name` field for `duty`), `Goal`, `Impact` and `Urgency` (each none, 1, 2 or 3), `Repo`, `Source` and `Depends on`. `Depends on` SHALL let the user pick cards of the shown board by id or title, each at most once, and remove a picked card.

#### Scenario: Fields are present
- **GIVEN** the user is on `/boards/alpha`
- **WHEN** the user activates `New card`
- **THEN** the composer has fields named `Title`, `Type`, `Goal`, `Impact`, `Urgency`, `Repo`, `Source` and `Depends on`

#### Scenario: Pick a dependency by title
- **GIVEN** card `<a>` titled `Card store` is on `alpha` and the composer is open
- **WHEN** the user types `Card st` into `Depends on` and picks the offered `<a>`
- **THEN** `<a>` is shown as a picked dependency, and `<a>` is not offered again in `Depends on`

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
- **WHEN** the user enters title `Export times out`, type `duty` with name `triage`, goal `g2`, impact 2, urgency 3, repo `ledger-sync`, source `chat`, picks `<a>` in `Depends on`, and submits
- **THEN** the API receives a create with body `{"title": "Export times out", "actor": "owner", "type": "duty:triage", "goal": "g2", "impact": 2, "urgency": 3, "repo": "ledger-sync", "source": "chat", "depends_on": ["<a>"]}` (key order aside)

### Requirement: Input checked before sending
The composer SHALL send nothing and show a message at the field when the title is empty or only whitespace, `duty` is chosen with an empty name, or any text field contains a control character, a line separator (U+2028), a paragraph separator (U+2029) or a broken character (an unpaired surrogate).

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
- **GIVEN** the composer is open with title `Something`
- **WHEN** the user pastes `chat` followed by U+2028 and `log` into `Source` and submits
- **THEN** the page shows a message at `Source` and the API receives no card create

#### Scenario: Accents and emoji are fine
- **GIVEN** the composer is open
- **WHEN** the user enters the title `Café déjà vu 👩‍💻` and submits
- **THEN** the API receives a create with `"title": "Café déjà vu 👩‍💻"` and answers 201

### Requirement: New card shown
On a 201 answer the app SHALL show the returned card in lane `Inbox` in its place by card number, once, increase the Inbox count by one, keep the composer open with all fields cleared, and put keyboard focus in `Title`.

#### Scenario: Card appears and the composer is ready again
- **GIVEN** lane `Inbox` on `/boards/alpha` shows count 2 and the composer is open
- **WHEN** the user adds a card titled `Write the release notes` with impact 2, and the API answers 201 with id `<n>`
- **THEN** lane `Inbox` shows a card with id `<n>` and title `Write the release notes`, exactly once, and count 3
- **AND** the composer is open, `Title` is empty and has keyboard focus, and `Impact` is none

#### Scenario: Two cards in a row
- **GIVEN** the composer is open on `/boards/alpha`
- **WHEN** the user types `First`, presses Enter, then types `Second` and presses Enter
- **THEN** lane `Inbox` shows `First` before `Second`, each exactly once

### Requirement: Refused or failed create
When the API refuses the create with any status, or gives no answer within 10 seconds, or the connection fails, the app SHALL keep every entered value in the composer, add no card, and show a notice containing the API's `error` text, or `Could not reach the Kaban server` when there was no answer.

#### Scenario: Create refused
- **GIVEN** the API answers the next card create with 400 and `{"error": "depends_on: unknown card"}`
- **WHEN** the user adds a card titled `Something` with goal `g1`
- **THEN** the composer still shows `Something` and `g1`, no card titled `Something` is shown, and a notice containing `depends_on: unknown card` is shown

#### Scenario: Body too large
- **GIVEN** the API answers the next card create with 413 and `{"error": "request too large"}`
- **WHEN** the user adds a card titled `Something`
- **THEN** the composer still shows `Something` and a notice containing `request too large` is shown

#### Scenario: Server unreachable on create
- **GIVEN** the API refuses connections for the next card create while the live connection still shows `Live`
- **WHEN** the user adds a card titled `Something`
- **THEN** the composer still shows `Something`, no card is added, and a notice containing `Could not reach the Kaban server` is shown
