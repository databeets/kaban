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

### Requirement: Show a card
`kaban card show <id>` SHALL send `GET /api/v1/boards/<board>/cards/<id>` and no other request. With `--json`, standard output SHALL be the card as answered, as "JSON output" in `cli-basics` says. When the board has no card with that id, including a card on another board, it SHALL exit 4 with nothing on standard output.

#### Scenario: Card as JSON
- **GIVEN** a card `<id>` was created on board `alpha` with `--body "Steps"` and then moved to `propose`
- **WHEN** the checker runs `kaban card show <id> --board alpha --json`
- **THEN** the exit code is 0 and standard output parses as JSON equal to the body of `GET /api/v1/boards/alpha/cards/<id>` through the API, with `body` `"Steps"` and `lane` `"propose"`

#### Scenario: One read and nothing else
- **GIVEN** a stand-in on port `Q` records every request it receives and answers `GET /api/v1/boards/alpha/cards/task-0001` with 200 and `{"id": "task-0001", "board": "alpha", "title": "A", "lane": "inbox", "revision": 1, "body": ""}`
- **WHEN** the checker runs `kaban card show task-0001 --board alpha --url http://127.0.0.1:Q`
- **THEN** the exit code is 0 and the stand-in has received exactly one request, `GET /api/v1/boards/alpha/cards/task-0001`

#### Scenario: Unknown card
- **GIVEN** a board `alpha` exists and card `<b>` exists on board `beta`
- **WHEN** the checker runs `kaban card show task-999999 --board alpha`, then `kaban card show <b> --board alpha`
- **THEN** both runs exit 4 and standard output is empty

### Requirement: A shown card as text
Without `--json`, `card show` SHALL first print one line per card field, holding the field's name, `: ` and its value, in this order: `id`, `board`, `title`, `lane`, `type`, `goal`, `impact`, `urgency`, `source`, `repo`, `change`, `depends_on`, `ai_budget_usd`, `external_ref`, `revision`, `lane_revision`, `created`, `updated`. A field that is not set (`null`, or an empty `depends_on`) SHALL show `-`, and `depends_on` SHALL show its ids in order, joined by `, `.

#### Scenario: Every field set
- **GIVEN** cards `<a>` and `<b>` exist on board `alpha`, and card `<c>` was created on `alpha` with `kaban card add "Fix it" --board alpha --type duty:triage --goal g2 --impact 2 --urgency 3 --source agent --repo kaban --change add-x --depends-on <b> --depends-on <a> --ai-budget-usd 2.5 --external-ref ABC-123`
- **WHEN** the checker runs `kaban card show <c> --board alpha`
- **THEN** the exit code is 0 and the first 18 lines of standard output are, in order: `id: <c>`, `board: alpha`, `title: Fix it`, `lane: inbox`, `type: duty:triage`, `goal: g2`, `impact: 2`, `urgency: 3`, `source: agent`, `repo: kaban`, `change: add-x`, `depends_on: <b>, <a>`, `ai_budget_usd: 2.5`, `external_ref: ABC-123`, `revision: 1`, `lane_revision: 1`, `created: <created>` and `updated: <updated>`, where `<created>` and `<updated>` are the card's values through the API

#### Scenario: Fields that are not set
- **GIVEN** a card `<id>` created on board `alpha` with a title only
- **WHEN** the checker runs `kaban card show <id> --board alpha`
- **THEN** standard output holds the lines `type: -`, `goal: -`, `impact: -`, `urgency: -`, `source: -`, `repo: -`, `change: -`, `depends_on: -`, `ai_budget_usd: -` and `external_ref: -`

### Requirement: A shown body as text
Without `--json`, when the body is not empty, `card show` SHALL print after the field lines one empty line and then the whole body, never shortened or wrapped, followed by a line feed unless the body already ends with one. When the body is empty, it SHALL print nothing after the field lines.

#### Scenario: Body after the fields
- **GIVEN** a card `<id>` created on board `alpha` with the body `Steps:` followed by a line feed and `1. Look`
- **WHEN** the checker runs `kaban card show <id> --board alpha`
- **THEN** standard output is the 18 field lines, an empty line, a line `Steps:` and a line `1. Look`, and ends with a line feed

#### Scenario: A long body in full
- **GIVEN** a card `<id>` on board `alpha` whose body is 2,000 lines, each of 99 characters `x` followed by a line feed (200,000 characters)
- **WHEN** the checker runs `kaban card show <id> --board alpha`
- **THEN** the exit code is 0, and standard output after its first 19 lines (the field lines and the empty line) is exactly the body

#### Scenario: An empty body
- **GIVEN** a card `<id>` created on board `alpha` with a title only
- **WHEN** the checker runs `kaban card show <id> --board alpha`
- **THEN** standard output is exactly 18 lines, the last one starting with `updated: `

### Requirement: Edit a card
`kaban card edit <id>` SHALL send `PATCH /api/v1/boards/<board>/cards/<id>` with `revision`, the actor, and exactly the fields the command line names, each as given. With `--json`, standard output SHALL be the card as answered.

