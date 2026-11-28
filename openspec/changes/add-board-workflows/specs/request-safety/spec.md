# Spec Delta

## ADDED Requirements

### Requirement: Order of the workflow's rules
Among the workflow's rules, a move SHALL be refused first when no transition allows it (409) and then when the actor's kind may not make it (403); a workflow replacement first when the actor is not the owner (403) and then when lanes that hold cards would disappear (409).

#### Scenario: Disallowed move before the actor's kind
- **GIVEN** board `docs` was created with the `document-review` example of the `board-workflows` spec and card `<id>` is in `drafted`
- **WHEN** a client moves `<id>` to `decided` with actor `agent:writer`
- **THEN** the response status is 409

#### Scenario: Non-owner before lanes that hold cards
- **GIVEN** board `alpha` has the default workflow and a card in `implement`
- **WHEN** a client replaces its workflow with actor `agent:writer` and a definition without the lane `implement`
- **THEN** the response status is 403

## MODIFIED Requirements

### Requirement: Accepted requests
A request whose `Host` names `127.0.0.1` or `localhost`, which has no `Origin` header or a loopback origin, and which, for a POST, PATCH or PUT, has the content type `application/json` (with or without parameters) and a body of at most 1,048,576 bytes SHALL pass these checks and be handled as the other capabilities specify. Scenarios in every capability that send a JSON body assume such a request with no `Origin` header.

#### Scenario: JSON with a charset from the web app's development server
- **GIVEN** a board `alpha` exists
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards` with `Content-Type: application/json; charset=utf-8`, `Origin: http://localhost:5173` and `{"title": "A", "actor": "owner"}`
- **THEN** the response status is 201

#### Scenario: Workflow replacement from the web app's development server
- **GIVEN** a board `alpha` has the default workflow
- **WHEN** a client sends `PUT /api/v1/boards/alpha/workflow` with `Content-Type: application/json; charset=utf-8`, `Origin: http://localhost:5173` and `{"actor": "owner", "workflow": <the factory example of the board-workflows spec>}`
- **THEN** the response status is 200

### Requirement: JSON content type only
Every POST, PATCH or PUT whose `Content-Type` media type is not `application/json` (compared case-insensitively; parameters such as `charset` are ignored) SHALL be refused with 415 and the JSON `{"error": ...}` body, and SHALL change nothing. This includes a request with no `Content-Type`, `text/plain`, `application/x-www-form-urlencoded` and `multipart/form-data`. Reason: browsers send these types cross-site without a preflight.

#### Scenario: Plain text create is refused
- **GIVEN** a board `alpha` exists
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards` with `Content-Type: text/plain` and the body `{"title": "A", "actor": "owner"}`
- **THEN** the response status is 415 with a JSON `error` body
- **AND** `GET /api/v1/boards/alpha/cards` returns the same cards as before and no event is emitted

#### Scenario: Form-encoded board create is refused
- **WHEN** a client sends `POST /api/v1/boards` with `Content-Type: application/x-www-form-urlencoded` and the body `key=other&name=Other&actor=owner`
- **THEN** the response status is 415 with a JSON `error` body
- **AND** `GET /api/v1/boards` lists no board `other`

#### Scenario: Move without a content type is refused
- **GIVEN** a card `<id>` in `inbox` on `alpha`
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards/<id>/move` with no `Content-Type` header and the body `{"lane": "propose", "actor": "owner"}`
- **THEN** the response status is 415 with a JSON `error` body
- **AND** the card file is byte-for-byte unchanged and no event is emitted

#### Scenario: Plain text edit is refused
- **GIVEN** a card `<id>` on `alpha` at revision 1
- **WHEN** a client sends `PATCH /api/v1/boards/alpha/cards/<id>` with `Content-Type: text/plain` and the body `{"revision": 1, "actor": "owner", "title": "X"}`
- **THEN** the response status is 415 with a JSON `error` body
- **AND** the card file is byte-for-byte unchanged and no event is emitted

#### Scenario: Plain text workflow replacement is refused
- **GIVEN** a board `alpha` has the default workflow
- **WHEN** a client sends `PUT /api/v1/boards/alpha/workflow` with `Content-Type: text/plain` and the body `{"actor": "owner", "workflow": <the factory example>}`
- **THEN** the response status is 415 with a JSON `error` body
- **AND** `GET /api/v1/boards/alpha/workflow` still returns the default workflow, there is no `boards/alpha/workflow.yaml`, and no event is emitted

### Requirement: Origin check on writes
A POST, PATCH or PUT that carries an `Origin` header SHALL be refused with 403 and the JSON `{"error": ...}` body, and SHALL change nothing, unless the origin is `http://127.0.0.1` or `http://localhost`, with or without a port. A POST, PATCH or PUT without an `Origin` header SHALL NOT be refused by this check. GET requests SHALL NOT be refused because of their `Origin`.

