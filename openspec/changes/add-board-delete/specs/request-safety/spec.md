# Spec Delta

## ADDED Requirements

### Requirement: Board delete in the order of checks
A board delete (`board-deletion`) SHALL go through every check of "Order of checks" as a POST does. In that order, an unknown board SHALL answer 404 before the body is examined; a body that is not a valid delete body, a wrong `confirm` included, SHALL count as body validation (400); a non-owner as the workflow's rules (403); and an agent at work as a conflict (409).

#### Scenario: Unknown board before the body
- **GIVEN** no board `nosuch` exists
- **WHEN** a client sends `POST /api/v1/boards/nosuch/delete` with `{"confirm": 7}`
- **THEN** the response status is 404

#### Scenario: Wrong confirmation before the owner check
- **WHEN** a client sends `POST /api/v1/boards/alpha/delete` with `{"actor": "agent:writer", "confirm": "beta"}`
- **THEN** the response status is 400

#### Scenario: Owner check before an agent at work
- **GIVEN** card `<a>` on `alpha` is in `propose` with a claimed run
- **WHEN** a client sends `POST /api/v1/boards/alpha/delete` with `{"actor": "agent:writer", "confirm": "alpha"}`
- **THEN** the response status is 403, not 409

#### Scenario: Plain text delete is refused
- **WHEN** a client sends `POST /api/v1/boards/alpha/delete` with `Content-Type: text/plain` and the body `{"actor": "owner", "confirm": "alpha"}`
- **THEN** the response status is 415 and `GET /api/v1/boards` still lists `alpha`

#### Scenario: Foreign origin on a delete
- **WHEN** a client sends `POST /api/v1/boards/alpha/delete` with `Origin: https://evil.example` and `{"actor": "owner", "confirm": "alpha"}`
- **THEN** the response status is 403 and `GET /api/v1/boards` still lists `alpha`

#### Scenario: Delete from the web app's development server
- **WHEN** a client sends `POST /api/v1/boards/alpha/delete` with `Content-Type: application/json; charset=utf-8`, `Origin: http://localhost:5173` and `{"actor": "owner", "confirm": "alpha"}`
- **THEN** the response status is 200

#### Scenario: Other methods on the delete path
- **WHEN** a client sends `GET /api/v1/boards/alpha/delete`
- **THEN** the response status is 405 and `GET /api/v1/boards` still lists `alpha`

#### Scenario: No delete method on a board
- **WHEN** a client sends `DELETE /api/v1/boards/alpha` with `{"actor": "owner", "confirm": "alpha"}`, and then `DELETE /api/v1/boards/alpha/delete` with the same body
- **THEN** each response status is 404 or 405 and `GET /api/v1/boards` still lists `alpha`
