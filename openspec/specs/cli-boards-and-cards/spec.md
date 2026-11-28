# cli-boards-and-cards Specification

## Purpose

The client's commands for boards and cards map one to one onto the board and card endpoints of the Kaban API, so a person or an agent can list and create boards and list, add and move cards without writing HTTP requests. The scenarios use the setup described in the `cli-basics` spec, and each is checked by running the command and comparing its output, exit code and the server's state through the API.

## Requirements

### Requirement: List boards
`kaban board list` SHALL send `GET /api/v1/boards`. Its text output SHALL be one line per board, ordered by key, holding the board's key and name. With no boards it SHALL print nothing and exit 0.

#### Scenario: Boards as text
- **GIVEN** boards `beta` named `Beta work` and `alpha` named `Alpha project` exist
- **WHEN** the checker runs `kaban board list`
- **THEN** the exit code is 0 and standard output has exactly two lines: the first holds `alpha` and `Alpha project`, the second `beta` and `Beta work`

#### Scenario: No boards
- **WHEN** the checker runs `kaban board list` against the empty server, and again with `--json`
- **THEN** both runs exit 0, the first prints nothing, and the second prints JSON equal to `{"boards": []}`

### Requirement: Create a board
`kaban board create <key> <name>` SHALL send `POST /api/v1/boards` with `key`, `name` and the actor. Its text output SHALL be one line holding the new board's key and name.

#### Scenario: Board is created
- **WHEN** the checker runs `kaban board create alpha "Alpha project"`
- **THEN** the exit code is 0, standard output holds `alpha` and `Alpha project`, and `GET /api/v1/boards` through the API lists a board with key `alpha` and name `Alpha project`

#### Scenario: Invalid key
- **WHEN** the checker runs `kaban board create Alpha-1 "A"`
- **THEN** the exit code is 1, standard output is empty, and `GET /api/v1/boards` through the API returns `{"boards": []}`

#### Scenario: Duplicate key
- **GIVEN** a board `alpha` named `Alpha project` exists
- **WHEN** the checker runs `kaban board create alpha Other`
- **THEN** the exit code is 5 and the board `alpha` through the API is still named `Alpha project`

#### Scenario: Missing name
- **WHEN** the checker runs `kaban board create alpha`
- **THEN** the exit code is 2 and `GET /api/v1/boards` through the API returns `{"boards": []}`

### Requirement: List cards
`kaban card list [--lane <lane>]` SHALL send `GET /api/v1/boards/<board>/cards`, with `?lane=<lane>` when a lane is given. Its text output SHALL be one line per card, in the API's order, holding the card's id, lane and title. With no cards it SHALL print nothing and exit 0.

#### Scenario: Cards as text
- **GIVEN** cards titled `First` and `Second` were created on board `alpha` in that order, and `Second` was moved to `propose`
- **WHEN** the checker runs `kaban card list --board alpha`
- **THEN** the exit code is 0 and standard output has exactly two lines: the first holds the id of `First`, `inbox` and `First`; the second the id of `Second`, `propose` and `Second`

#### Scenario: One lane
- **GIVEN** cards titled `First` in `inbox` and `Second` in `propose` on board `alpha`
- **WHEN** the checker runs `kaban card list --board alpha --lane propose --json`
- **THEN** standard output parses as JSON equal to the body of `GET /api/v1/boards/alpha/cards?lane=propose` through the API, holding only `Second`

#### Scenario: Unknown board
- **WHEN** the checker runs `kaban card list --board nosuch`
- **THEN** the exit code is 4 and standard output is empty

#### Scenario: Unknown lane
- **GIVEN** a board `alpha` exists
- **WHEN** the checker runs `kaban card list --board alpha --lane done`
- **THEN** the exit code is 1

### Requirement: Add a card
`kaban card add <title>` SHALL send `POST /api/v1/boards/<board>/cards` with `title`, the actor, and only the fields whose options are given. Its text output SHALL start with the new card's id.

#### Scenario: Title only
- **GIVEN** a board `alpha` exists
- **WHEN** the checker runs `kaban card add "Fix the login page" --board alpha --json`
- **THEN** the exit code is 0, and the printed card has `title` `"Fix the login page"`, `lane` `"inbox"`, `body` `""`, `depends_on` `[]`, and `null` for `type`, `goal`, `impact`, `urgency`, `source`, `repo`, `change`, `ai_budget_usd` and `external_ref`

#### Scenario: Text output starts with the id
- **GIVEN** a board `alpha` exists
- **WHEN** the checker runs `kaban card add "A" --board alpha`
- **THEN** standard output starts with the id of the only card that `GET /api/v1/boards/alpha/cards` through the API lists

#### Scenario: Unknown board
- **WHEN** the checker runs `kaban card add "A" --board nosuch`
- **THEN** the exit code is 4

### Requirement: Card field options
`card add` SHALL take `--type`, `--goal`, `--source`, `--repo`, `--change` and `--external-ref` as strings; `--impact` and `--urgency` as integers; `--ai-budget-usd` as a number; and `--depends-on <id>`, which may be repeated, as a list in the order given. A value that is not an integer or a number where one is required SHALL exit 2 without a request.

