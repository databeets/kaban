# card-comments Specification

## Purpose

Lets people and agents keep a thread of comments on a card, ask a question there and answer it, and lets every client see which questions on a card are still open, without changing the card itself. In the scenarios, board `alpha` has the default workflow and board `build` was created with the `factory` example of the `board-workflows` spec; "no event is emitted" means a subscriber connected to the stream receives no event within 2 seconds.

## Requirements

### Requirement: Add a comment
`POST /api/v1/boards/<board>/cards/<id>/comments` with a JSON body holding `actor` and `text` SHALL add a comment to that card and answer 201 with the comment. Without `kind`, the comment SHALL be of kind `comment`.

#### Scenario: Add a comment
- **GIVEN** a card `<id>` on `alpha` with no comments
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards/<id>/comments` with `{"actor": "agent:writer", "text": "Started on the parser."}`
- **THEN** the response status is 201 and the body has exactly the keys `id`, `kind`, `answers`, `author`, `created` and `text`, with `id` `"c1"`, `kind` `"comment"`, `answers` `null`, `author` `"agent:writer"` and `text` `"Started on the parser."`

#### Scenario: Added comment is listed
- **GIVEN** a client added a comment to card `<id>` on `alpha` and got the 201 response
- **WHEN** the client sends `GET /api/v1/boards/alpha/cards/<id>/comments`
- **THEN** `comments` holds exactly one entry, equal to that response

### Requirement: Comment values
A comment's `author` SHALL be the request's actor (with identity on, the token's actor, as `actor-identity` says), `created` the time it was added in the `cards` spec's timestamp form, and `text` exactly the text sent, tabs, line feeds and carriage returns included.

#### Scenario: Text kept exactly
- **GIVEN** a card `<id>` on `alpha`
- **WHEN** a client adds a comment with `"text": "Line one\n\tLine two\r\n"`
- **THEN** the response's `text` is exactly `"Line one\n\tLine two\r\n"` and its `created` matches `^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$`

#### Scenario: Author from the token
- **GIVEN** identity is on, as the `actor-identity` spec describes, `<D>` is the dispatcher's token, and a card `<id>` exists on `alpha`
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards/<id>/comments` with `Authorization: Bearer <D>` and `{"text": "x"}`
- **THEN** the response status is 201 with `author` `"dispatcher"`

### Requirement: Comment ids
A card's first comment SHALL have the id `c1`, and each further comment on that card the id `c<n+1>`, where `c<n>` is the card's last comment. Ids SHALL be counted per card.

#### Scenario: Ids on one card
- **GIVEN** a card `<id>` on `alpha` with no comments
- **WHEN** a client adds three comments to it, one after another
- **THEN** their ids are `c1`, `c2` and `c3`

#### Scenario: Ids are per card
- **GIVEN** card `<a>` on `alpha` has two comments and card `<b>` on `alpha` has none
- **WHEN** a client adds a comment to `<b>`
- **THEN** its id is `c1`

### Requirement: List comments
`GET /api/v1/boards/<board>/cards/<id>/comments` SHALL answer 200 with a JSON object `{"comments": [...]}` holding every comment of the card in the order they were added, oldest first, and `[]` for a card without comments. It SHALL change nothing.

#### Scenario: Comments in order
- **GIVEN** clients added comments with the texts `one`, `two` and `three` to card `<id>` on `alpha`, in that order
- **WHEN** a client sends `GET /api/v1/boards/alpha/cards/<id>/comments`
- **THEN** the response status is 200 and the `text` values in `comments` are `one`, `two` and `three`, in that order, with ids `c1`, `c2` and `c3`

#### Scenario: Card without comments
- **GIVEN** a card `<id>` on `alpha` that never got a comment
- **WHEN** a client sends `GET /api/v1/boards/alpha/cards/<id>/comments`
- **THEN** the response status is 200 and the body is `{"comments": []}`
- **AND** the data directory has no file `boards/alpha/cards/<id>.comments.jsonl`, and no event is emitted

### Requirement: Ask a question
A comment added with `"kind": "question"` SHALL be a question: its `kind` SHALL be `question` and its `answers` `null`. Adding it SHALL NOT move the card.

