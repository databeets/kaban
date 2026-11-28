# Spec Delta

## ADDED Requirements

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

## MODIFIED Requirements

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
