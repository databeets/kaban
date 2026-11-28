# Spec Delta

## ADDED Requirements

### Requirement: Files without a lane revision
When the server starts, a card file without `lane_revision`, as written before this change, SHALL be read as having `lane_revision` equal to its `revision`. The server SHALL NOT rewrite such a file until the card is next changed.

#### Scenario: Old card file
- **GIVEN** the server is stopped and a card file in the data directory has `revision: 3` and no `lane_revision` key
- **WHEN** the server is started and a client reads that card
- **THEN** the card has `revision` 3 and `lane_revision` 3, and the file is byte-for-byte unchanged

### Requirement: Hand-edited file is not overwritten
When a card's file on disk differs from what the server last read or wrote for it, a move or an edit of that card, including one that would change nothing, SHALL be refused with 409 and the JSON error body, SHALL leave the file byte-for-byte unchanged, and SHALL emit no event. The server SHALL NOT pick up the hand edit in this version.

#### Scenario: Edit after a hand edit
- **GIVEN** the server is running, card `<id>` on `alpha` is at revision 1, and a person then changes the card file's body on disk
- **WHEN** a client sends `PATCH /api/v1/boards/alpha/cards/<id>` with `{"revision": 1, "actor": "owner", "title": "X"}`
- **THEN** the response status is 409 with a JSON `error` body
- **AND** the card file still holds the person's change and no event is emitted

#### Scenario: Move after a hand edit
- **GIVEN** the server is running, card `<id>` on `alpha` is in `inbox`, and a person then changes the card file's title on disk
- **WHEN** a client moves the card to `propose`
- **THEN** the response status is 409
- **AND** the card file still holds the person's change and no event is emitted

#### Scenario: Move to the same lane after a hand edit
- **GIVEN** the server is running, card `<id>` on `alpha` is in `inbox`, and a person then changes the card file's title on disk
- **WHEN** a client moves the card to `inbox`
- **THEN** the response status is 409 with a JSON `error` body
- **AND** the card file still holds the person's change and no event is emitted

#### Scenario: Edit that changes nothing after a hand edit
- **GIVEN** the server is running, card `<id>` on `alpha` is at revision 1, and a person then changes the card file's body on disk
- **WHEN** a client sends `PATCH /api/v1/boards/alpha/cards/<id>` with `revision` 1, an `actor`, and values that all equal the card's current ones
- **THEN** the response status is 409 with a JSON `error` body
- **AND** the card file still holds the person's change and no event is emitted

### Requirement: Missing or unreadable card file counts as changed
A card file that is missing, cannot be read, or is no longer a regular file SHALL count as differing from what the server last read or wrote for it. A move or an edit of that card SHALL then be refused with 409 and the JSON error body, SHALL write nothing, and SHALL emit no event.

#### Scenario: Card file replaced by a directory
- **GIVEN** the server is running, card `<id>` on `alpha` is in `inbox`, and a person replaces the card's file with a directory of the same name
- **WHEN** a client moves the card to `propose`
- **THEN** the response status is 409 with a JSON `error` body
- **AND** the directory is still there, no file was written in its place, and no event is emitted

#### Scenario: Card file deleted
- **GIVEN** the server is running, card `<id>` on `alpha` is at revision 1, and a person deletes the card's file
- **WHEN** a client sends `PATCH /api/v1/boards/alpha/cards/<id>` with `{"revision": 1, "actor": "owner", "title": "X"}`
- **THEN** the response status is 409 with a JSON `error` body
- **AND** the file was not recreated and no event is emitted

## MODIFIED Requirements

### Requirement: File format
A card file SHALL start with a line `---`, then YAML frontmatter, then a line `---`, then the card's Markdown body. The frontmatter SHALL hold the keys `id`, `board`, `title`, `lane`, `revision`, `lane_revision`, `created` and `updated`, plus each optional field that is set (`depends_on` only when not empty), and no other keys. `revision`, `lane_revision`, `impact` and `urgency` SHALL be integers, `ai_budget_usd` a number, and timestamps strings in the `cards` spec's form.

#### Scenario: File matches the created card
- **WHEN** a client creates a card on `alpha` with `{"title": "Fix the login page", "actor": "owner", "goal": "g2", "urgency": 3, "body": "The button does nothing."}`
- **THEN** the file `boards/alpha/cards/<id>.md` parses as frontmatter with exactly the keys `id`, `board`, `title`, `lane`, `revision`, `lane_revision`, `created`, `updated`, `goal` and `urgency`
- **AND** each value equals the same field in the create response
- **AND** the text after the closing `---`, with leading and trailing whitespace removed, is `The button does nothing.`

#### Scenario: Unset fields are absent
- **WHEN** a client creates a card on `alpha` with only `title` and `actor`
- **THEN** its file's frontmatter has exactly the keys `id`, `board`, `title`, `lane`, `revision`, `lane_revision`, `created` and `updated`

#### Scenario: Budget is a number in the file
- **WHEN** a client creates a card on `alpha` with `"ai_budget_usd": 2.5`
- **THEN** its file's frontmatter value for `ai_budget_usd` parses as the number 2.5, not a string

### Requirement: File is current when the response is sent
When the server answers a create, a move or an edit with success, the card file SHALL already hold the card as returned in that response.

#### Scenario: File matches after a move
- **GIVEN** a card in `inbox` at revision 1
- **WHEN** a client moves it to `implement` and receives the 200 response
- **THEN** the file's frontmatter has `lane: implement`, `revision: 2` and `updated` equal to the response's, and its body is unchanged

#### Scenario: File matches after an edit
- **GIVEN** a card `<id>` on `alpha` at revision 1
- **WHEN** a client sends `PATCH /api/v1/boards/alpha/cards/<id>` with `{"revision": 1, "actor": "owner", "title": "New", "body": "Done."}` and receives the 200 response
- **THEN** the file's frontmatter has `title: New`, `revision: 2` and `updated` equal to the response's, and the text after the closing `---`, trimmed, is `Done.`