#### Scenario: Edit the title
- **GIVEN** a card `<id>` titled `Old` with `impact` 2 on board `alpha`, at revision 1
- **WHEN** the checker runs `kaban card edit <id> --title New --latest --board alpha --json`
- **THEN** the exit code is 0, the printed card has `title` `"New"`, `impact` 2 and `revision` 2, and `GET /api/v1/boards/alpha/cards/<id>` through the API has `title` `"New"`

#### Scenario: Only the named fields are sent
- **GIVEN** a stand-in on port `Q` records every request it receives and answers `PATCH /api/v1/boards/alpha/cards/task-0001` with 200 and `{"id": "task-0001", "board": "alpha", "title": "A", "lane": "inbox", "revision": 4, "body": ""}`
- **WHEN** the checker runs `kaban card edit task-0001 --goal g1 --revision 3 --board alpha --url http://127.0.0.1:Q`
- **THEN** the exit code is 0 and the stand-in has received exactly one request: `PATCH /api/v1/boards/alpha/cards/task-0001` with a body that parses as JSON equal to `{"revision": 3, "actor": "agent:test", "goal": "g1"}`

### Requirement: Edit field options
`card edit` SHALL take `--title` as a string, and the field options of `card add` (`--type`, `--goal`, `--source`, `--repo`, `--change`, `--external-ref`, `--impact`, `--urgency`, `--ai-budget-usd`, and `--depends-on`, which may be repeated) with the same value rules, each sent as the field of the same name. A value that is not an integer or a number where one is required SHALL exit 2 without a request.

#### Scenario: Every field
- **GIVEN** cards `<a>`, `<b>` and `<c>` exist on board `alpha`, `<c>` titled `C` with no other field set
- **WHEN** the checker runs `kaban card edit <c> --board alpha --latest --title D --type duty:triage --goal g2 --impact 2 --urgency 3 --source agent --repo kaban --change add-x --depends-on <b> --depends-on <a> --ai-budget-usd 2.5 --external-ref ABC-123`
- **THEN** the exit code is 0, and the card through the API has `title` `"D"`, `type` `"duty:triage"`, `goal` `"g2"`, `impact` 2, `urgency` 3, `source` `"agent"`, `repo` `"kaban"`, `change` `"add-x"`, `depends_on` `["<b>", "<a>"]`, `ai_budget_usd` 2.5, `external_ref` `"ABC-123"` and `revision` 2

#### Scenario: Not a number
- **GIVEN** a card `<id>` on board `alpha` at revision 1
- **WHEN** the checker runs `kaban card edit <id> --board alpha --latest --impact two`, then with `--urgency 2.5` in place of `--impact two`, then with `--ai-budget-usd cheap`
- **THEN** each run exits 2 and the card through the API is still at revision 1

#### Scenario: A value the server refuses
- **GIVEN** a card `<id>` on board `alpha` at revision 1
- **WHEN** the checker runs `kaban card edit <id> --board alpha --latest --impact 5`, then `kaban card edit <id> --board alpha --latest --depends-on <id>`
- **THEN** each run exits 1, standard output is empty, and the card through the API is still at revision 1

### Requirement: Clearing a field
`card edit` SHALL take `--clear <field>`, which may be repeated, and send that field as `null`. `<field>` SHALL be the name of one of the field options other than `--title`, without its leading dashes, or that name with `_` in place of each `-`. Clearing a field more than once, in either spelling, SHALL be the same as clearing it once. Any other name, or a field that the same command also sets, SHALL exit 2 without a request.

#### Scenario: Fields cleared
- **GIVEN** a card `<id>` on board `alpha` with `goal` `g1`, `impact` 2, `ai_budget_usd` 1.5 and `depends_on` `["<a>"]`
- **WHEN** the checker runs `kaban card edit <id> --board alpha --latest --clear goal --clear depends-on --clear ai_budget_usd --json`
- **THEN** the exit code is 0 and the printed card has `goal` `null`, `depends_on` `[]`, `ai_budget_usd` `null` and `impact` 2

#### Scenario: Clearing is sent as null
- **GIVEN** a stand-in on port `Q` records every request it receives and answers `PATCH /api/v1/boards/alpha/cards/task-0001` with 200 and `{"id": "task-0001", "board": "alpha", "title": "A", "lane": "inbox", "revision": 2, "body": ""}`
- **WHEN** the checker runs `kaban card edit task-0001 --clear external-ref --revision 1 --board alpha --url http://127.0.0.1:Q`
- **THEN** the stand-in has received exactly one request, whose body parses as JSON equal to `{"revision": 1, "actor": "agent:test", "external_ref": null}`

#### Scenario: A field cleared twice
- **GIVEN** a stand-in on port `Q` records every request it receives and answers `PATCH /api/v1/boards/alpha/cards/task-0001` with 200 and `{"id": "task-0001", "board": "alpha", "title": "A", "lane": "inbox", "revision": 2, "body": ""}`
- **WHEN** the checker runs `kaban card edit task-0001 --clear external-ref --clear external_ref --clear external-ref --revision 1 --board alpha --url http://127.0.0.1:Q`
- **THEN** the exit code is 0 and the stand-in has received exactly one request, whose body parses as JSON equal to `{"revision": 1, "actor": "agent:test", "external_ref": null}`

