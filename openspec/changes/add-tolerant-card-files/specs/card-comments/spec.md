# Spec Delta

## MODIFIED Requirements

### Requirement: Card file changed by hand
Adding a comment to a card whose card file is missing, or differs from what the server last read or wrote and is not a valid hand edit (`card-files`, "Hand edits are taken up"), or to an unavailable card (`cards`) SHALL be refused with 409 and the JSON error body, as an edit or a move of that card is. It SHALL write no file and emit no event.

#### Scenario: Card file deleted while the server runs
- **GIVEN** the server is running, card `<id>` on `alpha` has no comments, and a person deletes its card file `boards/alpha/cards/<id>.md`
- **WHEN** a client adds a comment to `<id>`
- **THEN** the response status is 409 with a JSON `error` body, the data directory has no file `boards/alpha/cards/<id>.comments.jsonl` and no file `boards/alpha/cards/<id>.md`, and no event is emitted

#### Scenario: Comment after a valid hand edit
- **GIVEN** the server is running, card `<id>` on `alpha` has title `Old` and no comments, and a person then replaces the line `title: Old` in its card file with `title: New` and saves
- **WHEN** a client at once adds a comment to `<id>`
- **THEN** the response status is 201, and within 3 seconds of the save `GET /api/v1/boards/alpha/cards/<id>` has `title` `"New"` and `comment_count` 1

#### Scenario: Comment after an invalid hand edit
- **GIVEN** the server is running, card `<id>` on `alpha` has no comments, and a person then replaces the whole content of its card file with the text `oops`
- **WHEN** a client adds a comment to `<id>`
- **THEN** the response status is 409 with a JSON `error` body, the data directory has no file `boards/alpha/cards/<id>.comments.jsonl`, and no event is emitted
