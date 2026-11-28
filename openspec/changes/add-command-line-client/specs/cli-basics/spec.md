# Spec Delta

## Purpose

A command-line client, `kaban`, lets people and agents work a Kaban board from any shell through the server's HTTP API alone, with settings that are set once, readable or JSON output, and exit codes a script can branch on. In the scenarios of the three `cli-*` specs, a Kaban server is running on a free port `P` with an empty data directory. The client is run with `KABAN_URL=http://127.0.0.1:P` and `KABAN_ACTOR=agent:test` and no other `KABAN_` variable, unless a scenario says otherwise. "The API" means HTTP requests sent directly to that server, and "a stand-in" is a small HTTP server written by the checker that answers as the scenario says. Every requirement is checked by running the command and looking at its exit code, its standard output and standard error, and the server's state through the API.

## ADDED Requirements

### Requirement: Command and help
The client SHALL be run as `kaban <command> [arguments] [options]`, with the commands `board list`, `board create`, `card list`, `card add`, `card move`, `card wait` and `watch`. `kaban --help` SHALL exit 0 and name every command on standard output. An unknown command or option SHALL exit 2 with a message on standard error, nothing on standard output, and no request sent.

#### Scenario: Help names every command
- **WHEN** the checker runs `kaban --help`
- **THEN** the exit code is 0 and standard output contains `board list`, `board create`, `card list`, `card add`, `card move`, `card wait` and `watch`

#### Scenario: Unknown command
- **WHEN** the checker runs `kaban card delete task-0001`
- **THEN** the exit code is 2, standard output is empty and standard error is not empty

#### Scenario: Unknown option sends nothing
- **GIVEN** a board `alpha` exists
- **WHEN** the checker runs `kaban card add "A" --board alpha --colour red`
- **THEN** the exit code is 2 and `GET /api/v1/boards/alpha/cards` through the API returns `{"cards": []}`

### Requirement: No command given
Run with no command, the client SHALL exit 2 without a request, write nothing to standard output, and write a usage message to standard error that names the commands and says that a server is started with `kaban-server`.

#### Scenario: Bare command
- **WHEN** the checker runs `kaban` with no arguments, with `KABAN_DATA_DIR` set as if to start a server
- **THEN** the exit code is 2, standard output is empty, standard error contains `kaban-server`, and the process has ended

### Requirement: HTTP API only
The client SHALL learn and change the board's state only through HTTP requests to the Kaban API under `/api/v1`, so it works the same against any server that answers that API.

#### Scenario: Works against a stand-in
- **GIVEN** a stand-in on a free port `Q` answers `GET /api/v1/boards` with status 200 and `{"boards": [{"key": "zeta", "name": "Zeta board", "created": "2026-01-02T03:04:05Z"}]}`
- **WHEN** the checker runs `kaban board list --url http://127.0.0.1:Q`
- **THEN** the exit code is 0 and standard output contains `zeta` and `Zeta board`

### Requirement: Server address
The client SHALL send its requests to the address given by `--url`, else by the setting `KABAN_URL`, else to `http://127.0.0.1:<KABAN_PORT>` when `KABAN_PORT` is set, else to `http://127.0.0.1:4100`. An address SHALL be `http://` or `https://`, a host, an optional port and an optional trailing `/`; anything else SHALL exit 2 without a request.

#### Scenario: Address from the setting
- **WHEN** the checker runs `kaban board list` with `KABAN_URL=http://127.0.0.1:P`
- **THEN** the exit code is 0

#### Scenario: The flag wins over the setting
- **GIVEN** nothing listens on port `Z`
- **WHEN** the checker runs `kaban board list --url http://127.0.0.1:P/` with `KABAN_URL=http://127.0.0.1:Z`
- **THEN** the exit code is 0

#### Scenario: Port setting when no address is set
- **WHEN** the checker runs `kaban board list` with `KABAN_URL` unset and `KABAN_PORT=P`
- **THEN** the exit code is 0

#### Scenario: Default address
- **GIVEN** the server runs on port 4100
- **WHEN** the checker runs `kaban board list` with neither `KABAN_URL` nor `KABAN_PORT` set
- **THEN** the exit code is 0

#### Scenario: Malformed address
- **WHEN** the checker runs `kaban board list --url ftp://127.0.0.1:P`, and again with `--url 127.0.0.1:P`, and again with `--url http://127.0.0.1:P/api/v1`
- **THEN** each run exits 2 with a message on standard error

### Requirement: Proxy settings are ignored
The client SHALL connect to the server directly, ignoring `HTTP_PROXY`, `HTTPS_PROXY`, `ALL_PROXY` and their lowercase forms.

#### Scenario: A dead proxy in the environment
- **GIVEN** nothing listens on port `Z`
- **WHEN** the checker runs `kaban board list` with `HTTP_PROXY`, `http_proxy`, `ALL_PROXY` and `all_proxy` all set to `http://127.0.0.1:Z`
- **THEN** the exit code is 0

### Requirement: Server unreachable
When no HTTP answer arrives (nothing listens, the name does not resolve, or no answer within 10 seconds), the client SHALL exit 3 with a message on standard error that names the address it tried.

#### Scenario: Nothing listens
- **GIVEN** nothing listens on port `Z`
- **WHEN** the checker runs `kaban board list --url http://127.0.0.1:Z`
- **THEN** the exit code is 3 within 15 seconds, standard output is empty and standard error contains `127.0.0.1:Z`

#### Scenario: No answer in time
- **GIVEN** a stand-in on port `Q` accepts connections but never answers
- **WHEN** the checker runs `kaban board list --url http://127.0.0.1:Q`
- **THEN** the exit code is 3, between 10 and 15 seconds after the start

