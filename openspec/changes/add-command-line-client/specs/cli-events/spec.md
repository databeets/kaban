# Spec Delta

## Purpose

Lets a shell script or an agent react to the board without polling: `watch` prints each `card.moved` event as it arrives, and `card wait` returns once a card is in a given lane. Both read the API's event stream and card list only. The scenarios use the setup described in the `cli-basics` spec; the checker runs the command in the background with its standard output connected to a pipe, changes the board through the API, and reads what the command prints, its exit code and when it ends.

## ADDED Requirements

### Requirement: Watch events
`kaban watch` SHALL open `GET /api/v1/events/stream`, with `?board=<board>` when a board is set by `--board` or `KABAN_BOARD`, unless `--all-boards` is given. It SHALL print each `card.moved` event within one second of receiving it, one line per event, flushed at once, and print nothing for comment lines.

#### Scenario: Events as text
- **GIVEN** a board `alpha` exists and `kaban watch --board alpha` is running
- **WHEN** a card is created on `alpha` through the API with actor `owner` and then moved to `propose` with actor `agent:triage`
- **THEN** within two seconds of each response the command has printed one more line: the first holds the card's id, `inbox` and `owner`; the second holds the card's id, `inbox`, `propose` and `agent:triage`

#### Scenario: Board filter
- **GIVEN** boards `alpha` and `beta` exist and `kaban watch --json` is running with `KABAN_BOARD=alpha`
- **WHEN** a card is created through the API on `beta` and then one on `alpha`
- **THEN** the command prints one line, for the `alpha` card

#### Scenario: All boards despite the setting
- **GIVEN** boards `alpha` and `beta` exist and `kaban watch --all-boards --json` is running with `KABAN_BOARD=alpha`
- **WHEN** a card is created through the API on `beta` and then one on `alpha`
- **THEN** the command prints two lines, the `beta` event first

#### Scenario: Nothing printed while idle
- **GIVEN** `kaban watch --all-boards` is running
- **WHEN** 20 seconds pass with no change on the server
- **THEN** the command has printed nothing and is still running

### Requirement: Watch output as JSON
With `--json`, `watch` SHALL print each event as one line holding the event's JSON object, equal (as parsed JSON) to the `data` of the stream message.

#### Scenario: One event per line
- **GIVEN** a subscriber is connected to `GET /api/v1/events/stream` through the API, and `kaban watch --all-boards --json` is running
- **WHEN** a card is created and then moved through the API
- **THEN** the command prints exactly two lines, each parsing as a JSON object equal to the event the subscriber received, in the same order

### Requirement: Watch ends
`watch` SHALL run until it is interrupted, then exit 0. When the stream ends or the connection is lost, it SHALL exit 3. A board that does not exist SHALL exit 4.

#### Scenario: Interrupted
- **GIVEN** `kaban watch --all-boards` is running
- **WHEN** the checker sends it SIGINT
- **THEN** it exits 0 within two seconds

#### Scenario: Server stops
- **GIVEN** `kaban watch --all-boards` is running
- **WHEN** the server is stopped
- **THEN** the command exits 3 within five seconds

#### Scenario: Unknown board
- **WHEN** the checker runs `kaban watch --board nosuch`
- **THEN** the exit code is 4 and standard output is empty

### Requirement: Wait for a lane
`kaban card wait <id> <lane>` SHALL exit 0 once the card is in that lane: at once if it already is, otherwise within two seconds of the response to the change that moves it there. On success it SHALL print the card: one line holding its id and lane, or with `--json` the card object as the API lists it.

#### Scenario: Already in the lane
- **GIVEN** a card `<id>` in `propose` on board `alpha`
- **WHEN** the checker runs `kaban card wait <id> propose --board alpha --json`
- **THEN** the exit code is 0 within two seconds, and standard output parses as a JSON object equal to the card's entry in `GET /api/v1/boards/alpha/cards` through the API

#### Scenario: Moved while waiting
- **GIVEN** a card `<id>` in `inbox` on board `alpha`, and `kaban card wait <id> approve --board alpha` has been running for two seconds
- **WHEN** the card is moved through the API to `propose`, and then to `approve`
- **THEN** the command is still running after the first move, and exits 0 within two seconds of the response to the second, having printed a line holding `<id>` and `approve`

#### Scenario: Forgiving lane name
- **GIVEN** a card `<id>` in `inbox` on board `alpha`, and `kaban card wait <id> Needs_Input --board alpha` is running
- **WHEN** the card is moved through the API to `needs-input`
- **THEN** the command exits 0 within two seconds of the response

### Requirement: Wait survives a reconnect
When the connection to the stream is lost while `card wait` runs, it SHALL keep trying to reconnect until it succeeds or its time runs out, and after each reconnect SHALL check the card's lane again.

#### Scenario: Server restarted while waiting
- **GIVEN** a card `<id>` in `inbox` on board `alpha`, and `kaban card wait <id> verify --board alpha` is running
- **WHEN** the server is stopped for three seconds and started again on the same port and data directory, and five seconds later the card is moved through the API to `verify`
- **THEN** the command is still running before the move, and exits 0 within two seconds of the move's response

#### Scenario: Move made while the server was away from the client
- **GIVEN** a card `<id>` in `inbox` on board `alpha`, and `kaban card wait <id> verify --board alpha` is running
- **WHEN** the server is stopped and started again on the same port and data directory, and the card is moved through the API to `verify` before the command has reconnected
- **THEN** the command exits 0 within five seconds of the server's restart

### Requirement: Wait time limit
With `--timeout <seconds>` (a positive number), `card wait` SHALL exit 7, printing nothing on standard output, when the card is not in the lane within that time. Without it, `card wait` SHALL wait without limit. A timeout that is not a positive number SHALL exit 2 without a request.

#### Scenario: Time runs out
- **GIVEN** a card `<id>` in `inbox` on board `alpha`
- **WHEN** the checker runs `kaban card wait <id> archive --board alpha --timeout 3`
- **THEN** the exit code is 7, between 3 and 6 seconds after the start, and standard output is empty

#### Scenario: Bad timeouts
- **WHEN** the checker runs `kaban card wait task-0001 archive --board alpha --timeout 0`, then with `--timeout -1`, then with `--timeout soon`
- **THEN** each run exits 2

### Requirement: Wait refusals
`card wait` SHALL exit 4 when the board does not exist or the card is not on it, and exit 1 when the server refuses the lane, before waiting.

#### Scenario: Unknown card
- **GIVEN** a board `alpha` exists and no card `task-999999` exists
- **WHEN** the checker runs `kaban card wait task-999999 propose --board alpha`
- **THEN** the exit code is 4 within five seconds

#### Scenario: Unknown lane
- **GIVEN** a card `<id>` in `inbox` on board `alpha`
- **WHEN** the checker runs `kaban card wait <id> done --board alpha`
- **THEN** the exit code is 1 within five seconds
