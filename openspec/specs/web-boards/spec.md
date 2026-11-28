# web-boards Specification

## Purpose

Lets the user pick which board to work on, keeps that choice in the page address so reloads and bookmarks return to it, and lets the user create a board, including the first one on an empty server.

## Requirements

### Requirement: Board in the address
The app SHALL show board `<key>` at the path `/boards/<key>`, and at `/boards/<key>/cards/<id>` with the card panel open for card `<id>` (see `web-card-panel`). It SHALL keep the path equal to one of these two forms for the board shown. Opening or reloading either path SHALL show that board.

#### Scenario: Open a board by its path
- **GIVEN** boards `alpha` and `beta` exist
- **WHEN** the user opens `/boards/beta`
- **THEN** the page shows board `beta`, with its name visible
- **AND** the API receives `GET /api/v1/boards/beta/cards`

#### Scenario: Reload keeps the board
- **GIVEN** the user is on `/boards/beta`
- **WHEN** the user reloads the page
- **THEN** the page shows board `beta` again

#### Scenario: A card address opens its board
- **GIVEN** boards `alpha` and `beta` exist and card `<b>` is on `beta`
- **WHEN** the user opens `/boards/beta/cards/<b>`
- **THEN** the page shows board `beta`, marked as current in the top bar, with the card panel for `<b>` open
- **AND** after the panel is closed, opening `/` in this browser shows board `beta`

### Requirement: Default board
At `/`, when at least one board exists, the app SHALL show the board last shown in this browser if it still exists, and otherwise the board whose key sorts first, and SHALL change the path to `/boards/<key>` of that board without adding a history entry.

#### Scenario: First visit opens the first board by key
- **GIVEN** boards `beta` and `alpha` exist and this browser has never opened the app
- **WHEN** the user opens `/`
- **THEN** the page shows board `alpha` and the path is `/boards/alpha`

#### Scenario: Last board is remembered
- **GIVEN** boards `alpha` and `beta` exist and the user last viewed `/boards/beta` in this browser
- **WHEN** the user opens `/`
- **THEN** the page shows board `beta` and the path is `/boards/beta`

#### Scenario: Default does not add a history entry
- **GIVEN** the user was on another page, then opened `/` and was shown `/boards/alpha`
- **WHEN** the user goes back in the browser history
- **THEN** the browser leaves the app for the other page rather than returning to `/`

### Requirement: Boards in the top bar
The top bar SHALL show up to three boards by name, each one activation away: the current board and the boards opened most recently in this browser, topped up with other boards in key order when fewer have been opened. They SHALL be shown in key order, with the current board marked. Activating one SHALL show it and change the path to its `/boards/<key>`.

Illustration only, not normative: [board tabs and More](../../../../../design/board-mockup/more-menu-compact-light-1440.png).

#### Scenario: Current and recent boards are shown
- **GIVEN** boards `alpha`, `beta`, `gamma` and `delta` exist, and this browser opened `/boards/gamma`, then `/boards/alpha`, then `/boards/delta`
- **WHEN** the user is on `/boards/delta`
- **THEN** the top bar shows exactly the boards `alpha`, `delta` and `gamma`, in that order, with `delta` marked as the current one to assistive technology

#### Scenario: Fresh browser fills up by key
- **GIVEN** boards `delta`, `beta`, `alpha` and `gamma` exist and this browser has never opened the app
- **WHEN** the user opens `/boards/gamma`
- **THEN** the top bar shows exactly `alpha`, `beta` and `gamma`, with `gamma` marked as current

#### Scenario: Switch with one click
- **GIVEN** the user is on `/boards/alpha`, `beta` is shown in the top bar, and board `beta` has a card titled `Beta card`
- **WHEN** the user activates `beta` in the top bar
- **THEN** the path is `/boards/beta` and the page shows the card `Beta card` and no card of board `alpha`

#### Scenario: Only one board
- **GIVEN** board `alpha` is the only board
- **WHEN** the user opens `/boards/alpha`
- **THEN** the top bar shows `alpha` alone, marked as current, and the `More` control

### Requirement: More boards
The top bar SHALL have a control named `More` that, when opened, lists every board in key order with its name and key, the current one marked, followed by `New board`, and re-reads the board list, showing the re-read list within 5 seconds of opening (the list already held MAY show until then). Choosing a board there SHALL show it and put it in the top bar in place of the least recently opened board other than the current one.

