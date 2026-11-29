# actor-identity Specification

## Purpose

Lets the server know which actor makes each write instead of believing the `actor` a caller declares: with identity on, every write must carry a token, and the write is made as that token's actor. Reads stay open. In the scenarios of this spec, "identity on" means the server was started with `KABAN_TOKENS_FILE` naming a tokens file in which `kaban-server token add owner` created the token `<O>` and `kaban-server token add dispatcher` created the token `<D>` (the `access-tokens` spec). `<X>` is a token of the right form that is in no tokens file, such as `kaban_` followed by `0123456789abcdef` four times. "With `<T>`" means the request carries the header `Authorization: Bearer <T>`. "Identity off" means `KABAN_TOKENS_FILE` is not set. Board `alpha` exists with the default workflow.

## Requirements

### Requirement: Identity off changes nothing
When `KABAN_TOKENS_FILE` is not set, identity SHALL be off. Every request SHALL then be handled exactly as the other capabilities specify, and the `Authorization` header SHALL be ignored on every request, whatever it holds.

#### Scenario: A write without a token
- **GIVEN** identity is off
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards` with `{"title": "A", "actor": "owner"}` and no `Authorization` header
- **THEN** the response status is 201

#### Scenario: A nonsense token is ignored
- **GIVEN** identity is off and a subscriber is connected to the stream
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards` with `Authorization: Bearer nonsense` and `{"title": "A", "actor": "agent:x"}`
- **THEN** the response status is 201 and the subscriber receives a `card.moved` event whose `actor` is `agent:x`

### Requirement: Writes need a valid token
With identity on, every POST, PATCH or PUT to a path in the API space without a valid token SHALL be refused with 401, the JSON `{"error": ...}` body and the header `WWW-Authenticate: Bearer realm="kaban"`. It SHALL change nothing and emit no event. A token is valid when its SHA-256 is in the tokens file. A token in the address SHALL NOT count.

#### Scenario: Create without a token
- **GIVEN** identity is on
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards` with `{"title": "A", "actor": "owner"}` and no `Authorization` header
- **THEN** the response status is 401 with a JSON `error` body and the header `WWW-Authenticate: Bearer realm="kaban"`
- **AND** `GET /api/v1/boards/alpha/cards` returns the same cards as before and no event is emitted

#### Scenario: Move with an unknown token
- **GIVEN** identity is on and card `<id>` is in `inbox` on `alpha`
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards/<id>/move` with `<X>` and `{"lane": "propose", "actor": "owner"}`
- **THEN** the response status is 401
- **AND** the card file is byte-for-byte unchanged and no event is emitted

#### Scenario: Another scheme is not a token
- **GIVEN** identity is on
- **WHEN** a client sends `POST /api/v1/boards` with `Authorization: Basic b3duZXI6b3duZXI=` and `{"key": "other", "name": "Other", "actor": "owner"}`
- **THEN** the response status is 401 and `GET /api/v1/boards` lists no board `other`

#### Scenario: A token in the address is not accepted
- **GIVEN** identity is on
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards?access_token=<O>` with `{"title": "A", "actor": "owner"}` and no `Authorization` header
- **THEN** the response status is 401 and `GET /api/v1/boards/alpha/cards` returns the same cards as before

#### Scenario: Edits and workflow replacements need a token
- **GIVEN** identity is on and card `<id>` on `alpha` is at revision 1
- **WHEN** a client sends `PATCH /api/v1/boards/alpha/cards/<id>` with `{"revision": 1, "actor": "owner", "title": "X"}`, and then `PUT /api/v1/boards/alpha/workflow` with `{"actor": "owner", "workflow": <the factory example of the board-workflows spec>}`, both without an `Authorization` header
- **THEN** both responses are 401
- **AND** the card file is byte-for-byte unchanged, `GET /api/v1/boards/alpha/workflow` still returns the default workflow, and no event is emitted

#### Scenario: A valid token is accepted
- **GIVEN** identity is on
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards` with `<O>` and `{"title": "A", "actor": "owner"}`
- **THEN** the response status is 201

