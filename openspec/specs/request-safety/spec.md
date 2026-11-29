# request-safety Specification

## Purpose

Protects the server, whether or not actor identity is switched on (see `actor-identity`), from requests a web page or a rebound DNS name can make on the owner's machine, and from oversized or malformed input, while leaving command-line tools and agents on the same machine unaffected.

## Requirements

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

### Requirement: Host check
Every request, including GETs and the event stream, whose `Host` header names a host other than `127.0.0.1` or `localhost` (compared case-insensitively, with or without a port) SHALL be refused with 421 and the JSON `{"error": ...}` body, and SHALL change nothing. Reason: DNS rebinding.

#### Scenario: Foreign host on a read
- **WHEN** a client sends `GET /api/v1/boards` with `Host: kaban.example.com:4100`
- **THEN** the response status is 421 with a JSON `error` body

#### Scenario: Foreign host on the stream
- **WHEN** a client sends `GET /api/v1/events/stream` with `Host: rebind.example`
- **THEN** the response status is 421 with a JSON `error` body and no event stream is opened

#### Scenario: Foreign host on a write
- **WHEN** a client sends `POST /api/v1/boards` with `Host: rebind.example` and `{"key": "other", "name": "Other", "actor": "owner"}`
- **THEN** the response status is 421
- **AND** `GET /api/v1/boards` lists no board `other`

#### Scenario: localhost with a port is accepted
- **WHEN** a client sends `GET /api/v1/boards` with `Host: localhost:<port>`
- **THEN** the response status is 200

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

### Requirement: Request size limit
A request whose body is larger than 1,048,576 bytes SHALL be refused with 413 and the JSON `{"error": ...}` body, and SHALL change nothing, whether or not it declares a `Content-Length`.

#### Scenario: Oversized create is refused
- **GIVEN** a board `alpha` exists
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards` with a valid JSON body of 1,048,577 bytes (a long `body` string)
- **THEN** the response status is 413 with a JSON `error` body
- **AND** `GET /api/v1/boards/alpha/cards` returns the same cards as before and no event is emitted

#### Scenario: Body at the limit is accepted
- **GIVEN** a board `alpha` exists
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards` with a valid JSON body of exactly 1,048,576 bytes
- **THEN** the response status is 201

#### Scenario: Oversized body without a length is refused
- **GIVEN** a board `alpha` exists
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards` with chunked transfer encoding, no `Content-Length`, and a JSON body of 1,048,577 bytes
- **THEN** the response status is 413
- **AND** `GET /api/v1/boards/alpha/cards` returns the same cards as before and no event is emitted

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

### Requirement: Characters in text
A request SHALL be refused with 400 if its body is not valid UTF-8, or if any string in it contains a lone surrogate (unpaired U+D800 to U+DFFF) or a control character (category Cc: U+0000 to U+001F, U+007F to U+009F). Only the card `body` and a comment's `text` MAY contain U+0009, U+000A and U+000D. All other characters, including accents, emoji and U+200D, SHALL be accepted.

#### Scenario: Next-line character in a board name
- **WHEN** a client sends `POST /api/v1/boards` with `{"key": "other", "name": "A\u0085B", "actor": "owner"}`
- **THEN** the response status is 400
- **AND** `GET /api/v1/boards` lists no board `other`

#### Scenario: NUL in an actor
- **WHEN** a client creates a card on `alpha` with `"title": "A"` and `"actor": "own\u0000er"`
- **THEN** the response status is 400 and no event is emitted

#### Scenario: Lone surrogate in a body
- **WHEN** a client creates a card on `alpha` with `"title": "A"` and `"body": "broken \ud800 text"`
- **THEN** the response status is 400 and no file is added under `boards/alpha/cards/`

#### Scenario: Tabs and line breaks in a body
- **WHEN** a client creates a card on `alpha` with `"body": "Line one\n\tLine two\r\n"`
- **THEN** the response status is 201 and `body` is `"Line one\n\tLine two\r\n"`

#### Scenario: Accents and emoji in a title
- **WHEN** a client creates a card on `alpha` with `"title": "Café déjà vu 👩‍💻"`
- **THEN** the response status is 201 and `title` is `"Café déjà vu 👩‍💻"`

#### Scenario: Bell character in a comment
- **GIVEN** a card `<id>` on `alpha` with no comments
- **WHEN** a client adds a comment with `{"actor": "owner", "text": "Ring\u0007"}`
- **THEN** the response status is 400, the card has no comments, and no event is emitted

#### Scenario: Lone surrogate in a comment
- **GIVEN** a card `<id>` on `alpha` with no comments
- **WHEN** a client adds a comment with `{"actor": "owner", "text": "broken \ud800 text"}`
- **THEN** the response status is 400, the card has no comments, and no event is emitted

### Requirement: Single-line strings
Every string in a request except the card `body` and a comment's `text` is single-line: besides the control characters refused above (which include line feed, carriage return and U+0085), it SHALL be refused with 400 if it contains U+2028 (line separator) or U+2029 (paragraph separator).

#### Scenario: Line separator in a title
- **WHEN** a client creates a card on `alpha` with `"title": "First\u2028Second"` (a JSON escape, so the title holds a real U+2028)
- **THEN** the response status is 400 and no file is added under `boards/alpha/cards/`

#### Scenario: Paragraph separator in an actor
- **GIVEN** a card `<id>` in `inbox` on `alpha`
- **WHEN** a client moves it with `{"lane": "propose", "actor": "owner\u2029x"}` (a JSON escape, so the actor holds a real U+2029)
- **THEN** the response status is 400, the card file is byte-for-byte unchanged and no event is emitted

#### Scenario: Line separator in an answer's question id
- **GIVEN** card `<id>` on `alpha` has the question `c1`
- **WHEN** a client adds `{"actor": "owner", "kind": "answer", "answers": "c1\u2028", "text": "Yes"}` (a JSON escape, so the id holds a real U+2028)
- **THEN** the response status is 400 and `c1` is still in the card's `open_questions`

### Requirement: No repeated keys
A request body in which any JSON object has the same key more than once SHALL be refused with 400 and change nothing.

#### Scenario: Repeated title
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards` with the body `{"title": "A", "title": "B", "actor": "owner"}`
- **THEN** the response status is 400 and no file is added under `boards/alpha/cards/`