#### Scenario: An agent asks a question
- **GIVEN** card `<id>` on `build` is in `propose`
- **WHEN** a client sends `POST /api/v1/boards/build/cards/<id>/comments` with `{"actor": "agent:writer", "kind": "question", "text": "Which store should it use?"}`
- **THEN** the response status is 201 with `kind` `"question"` and `answers` `null`
- **AND** `GET /api/v1/boards/build/cards/<id>` shows `lane` `"propose"`

### Requirement: Answer a question
A comment added with `"kind": "answer"` and `"answers": <question id>` SHALL be the answer to that question of the same card: its `kind` SHALL be `answer` and its `answers` the question's id.

#### Scenario: The owner answers
- **GIVEN** card `<id>` on `alpha` has the question `c1`
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards/<id>/comments` with `{"actor": "owner", "kind": "answer", "answers": "c1", "text": "Use files."}`
- **THEN** the response status is 201 with `id` `"c2"`, `kind` `"answer"`, `answers` `"c1"` and `author` `"owner"`

### Requirement: Open questions on the card
Every card the API returns SHALL carry `comment_count`, the number of its comments, and `open_questions`, the ids of its questions that have no answer, in the order they were asked (`[]` when there are none).

#### Scenario: New card
- **WHEN** a client creates a card on `alpha`
- **THEN** the response has `comment_count` 0 and `open_questions` `[]`

#### Scenario: Open question in the card list
- **GIVEN** card `<id>` on `alpha` has the comment `c1` and the question `c2`
- **WHEN** a client sends `GET /api/v1/boards/alpha/cards`
- **THEN** the entry for `<id>` has `comment_count` 2 and `open_questions` `["c2"]`

#### Scenario: Answered question is no longer open
- **GIVEN** card `<id>` on `alpha` has the questions `c1` and `c2`, both without an answer
- **WHEN** a client answers `c1`
- **THEN** `GET /api/v1/boards/alpha/cards/<id>` has `comment_count` 3 and `open_questions` `["c2"]`

#### Scenario: Move answer carries the open questions
- **GIVEN** card `<id>` in `inbox` on `alpha` has the question `c1`
- **WHEN** a client moves it to `propose` with actor `owner`
- **THEN** the response status is 200 with `comment_count` 1 and `open_questions` `["c1"]`

#### Scenario: Edit answer carries the open questions
- **GIVEN** card `<id>` on `alpha` at revision 1 has the question `c1`
- **WHEN** a client sends `PATCH /api/v1/boards/alpha/cards/<id>` with `{"revision": 1, "actor": "owner", "title": "New"}`
- **THEN** the response status is 200 with `comment_count` 1 and `open_questions` `["c1"]`

#### Scenario: Card in a conflict carries the open questions
- **GIVEN** card `<id>` on `alpha` was edited once, so it is at revision 2, and has the question `c1`
- **WHEN** a client sends `PATCH /api/v1/boards/alpha/cards/<id>` with `{"revision": 1, "actor": "owner", "title": "Late"}`
- **THEN** the response status is 409 and its `card` has `comment_count` 1 and `open_questions` `["c1"]`

### Requirement: A comment leaves the card as it is
Adding a comment SHALL NOT change the card's own fields, `lane`, `revision`, `lane_revision`, `previous_lane`, `created` or `updated`, SHALL leave the card's file byte-for-byte unchanged, and SHALL emit no `card.moved` or `card.updated` event.

#### Scenario: Revision and file unchanged
- **GIVEN** card `<id>` on `alpha` is at revision 2 with `updated` `U`
- **WHEN** a client adds a question to it
- **THEN** `GET /api/v1/boards/alpha/cards/<id>` has `revision` 2 and `updated` `U`, and the card's file `boards/alpha/cards/<id>.md` is byte-for-byte as before

#### Scenario: An edit based on the revision before the comment
- **GIVEN** a client read card `<id>` on `alpha` at revision 1, and another client then added a comment to it
- **WHEN** the first client sends `PATCH /api/v1/boards/alpha/cards/<id>` with `{"revision": 1, "actor": "owner", "title": "New"}`
- **THEN** the response status is 200 with `revision` 2

### Requirement: Card file changed by hand
Adding a comment to a card whose card file is missing or differs from what the server last read or wrote SHALL be refused with 409 and the JSON error body, as an edit or a move of that card is. It SHALL write no file and emit no event.

#### Scenario: Card file deleted while the server runs
- **GIVEN** the server is running, card `<id>` on `alpha` has no comments, and a person deletes its card file `boards/alpha/cards/<id>.md`
- **WHEN** a client adds a comment to `<id>`
- **THEN** the response status is 409 with a JSON `error` body, the data directory has no file `boards/alpha/cards/<id>.comments.jsonl` and no file `boards/alpha/cards/<id>.md`, and no event is emitted

### Requirement: Comments in every lane and by every actor
A comment, a question or an answer SHALL be accepted on a card in any lane, a lane of kind `done` included, and from any actor, whatever the board's workflow allows that actor to move.

#### Scenario: Comment on an archived card
- **GIVEN** card `<id>` on `alpha` is in `archive`
- **WHEN** a client adds a comment to it with actor `owner`
- **THEN** the response status is 201

#### Scenario: Question from an agent the workflow lets move nothing
- **GIVEN** card `<id>` on `build` is in `needs-input`
- **WHEN** a client adds a question to it with actor `agent:writer`
- **THEN** the response status is 201 and the card's `open_questions` holds the new comment's id

### Requirement: Comments of an unknown card
Listing or adding comments SHALL answer 404 when the board does not exist or has no card with that id, including a card on another board. A refused add SHALL write no file and emit no event.

#### Scenario: List for a card that does not exist
- **GIVEN** board `alpha` exists and has no card `task-999999`
- **WHEN** a client sends `GET /api/v1/boards/alpha/cards/task-999999/comments`
- **THEN** the response status is 404 with a JSON `error` body

#### Scenario: Comments on a board that does not exist
- **GIVEN** no board `nosuch` exists
- **WHEN** a client sends `GET /api/v1/boards/nosuch/cards/task-0001/comments`
- **THEN** the response status is 404 with a JSON `error` body

#### Scenario: Add to a card that does not exist
- **GIVEN** board `alpha` exists and has no card `task-999999`
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards/task-999999/comments` with `{"actor": "owner", "text": "Hello"}`
- **THEN** the response status is 404 with a JSON `error` body
- **AND** the data directory has no file `boards/alpha/cards/task-999999.comments.jsonl`, and no event is emitted