#### Scenario: More lists every board
- **GIVEN** boards `beta` (name `Beta work`), `alpha` (name `Alpha project`), `gamma` and `delta` exist
- **WHEN** the user opens `More`
- **THEN** it lists all four boards in key order, starting with `Alpha project` with key `alpha` and then `Beta work` with key `beta`, followed by `New board`

#### Scenario: Choosing from More promotes the board
- **GIVEN** boards `alpha`, `beta`, `gamma` and `delta` exist, the top bar shows `alpha`, `beta` and `gamma`, the user is on `/boards/gamma`, and `alpha` was opened less recently than `beta`
- **WHEN** the user chooses `delta` in `More`
- **THEN** the path is `/boards/delta` and the top bar shows exactly `beta`, `delta` and `gamma`, with `delta` marked as current

#### Scenario: Board created elsewhere appears in More
- **GIVEN** the user is on `/boards/alpha` and a client then creates board `zeta` through the API
- **WHEN** the user opens `More`
- **THEN** within 5 seconds of opening, it lists `zeta`

### Requirement: Waiting badge
In the top bar and in `More`, each board other than the current one SHALL show the number of its cards in lanes of kind `gate` of its own workflow (on a board with the default workflow, `approve`, `verify` and `needs-input`) when that number is above zero, and nothing when it is zero or the board's workflow is not known yet. The number SHALL follow changes to that board's cards or workflow within two seconds of the API's response to the change.

#### Scenario: Badge counts waiting cards
- **GIVEN** board `beta` has one card in each of `approve`, `verify`, `needs-input` and `inbox`, and the user is on `/boards/alpha` with `beta` in the top bar
- **WHEN** the page has loaded
- **THEN** `beta` in the top bar shows a waiting count of 3, also in its accessible name

#### Scenario: No badge at zero, none on the current board
- **GIVEN** board `gamma` has cards only in `inbox` and `implement`, board `alpha` has a card in `approve`, and the user is on `/boards/alpha`
- **WHEN** the user opens `More`
- **THEN** `gamma` shows no waiting count and `alpha`, the current board, shows none either

#### Scenario: Badges in More
- **GIVEN** board `delta` is not in the top bar and has two cards in `needs-input`
- **WHEN** the user opens `More`
- **THEN** `delta` shows a waiting count of 2

#### Scenario: Badge follows a move on another board
- **GIVEN** the user is on `/boards/alpha` with the live connection up, and `beta` in the top bar shows a waiting count of 1
- **WHEN** a client moves a card on `beta` from `propose` to `approve` through the API, and then moves another `beta` card from `verify` to `archive`
- **THEN** within two seconds of the first response `beta` shows 2, and within two seconds of the second it shows 1

#### Scenario: Badge appears for a new card
- **GIVEN** the user is on `/boards/alpha` with the live connection up, and `beta` shows no waiting count
- **WHEN** a client creates a card on `beta` and then moves it to `verify` through the API
- **THEN** within two seconds of the move's response `beta` shows a waiting count of 1

#### Scenario: Badge caught up after a reconnect
- **GIVEN** the user is on `/boards/alpha`, `beta` shows no waiting count, and the page's stream connection is cut and held off
- **WHEN** a client moves a `beta` card to `approve`, and the stream is then allowed again
- **THEN** within 15 seconds of the stream being allowed, `beta` shows a waiting count of 1

#### Scenario: Only gate lanes count on a document review board
- **GIVEN** board `docs` (see `web-board-workflow`) has one card in each of `drafted`, `open-for-comment`, `revising` and `awaiting-decision`, and the user is on `/boards/alpha` with `docs` in the top bar
- **WHEN** the page has loaded
- **THEN** `docs` in the top bar shows a waiting count of 1

#### Scenario: Backlog never counts as waiting
- **GIVEN** board `build` (see `web-board-workflow`) has two cards in `backlog`, one in `inbox` and none in a gate lane, and the user is on `/boards/alpha` with `build` in the top bar
- **WHEN** the page has loaded
- **THEN** `build` shows no waiting count

#### Scenario: Badge follows a replaced workflow
- **GIVEN** the user is on `/boards/alpha` with the live connection up, board `beta` has the default workflow and one card, in `inbox`, and `beta` in the top bar shows no waiting count
- **WHEN** a client replaces the workflow of `beta` with the default workflow (as `GET /api/v1/boards/alpha/workflow` returns it) in which the lane `inbox` has the kind `gate`
- **THEN** within two seconds of the API's response `beta` shows a waiting count of 1