### Requirement: Board setting
`card list`, `card add`, `card move` and `card wait` SHALL act on the board named by `--board`, else by the setting `KABAN_BOARD`. When neither is set, they SHALL exit 2 without a request.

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

### Requirement: Actor
`board create`, `card add` and `card move` SHALL send as `actor` the value of `--actor`, else of the setting `KABAN_ACTOR`. When neither is set, or the value is empty, they SHALL exit 2 without a request. Commands that only read SHALL NOT need an actor.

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

### Requirement: Lane names
Wherever the client takes a lane, it SHALL lowercase the value and replace each `_` and space with `-` before sending it. A value that is still not a lane is left for the server to refuse.

#### Scenario: Forgiving lane names on a move
- **GIVEN** a card `<id>` in `inbox` on board `alpha`
- **WHEN** the checker runs `kaban card move <id> needs_input --board alpha`, then `kaban card move <id> "Needs input" --board alpha`, then `kaban card move <id> PROPOSE --board alpha`
- **THEN** each run exits 0, and after the first and second the card's `lane` through the API is `needs-input`, and after the third `propose`

#### Scenario: Forgiving lane names in a filter
- **GIVEN** a card in `needs-input` and a card in `inbox` on board `alpha`
- **WHEN** the checker runs `kaban card list --lane Needs_Input --board alpha --json`
- **THEN** the output lists exactly the card in `needs-input`

#### Scenario: Unknown lane is the server's refusal
- **GIVEN** a card `<id>` in `inbox` on board `alpha`
- **WHEN** the checker runs `kaban card move <id> done --board alpha`
- **THEN** the exit code is 1 and the card's `lane` through the API is still `inbox`

### Requirement: Text is sent unchanged
Apart from lane names, the client SHALL send every text argument exactly as given, without trimming or other changes, and SHALL leave refusing text to the server.

#### Scenario: Accents and emoji
- **GIVEN** a board `alpha` exists
- **WHEN** the checker runs `kaban card add "Café déjà vu 👩‍💻" --board alpha`
- **THEN** the card's `title` through the API is exactly `Café déjà vu 👩‍💻`

#### Scenario: A line break in a title is the server's refusal
- **GIVEN** a board `alpha` exists
- **WHEN** the checker runs `kaban card add` with the title `A` followed by a line feed and `B`, and `--board alpha`
- **THEN** the exit code is 1 and `GET /api/v1/boards/alpha/cards` through the API returns `{"cards": []}`

### Requirement: JSON output
With `--json`, on success, standard output SHALL be exactly one JSON value followed by a line break, equal (as parsed JSON) to the body of the API's response to the request the command made. `watch` is the exception described in the `cli-events` spec.

#### Scenario: Board list as JSON
- **GIVEN** boards `alpha` and `beta` exist
- **WHEN** the checker runs `kaban board list --json`
- **THEN** the exit code is 0 and standard output parses as JSON equal to the body of `GET /api/v1/boards` through the API

#### Scenario: Created card as JSON
- **GIVEN** a board `alpha` exists
- **WHEN** the checker runs `kaban card add "A" --board alpha --json`
- **THEN** standard output parses as a JSON object with exactly the card field keys of the `cards` spec plus `body`, with `title` `"A"` and `lane` `"inbox"`

### Requirement: Text output
Without `--json`, a successful command SHALL write readable text to standard output, with the content each command's requirement names, and nothing to standard error. Text output is for people and MAY change between versions; scripts use `--json`.

#### Scenario: Quiet standard error on success
- **WHEN** the checker runs `kaban board create alpha "Alpha project"`
- **THEN** the exit code is 0, standard output is not empty and standard error is empty

### Requirement: Errors carry the server's message
When the server refuses a request, the client SHALL write nothing to standard output and SHALL write the server's `error` text unchanged to standard error: as one line of text, or with `--json` as one JSON object `{"error": <text>, "status": <HTTP status>}`. Errors with no HTTP answer, and usage errors, SHALL use the same JSON form with `status` `null`.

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

### Requirement: Exit codes
The client SHALL exit with 0 on success; 1 when the server refuses with any 4xx status other than 404 and 409; 2 on a usage error, before any request; 3 when the server cannot be reached; 4 on 404; 5 on 409; 6 on any other answer, including a 3xx or 5xx status and a body that is not the JSON the API defines; and 7 when `card wait` runs out of time.

#### Scenario: Refused, not found and conflict
- **GIVEN** a board `alpha` exists
- **WHEN** the checker runs `kaban card add "A" --board alpha --impact 5`, then `kaban card list --board nosuch`, then `kaban board create alpha Again`
- **THEN** the exit codes are 1, 4 and 5

#### Scenario: Other refusals count as refused
- **GIVEN** a stand-in on port `Q` answers every request with 421 and `{"error": "wrong host"}`
- **WHEN** the checker runs `kaban board list --url http://127.0.0.1:Q`
- **THEN** the exit code is 1 and standard error contains `wrong host`

#### Scenario: Server error
- **GIVEN** a stand-in on port `Q` answers every request with 500 and `{"error": "internal error"}`
- **WHEN** the checker runs `kaban board list --url http://127.0.0.1:Q`
- **THEN** the exit code is 6

#### Scenario: Not the API's JSON
- **GIVEN** a stand-in on port `Q` answers every request with 200, `Content-Type: text/html` and `<html></html>`
- **WHEN** the checker runs `kaban board list --url http://127.0.0.1:Q`
- **THEN** the exit code is 6

#### Scenario: Redirects are not followed
- **GIVEN** a stand-in on port `Q` answers every request with 302 and `Location: http://127.0.0.1:P/api/v1/boards`
- **WHEN** the checker runs `kaban board list --url http://127.0.0.1:Q`
- **THEN** the exit code is 6 and standard output is empty
