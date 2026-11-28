# Spec Delta

## MODIFIED Requirements

### Requirement: Create a board
`POST /api/v1/boards` with a JSON body `{"key": <string>, "name": <string>, "actor": <string>}` SHALL create the board and answer 201 with it. The body MAY also contain `workflow`, a workflow definition as the `board-workflows` spec describes, which becomes the board's workflow; without it the board has the default workflow. The body SHALL contain no other keys. A new board has no cards.

#### Scenario: Create a board
- **GIVEN** no board `alpha` exists
- **WHEN** a client sends `POST /api/v1/boards` with `{"key": "alpha", "name": "Alpha project", "actor": "owner"}`
- **THEN** the response status is 201
- **AND** `GET /api/v1/boards/alpha/cards` answers 200 with `{"cards": []}`

#### Scenario: Create a board with a workflow
- **GIVEN** no board `docs` exists
- **WHEN** a client sends `POST /api/v1/boards` with `{"key": "docs", "name": "Design reviews", "actor": "owner", "workflow": <the document-review example of the board-workflows spec>}`
- **THEN** the response status is 201 and the body has exactly the keys `key`, `name` and `created`
- **AND** `GET /api/v1/boards/docs/workflow` answers 200 with `start` `"drafted"` and `GET /api/v1/boards/docs/cards` with `{"cards": []}`

### Requirement: Invalid board create is refused without effect
A board create SHALL be refused with 400 when the body is not a JSON object, `key` is missing or does not match the key pattern, `name` is missing, empty, only whitespace or contains a line break, `actor` is missing, empty or only whitespace, `workflow` is given but is not a valid workflow definition, or the body has another key (whatever its value, `null` included); and with 409 when a board with that key already exists. A refused create SHALL change no board and write nothing.

#### Scenario: Invalid key
- **WHEN** a client sends `POST /api/v1/boards` with `{"key": "Alpha-1", "name": "A", "actor": "owner"}`
- **THEN** the response status is 400
- **AND** `GET /api/v1/boards` returns the same boards as before and the data directory's `boards/` folder has the same entries as before

#### Scenario: Duplicate key
- **GIVEN** a board `alpha` exists with name `Alpha project`
- **WHEN** a client sends `POST /api/v1/boards` with `{"key": "alpha", "name": "Other", "actor": "owner"}`
- **THEN** the response status is 409
- **AND** `GET /api/v1/boards` still shows board `alpha` with name `Alpha project`, and `boards/alpha/board.md` is byte-for-byte unchanged

#### Scenario: Empty name
- **WHEN** a client sends `POST /api/v1/boards` with `{"key": "other", "name": "", "actor": "owner"}`
- **THEN** the response status is 400 with a JSON `error` body
- **AND** `GET /api/v1/boards` returns the same boards as before and the data directory's `boards/` folder has the same entries as before

#### Scenario: Whitespace-only name
- **WHEN** a client sends `POST /api/v1/boards` with `{"key": "other", "name": "   ", "actor": "owner"}`
- **THEN** the response status is 400 with a JSON `error` body
- **AND** `GET /api/v1/boards` returns the same boards as before and the data directory's `boards/` folder has the same entries as before

#### Scenario: Multi-line name
- **WHEN** a client sends `POST /api/v1/boards` with `{"key": "other", "name": "A\nB", "actor": "owner"}`
- **THEN** the response status is 400 with a JSON `error` body
- **AND** `GET /api/v1/boards` returns the same boards as before and the data directory's `boards/` folder has the same entries as before

#### Scenario: Missing actor on board create
- **WHEN** a client sends `POST /api/v1/boards` with `{"key": "other", "name": "Other"}`
- **THEN** the response status is 400 with a JSON `error` body
- **AND** `GET /api/v1/boards` returns the same boards as before and the data directory's `boards/` folder has the same entries as before

#### Scenario: Empty actor on board create
- **WHEN** a client sends `POST /api/v1/boards` with `{"key": "other", "name": "Other", "actor": ""}`
- **THEN** the response status is 400 with a JSON `error` body
- **AND** `GET /api/v1/boards` returns the same boards as before and the data directory's `boards/` folder has the same entries as before

#### Scenario: Extra key on board create
- **WHEN** a client sends `POST /api/v1/boards` with `{"key": "other", "name": "Other", "actor": "owner", "lanes": []}`
- **THEN** the response status is 400 with a JSON `error` body
- **AND** `GET /api/v1/boards` returns the same boards as before and the data directory's `boards/` folder has the same entries as before

#### Scenario: Board body that is not an object
- **WHEN** a client sends `POST /api/v1/boards` with `["other"]`
- **THEN** the response status is 400 with a JSON `error` body
- **AND** `GET /api/v1/boards` returns the same boards as before and the data directory's `boards/` folder has the same entries as before

#### Scenario: Whitespace-only actor on board create
- **WHEN** a client sends `POST /api/v1/boards` with `{"key": "other", "name": "Other", "actor": "   "}`
- **THEN** the response status is 400 with a JSON `error` body
- **AND** `GET /api/v1/boards` returns the same boards as before and the data directory's `boards/` folder has the same entries as before

#### Scenario: Null workflow on board create
- **WHEN** a client sends `POST /api/v1/boards` with `{"key": "other", "name": "Other", "actor": "owner", "workflow": null}`
- **THEN** the response status is 400 with a JSON `error` body
- **AND** `GET /api/v1/boards` returns the same boards as before and the data directory's `boards/` folder has the same entries as before

#### Scenario: Invalid workflow on board create writes nothing
- **WHEN** a client sends `POST /api/v1/boards` with `{"key": "other", "name": "Other", "actor": "owner", "workflow": <the document-review example of the board-workflows spec with a transition to a lane it does not have>}`
- **THEN** the response status is 400 with a JSON `error` body
- **AND** `GET /api/v1/boards` returns the same boards as before and the data directory's `boards/` folder has the same entries as before