### Requirement: One answer for every refused token
With identity on, the 401 answers to a write with no `Authorization` header, with a malformed one, with an unknown token, and with a token that differs from a valid one in a single character SHALL be identical in status, `WWW-Authenticate` header and body. The body SHALL NOT contain any token that was sent.

#### Scenario: A near miss looks like no token
- **GIVEN** identity is on, and `<N>` is `<O>` with its last character replaced by another hexadecimal digit
- **WHEN** a client sends the same `POST /api/v1/boards/alpha/cards` with `{"title": "A", "actor": "owner"}` four times: without `Authorization`, with `Authorization: Bearer`, with `<X>`, and with `<N>`
- **THEN** all four responses are 401 with the same `WWW-Authenticate` value and byte-for-byte the same body
- **AND** no body contains `<X>`, `<N>` or `<O>`

### Requirement: How a token is sent
A token SHALL be accepted only as a request's single `Authorization` header holding the scheme `Bearer`, in any letter case, then one or more spaces, then the token and nothing else. A request with two `Authorization` headers, or with anything after the token, SHALL count as having no valid token.

#### Scenario: Scheme in lowercase
- **GIVEN** identity is on
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards` with `Authorization: bearer <O>` and `{"title": "A", "actor": "owner"}`
- **THEN** the response status is 201

#### Scenario: Text after the token
- **GIVEN** identity is on
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards` with `Authorization: Bearer <O> extra` and `{"title": "A", "actor": "owner"}`
- **THEN** the response status is 401 and `GET /api/v1/boards/alpha/cards` returns the same cards as before

#### Scenario: Two authorization headers
- **GIVEN** identity is on
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards` with two `Authorization` headers, `Bearer <O>` and `Bearer <D>`, and `{"title": "A", "actor": "owner"}`
- **THEN** the response status is 401 and `GET /api/v1/boards/alpha/cards` returns the same cards as before

### Requirement: Writes outside the API are unchanged
With identity on, a request to a path outside the API space SHALL be answered exactly as with identity off, whatever its method and whether or not it carries a token.

#### Scenario: Post to a web app path without a token
- **GIVEN** identity is on and `KABAN_WEB_DIR` is not set
- **WHEN** a client sends `POST /boards` with `{"key": "other", "name": "Other", "actor": "owner"}` and no `Authorization` header
- **THEN** the response status is 404 with a JSON `error` body and `GET /api/v1/boards` lists no board `other`

### Requirement: Reads stay open
With identity on, every GET and HEAD SHALL be answered as with identity off, without a token and whatever `Authorization` header it carries: board and card lists, single cards, workflows, the event stream and the web app's files. Tokens prove who writes; they do not keep the board private. The server listens on the loopback address only, and the Host and Origin checks stay as they are.

#### Scenario: Reads without a token
- **GIVEN** identity is on and card `<id>` exists on `alpha`
- **WHEN** a client sends `GET /api/v1/boards`, `GET /api/v1/boards/alpha/cards`, `GET /api/v1/boards/alpha/cards/<id>` and `GET /api/v1/boards/alpha/workflow`, each without an `Authorization` header
- **THEN** each response status is 200

#### Scenario: Stream without a token
- **GIVEN** identity is on and a client is connected to `GET /api/v1/events/stream` without an `Authorization` header
- **WHEN** a client creates a card on `alpha` with `<O>`
- **THEN** the stream client receives the `card.moved` event for that card

#### Scenario: Reads ignore an unknown token
- **GIVEN** identity is on
- **WHEN** a client sends `GET /api/v1/boards` with `<X>`
- **THEN** the response status is 200

### Requirement: The write is made as the token's actor
With identity on, a write with a valid token SHALL be made as that token's actor. Its body MAY leave out `actor` or give it as `null`; this SHALL NOT be refused, although other capabilities refuse a missing `actor`. Wherever another capability says an event carries the actor named in the request, it SHALL carry the token's actor.

#### Scenario: Create without an actor
- **GIVEN** identity is on and a subscriber is connected to the stream
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards` with `<D>` and `{"title": "A"}`
- **THEN** the response status is 201 and the subscriber receives a `card.moved` event whose `actor` is `dispatcher`