#### Scenario: Repeated lane on a move
- **GIVEN** a card `<id>` in `inbox` on `alpha`
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards/<id>/move` with the body `{"lane": "propose", "lane": "verify", "actor": "owner"}`
- **THEN** the response status is 400
- **AND** the card file is byte-for-byte unchanged and no event is emitted

### Requirement: No redirects
The server SHALL NOT answer any request with a redirect. A path with a trailing slash that is not a defined endpoint, such as `/api/v1/boards/`, SHALL answer 404 with the JSON `{"error": ...}` body.

#### Scenario: Trailing slash
- **WHEN** a client sends `GET /api/v1/boards/`
- **THEN** the response status is 404 with a JSON `error` body and no `Location` header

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

### Requirement: Comment refusals in the order of checks
In "Order of checks", an invalid comment body, including an answer that names no question of the card, SHALL count as body validation (400), and an answer to a question that has an answer, an add past a card's comment limits, and a card file or comments file changed by hand SHALL count as conflicts (409). Which of these 409s is answered when more than one applies is not part of the contract.

#### Scenario: Invalid body before an answered question
- **GIVEN** card `<id>` on `alpha` has the question `c1` and its answer `c2`
- **WHEN** a client adds `{"actor": "owner", "kind": "answer", "answers": "c1", "text": ""}` to it
- **THEN** the response status is 400, not 409

#### Scenario: Unknown card before an invalid comment
- **GIVEN** board `alpha` exists and has no card `task-999999`
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards/task-999999/comments` with `{"text": null}`
- **THEN** the response status is 404

#### Scenario: Size before an unknown card on a comment
- **GIVEN** board `alpha` exists and has no card `task-999999`
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards/task-999999/comments` with a valid JSON body of 1,048,577 bytes
- **THEN** the response status is 413

#### Scenario: Content type on a comment
- **GIVEN** a card `<id>` on `alpha`
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards/<id>/comments` with `Content-Type: text/plain` and the body `{"actor": "owner", "text": "x"}`
- **THEN** the response status is 415, the card has no comments, and no event is emitted

#### Scenario: Foreign origin on a comment
- **GIVEN** a card `<id>` on `alpha`
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards/<id>/comments` with `Origin: https://evil.example` and `{"actor": "owner", "text": "x"}`
- **THEN** the response status is 403, the card has no comments, and no event is emitted

### Requirement: Run refusals in the order of checks
In "Order of checks", an unknown run SHALL count as an unknown card (404, before the body is examined); an invalid claim or report body, including a `question` that names no question of the card, as body validation (400); the dispatcher check of a claim and the reporter check of a report as the workflow's rules (403); and every refusal with a `reason` as a conflict (409).

#### Scenario: Unknown run before body validation
- **GIVEN** card `<id>` on `alpha` is in `propose` with no runs
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards/<id>/runs/r1/report` with `{"state": "finished"}`
- **THEN** the response status is 404

#### Scenario: Body validation before the dispatcher check
- **GIVEN** card `<id>` on `alpha` is in `propose` at `lane_revision` 2
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards/<id>/runs` with `{"actor": "owner", "lane_revision": 0}`
- **THEN** the response status is 400

