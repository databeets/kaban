# Spec Delta

## ADDED Requirements

### Requirement: Board deletes in watch
As an exception to "Watch events", `watch` SHALL also print each `board.deleted` event, within one second of receiving it: as text, one line holding the board's key, `deleted` and the actor; with `--json`, the event as received. With `--all-boards` it SHALL then keep running.

#### Scenario: A delete as text
- **GIVEN** boards `alpha` and `beta` exist and `kaban watch --all-boards` is running
- **WHEN** a client deletes `alpha` through the API with actor `owner`
- **THEN** within two seconds of the response the command has printed one line that holds `alpha`, `deleted` and `owner`, and it is still running

#### Scenario: A delete as JSON
- **GIVEN** a subscriber is connected to `GET /api/v1/events/stream` through the API, and `kaban watch --all-boards --json` is running
- **WHEN** a client deletes `alpha` through the API
- **THEN** the command prints one line, parsing as a JSON object equal to the `board.deleted` event the subscriber received

### Requirement: Watch of a deleted board ends
A `watch` that follows one board SHALL, after printing that board's `board.deleted` event, exit 4 with a message naming the board on standard error, rather than 3 for a lost stream.

#### Scenario: The followed board is deleted
- **GIVEN** a board `alpha` exists and `kaban watch --board alpha` is running
- **WHEN** a client deletes `alpha` through the API
- **THEN** within two seconds of the response the command has printed one line holding `alpha` and `deleted`, and has exited 4 with standard error containing `alpha`

#### Scenario: Another board is deleted
- **GIVEN** boards `alpha` and `beta` exist and `kaban watch --board beta` is running
- **WHEN** a client deletes `alpha` through the API
- **THEN** two seconds later the command has printed nothing and is still running

### Requirement: Wait ends when its board is deleted
`card wait` SHALL exit 4, with nothing on standard output and a message naming the board on standard error, when its board is deleted while it waits: on that board's `board.deleted` event, or when, after a reconnect, the board no longer exists.

#### Scenario: Board deleted while waiting
- **GIVEN** a card `<id>` in `inbox` on board `alpha`, and `kaban card wait <id> archive --board alpha` has been running for two seconds
- **WHEN** a client deletes `alpha` through the API
- **THEN** the command exits 4 within two seconds of the response, with standard output empty and standard error containing `alpha`

#### Scenario: Board deleted while the server was away
- **GIVEN** a card `<id>` in `inbox` on board `alpha`, and `kaban card wait <id> archive --board alpha` is running
- **WHEN** the server is stopped, the board's folder is moved from `boards/alpha` into the deleted place by hand, and the server is started again on the same port and data directory
- **THEN** the command exits 4 within fifteen seconds of the restart, with standard output empty