#### Scenario: Names that cannot be cleared
- **GIVEN** a stand-in on port `Q` records every request it receives
- **WHEN** the checker runs `kaban card edit task-0001 --latest --board alpha --url http://127.0.0.1:Q` with `--clear title`, then with `--clear body`, then with `--clear colour`, then with `--goal g1 --clear goal`
- **THEN** each run exits 2, standard output is empty, and the stand-in has received no request

### Requirement: Body of an edit
`card edit` SHALL take the new body from `--body <text>`, or from `--body-file <path>`, where the path `-` means standard input, and send it unchanged; `--body ""` sends an empty body. Giving both, a file that cannot be read, contents that are not valid UTF-8, or empty contents read through `--body-file` SHALL exit 2 without a request.

#### Scenario: Body from standard input
- **GIVEN** a card `<id>` on board `alpha` with the body `First draft`
- **WHEN** the checker runs `kaban card edit <id> --board alpha --latest --body-file -` with `Decision: use files.` and a line feed on standard input
- **THEN** the exit code is 0 and the card's `body` through the API is exactly `"Decision: use files.\n"`

#### Scenario: Body emptied on purpose
- **GIVEN** a card `<id>` on board `alpha` with the body `First draft`
- **WHEN** the checker runs `kaban card edit <id> --board alpha --latest --body ""`
- **THEN** the exit code is 0 and the card's `body` through the API is `""`

#### Scenario: Empty standard input is refused
- **GIVEN** a card `<id>` on board `alpha` at revision 1 with the body `First draft`
- **WHEN** the checker runs `kaban card edit <id> --board alpha --latest --body-file -` with an empty standard input, and again with `--body-file` naming an empty file
- **THEN** each run exits 2 with a message on standard error, and the card through the API is still at revision 1 with the body `First draft`

#### Scenario: Refused body sources
- **GIVEN** a stand-in on port `Q` records every request it receives, and a file holds the bytes `FF FE`
- **WHEN** the checker runs `kaban card edit task-0001 --latest --board alpha --url http://127.0.0.1:Q` with both `--body x` and `--body-file <a readable file>`, then with `--body-file` naming a missing file, then with `--body-file` naming the `FF FE` file
- **THEN** each run exits 2 and the stand-in has received no request

### Requirement: Size of a body source
`card add` and `card edit` SHALL read at most 1,048,576 bytes of body through `--body-file`, from a file or from standard input. A source that holds more SHALL exit 2 without a request.

#### Scenario: A body file one byte too long
- **GIVEN** a board `alpha` exists and a file holds 1,048,577 bytes, each the letter `x`
- **WHEN** the checker runs `kaban card add "A" --board alpha --body-file <that file>`
- **THEN** the exit code is 2, standard output is empty, standard error is not empty, and `GET /api/v1/boards/alpha/cards` through the API returns `{"cards": []}`

#### Scenario: Standard input one byte too long
- **GIVEN** a stand-in on port `Q` records every request it receives
- **WHEN** the checker runs `kaban card edit task-0001 --title X --latest --board alpha --url http://127.0.0.1:Q --body-file -` with 1,048,577 bytes, each the letter `x`, on standard input
- **THEN** the exit code is 2, standard output is empty, and the stand-in has received no request

#### Scenario: A body file at the limit
- **GIVEN** a stand-in on port `Q` records every request it receives, accepts request bodies of any size, and answers `PATCH /api/v1/boards/alpha/cards/task-0001` with 200 and `{"id": "task-0001", "board": "alpha", "title": "A", "lane": "inbox", "revision": 2, "body": ""}`; and a file holds 1,048,576 bytes, each the letter `x`
- **WHEN** the checker runs `kaban card edit task-0001 --revision 1 --board alpha --url http://127.0.0.1:Q --body-file <that file>`
- **THEN** the exit code is 0 and the stand-in has received exactly one request, whose body's `body` is the file's 1,048,576 characters

### Requirement: A card read that is not usable
An answer to the client's `GET` of one card whose `revision` is not a JSON integer of at least 1 (`true`, `1.5` and `"1"` are not), or whose `body` is missing or not a string, SHALL be an unexpected answer: exit 6 with nothing on standard output, for `card show` and for the read of `card edit --latest`, which then SHALL send no edit.

#### Scenario: Unusable revision on show
- **GIVEN** a stand-in on port `Q` answers `GET /api/v1/boards/alpha/cards/task-0001` with 200 and `{"id": "task-0001", "board": "alpha", "title": "A", "lane": "inbox", "revision": "1", "body": ""}`; in later runs the same with `revision` 0, then `true`, then `1.5`
- **WHEN** the checker runs `kaban card show task-0001 --board alpha --url http://127.0.0.1:Q` against each, and again with `--json`
- **THEN** each run exits 6, standard output is empty, and in the `--json` runs standard error is one JSON object with `status` 200

#### Scenario: No body on the read of an edit
- **GIVEN** a stand-in on port `Q` records every request it receives and answers `GET /api/v1/boards/alpha/cards/task-0001` with 200 and `{"id": "task-0001", "board": "alpha", "title": "A", "lane": "inbox", "revision": 1}`
- **WHEN** the checker runs `kaban card edit task-0001 --title X --latest --board alpha --url http://127.0.0.1:Q`, then `kaban card show task-0001 --board alpha --url http://127.0.0.1:Q`
- **THEN** both runs exit 6 with standard output empty, and the stand-in has received only the two `GET` requests

