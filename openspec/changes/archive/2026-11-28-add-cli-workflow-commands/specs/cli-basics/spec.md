# Spec Delta

## MODIFIED Requirements

### Requirement: Command and help
The client SHALL be run as `kaban <command> [arguments] [options]`, with the commands `board list`, `board create`, `card list`, `card show`, `card add`, `card edit`, `card move`, `card wait`, `watch`, `workflow show` and `workflow replace`. `kaban --help` SHALL exit 0 and name every command on standard output. An unknown command or option SHALL exit 2 with a message on standard error, nothing on standard output, and no request sent.

#### Scenario: Help names every command
- **WHEN** the checker runs `kaban --help`
- **THEN** the exit code is 0 and standard output contains `board list`, `board create`, `card list`, `card show`, `card add`, `card edit`, `card move`, `card wait`, `watch`, `workflow show` and `workflow replace`

#### Scenario: Unknown command
- **WHEN** the checker runs `kaban card delete task-0001`
- **THEN** the exit code is 2, standard output is empty and standard error is not empty

#### Scenario: Unknown option sends nothing
- **GIVEN** a board `alpha` exists
- **WHEN** the checker runs `kaban card add "A" --board alpha --colour red`
- **THEN** the exit code is 2 and `GET /api/v1/boards/alpha/cards` through the API returns `{"cards": []}`

#### Scenario: Unknown workflow command
- **GIVEN** a stand-in on port `Q` records every request it receives
- **WHEN** the checker runs `kaban workflow edit --board alpha --url http://127.0.0.1:Q`, then `kaban workflow --board alpha --url http://127.0.0.1:Q`
- **THEN** each run exits 2, standard output is empty, standard error is not empty, and the stand-in has received no request

### Requirement: Board setting
`card list`, `card show`, `card add`, `card edit`, `card move`, `card wait`, `workflow show` and `workflow replace` SHALL act on the board named by `--board`, else by the setting `KABAN_BOARD`. When neither is set, they SHALL exit 2 without a request.

#### Scenario: Board from the setting
- **GIVEN** a board `alpha` exists
- **WHEN** the checker runs `kaban card add "A"` with `KABAN_BOARD=alpha`
- **THEN** the exit code is 0 and `GET /api/v1/boards/alpha/cards` through the API lists one card titled `A`

#### Scenario: The flag wins over the setting
- **GIVEN** boards `alpha` and `beta` exist
- **WHEN** the checker runs `kaban card add "B" --board beta` with `KABAN_BOARD=alpha`
- **THEN** the card titled `B` is listed on `beta` and not on `alpha`

#### Scenario: No board
- **WHEN** the checker runs `kaban card list` with `KABAN_BOARD` unset and no `--board`
- **THEN** the exit code is 2 and standard error is not empty

#### Scenario: No board for show or edit
- **GIVEN** a stand-in on port `Q` records every request it receives
- **WHEN** the checker runs `kaban card show task-0001 --url http://127.0.0.1:Q`, then `kaban card edit task-0001 --title X --latest --url http://127.0.0.1:Q`, both with `KABAN_BOARD` unset
- **THEN** each run exits 2 and the stand-in has received no request

#### Scenario: No board for the workflow commands
- **GIVEN** a stand-in on port `Q` records every request it receives
- **WHEN** the checker runs `kaban workflow show --url http://127.0.0.1:Q`, then `kaban workflow replace --example factory --actor owner --url http://127.0.0.1:Q`, both with `KABAN_BOARD` unset
- **THEN** each run exits 2, standard output is empty, and the stand-in has received no request

#### Scenario: Workflow board from the setting
- **GIVEN** board `docs` was created with the `document-review` example through the API
- **WHEN** the checker runs `kaban workflow show --json` with `KABAN_BOARD=docs`
- **THEN** the exit code is 0 and standard output parses as JSON equal to the body of `GET /api/v1/boards/docs/workflow` through the API

### Requirement: Actor
`board create`, `card add`, `card edit`, `card move` and `workflow replace` SHALL send as `actor` the value of `--actor`, else of the setting `KABAN_ACTOR`. When neither is set, or the value is empty, they SHALL exit 2 without a request. Commands that only read SHALL NOT need an actor.

#### Scenario: Actor reaches the event
- **GIVEN** a board `alpha` exists and a subscriber is connected to `GET /api/v1/events/stream` through the API
- **WHEN** the checker runs `kaban card add "A" --board alpha --actor agent:triage` with `KABAN_ACTOR=agent:test`
- **THEN** the subscriber receives a `card.moved` event whose `actor` is `agent:triage`

#### Scenario: Actor from the setting
- **GIVEN** a board `alpha` exists and a subscriber is connected to the stream through the API
- **WHEN** the checker runs `kaban card add "A" --board alpha`
- **THEN** the event's `actor` is `agent:test`

#### Scenario: No actor
- **WHEN** the checker runs `kaban board create other Other` with `KABAN_ACTOR` unset, and again with `KABAN_ACTOR` set to the empty string
- **THEN** each run exits 2, and `GET /api/v1/boards` through the API lists no board `other`

#### Scenario: Reads need no actor
- **WHEN** the checker runs `kaban board list` with `KABAN_ACTOR` unset
- **THEN** the exit code is 0

#### Scenario: An edit needs an actor
- **GIVEN** a stand-in on port `Q` records every request it receives
- **WHEN** the checker runs `kaban card edit task-0001 --title X --latest --board alpha --url http://127.0.0.1:Q` with `KABAN_ACTOR` unset, and again with `--revision 1` in place of `--latest`
- **THEN** each run exits 2 and the stand-in has received no request