#### Scenario: No badge while the workflow is unknown
- **GIVEN** board `beta` has one card in `approve`, and the API holds every `GET /api/v1/boards/beta/workflow` from the page without answering
- **WHEN** the user opens `/boards/alpha` with `beta` in the top bar
- **THEN** `beta` shows no waiting count
- **AND** once the API answers those reads normally, `beta` shows a waiting count of 1 within two seconds

### Requirement: Shown board no longer exists
When a re-read of the board list no longer contains a board shown in the top bar, the app SHALL drop it from the top bar and fill its place by the rule above.

#### Scenario: Board vanishes from the list
- **GIVEN** the top bar shows `alpha`, `beta` and `gamma`, the user is on `/boards/alpha`, board `delta` exists, and the next `GET /api/v1/boards` answers without `beta`
- **WHEN** the user opens `More`
- **THEN** `More` does not list `beta`, and the top bar shows exactly `alpha`, `delta` and `gamma`

### Requirement: Unknown board
When the path names a board that does not exist, the app SHALL show text containing `Board <key> not found`, the boards of the top bar and `More`, and no lanes.

#### Scenario: Path names no board
- **GIVEN** board `alpha` exists and no board `nosuch` exists
- **WHEN** the user opens `/boards/nosuch`
- **THEN** the page shows `Board nosuch not found`, `alpha` in the top bar, and the `More` control
- **AND** no lane is shown

### Requirement: No boards yet
When the server has no boards, the app SHALL show text containing `No boards yet` and the create-board form, no board in the top bar, and no lanes.

#### Scenario: Empty server
- **GIVEN** the server has no boards
- **WHEN** the user opens `/`
- **THEN** the page shows `No boards yet` and a form with fields named `Key` and `Name`
- **AND** the top bar shows no board and no lane is shown

### Requirement: Create a board
The create-board form, reached by `New board` in `More` and shown on an empty server, SHALL take a key and a name and send `POST /api/v1/boards` with `{"key": <key>, "name": <name>, "actor": "owner"}`. On 201 the app SHALL show the new board at `/boards/<key>`.

#### Scenario: Create the first board
- **GIVEN** the server has no boards and the page shows `No boards yet`
- **WHEN** the user enters key `factory` and name `Factory` and submits
- **THEN** the API receives `POST /api/v1/boards` with body `{"key": "factory", "name": "Factory", "actor": "owner"}`
- **AND** the path is `/boards/factory` and the page shows the six lanes, each with count 0, and the Archive rail with `0/0`

#### Scenario: Create another board from More
- **GIVEN** the user is on `/boards/alpha`
- **WHEN** the user chooses `New board` in `More`, enters key `beta` and name `Beta work`, and submits
- **THEN** the path is `/boards/beta`, `beta` is shown in the top bar as current, and `GET /api/v1/boards` lists `beta` with name `Beta work`

### Requirement: Invalid board input is not sent
The form SHALL NOT send a create when the key does not match `^[a-z][a-z0-9]{1,19}$`, or the name is empty, only whitespace, or contains a control character, a line or paragraph separator or a broken character; it SHALL show a message at the field instead. The name SHALL be sent with leading and trailing whitespace removed.

#### Scenario: Key with capitals and a hyphen
- **GIVEN** the create-board form is shown
- **WHEN** the user enters key `Alpha-1` and name `A` and submits
- **THEN** the page shows a message at the `Key` field
- **AND** the API receives no `POST /api/v1/boards`

#### Scenario: Blank name
- **GIVEN** the create-board form is shown
- **WHEN** the user enters key `alpha` and a name of three spaces and submits
- **THEN** the page shows a message at the `Name` field and the API receives no `POST /api/v1/boards`

#### Scenario: Tab pasted into the name
- **GIVEN** the create-board form is shown
- **WHEN** the user pastes `Alpha` followed by a tab character and `project` into `Name`, enters key `alpha` and submits
- **THEN** the page shows a message at the `Name` field and the API receives no `POST /api/v1/boards`

#### Scenario: Name is trimmed
- **GIVEN** the create-board form is shown
- **WHEN** the user enters key `gamma` and name `  Gamma  ` and submits
- **THEN** the API receives `POST /api/v1/boards` with `"name": "Gamma"`

### Requirement: Refused board create
When the API refuses a board create, the app SHALL keep the form open with the entered values and show the API's `error` text, and SHALL NOT change the board shown.

#### Scenario: Duplicate key
- **GIVEN** board `alpha` exists and the user is on `/boards/alpha`
- **WHEN** the user creates a board with key `alpha` and name `Other`, and the API answers 409
- **THEN** the form still shows key `alpha` and name `Other`, and the page shows the API's `error` text
- **AND** the path is still `/boards/alpha`