### Requirement: The revision an edit is based on
`card edit` SHALL be given exactly one of `--revision <n>` and `--latest`, which state what the edit is based on. Given neither, or both, it SHALL exit 2 without a request, with a message on standard error that names both options.

#### Scenario: Neither or both
- **GIVEN** a stand-in on port `Q` records every request it receives
- **WHEN** the checker runs `kaban card edit task-0001 --title X --board alpha --url http://127.0.0.1:Q`, then the same with `--revision 1 --latest` added
- **THEN** each run exits 2, standard output is empty, standard error contains `--revision` and `--latest`, and the stand-in has received no request

#### Scenario: Neither, as JSON
- **GIVEN** a card `<id>` on board `alpha` at revision 1 titled `Old`
- **WHEN** the checker runs `kaban card edit <id> --title New --board alpha --json`
- **THEN** the exit code is 2, standard output is empty, standard error is one JSON object whose `status` is `null`, and the card through the API is still titled `Old` at revision 1

### Requirement: An edit at a stated revision
With `--revision <n>`, `card edit` SHALL send `n` as `revision` without reading the card first. A `--revision` that is not a positive integer SHALL exit 2 without a request.

#### Scenario: A stated revision that is stale
- **GIVEN** a card `<id>` titled `Old` on board `alpha` was created (revision 1) and moved to `propose` (revision 2)
- **WHEN** the checker runs `kaban card edit <id> --title Late --revision 1 --board alpha`
- **THEN** the exit code is 5, standard output is empty, and the card through the API is still titled `Old` at revision 2

#### Scenario: A stated revision that is current
- **GIVEN** a card `<id>` titled `Old` on board `alpha` was created (revision 1) and moved to `propose` (revision 2)
- **WHEN** the checker runs `kaban card edit <id> --title New --revision 2 --board alpha`
- **THEN** the exit code is 0 and the card through the API is titled `New` at revision 3

#### Scenario: Revisions that are not positive integers
- **GIVEN** a stand-in on port `Q` records every request it receives
- **WHEN** the checker runs `kaban card edit task-0001 --title X --board alpha --url http://127.0.0.1:Q` with `--revision 0`, then `--revision -1`, then `--revision 1.5`, then `--revision two`
- **THEN** each run exits 2 and the stand-in has received no request

### Requirement: An edit at the latest revision
With `--latest`, `card edit` SHALL first send `GET` of the card and then send the edit with the `revision` of that answer, so the edit is checked only against changes made between that read and the write.

#### Scenario: Read before the write
- **GIVEN** a stand-in on port `Q` records every request it receives and answers `GET /api/v1/boards/alpha/cards/task-0001` with 200 and `{"id": "task-0001", "board": "alpha", "title": "A", "lane": "inbox", "revision": 7, "body": ""}`, and `PATCH` of the same path with 200 and the same card at revision 8 with `title` `"B"`
- **WHEN** the checker runs `kaban card edit task-0001 --title B --latest --board alpha --url http://127.0.0.1:Q`
- **THEN** the exit code is 0 and the stand-in has received exactly two requests: the `GET`, then the `PATCH` with a body that parses as JSON equal to `{"revision": 7, "actor": "agent:test", "title": "B"}`

#### Scenario: A change between the read and the write
- **GIVEN** a stand-in on port `Q` answers `GET /api/v1/boards/alpha/cards/task-0001` with 200 and `{"id": "task-0001", "board": "alpha", "title": "A", "lane": "inbox", "revision": 1, "body": ""}`, and `PATCH` of the same path with 409 and `{"error": "stale revision", "card": {"id": "task-0001", "board": "alpha", "title": "Other", "lane": "inbox", "revision": 2, "body": ""}}`
- **WHEN** the checker runs `kaban card edit task-0001 --title B --latest --board alpha --url http://127.0.0.1:Q`
- **THEN** the exit code is 5 and standard output is empty

### Requirement: The help on the latest revision
`kaban card edit --help` SHALL say that with `--latest` the client reads the card and then writes, which protects only against a change between that read and the write, and that a caller who decided on an earlier read passes `--revision` with the revision it read.

#### Scenario: Help on the two options
- **WHEN** the checker runs `kaban card edit --help`
- **THEN** the exit code is 0 and standard output contains `--revision`, `--latest` and `between that read and the write`

### Requirement: An edit must name a field
`card edit` with `--revision` or `--latest` but none of `--title`, the field options, `--clear`, `--body` and `--body-file` SHALL exit 2 without a request.

#### Scenario: Nothing to change
- **GIVEN** a stand-in on port `Q` records every request it receives
- **WHEN** the checker runs `kaban card edit task-0001 --latest --board alpha --url http://127.0.0.1:Q`, and again with `--revision 1` in place of `--latest`
- **THEN** each run exits 2, standard output is empty, standard error is not empty, and the stand-in has received no request

### Requirement: Edit output
Without `--json`, a successful `card edit` SHALL print one line holding the card's id, its lane and `revision <n>` with the answer's revision, followed by the word `unchanged` when that revision equals the revision the edit was based on.

#### Scenario: A change
- **GIVEN** a card `<id>` in `inbox` on board `alpha` at revision 1 with title `Old`
- **WHEN** the checker runs `kaban card edit <id> --title New --latest --board alpha`
- **THEN** the exit code is 0, and standard output is one line holding `<id>`, `inbox` and `revision 2`, and not `unchanged`