#### Scenario: Dispatcher check before the card's lane
- **GIVEN** card `<id>` on `alpha` is in `inbox` at `lane_revision` 1
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards/<id>/runs` with `{"actor": "agent:planner", "lane_revision": 1}`
- **THEN** the response status is 403, not 409

#### Scenario: Reporter check before an ended run
- **GIVEN** card `<id>` on `alpha` is in `propose` with run `r1`, claimed by `dispatcher` and ended `failed`
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards/<id>/runs/r1/report` with `{"actor": "agent:other", "state": "done"}`
- **THEN** the response status is 403, not 409

#### Scenario: Foreign origin on a claim
- **GIVEN** card `<id>` on `alpha` is in `propose` at `lane_revision` 2
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards/<id>/runs` with `Origin: https://evil.example` and `{"actor": "dispatcher", "lane_revision": 2}`
- **THEN** the response status is 403, the card has no runs, and no event is emitted

#### Scenario: Content type on a report
- **GIVEN** card `<id>` on `alpha` is in `propose` with the claimed run `r1`
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards/<id>/runs/r1/report` with `Content-Type: text/plain` and the body `{"actor": "dispatcher", "state": "done"}`
- **THEN** the response status is 415 and the run is still `claimed`

### Requirement: Order of the claim's conflicts
When a claim fails more than one of the conflicts of the `card-runs` spec, the server SHALL answer with the first in this order: `not-agent-lane`, `lane-revision`, `run-exists`, `blocked`, `runs-full`, `file-changed`.

#### Scenario: Wrong lane revision while another holds the card
- **GIVEN** card `<id>` on `alpha` is in `propose` at `lane_revision` 2 with the claimed run `r1`
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards/<id>/runs` with `{"actor": "dispatcher", "lane_revision": 1}`
- **THEN** the response status is 409 with `reason` `"lane-revision"`

#### Scenario: Held and blocked
- **GIVEN** card `<a>` on `alpha` is in `archive`; card `<id>` was created on `alpha` with `"depends_on": ["<a>"]`, moved to `propose` and claimed, so it has the open run `r1`; and `<a>` was then moved to `inbox`
- **WHEN** a client claims `<id>` again with its `lane_revision`
- **THEN** the response status is 409 with `reason` `"run-exists"`

### Requirement: A stale lane revision in the order of checks
In "Order of checks", a move's `lane_revision` that is not a positive JSON integer SHALL count as body validation (400), and a `lane_revision` that differs from the card's as a conflict (409), like a stale `revision`: after the workflow's rules and before a hand-edited file.

#### Scenario: Workflow's rules before a stale lane revision
- **GIVEN** board `docs` was created with the `document-review` example of the `board-workflows` spec and card `<id>` is in `drafted` at `lane_revision` 1
- **WHEN** a client sends `POST /api/v1/boards/docs/cards/<id>/move` with `{"lane": "open-for-comment", "actor": "agent:writer", "lane_revision": 7}`
- **THEN** the response status is 403

#### Scenario: Stale lane revision before a hand-edited file
- **GIVEN** the server is running, card `<id>` on `alpha` is in `propose` at `lane_revision` 2, and a person then changes the card file's title on disk
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards/<id>/move` with `{"lane": "approve", "actor": "owner", "lane_revision": 1}`
- **THEN** the response status is 409 with a JSON body holding `card`, and the card file still holds the person's change

### Requirement: Line breaks in a run's note
As an exception to "Characters in text" and "Single-line strings", a report's `note` SHALL be judged as the card `body` is: it MAY contain U+0009, U+000A, U+000D, U+2028 and U+2029, and every other control character in it SHALL be refused with 400. Every other string of a claim or report SHALL be single-line.

#### Scenario: Carriage return and tab in a note
- **GIVEN** card `<id>` on `alpha` is in `propose` with the claimed run `r1`
- **WHEN** a client reports `failed` on `r1` with `"note": "Line one\r\n\tLine two"`
- **THEN** the response status is 200 and `note` is `"Line one\r\n\tLine two"`

#### Scenario: Escape character in a note
- **GIVEN** card `<id>` on `alpha` is in `propose` with the claimed run `r1`
- **WHEN** a client reports `failed` on `r1` with `"note": "Red\u001b[31m"`
- **THEN** the response status is 400 and the run is still `claimed`

#### Scenario: Line break in a reporter
- **GIVEN** card `<id>` on `alpha` is in `propose` at `lane_revision` 2
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards/<id>/runs` with `{"actor": "dispatcher", "lane_revision": 2, "reporter": "agent:a\nb"}`
- **THEN** the response status is 400 and the card has no runs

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
