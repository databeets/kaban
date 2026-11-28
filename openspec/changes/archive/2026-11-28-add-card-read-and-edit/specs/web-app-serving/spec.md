# Spec Delta

## MODIFIED Requirements

### Requirement: Only GET and HEAD outside the API
A request outside the API space with a method other than `GET` or `HEAD` that passes the request-safety checks SHALL answer 405 with the JSON `{"error": ...}` body and the header `Allow: GET, HEAD`, whatever its path, and SHALL change no file in `W` and nothing in the data directory.

#### Scenario: Write methods are refused
- **GIVEN** `W` holds `index.html` and `assets/app-1a2b3c.js`
- **WHEN** a client sends `POST /boards` with `{"key": "other", "name": "Other", "actor": "owner"}`, `PUT /index.html` with `Content-Type: application/json` and `{}`, `DELETE /assets/app-1a2b3c.js` and `PATCH /` with `Content-Type: application/json` and `{}`
- **THEN** each response is 405 with a JSON `error` body and `Allow: GET, HEAD`
- **AND** every file in `W` is byte-for-byte unchanged and `GET /api/v1/boards` lists no board `other`

#### Scenario: Method is checked before the path
- **WHEN** a client sends `POST /../index.html` with `{"actor": "owner"}`, without normalising the path
- **THEN** the response status is 405 with a JSON `error` body

### Requirement: Request safety still applies
Requests outside the API space SHALL pass the checks of the `request-safety` spec (Host 421, Origin on POST and PATCH 403, content type on POST and PATCH 415, size 413) in that order, before any file is looked up or any method is refused.

#### Scenario: Foreign host on the app
- **GIVEN** `W` holds `assets/app-1a2b3c.js`
- **WHEN** a client sends `GET /`, `GET /boards/factory` and `GET /assets/app-1a2b3c.js`, each with `Host: rebind.example`
- **THEN** each response is 421 with a JSON `error` body, and no body is the bytes of a file in `W`

#### Scenario: Loopback host names are accepted
- **WHEN** a client sends `GET /` with `Host: localhost:<port>` and again with `Host: 127.0.0.1:<port>`
- **THEN** each response is 200 with exactly the bytes of `W/index.html`

#### Scenario: Origin, content type and size before the method
- **WHEN** a client sends `POST /boards` with `Origin: https://evil.example` and a JSON body; then `POST /boards` with `Content-Type: text/plain`; then `POST /boards` with a JSON body of 1,048,577 bytes
- **THEN** the responses are 403, 415 and 413, each with a JSON `error` body

#### Scenario: PATCH outside the API goes through the checks
- **WHEN** a client sends `PATCH /` with no `Content-Type` header and `{}`; then `PATCH /` with `Origin: https://evil.example`, `Content-Type: application/json` and `{}`
- **THEN** the responses are 415 and 403, each with a JSON `error` body

#### Scenario: Reads of the app ignore the origin
- **WHEN** a client sends `GET /` with `Origin: https://evil.example`
- **THEN** the response status is 200 with exactly the bytes of `W/index.html`