#### Scenario: An edit that changes nothing
- **GIVEN** a card `<id>` on board `alpha` at revision 1 with title `Same`
- **WHEN** the checker runs `kaban card edit <id> --title Same --latest --board alpha`
- **THEN** the exit code is 0, standard output is one line holding `<id>`, `revision 1` and `unchanged`, and the card through the API is still at revision 1

### Requirement: Edit of a card that does not exist
`card edit` SHALL exit 4 when the board has no card with that id, including a card on another board. When its own read for `--latest` finds no card, it SHALL send no edit.

#### Scenario: Unknown card
- **GIVEN** a board `alpha` exists and card `<b>` exists on board `beta` at revision 1
- **WHEN** the checker runs `kaban card edit task-999999 --title X --latest --board alpha`, then `kaban card edit <b> --title X --board alpha --revision 1`
- **THEN** both runs exit 4, standard output is empty, and `<b>` through the API is still at revision 1

#### Scenario: No edit after a failed read
- **GIVEN** a stand-in on port `Q` records every request it receives and answers every request with 404 and `{"error": "no such card"}`
- **WHEN** the checker runs `kaban card edit task-0001 --title X --latest --board alpha --url http://127.0.0.1:Q`
- **THEN** the exit code is 4, and the stand-in has received exactly one request, `GET /api/v1/boards/alpha/cards/task-0001`

### Requirement: Move based on a revision
`card move` SHALL take `--revision <n>` and send `n` as `revision` in the move body; without it, the body SHALL hold only the lane and the actor, as before. A `--revision` that is not a positive integer SHALL exit 2 without a request.

#### Scenario: Revision in the move
- **GIVEN** a stand-in on port `Q` records every request it receives and answers `POST /api/v1/boards/alpha/cards/task-0001/move` with 200 and `{"id": "task-0001", "board": "alpha", "title": "A", "lane": "implement", "revision": 5}`
- **WHEN** the checker runs `kaban card move task-0001 implement --revision 4 --board alpha --url http://127.0.0.1:Q`, then `kaban card move task-0001 implement --board alpha --url http://127.0.0.1:Q`
- **THEN** both runs exit 0; the first request's body parses as JSON equal to `{"lane": "implement", "actor": "agent:test", "revision": 4}` and the second's to `{"lane": "implement", "actor": "agent:test"}`

#### Scenario: A stale move
- **GIVEN** a card `<id>` in `approve` on board `alpha` at revision 4
- **WHEN** the checker runs `kaban card move <id> implement --revision 3 --board alpha --json`
- **THEN** the exit code is 5, standard output is empty, standard error is one JSON object whose `card` has `revision` 4 and `lane` `"approve"`, and the card through the API is still in `approve`

#### Scenario: A current move
- **GIVEN** a card `<id>` in `approve` on board `alpha` at revision 4
- **WHEN** the checker runs `kaban card move <id> implement --revision 4 --board alpha`
- **THEN** the exit code is 0 and the card through the API is in `implement` at revision 5

#### Scenario: Bad move revisions
- **GIVEN** a card `<id>` in `inbox` on board `alpha`
- **WHEN** the checker runs `kaban card move <id> propose --board alpha` with `--revision 0`, then `--revision -1`, then `--revision two`
- **THEN** each run exits 2 and the card through the API is still in `inbox`

### Requirement: List a card's comments
`kaban card comments <id>` SHALL send `GET /api/v1/boards/<board>/cards/<id>/comments` and no other request. With `--json`, standard output SHALL be the API's answer, as "JSON output" in `cli-basics` says. When the board has no card with that id, it SHALL exit 4 with nothing on standard output.

#### Scenario: Comments as JSON
- **GIVEN** card `<id>` on board `alpha` has a comment and a question, added through the API
- **WHEN** the checker runs `kaban card comments <id> --board alpha --json`
- **THEN** the exit code is 0 and standard output parses as JSON equal to the body of `GET /api/v1/boards/alpha/cards/<id>/comments` through the API

#### Scenario: Only the comments are read
- **GIVEN** a stand-in on port `Q` records every request it receives and answers `GET /api/v1/boards/alpha/cards/task-0001/comments` with status 200 and `{"comments": []}`
- **WHEN** the checker runs `kaban card comments task-0001 --board alpha --url http://127.0.0.1:Q`
- **THEN** the exit code is 0 and the stand-in has received exactly one request, `GET /api/v1/boards/alpha/cards/task-0001/comments`

#### Scenario: Comments of an unknown card
- **GIVEN** a board `alpha` exists and card `<b>` exists on board `beta`
- **WHEN** the checker runs `kaban card comments task-999999 --board alpha`, then `kaban card comments <b> --board alpha`
- **THEN** both runs exit 4 and standard output is empty

### Requirement: Comment headers as text
Without `--json`, `card comments` SHALL print for each comment, oldest first, a header line of fields separated by one tab each, like the client's other text outputs: its id, `created`, author and kind, then `answers <question id>` for an answer and `open` for a question that has no answer in the list. Consecutive comments SHALL be separated by one empty line. No comments SHALL print nothing.

