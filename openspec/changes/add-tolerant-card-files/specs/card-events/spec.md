# Spec Delta

## ADDED Requirements

### Requirement: Hand edit emits card.updated
Each hand edit taken up (`card-files`, "Hand edits are taken up") that changes at least one value SHALL emit exactly one `card.updated` event with `actor` `"hand-edit"` and `fields` naming the changed fields, within 3 seconds of the change on disk, and before the answer to a request that took it up. Writing back fields a hand edit cannot change, and a change that alters no card value, SHALL emit none.

#### Scenario: Event for a hand edit
- **GIVEN** a subscriber is connected to the stream and card `<id>` in `inbox` on `alpha` is at revision 1 with title `Old` and body `First draft`
- **WHEN** a person changes its title to `New` and its body to `By hand.` in the file and saves, and no client sends a request
- **THEN** within 3 seconds of the save the subscriber receives one event with `kind` `"card.updated"`, `board` `"alpha"`, `card` `"<id>"`, `lane` `"inbox"`, `revision` 2, `fields` `["body", "title"]`, `key` `"<id>:updated:2"` and `actor` `"hand-edit"`, and no other event for that card

#### Scenario: Event before the answer that took it up
- **GIVEN** a subscriber is connected to the stream and card `<id>` on `alpha` is at revision 1
- **WHEN** a person changes the card's title in its file and saves, and a client at once sends `GET /api/v1/boards/alpha/cards/<id>` and gets `revision` 2
- **THEN** the subscriber receives the `card.updated` event with `revision` 2 and `actor` `"hand-edit"` within one second of that response

#### Scenario: Invalid hand edit emits nothing
- **GIVEN** a subscriber is connected to the stream and card `<id>` on `alpha` is at revision 1
- **WHEN** a person replaces the card file's whole content with the text `oops` and saves
- **THEN** the subscriber receives no event for that card within 5 seconds of the save

### Requirement: Card file problems emit card.problem
While the server runs, each time a file of a board becomes one of its card file problems (`card-files`, "Card file problems"), and each time it stops being one, the server SHALL emit exactly one `card.problem` event, with `state` `"listed"` or `"cleared"`. It SHALL be on the board filter of that board, and share the one sequence of event ids with every other kind.

#### Scenario: A file broken and mended
- **GIVEN** the server is running, card `<id>` on `alpha` was created with `impact` 2, and a subscriber is connected to `GET /api/v1/events/stream?board=alpha`
- **WHEN** a person replaces the line `impact: 2` in its file with `impact: 9` and saves, and 6 seconds later changes it back to `impact: 2` and saves
- **THEN** within 5 seconds of the first save the subscriber receives a `card.problem` event with `card` `"<id>"` and `state` `"listed"`, within 5 seconds of the second one with `state` `"cleared"`, and no other `card.problem` event

### Requirement: card.problem shape
A `card.problem` event SHALL be a JSON object with exactly the keys `id`, `at`, `source` (`"board"`), `kind` (`"card.problem"`), `board`, `card` (the card's id, or `null` for a file that belongs to no card), `file` (as the card file problems give it) and `state`. It SHALL NOT carry the problem's `error`.

#### Scenario: Event for a broken file
- **GIVEN** the server is running and a subscriber is connected to the stream
- **WHEN** a person replaces the whole content of card `<id>`'s file on `alpha` with the text `oops`
- **THEN** within 5 seconds the subscriber receives an event with exactly the keys `id`, `at`, `source`, `kind`, `board`, `card`, `file` and `state`: `source` `"board"`, `kind` `"card.problem"`, `board` `"alpha"`, `card` `"<id>"`, `file` `"boards/alpha/cards/<id>.md"` and `state` `"listed"`, sent as a message of event type `card.problem` whose SSE id equals the event's `id`