#### Scenario: Every field
- **GIVEN** card `<a>` exists on board `alpha`
- **WHEN** the checker runs `kaban card add "B" --board alpha --type duty:triage --goal g2 --impact 2 --urgency 3 --source agent --repo kaban --change add-x --depends-on <a> --ai-budget-usd 2.5 --external-ref ABC-123`
- **THEN** the exit code is 0, and the card listed through the API has `type` `"duty:triage"`, `goal` `"g2"`, `impact` 2, `urgency` 3, `source` `"agent"`, `repo` `"kaban"`, `change` `"add-x"`, `depends_on` `["<a>"]`, `ai_budget_usd` 2.5 and `external_ref` `"ABC-123"`

#### Scenario: Several dependencies keep their order
- **GIVEN** cards `<a>` and `<b>` exist on board `alpha`
- **WHEN** the checker runs `kaban card add "C" --board alpha --depends-on <b> --depends-on <a>`
- **THEN** the new card's `depends_on` through the API is `["<b>", "<a>"]`

#### Scenario: Not a number
- **GIVEN** a board `alpha` exists
- **WHEN** the checker runs `kaban card add "A" --board alpha --impact two`, then with `--impact 2.5`, then with `--ai-budget-usd cheap`
- **THEN** each run exits 2 and `GET /api/v1/boards/alpha/cards` through the API returns `{"cards": []}`

#### Scenario: A value the server refuses
- **GIVEN** a board `alpha` exists
- **WHEN** the checker runs `kaban card add "A" --board alpha --impact 5`, then `kaban card add "A" --board alpha --type bug`, then `kaban card add "A" --board alpha --depends-on task-999999`
- **THEN** each run exits 1 and `GET /api/v1/boards/alpha/cards` through the API returns `{"cards": []}`

### Requirement: Card body
`card add` SHALL take the card's body from `--body <text>`, or from `--body-file <path>`, where the path `-` means standard input, and send it unchanged. Giving both, a file that cannot be read, or contents that are not valid UTF-8 SHALL exit 2 without a request.

#### Scenario: Body as text
- **GIVEN** a board `alpha` exists
- **WHEN** the checker runs `kaban card add "A" --board alpha --body "The button does nothing." --json`
- **THEN** the printed card's `body` is `"The button does nothing."`

#### Scenario: Body from a file, unchanged
- **GIVEN** a board `alpha` exists and a file holds `Line one\n\tLine two\r\n` (with a real tab, line feed and carriage return)
- **WHEN** the checker runs `kaban card add "A" --board alpha --body-file <that file> --json`
- **THEN** the printed card's `body` is exactly `"Line one\n\tLine two\r\n"`

#### Scenario: Body from standard input
- **GIVEN** a board `alpha` exists
- **WHEN** the checker runs `kaban card add "A" --board alpha --body-file - --json` with `Piped text` on standard input
- **THEN** the printed card's `body` is `"Piped text"`

#### Scenario: Refused body sources
- **GIVEN** a board `alpha` exists and a file holds the bytes `FF FE`
- **WHEN** the checker runs `kaban card add "A" --board alpha` with both `--body x` and `--body-file <a readable file>`, then with `--body-file` naming a missing file, then with `--body-file` naming the `FF FE` file
- **THEN** each run exits 2 and `GET /api/v1/boards/alpha/cards` through the API returns `{"cards": []}`

### Requirement: Move a card
`kaban card move <id> <lane>` SHALL send `POST /api/v1/boards/<board>/cards/<id>/move` with the lane and the actor. Its text output SHALL be one line holding the card's id, its lane and its revision.

#### Scenario: Card is moved
- **GIVEN** a card `<id>` in `inbox` at revision 1 on board `alpha`
- **WHEN** the checker runs `kaban card move <id> propose --board alpha`
- **THEN** the exit code is 0, standard output holds `<id>`, `propose` and `2`, and the card through the API has `lane` `"propose"` and `revision` 2

#### Scenario: Move as JSON
- **GIVEN** a card `<id>` in `inbox` on board `alpha`
- **WHEN** the checker runs `kaban card move <id> verify --board alpha --json`
- **THEN** standard output parses as a JSON object with exactly the card field keys of the `cards` spec, with `lane` `"verify"`

#### Scenario: Move to the current lane
- **GIVEN** a card `<id>` in `propose` at revision 2 on board `alpha`
- **WHEN** the checker runs `kaban card move <id> propose --board alpha`
- **THEN** the exit code is 0 and the card through the API is still at revision 2

#### Scenario: Unknown card
- **GIVEN** a board `alpha` exists and card `<b>` exists on board `beta`
- **WHEN** the checker runs `kaban card move task-999999 propose --board alpha`, then `kaban card move <b> propose --board alpha`
- **THEN** both runs exit 4 and the card `<b>` through the API is still in its lane
