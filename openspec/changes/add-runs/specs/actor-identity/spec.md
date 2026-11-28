# Spec Delta

## ADDED Requirements

### Requirement: Who am I
`GET /api/v1/whoami` SHALL answer 200 with exactly `{"identity": false, "actor": null}` when identity is off, whatever `Authorization` header it carries, and with exactly `{"identity": true, "actor": <the token's actor>}` when identity is on and the request carries a valid token. It SHALL change nothing and emit no event.

#### Scenario: Identity off
- **GIVEN** identity is off
- **WHEN** a client sends `GET /api/v1/whoami` without an `Authorization` header, and again with `Authorization: Bearer nonsense`
- **THEN** both responses are 200 with a body that is exactly `{"identity": false, "actor": null}`

#### Scenario: The dispatcher's token
- **GIVEN** identity is on
- **WHEN** a client sends `GET /api/v1/whoami` with `<D>`
- **THEN** the response status is 200 and the body is exactly `{"identity": true, "actor": "dispatcher"}`

#### Scenario: Asking changes nothing
- **GIVEN** identity is on and a subscriber is connected to the stream
- **WHEN** a client sends `GET /api/v1/whoami` with `<O>`
- **THEN** the body is exactly `{"identity": true, "actor": "owner"}`, the subscriber receives no event within 2 seconds, and no file in the data directory or the tokens file has changed

### Requirement: Who am I needs a token when identity is on
As an exception to "Reads stay open", with identity on, `GET /api/v1/whoami` without a valid token SHALL be refused exactly as a write without one is: 401 with the same body and `WWW-Authenticate` header ("One answer for every refused token"), and 503 while the tokens file cannot be used. Its token check SHALL come after the Host check (421).

#### Scenario: No token
- **GIVEN** identity is on, and `B` and `W` are the body and the `WWW-Authenticate` header of the 401 answer to `POST /api/v1/boards/alpha/cards` with `{"title": "A"}` and no `Authorization` header
- **WHEN** a client sends `GET /api/v1/whoami` without an `Authorization` header, and again with `<X>`
- **THEN** both responses are 401 with the header `W` and byte-for-byte the body `B`

#### Scenario: Tokens file gone
- **GIVEN** identity is on and the tokens file is then moved away
- **WHEN** a client sends `GET /api/v1/whoami` with `<O>`
- **THEN** the response status is 503 with a JSON `error` body

#### Scenario: Host before the token
- **GIVEN** identity is on
- **WHEN** a client sends `GET /api/v1/whoami` with `Host: rebind.example` and no `Authorization` header
- **THEN** the response status is 421
