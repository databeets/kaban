# Spec Delta

## MODIFIED Requirements

### Requirement: Order of checks
When a request fails more than one check, the server SHALL answer with the first failing one in this order: Host (421), Origin (403), access token (401 or 503), content type (415), size (413), unknown path, method, board or card (404 or 405), body validation (400), the token's actor (403), the workflow's rules (403 or 409), then conflicts (409: a stale `revision`, a hand-edited file). An unknown board, or an unknown card on a known board, SHALL answer 404 before the request body is examined.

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

#### Scenario: Origin before the access token
- **GIVEN** identity is on, as the `actor-identity` spec describes
- **WHEN** a client sends `POST /api/v1/boards` with `Origin: https://evil.example`, no `Authorization` header and `{"key": "other", "name": "Other", "actor": "owner"}`
- **THEN** the response status is 403

#### Scenario: Access token before content type
- **GIVEN** identity is on
- **WHEN** a client sends `POST /api/v1/boards` with `Content-Type: text/plain`, no `Authorization` header and a body of 1,048,577 bytes
- **THEN** the response status is 401

#### Scenario: Access token before unknown board
- **GIVEN** identity is on and no board `nosuch` exists
- **WHEN** a client sends `POST /api/v1/boards/nosuch/cards` with `{"title": "A"}` and no `Authorization` header
- **THEN** the response status is 401

#### Scenario: Body validation before the actor check
- **GIVEN** identity is on and `<D>` is the dispatcher's token
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards` with `Authorization: Bearer <D>` and `{"actor": "owner"}`, which has no `title`
- **THEN** the response status is 400

#### Scenario: Actor check before the workflow's rules
- **GIVEN** identity is on, `<D>` is the dispatcher's token, board `docs` was created with the `document-review` example and card `<id>` is in `drafted`
- **WHEN** a client sends `POST /api/v1/boards/docs/cards/<id>/move` with `Authorization: Bearer <D>` and `{"lane": "decided", "actor": "owner"}`, a move no transition allows
- **THEN** the response status is 403, not 409
