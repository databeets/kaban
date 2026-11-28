# Spec Delta

## ADDED Requirements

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