#### Scenario: Question, answer and an open question
- **GIVEN** card `<id>` on board `alpha` has, through the API, the question `c1` by `agent:writer`, its answer `c2` by `owner`, and the question `c3` by `agent:writer` without an answer
- **WHEN** the checker runs `kaban card comments <id> --board alpha`
- **THEN** the exit code is 0 and standard output holds three header lines, in order: exactly `c1`, a tab, `c1`'s `created` as the API lists it, a tab, `agent:writer`, a tab and `question`; exactly `c2`, a tab, `c2`'s `created`, a tab, `owner`, a tab, `answer`, a tab and `answers c1`; exactly `c3`, a tab, `c3`'s `created`, a tab, `agent:writer`, a tab, `question`, a tab and `open`

#### Scenario: Comments apart
- **GIVEN** card `<id>` on board `alpha` has exactly two comments, with the texts `one` and `two`
- **WHEN** the checker runs `kaban card comments <id> --board alpha`
- **THEN** standard output is exactly five lines: the header starting with `c1` and a tab, `  one`, an empty line, the header starting with `c2` and a tab, and `  two`

#### Scenario: No comments
- **GIVEN** a card `<id>` on board `alpha` with no comments
- **WHEN** the checker runs `kaban card comments <id> --board alpha`
- **THEN** the exit code is 0 and standard output is empty

### Requirement: Comment text as text
Without `--json`, `card comments` SHALL print a comment's whole text after its header line, never shortened or wrapped, each line of the text preceded by two spaces.

#### Scenario: Text under its header
- **GIVEN** card `<id>` on board `alpha` has exactly one comment, with the text `Steps:` followed by a line feed and `1. Look`
- **WHEN** the checker runs `kaban card comments <id> --board alpha`
- **THEN** standard output is exactly three lines: the header starting with `c1` and a tab, then `  Steps:`, then `  1. Look`

#### Scenario: Long text kept whole
- **GIVEN** card `<id>` on board `alpha` has exactly one comment, whose text is 5,000 characters `a` with no line break
- **WHEN** the checker runs `kaban card comments <id> --board alpha`
- **THEN** standard output is exactly two lines, the second being two spaces followed by the 5,000 characters `a`

### Requirement: Add a comment
`kaban card comment <id>` SHALL send `POST /api/v1/boards/<board>/cards/<id>/comments` with the actor and the text, and no `kind` or `answers` unless "Questions and answers" says otherwise. With `--json`, standard output SHALL be the comment as answered.

#### Scenario: Comment as JSON
- **GIVEN** a card `<id>` on board `alpha` with no comments
- **WHEN** the checker runs `kaban card comment <id> --text "Started." --board alpha --json`
- **THEN** the exit code is 0, the printed comment has `id` `"c1"`, `kind` `"comment"`, `author` `"agent:test"` and `text` `"Started."`, and it equals, as parsed JSON, the one comment that `GET /api/v1/boards/alpha/cards/<id>/comments` lists through the API

#### Scenario: Exactly the comment is sent
- **GIVEN** a stand-in on port `Q` records every request it receives and answers `POST /api/v1/boards/alpha/cards/task-0001/comments` with 201 and `{"id": "c1", "kind": "comment", "answers": null, "author": "agent:test", "created": "2026-01-02T03:04:05Z", "text": "Hi"}`
- **WHEN** the checker runs `kaban card comment task-0001 --text Hi --board alpha --url http://127.0.0.1:Q`
- **THEN** the exit code is 0 and the stand-in has received exactly one request, with a body that parses as JSON equal to `{"actor": "agent:test", "text": "Hi"}`

### Requirement: Questions and answers
`card comment` SHALL send `"kind": "question"` when given `--question`, and `"kind": "answer"` with `"answers": <value>` when given `--answers <value>`, the value as given. Giving both SHALL exit 2 without a request.

#### Scenario: An agent asks
- **GIVEN** a card `<id>` on board `alpha` with no comments
- **WHEN** the checker runs `kaban card comment <id> --question --text "Which store?" --board alpha --actor agent:writer --json`
- **THEN** the exit code is 0, the printed comment has `kind` `"question"`, and the card through the API has `open_questions` `["c1"]`

#### Scenario: The owner answers
- **GIVEN** card `<id>` on board `alpha` has the question `c1`
- **WHEN** the checker runs `kaban card comment <id> --answers c1 --text "Files." --board alpha --actor owner --json`
- **THEN** the exit code is 0, the printed comment has `kind` `"answer"` and `answers` `"c1"`, and the card through the API has `open_questions` `[]`

#### Scenario: The question id is sent as given
- **GIVEN** a stand-in on port `Q` records every request it receives and answers `POST /api/v1/boards/alpha/cards/task-0001/comments` with 400 and `{"error": "answers: no such question"}`
- **WHEN** the checker runs `kaban card comment task-0001 --answers C01 --text x --board alpha --url http://127.0.0.1:Q`
- **THEN** the exit code is 1 and the stand-in has received exactly one request, with a body that parses as JSON equal to `{"actor": "agent:test", "kind": "answer", "answers": "C01", "text": "x"}`

#### Scenario: Question and answer at once
- **GIVEN** a stand-in on port `Q` records every request it receives
- **WHEN** the checker runs `kaban card comment task-0001 --question --answers c1 --text x --board alpha --url http://127.0.0.1:Q`
- **THEN** the exit code is 2 and the stand-in has received no request