#### Scenario: Null actor on a move
- **GIVEN** identity is on, card `<id>` is in `inbox` on `alpha` and a subscriber is connected to the stream
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards/<id>/move` with `<O>` and `{"lane": "propose", "actor": null}`
- **THEN** the response status is 200 and the subscriber receives a `card.moved` event whose `actor` is `owner`

#### Scenario: Board create without an actor
- **GIVEN** identity is on
- **WHEN** a client sends `POST /api/v1/boards` with `<O>` and `{"key": "other", "name": "Other"}`
- **THEN** the response status is 201 and `GET /api/v1/boards` lists board `other`

#### Scenario: Workflow replacement event names the token's actor
- **GIVEN** identity is on and a subscriber is connected to the stream
- **WHEN** a client sends `PUT /api/v1/boards/alpha/workflow` with `<O>` and `{"workflow": <the factory example of the board-workflows spec>}`
- **THEN** the response status is 200 and the subscriber receives a `workflow.replaced` event whose `actor` is `owner`

### Requirement: A named actor must be the token's actor
With identity on, a write whose body gives `actor` as a string that differs from the token's actor (compared exactly, letter case included) SHALL be refused with 403 and the JSON error body, whose `error` names the token's actor. It SHALL change nothing and emit no event. An `actor` equal to the token's actor SHALL be accepted.

#### Scenario: Dispatcher claims to be the owner
- **GIVEN** identity is on
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards` with `<D>` and `{"title": "A", "actor": "owner"}`
- **THEN** the response status is 403 with a JSON `error` body that contains `dispatcher`
- **AND** `GET /api/v1/boards/alpha/cards` returns the same cards as before and no event is emitted

#### Scenario: Letter case counts
- **GIVEN** identity is on
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards` with `<O>` and `{"title": "A", "actor": "Owner"}`
- **THEN** the response status is 403 and `GET /api/v1/boards/alpha/cards` returns the same cards as before

#### Scenario: The token's own name
- **GIVEN** identity is on
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards` with `<D>` and `{"title": "A", "actor": "dispatcher"}`
- **THEN** the response status is 201

### Requirement: The workflow judges the token's actor
With identity on, a board's workflow SHALL judge the kind of the token's actor for every move and workflow replacement (`board-workflows`, "Actor kinds"), so a token SHALL never make a move or a replacement that the workflow reserves for a kind its actor does not have, whatever the body's `actor` holds.

#### Scenario: The dispatcher's token cannot make the owner's decision
- **GIVEN** identity is on, board `docs` was created with the `document-review` example of the `board-workflows` spec, and card `<id>` is in `awaiting-decision`
- **WHEN** a client moves `<id>` to `decided` with `<D>` and the body `{"lane": "decided", "actor": "owner"}`, and then with `<D>` and the body `{"lane": "decided"}`
- **THEN** both responses are 403, the card is still in `awaiting-decision` at the same revision, its file is byte-for-byte unchanged, and no event is emitted

#### Scenario: The owner's token makes the decision
- **GIVEN** the board and card of the scenario above
- **WHEN** a client moves `<id>` to `decided` with `<O>` and the body `{"lane": "decided"}`
- **THEN** the response status is 200 with `lane` `"decided"`

#### Scenario: Only an owner's token replaces a workflow
- **GIVEN** identity is on and board `docs` was created with the `document-review` example
- **WHEN** a client sends `PUT /api/v1/boards/docs/workflow` with `<D>` and `{"workflow": <the document-review example with every transition by all three kinds>}`
- **THEN** the response status is 403
- **AND** `GET /api/v1/boards/docs/workflow` returns the same as before and `boards/docs/workflow.yaml` is byte-for-byte unchanged

### Requirement: Tokens are never shown
The server SHALL NOT write a token it received, in whole or in part, into a response, an event, a card or board file, the tokens file, or its standard output or standard error.