#### Scenario: Show needs no actor
- **GIVEN** a card `<id>` on board `alpha`
- **WHEN** the checker runs `kaban card show <id> --board alpha` with `KABAN_ACTOR` unset
- **THEN** the exit code is 0

#### Scenario: A replacement needs an actor
- **GIVEN** a stand-in on port `Q` records every request it receives
- **WHEN** the checker runs `kaban workflow replace --example factory --board alpha --url http://127.0.0.1:Q` with `KABAN_ACTOR` unset, and again with `KABAN_ACTOR` set to the empty string
- **THEN** each run exits 2, standard output is empty, and the stand-in has received no request

#### Scenario: Showing a workflow needs no actor
- **GIVEN** a board `alpha` exists
- **WHEN** the checker runs `kaban workflow show --board alpha` with `KABAN_ACTOR` unset
- **THEN** the exit code is 0

#### Scenario: The actor of a replacement
- **GIVEN** a stand-in on port `Q` records every request it receives and answers `PUT /api/v1/boards/alpha/workflow` with 200 and the body of `GET /api/v1/boards/alpha/workflow` of a board with the default workflow
- **WHEN** the checker runs `kaban workflow replace --example factory --board alpha --actor owner --url http://127.0.0.1:Q` with `KABAN_ACTOR=agent:test`
- **THEN** the exit code is 0 and the stand-in received one `PUT` whose JSON body's `actor` is `"owner"`

### Requirement: Errors carry the server's message
When the server refuses a request, the client SHALL write nothing to standard output and SHALL write the server's `error` text to standard error: as one line of text, changed only as "Control characters in text output" says, or with `--json` unchanged, as one JSON object `{"error": <text>, "status": <status>}`, plus `card` and `lanes` where the two "A conflict ..." requirements say. Every other error SHALL use the same JSON form with `--json`, with `status` as "Status in a JSON error" says.

#### Scenario: Server's text on a refusal
- **GIVEN** a board `alpha` exists, and `E` is the `error` text of the API's 404 answer to `POST /api/v1/boards/alpha/cards/task-999999/move` with `{"lane": "propose", "actor": "agent:test"}`
- **WHEN** the checker runs `kaban card move task-999999 propose --board alpha`
- **THEN** standard output is empty and standard error contains `E`

#### Scenario: Refusal as JSON
- **GIVEN** a board `alpha` exists
- **WHEN** the checker runs `kaban board create alpha Again --json`
- **THEN** standard output is empty and standard error is one JSON object with `status` 409 and `error` equal to the `error` the API answers for the same request

#### Scenario: Unreachable as JSON
- **GIVEN** nothing listens on port `Z`
- **WHEN** the checker runs `kaban board list --url http://127.0.0.1:Z --json`
- **THEN** standard error is one JSON object whose `error` is a non-empty string and whose `status` is `null`

## ADDED Requirements

### Requirement: A conflict names the lanes that hold cards
For a refusal with status 409 whose body holds `lanes` as a list of strings, from any command, the client SHALL with `--json` add the key `lanes` to the JSON error object, equal to that list, and without `--json` write one line holding the server's `error` text and each of those lanes. Every other error object SHALL hold no `lanes` key. Such a refusal SHALL exit 5.

#### Scenario: Lanes in use as JSON
- **GIVEN** a stand-in on port `Q` answers `PUT /api/v1/boards/alpha/workflow` with 409 and `{"error": "lanes still hold cards", "lanes": ["implement", "verify"]}`
- **WHEN** the checker runs `kaban workflow replace --example document-review --board alpha --actor owner --url http://127.0.0.1:Q --json`
- **THEN** the exit code is 5, standard output is empty, and standard error is one JSON object with exactly the keys `error`, `status` and `lanes`: `error` `"lanes still hold cards"`, `status` 409 and `lanes` `["implement", "verify"]`

#### Scenario: Lanes in use as text
- **GIVEN** the stand-in of "Lanes in use as JSON"
- **WHEN** the checker runs `kaban workflow replace --example document-review --board alpha --actor owner --url http://127.0.0.1:Q`
- **THEN** the exit code is 5, standard output is empty, and standard error is one line containing `lanes still hold cards`, `implement` and `verify`

#### Scenario: Lanes in use on a real server
- **GIVEN** board `alpha` has the default workflow, one card in `implement` and one in `verify`
- **WHEN** the checker runs `kaban workflow replace --example document-review --board alpha --actor owner --json`
- **THEN** the exit code is 5, standard error is one JSON object whose `lanes` is `["implement", "verify"]`, and `GET /api/v1/boards/alpha/workflow` through the API still returns the default workflow

#### Scenario: A conflict without lanes
- **GIVEN** a stand-in on port `Q` answers `PUT /api/v1/boards/alpha/workflow` with 409 and `{"error": "the workflow file was changed by hand"}`; in a second run with 409 and `{"error": "x", "lanes": "implement"}`
- **WHEN** the checker runs `kaban workflow replace --example factory --board alpha --actor owner --url http://127.0.0.1:Q --json` against each
- **THEN** each run exits 5 and standard error is one JSON object with exactly the keys `error` and `status`, `status` being 409

#### Scenario: No lanes outside a 409
- **GIVEN** a stand-in on port `Q` answers every request with 400 and `{"error": "bad workflow", "lanes": ["inbox"]}`
- **WHEN** the checker runs `kaban workflow replace --example factory --board alpha --actor owner --url http://127.0.0.1:Q --json`
- **THEN** the exit code is 1 and standard error is one JSON object with exactly the keys `error` and `status`, `status` being 400