#### Scenario: Add through another board
- **GIVEN** card `<b>` exists on board `beta`, and board `alpha` exists
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards/<b>/comments` with `{"actor": "owner", "text": "Hello"}`
- **THEN** the response status is 404
- **AND** no file is added under `boards/alpha/cards/` or `boards/beta/cards/`, `<b>` has no comments, and no event is emitted

### Requirement: Invalid comment is refused without effect
An add SHALL answer 400 when the body is not a JSON object, `actor` is missing (with identity off), empty or only whitespace, `text` is missing, not a string, empty or only whitespace, `kind` is not `comment`, `question` or `answer`, or the body has any other key. A refused add SHALL change no file and emit no event.

#### Scenario: Whitespace-only text
- **GIVEN** a card `<id>` on `alpha` with no comments
- **WHEN** a client adds a comment with `{"actor": "owner", "text": " \n\t "}`
- **THEN** the response status is 400 with a JSON `error` body
- **AND** `GET /api/v1/boards/alpha/cards/<id>/comments` answers `{"comments": []}`, no file is added under `boards/alpha/cards/`, and no event is emitted

#### Scenario: Body that is not an object
- **GIVEN** a card `<id>` on `alpha` with no comments
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards/<id>/comments` with the JSON body `["owner", "x"]`
- **THEN** the response status is 400, the card has no comments, and no event is emitted

#### Scenario: Blank actor
- **GIVEN** a card `<id>` on `alpha` with no comments
- **WHEN** a client adds a comment with `{"actor": "  ", "text": "x"}`
- **THEN** the response status is 400, the card has no comments, and no event is emitted

