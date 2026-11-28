# Spec Delta

## Purpose

Groups cards into boards, one per project, so that one server can hold several projects' work while every card, file and event says which board it belongs to.

## ADDED Requirements

### Requirement: Board identity
A board SHALL have a `key` and a `name`. The key SHALL match `^[a-z][a-z0-9]{1,19}$` (2 to 20 characters: a lowercase letter, then lowercase letters or digits) and SHALL be unique on the server. The name SHALL be a non-empty single-line string. A board returned by the API SHALL be a JSON object with exactly the keys `key`, `name` and `created`, where `created` is a timestamp in the form given in the `cards` spec.

#### Scenario: Board has exactly its keys
- **WHEN** a client sends `POST /boards` with `{"key": "alpha", "name": "Alpha project", "actor": "owner"}`
- **THEN** the response body has exactly the keys `key`, `name` and `created`, with `key` `"alpha"` and `name` `"Alpha project"`

### Requirement: Create a board
`POST /boards` with a JSON body `{"key": <string>, "name": <string>, "actor": <string>}` SHALL create the board and answer 201 with it. The body SHALL contain no other keys. A new board has no cards.

#### Scenario: Create a board
- **GIVEN** no board `alpha` exists
- **WHEN** a client sends `POST /boards` with `{"key": "alpha", "name": "Alpha project", "actor": "owner"}`
- **THEN** the response status is 201
- **AND** `GET /boards/alpha/cards` answers 200 with `{"cards": []}`

### Requirement: Invalid board create is refused without effect
A board create SHALL be refused with 400 when the body is not a JSON object, `key` is missing or does not match the key pattern, `name` is missing, empty, only whitespace or contains a line break, `actor` is missing or empty, or the body has another key; and with 409 when a board with that key already exists. A refused create SHALL change no board and write nothing.

#### Scenario: Invalid key
- **WHEN** a client sends `POST /boards` with `{"key": "Alpha-1", "name": "A", "actor": "owner"}`
- **THEN** the response status is 400
- **AND** `GET /boards` returns the same boards as before

#### Scenario: Duplicate key
- **GIVEN** a board `alpha` exists with name `Alpha project`
- **WHEN** a client sends `POST /boards` with `{"key": "alpha", "name": "Other", "actor": "owner"}`
- **THEN** the response status is 409
- **AND** `GET /boards` still shows board `alpha` with name `Alpha project`

### Requirement: List boards
`GET /boards` SHALL answer 200 with `{"boards": [...]}` holding every board. The order is not specified.

#### Scenario: Empty server
- **GIVEN** the server is started on an empty data directory
- **WHEN** a client sends `GET /boards`
- **THEN** the response status is 200 and the body is `{"boards": []}`

#### Scenario: Created board is listed
- **GIVEN** a client created board `alpha`
- **WHEN** the client sends `GET /boards`
- **THEN** `boards` contains one entry with `key` `"alpha"`, equal to the create response

### Requirement: Unknown board
Every request under `/boards/<key>/` for a key that names no board SHALL answer 404 and change nothing.

#### Scenario: Card create on an unknown board
- **GIVEN** no board `nosuch` exists
- **WHEN** a client sends `POST /boards/nosuch/cards` with `{"title": "A", "actor": "owner"}`
- **THEN** the response status is 404
- **AND** `GET /boards` returns the same boards as before

### Requirement: Board file
Each board SHALL be stored as the file `boards/<key>/board.md` in the data directory, with frontmatter holding exactly `key`, `name` and `created`, in the frontmatter format of the `card-files` spec.

#### Scenario: Create writes the board file
- **WHEN** a client creates board `alpha` with name `Alpha project`
- **THEN** the data directory contains `boards/alpha/board.md`, whose frontmatter has exactly the keys `key`, `name` and `created`, with values equal to the create response

### Requirement: Boards survive a restart
On start, the server SHALL serve every board it created earlier, with the same key, name and created time.

#### Scenario: Restart keeps boards
- **GIVEN** board `alpha` was created and the server was then stopped
- **WHEN** the server is started again on the same data directory and a client sends `GET /boards`
- **THEN** `boards` contains `alpha` with the same `name` and `created` as before the stop