#### Scenario: Foreign origin on a create
- **GIVEN** a board `alpha` exists
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards` with `Origin: https://evil.example` and `{"title": "A", "actor": "owner"}`
- **THEN** the response status is 403 with a JSON `error` body
- **AND** `GET /api/v1/boards/alpha/cards` returns the same cards as before and no event is emitted

#### Scenario: Null origin on a move
- **GIVEN** a card `<id>` in `inbox` on `alpha`
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards/<id>/move` with `Origin: null` and `{"lane": "propose", "actor": "owner"}`
- **THEN** the response status is 403
- **AND** the card file is byte-for-byte unchanged and no event is emitted

#### Scenario: HTTPS loopback origin is refused
- **WHEN** a client sends `POST /api/v1/boards` with `Origin: https://localhost:5173` and `{"key": "other", "name": "Other", "actor": "owner"}`
- **THEN** the response status is 403
- **AND** `GET /api/v1/boards` lists no board `other`

#### Scenario: Reads ignore the origin
- **WHEN** a client sends `GET /api/v1/boards` with `Origin: https://evil.example`
- **THEN** the response status is 200

#### Scenario: Foreign origin on an edit
- **GIVEN** a card `<id>` on `alpha` at revision 1
- **WHEN** a client sends `PATCH /api/v1/boards/alpha/cards/<id>` with `Origin: https://evil.example` and `{"revision": 1, "actor": "owner", "title": "X"}`
- **THEN** the response status is 403
- **AND** the card file is byte-for-byte unchanged and no event is emitted

#### Scenario: Foreign origin on a workflow replacement
- **GIVEN** a board `alpha` has the default workflow
- **WHEN** a client sends `PUT /api/v1/boards/alpha/workflow` with `Origin: https://evil.example` and `{"actor": "owner", "workflow": <the factory example>}`
- **THEN** the response status is 403
- **AND** `GET /api/v1/boards/alpha/workflow` still returns the default workflow and there is no `boards/alpha/workflow.yaml`

### Requirement: Order of checks
When a request fails more than one check, the server SHALL answer with the first failing one in this order: Host (421), Origin (403), content type (415), size (413), unknown path, method, board or card (404 or 405), body validation (400), the workflow's rules (403 or 409, see "Order of the workflow's rules"), then conflicts (409: a stale `revision`, a hand-edited file). An unknown board, or an unknown card on a known board, SHALL answer 404 before the request body is examined.

#### Scenario: Host before origin
- **WHEN** a client sends `POST /api/v1/boards` with `Host: rebind.example`, `Origin: https://evil.example` and `Content-Type: text/plain`
- **THEN** the response status is 421

#### Scenario: Origin before content type
- **WHEN** a client sends `POST /api/v1/boards` with `Origin: https://evil.example` and `Content-Type: text/plain`
- **THEN** the response status is 403

#### Scenario: Content type before size
- **WHEN** a client sends `POST /api/v1/boards` with `Content-Type: text/plain` and a body of 1,048,577 bytes
- **THEN** the response status is 415

#### Scenario: Size before unknown board
- **WHEN** a client sends `POST /api/v1/boards/nosuch/cards` with a JSON body of 1,048,577 bytes and no board `nosuch` exists
- **THEN** the response status is 413

#### Scenario: Unknown board before body validation
- **WHEN** a client sends `POST /api/v1/boards/nosuch/cards` with `{"actor": "owner"}` and no board `nosuch` exists
- **THEN** the response status is 404

#### Scenario: Unknown card before body validation
- **GIVEN** a board `alpha` exists and no card `task-999999` exists
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards/task-999999/move` with `{"lane": "done"}`
- **THEN** the response status is 404

#### Scenario: Unknown card before an invalid edit
- **WHEN** a client sends `PATCH /api/v1/boards/alpha/cards/task-999999` with `{"title": null}`
- **THEN** the response status is 404

#### Scenario: Unknown lane before the workflow's rules
- **GIVEN** board `docs` was created with the `document-review` example of the `board-workflows` spec and card `<id>` is in `drafted`
- **WHEN** a client moves `<id>` with `{"lane": "nosuch", "actor": "agent:writer"}`
- **THEN** the response status is 400

#### Scenario: Workflow's rules before a stale revision
- **GIVEN** board `docs` was created with the `document-review` example and card `<id>` is in `drafted` at revision 1
- **WHEN** a client sends `POST /api/v1/boards/docs/cards/<id>/move` with `{"lane": "open-for-comment", "actor": "agent:writer", "revision": 7}`
- **THEN** the response status is 403