#### Scenario: Text that is not a string
- **GIVEN** a card `<id>` on `alpha` with no comments
- **WHEN** a client adds a comment with `{"actor": "owner", "text": 5}`
- **THEN** the response status is 400, the card has no comments, and no event is emitted

#### Scenario: Unknown kind
- **GIVEN** a card `<id>` on `alpha`
- **WHEN** a client adds a comment with `{"actor": "owner", "kind": "note", "text": "x"}`
- **THEN** the response status is 400 and no event is emitted

#### Scenario: Missing actor
- **GIVEN** a card `<id>` on `alpha`
- **WHEN** a client adds a comment with `{"text": "x"}`
- **THEN** the response status is 400 and no event is emitted

#### Scenario: Another key
- **GIVEN** a card `<id>` on `alpha`
- **WHEN** a client adds a comment with `{"actor": "owner", "text": "x", "lane": "propose"}`
- **THEN** the response status is 400, the card's file is byte-for-byte unchanged, and no event is emitted

### Requirement: Kind and answers agree
`answers` SHALL be a string naming a comment, given exactly when `kind` is `answer`. An answer without `answers`, `answers` of another type, or `answers` with any other kind or without `kind`, SHALL be refused with 400 and change nothing. `kind` or `answers` given as `null` SHALL count as not given.

#### Scenario: Answer without a question named
- **GIVEN** card `<id>` on `alpha` has the question `c1`
- **WHEN** a client adds a comment with `{"actor": "owner", "kind": "answer", "text": "Yes"}`
- **THEN** the response status is 400 and `c1` is still in the card's `open_questions`

#### Scenario: Null answers on an answer
- **GIVEN** card `<id>` on `alpha` has the question `c1`
- **WHEN** a client adds a comment with `{"actor": "owner", "kind": "answer", "answers": null, "text": "Yes"}`
- **THEN** the response status is 400 and `c1` is still in the card's `open_questions`

#### Scenario: Answers that is not a string
- **GIVEN** card `<id>` on `alpha` has the question `c1`
- **WHEN** a client adds a comment with `{"actor": "owner", "kind": "answer", "answers": 1, "text": "Yes"}`
- **THEN** the response status is 400 and `c1` is still in the card's `open_questions`

#### Scenario: Answers without a kind
- **GIVEN** card `<id>` on `alpha` has the question `c1`
- **WHEN** a client adds a comment with `{"actor": "owner", "answers": "c1", "text": "Yes"}`
- **THEN** the response status is 400 and the card's `comment_count` is still 1

#### Scenario: Answers with a null kind
- **GIVEN** card `<id>` on `alpha` has the question `c1`
- **WHEN** a client adds a comment with `{"actor": "owner", "kind": null, "answers": "c1", "text": "Yes"}`
- **THEN** the response status is 400 and the card's `comment_count` is still 1

#### Scenario: Answers on a plain comment
- **GIVEN** card `<id>` on `alpha` has the question `c1`
- **WHEN** a client adds a comment with `{"actor": "owner", "kind": "comment", "answers": "c1", "text": "Yes"}`
- **THEN** the response status is 400 and the card's `comment_count` is still 1

#### Scenario: A question that names a question
- **GIVEN** card `<id>` on `alpha` has the question `c1`
- **WHEN** a client adds a comment with `{"actor": "owner", "kind": "question", "answers": "c1", "text": "Why?"}`
- **THEN** the response status is 400 and the card's `comment_count` is still 1

#### Scenario: Null kind
- **GIVEN** a card `<id>` on `alpha`
- **WHEN** a client adds a comment with `{"actor": "owner", "kind": null, "answers": null, "text": "x"}`
- **THEN** the response status is 201 with `kind` `"comment"`

### Requirement: An answer names a question of the card
An answer whose `answers` is not the id of a question on the same card (no such comment, a comment of another kind, or a comment of another card only) SHALL be refused with 400 and change nothing.

#### Scenario: Question that does not exist
- **GIVEN** card `<id>` on `alpha` has the question `c1`
- **WHEN** a client adds `{"actor": "owner", "kind": "answer", "answers": "c9", "text": "Yes"}`
- **THEN** the response status is 400, the card's `comment_count` is still 1, and no event is emitted