### Requirement: Text of a comment
`card comment` SHALL take the text from exactly one of `--text <text>` and `--text-file <path>`, where the path `-` means standard input, and send it unchanged. Neither or both, a file that cannot be read, contents that are not valid UTF-8, or empty contents read through `--text-file` SHALL exit 2 without a request.

#### Scenario: Text from standard input
- **GIVEN** a card `<id>` on board `alpha` with no comments
- **WHEN** the checker runs `kaban card comment <id> --text-file - --board alpha` with `Line one`, a line feed, a tab and `Line two` on standard input
- **THEN** the exit code is 0 and the comment's `text` through the API is exactly `"Line one\n\tLine two"`

#### Scenario: Refused text sources
- **GIVEN** a stand-in on port `Q` records every request it receives, and a file holds the bytes `FF FE`
- **WHEN** the checker runs `kaban card comment task-0001 --board alpha --url http://127.0.0.1:Q` with no text option, then with both `--text x` and `--text-file <a readable file>`, then with `--text-file` naming a missing file, then naming a directory, then naming the `FF FE` file, then with `--text-file -` and an empty standard input
- **THEN** each run exits 2 with a message on standard error, and the stand-in has received no request

### Requirement: Comment add output
Without `--json`, a successful `card comment` SHALL print one line holding the card's id, the new comment's id and its kind.

#### Scenario: One line for a question
- **GIVEN** a card `<id>` on board `alpha` with one comment
- **WHEN** the checker runs `kaban card comment <id> --question --text "Why?" --board alpha`
- **THEN** the exit code is 0 and standard output is one line holding `<id>`, `c2` and `question`

### Requirement: Comment refusals
`card comment` SHALL exit 4 when the card does not exist, 5 when the question already has an answer or the card's comments are full, and 1 when the server refuses the comment with 400, each with the server's message on standard error and nothing on standard output.

#### Scenario: Unknown card, answered question, unknown question
- **GIVEN** card `<id>` on board `alpha` has the question `c1` and its answer `c2`
- **WHEN** the checker runs `kaban card comment task-999999 --text x --board alpha`, then `kaban card comment <id> --answers c1 --text x --board alpha`, then `kaban card comment <id> --answers c9 --text x --board alpha`
- **THEN** the exit codes are 4, 5 and 1, standard output is empty each time, and the card through the API still has `comment_count` 2

#### Scenario: Comments full
- **GIVEN** a stand-in on port `Q` answers `POST /api/v1/boards/alpha/cards/task-0001/comments` with 409 and `{"error": "the card's comments are full"}`
- **WHEN** the checker runs `kaban card comment task-0001 --text x --board alpha --url http://127.0.0.1:Q`
- **THEN** the exit code is 5, standard output is empty, and standard error is one line containing `the card's comments are full`

### Requirement: Move based on a lane revision
`card move` SHALL take `--lane-revision <n>` and send `n` as `lane_revision` in the move body, with or without `--revision`; the body SHALL then hold it besides what "Move based on a revision" names. A `--lane-revision` that is not a positive integer SHALL exit 2 without a request, and a refused stale move SHALL exit 5 with the card as "A conflict carries the current card" says. With `--lane-revision` given, that text line SHALL also name the card's `lane_revision` as `lane revision <n>`.

#### Scenario: Lane revision in the move
- **GIVEN** a stand-in on port `Q` records every request it receives and answers `POST /api/v1/boards/alpha/cards/task-0001/move` with 200 and `{"id": "task-0001", "board": "alpha", "title": "A", "lane": "approve", "revision": 4}`
- **WHEN** the checker runs `kaban card move task-0001 approve --lane-revision 2 --board alpha --actor dispatcher --url http://127.0.0.1:Q`
- **THEN** the exit code is 0 and the request's body parses as JSON equal to `{"lane": "approve", "actor": "dispatcher", "lane_revision": 2}`

#### Scenario: The card has left the visit
- **GIVEN** a card `<id>` on board `alpha` was moved through the API to `propose`, then to `inbox` and back to `propose`, so its `lane_revision` is 4
- **WHEN** the checker runs `kaban card move <id> approve --lane-revision 2 --board alpha --actor dispatcher --json`
- **THEN** the exit code is 5, standard output is empty, standard error is one JSON object whose `card` has `lane` `"propose"` and `lane_revision` 4, and the card through the API is still in `propose`

#### Scenario: The conflict names the lane revision
- **GIVEN** a stand-in on port `Q` answers `POST /api/v1/boards/alpha/cards/task-0001/move` with 409 and `{"error": "stale lane revision", "card": {"id": "task-0001", "board": "alpha", "title": "A", "lane": "propose", "revision": 6, "lane_revision": 4, "body": ""}}`
- **WHEN** the checker runs `kaban card move task-0001 approve --lane-revision 2 --board alpha --actor dispatcher --url http://127.0.0.1:Q`
- **THEN** the exit code is 5, standard output is empty, and standard error is one line containing `stale lane revision`, `revision 6` and `lane revision 4`