#### Scenario: No trace of a token
- **GIVEN** identity is on and the checker records the server's standard output and standard error, every response and every event on the stream
- **WHEN** a client creates a card on `alpha` with `<O>`, edits it with `<O>`, and sends a create with `<X>`
- **THEN** none of the recorded text, and no file in the data directory or the tokens file, contains `<O>`, `<X>`, or the 64 hexadecimal characters of either

### Requirement: Token-shaped text is kept out of the log
The server SHALL NOT write on its standard output or standard error any text of the token form (the `access-tokens` spec), including one sent in the address of a request, whether it appears there plain or percent-encoded (text that has the token form once its percent escapes are decoded).

#### Scenario: A token in the address stays out of the log
- **GIVEN** identity is on and the checker records the server's standard output and standard error
- **WHEN** a client sends `POST /api/v1/boards?access_token=<X>` with `{"key": "other", "name": "Other", "actor": "owner"}`, and then `GET /api/v1/boards?t=<X>`
- **THEN** the first response is 401, and the recorded output contains neither `<X>` nor its 64 hexadecimal characters

#### Scenario: A percent-encoded token in the address stays out of the log
- **GIVEN** identity is on, the checker records the server's standard output and standard error, and `<E>` is `<X>` with every one of its 70 characters written as a percent escape (`%6B%61%62` and so on)
- **WHEN** a client sends `POST /api/v1/boards?access_token=<E>` with `{"key": "other", "name": "Other", "actor": "owner"}`
- **THEN** the response is 401, and the recorded output contains none of `<X>`, its 64 hexadecimal characters, or `<E>`

### Requirement: Request text in the log is escaped
Any part of a line the server writes on its standard output or standard error that comes from a request (its path, its query or a header value) SHALL be written with every control character (U+0000 to U+001F, U+007F to U+009F), line separator and paragraph separator escaped, so that a request can put no line break and no escape byte into the output. Percent-encoded text from a request SHALL NOT be decoded for printing.

#### Scenario: An encoded line break and escape byte in the query
- **GIVEN** identity is on and the checker records the server's standard output and standard error
- **WHEN** a client sends `GET /api/v1/boards?q=x%0Aforged-line%1B%5B31m` and then `POST /api/v1/boards?q=x%0Aforged-line%1B%5B31m` with `{"key": "other", "name": "Other", "actor": "owner"}` and no `Authorization` header
- **THEN** the responses are 200 and 401, the recorded output contains no ESCAPE character (U+001B), and no line of the recorded output starts with `forged-line`

#### Scenario: An encoded line break and escape byte in the path
- **GIVEN** identity is on and the checker records the server's standard output and standard error
- **WHEN** a client sends `GET /api/v1/boards/x%0Aforged-line%1B%5B31m` and `POST /api/v1/boards/x%0Aforged-line%1B%5B31m/cards` with `{"title": "A"}` and no `Authorization` header
- **THEN** the recorded output contains no ESCAPE character (U+001B), and no line of the recorded output starts with `forged-line`

#### Scenario: Encoded line break and escape byte beside an encoded token
- **GIVEN** identity is on, the checker records the server's standard output and standard error, and `<E>` is `<X>` with every one of its 70 characters written as a percent escape
- **WHEN** a client sends `POST /api/v1/boards?q=x%0Aforged-line%1B%5B31m&access_token=<E>` with `{"key": "other", "name": "Other", "actor": "owner"}` and no `Authorization` header
- **THEN** the response is 401, the recorded output contains no ESCAPE character (U+001B), no line of it starts with `forged-line`, and it contains none of `<X>`, its 64 hexadecimal characters, or `<E>`

### Requirement: Tokens file unusable while running
With identity on, a write that arrives while the tokens file cannot be used (missing, unreadable, not a regular file, with more than one hard link, open to group or others, or invalid) SHALL be refused with 503 and the JSON error body, whatever token it carries, and change nothing. Reads SHALL go on as before. Once the file is usable again, writes SHALL be checked against it without a restart.