#### Scenario: Answer to a plain comment
- **GIVEN** card `<id>` on `alpha` has the comment `c1` of kind `comment`
- **WHEN** a client adds `{"actor": "owner", "kind": "answer", "answers": "c1", "text": "Yes"}`
- **THEN** the response status is 400 and no event is emitted

#### Scenario: Question of another card
- **GIVEN** card `<a>` on `alpha` has the question `c1`, and card `<b>` on `alpha` has no comments
- **WHEN** a client adds to `<b>` `{"actor": "owner", "kind": "answer", "answers": "c1", "text": "Yes"}`
- **THEN** the response status is 400, `<a>`'s `open_questions` is still `["c1"]`, and `<b>` has no comments

### Requirement: One answer per question
An answer to a question that already has an answer SHALL be refused with 409 and the JSON error body, and SHALL change nothing.

#### Scenario: Second answer
- **GIVEN** card `<id>` on `alpha` has the question `c1` and its answer `c2`
- **WHEN** a client adds `{"actor": "agent:x", "kind": "answer", "answers": "c1", "text": "Also yes"}`
- **THEN** the response status is 409 with a JSON `error` body
- **AND** the card's `comment_count` is still 2, its comments file is byte-for-byte unchanged, and no event is emitted

### Requirement: Comments per card
A card SHALL hold at most 500 comments, and the `text` values of its comments SHALL together hold at most 10,485,760 bytes (10 MiB) of UTF-8; reaching either limit exactly is allowed. An add that would take the card past either limit SHALL be refused with 409 and a JSON error body whose `error` contains `full`, and SHALL change nothing.

#### Scenario: The 501st comment
- **GIVEN** card `<id>` on `alpha` has 500 comments
- **WHEN** a client adds another comment to it
- **THEN** the response status is 409 with a JSON `error` body whose `error` contains `full`
- **AND** `comment_count` is still 500, its comments file is byte-for-byte unchanged, and no event is emitted

#### Scenario: Comments at exactly 10 MiB of text
- **GIVEN** card `<id>` on `alpha` got, through the API, ten comments each with `{"actor": "owner", "text": <1,000,000 characters a>}`, all answered 201 (10,000,000 bytes of text in all)
- **WHEN** a client adds `{"actor": "owner", "text": <485,760 characters a>}` to it, which makes exactly 10,485,760 bytes
- **THEN** the response status is 201 and the card has `comment_count` 11

#### Scenario: Comments past 10 MiB of text
- **GIVEN** card `<id>` on `alpha` got, through the API, ten comments each with `{"actor": "owner", "text": <1,000,000 characters a>}`, all answered 201 (10,000,000 bytes of text in all)
- **WHEN** a client adds `{"actor": "owner", "text": <485,761 characters a>}` to it, which would make 10,485,761 bytes
- **THEN** the response status is 409 with a JSON `error` body whose `error` contains `full`
- **AND** `comment_count` is still 10, its comments file is byte-for-byte unchanged, and no event is emitted

### Requirement: Comment size
A comment's text SHALL be accepted at any length that keeps the request within the request size limit of `request-safety` (a body of at most 1,048,576 bytes); a larger request SHALL be refused with 413 as that spec says.

#### Scenario: Long comment
- **GIVEN** a card `<id>` on `alpha`
- **WHEN** a client adds a comment whose text is 1,000,000 characters `a`
- **THEN** the response status is 201 and the listed comment's `text` equals the text sent

#### Scenario: Comment at the request limit
- **GIVEN** a card `<id>` on `alpha` with no comments
- **WHEN** a client sends, with `Content-Length`, the body `{"actor": "owner", "text": "<1,048,546 characters a>"}`, written with exactly those separators, which is exactly 1,048,576 bytes
- **THEN** the response status is 201 and the listed comment's `text` is those 1,048,546 characters

#### Scenario: Comment over the limit
- **GIVEN** a card `<id>` on `alpha` with no comments
- **WHEN** a client adds a comment in a valid JSON body of 1,048,577 bytes
- **THEN** the response status is 413 and the card has no comments