#### Scenario: Bad lane revisions
- **GIVEN** a stand-in on port `Q` records every request it receives
- **WHEN** the checker runs `kaban card move task-0001 approve --board alpha --url http://127.0.0.1:Q` with `--lane-revision 0`, then `--lane-revision 1.5`, then `--lane-revision two`
- **THEN** each run exits 2 and the stand-in has received no request

### Requirement: Delete a board
`kaban board delete <key> --confirm <key>` SHALL send `POST /api/v1/boards/<key>/delete` with `actor` and `confirm`, the value of `--confirm` sent as it is. Its text output SHALL be one line holding `deleted`, the board's key, the number of cards the answer gives and the answer's `moved_to`. With `--json` it SHALL print the API's answer.

#### Scenario: Board deleted as text
- **GIVEN** board `alpha` named `Alpha project` has two cards
- **WHEN** the checker runs `kaban board delete alpha --confirm alpha --actor owner`
- **THEN** the exit code is 0, standard error is empty, and standard output is one line that holds `deleted`, `alpha`, `2` and the `moved_to` of the delete
- **AND** `GET /api/v1/boards` through the API does not list `alpha`, and the data directory holds the folder that line names

#### Scenario: Board deleted as JSON
- **GIVEN** board `alpha` has two cards
- **WHEN** the checker runs `kaban board delete alpha --confirm alpha --actor owner --json`
- **THEN** the exit code is 0 and standard output is one line parsing as a JSON object with exactly the keys `board`, `cards` and `moved_to`, `board.key` `"alpha"` and `cards` 2

### Requirement: The confirmation option
`board delete` SHALL require `--confirm` with a value equal to the key argument, compared exactly. Without it, or with another value, it SHALL exit 2 with a message on standard error and no request. It SHALL never ask a question or read standard input.

#### Scenario: No confirmation sends nothing
- **GIVEN** a stand-in on port `Q` records every request it receives
- **WHEN** the checker runs `kaban board delete alpha --actor owner --url http://127.0.0.1:Q`
- **THEN** the exit code is 2, standard output is empty, standard error is not empty, and the stand-in has received no request

#### Scenario: Another key sends nothing
- **GIVEN** a stand-in on port `Q` records every request it receives
- **WHEN** the checker runs `kaban board delete alpha --confirm beta --actor owner --url http://127.0.0.1:Q`, and again with `--confirm Alpha`
- **THEN** each run exits 2 and the stand-in has received no request

#### Scenario: No question at a terminal
- **GIVEN** a board `alpha` exists
- **WHEN** the checker runs `kaban board delete alpha --actor owner` with its standard input connected to a pseudo-terminal that nobody types into
- **THEN** the command exits 2 within five seconds, having printed nothing on standard output, and `GET /api/v1/boards` through the API still lists `alpha`

#### Scenario: No key
- **WHEN** the checker runs `kaban board delete --confirm alpha --actor owner`
- **THEN** the exit code is 2

### Requirement: The board to delete is the argument
`board delete` SHALL act on the board named by its key argument only. `KABAN_BOARD` SHALL NOT choose or change it, and `--board` SHALL be a usage error for this command (exit 2, no request).

#### Scenario: The setting does not choose the board
- **GIVEN** boards `alpha` and `beta` exist
- **WHEN** the checker runs `kaban board delete alpha --confirm alpha --actor owner` with `KABAN_BOARD=beta`
- **THEN** the exit code is 0, and `GET /api/v1/boards` through the API lists `beta` and not `alpha`

#### Scenario: The board option is refused
- **GIVEN** a stand-in on port `Q` records every request it receives
- **WHEN** the checker runs `kaban board delete alpha --confirm alpha --board alpha --actor owner --url http://127.0.0.1:Q`
- **THEN** the exit code is 2 and the stand-in has received no request

### Requirement: Board delete refusals
`board delete` SHALL exit 1 when the actor is not an owner of the board (403), 5 while an agent is working on one of its cards (409), with the server's message, which names those cards, on standard error, 4 when the board does not exist (404), and 6 when the server fails to move the folder (500). It SHALL print nothing on standard output then.

#### Scenario: Not an owner
- **GIVEN** a board `alpha` exists
- **WHEN** the checker runs `kaban board delete alpha --confirm alpha --actor agent:writer`
- **THEN** the exit code is 1, standard output is empty, and `GET /api/v1/boards` through the API still lists `alpha`

#### Scenario: An agent is working
- **GIVEN** card `<a>` on `alpha` is in `propose` with a run claimed by `dispatcher`
- **WHEN** the checker runs `kaban board delete alpha --confirm alpha --actor owner`, and again with `--json`
- **THEN** each run exits 5 with standard output empty; the first's standard error contains `<a>`, and the second's is one JSON object with `status` 409 and an `error` that contains `<a>`
- **AND** `GET /api/v1/boards` through the API still lists `alpha`

#### Scenario: Unknown board
- **WHEN** the checker runs `kaban board delete nosuch --confirm nosuch --actor owner`
- **THEN** the exit code is 4 and standard output is empty

#### Scenario: The folder cannot be moved
- **GIVEN** a board `alpha` exists and a person put a regular file named `deleted-boards` in the server's data directory
- **WHEN** the checker runs `kaban board delete alpha --confirm alpha --actor owner`
- **THEN** the exit code is 6, standard output is empty, and `GET /api/v1/boards` through the API still lists `alpha`