#### Scenario: File removed while running
- **GIVEN** identity is on and the tokens file is then moved away
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards` with `<O>` and `{"title": "A"}`, and then `GET /api/v1/boards`
- **THEN** the first response status is 503 with a JSON `error` body and the second is 200
- **AND** `GET /api/v1/boards/alpha/cards` returns the same cards as before and no event is emitted

#### Scenario: File opened to others while running
- **GIVEN** identity is on and the tokens file's permissions are then changed to allow reading by others
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards` with `<O>` and `{"title": "A"}`
- **THEN** the response status is 503 and `GET /api/v1/boards/alpha/cards` returns the same cards as before

#### Scenario: File restored
- **GIVEN** the tokens file was moved away while the server ran and a write was refused with 503
- **WHEN** the file is moved back unchanged and a client sends `POST /api/v1/boards/alpha/cards` with `<O>` and `{"title": "A"}`
- **THEN** the response status is 201

#### Scenario: A second hard link made while running
- **GIVEN** identity is on and the checker then makes a second hard link to the tokens file, in the same folder under another name
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards` with `<O>` and `{"title": "A"}`
- **THEN** the response status is 503 and `GET /api/v1/boards/alpha/cards` returns the same cards as before

### Requirement: A tokens path that is not a regular file never holds a write
With identity on, when the tokens path is a named pipe, a device, a folder or a symbolic link while the server runs, a write SHALL be answered 503 within 5 seconds of its arrival, without waiting for anything to be written to or read from that path, and reads SHALL go on being answered.

#### Scenario: Tokens file replaced by a named pipe while running
- **GIVEN** identity is on and the checker then replaces the tokens file with a named pipe at the same path, which nothing writes to
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards` with `<O>` and `{"title": "A"}`, and then `GET /api/v1/boards`
- **THEN** the first response status is 503, received within 5 seconds of sending it, and the second is 200
- **AND** `GET /api/v1/boards/alpha/cards` returns the same cards as before and no event is emitted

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
As an exception to "Reads stay open", with identity on, `GET /api/v1/whoami` without a valid token SHALL be refused as a write without one is: 401 with the `WWW-Authenticate` header of a write's 401 and one JSON error body for every refused token ("One answer for every refused token"), whose `error` does not speak of changes, and 503 while the tokens file cannot be used. Its token check SHALL come after the Host check (421).

#### Scenario: No token
- **GIVEN** identity is on, and `W` is the `WWW-Authenticate` header of the 401 answer to `POST /api/v1/boards/alpha/cards` with `{"title": "A"}` and no `Authorization` header
- **WHEN** a client sends `GET /api/v1/whoami` without an `Authorization` header, and again with `<X>`
- **THEN** both responses are 401 with the header `W` and byte-for-byte the same body, a JSON object whose `error` is a non-empty string that does not contain `change` in any letter case

#### Scenario: Tokens file gone
- **GIVEN** identity is on and the tokens file is then moved away
- **WHEN** a client sends `GET /api/v1/whoami` with `<O>`
- **THEN** the response status is 503 with a JSON `error` body

#### Scenario: Host before the token
- **GIVEN** identity is on
- **WHEN** a client sends `GET /api/v1/whoami` with `Host: rebind.example` and no `Authorization` header
- **THEN** the response status is 421

### Requirement: Log line of a refused whoami
With identity on, for a refused `GET /api/v1/whoami` the server SHALL write on standard error the line it writes for a refused write, with `request` in place of `write`: `kaban: request refused: no valid access token (<missing | malformed | unknown>) GET /api/v1/whoami` for a 401, and `kaban: request refused with 503: ` and the reason for a 503. The lines for refused writes SHALL stay as they are.

#### Scenario: A whoami without a token in the log
- **GIVEN** identity is on and the checker records the server's standard error
- **WHEN** a client sends `GET /api/v1/whoami` without an `Authorization` header, and then `POST /api/v1/boards/alpha/cards` with `{"title": "A"}` and no `Authorization` header
- **THEN** both responses are 401, the recorded output holds a line that is exactly `kaban: request refused: no valid access token (missing) GET /api/v1/whoami` and a line that is exactly `kaban: write refused: no valid access token (missing) POST /api/v1/boards/alpha/cards`
