# Spec Delta

## ADDED Requirements

### Requirement: Board delete emits board.deleted
Each delete of a board that answers 200 (`board-deletion`) SHALL emit exactly one event of kind `board.deleted`, and no other event: none for the board's cards, comments or runs. A delete that is refused or fails SHALL emit none.

#### Scenario: One delete, one event
- **GIVEN** a subscriber is connected to `GET /api/v1/events/stream` and board `alpha` holds two cards
- **WHEN** a client deletes `alpha` with `{"actor": "owner", "confirm": "alpha"}` and gets 200
- **THEN** within one second of that response the subscriber receives exactly one event, of kind `board.deleted`, and no further event within 2 seconds

#### Scenario: Refused delete emits nothing
- **GIVEN** a subscriber is connected to the stream
- **WHEN** a client deletes `alpha` with `{"actor": "agent:writer", "confirm": "alpha"}` and gets 403
- **THEN** the subscriber receives no event within 2 seconds

### Requirement: board.deleted shape
A `board.deleted` event SHALL be a JSON object with exactly the keys `id`, `at` (timestamp in the `cards` spec's form, the time of the delete), `source` (`"board"`), `kind` (`"board.deleted"`), `board` (the deleted board's key) and `actor` (the actor named in the request, or with identity on the token's actor).

#### Scenario: Event for a delete
- **GIVEN** a subscriber is connected to the stream
- **WHEN** a client deletes `alpha` with `{"actor": "owner", "confirm": "alpha"}`
- **THEN** the subscriber receives an event with exactly the keys `id`, `at`, `source`, `kind`, `board` and `actor`, `at` in the timestamp form, `source` `"board"`, `kind` `"board.deleted"`, `board` `"alpha"` and `actor` `"owner"`

### Requirement: Board delete message format
A `board.deleted` event SHALL be sent on the stream as one message with event type `board.deleted`, SSE id equal to the event's `id`, and the event JSON object as its data.

#### Scenario: Delete message format
- **GIVEN** a client is connected to `GET /api/v1/events/stream`
- **WHEN** a client deletes `alpha`
- **THEN** the stream client receives a message whose event type is `board.deleted`, whose data parses as the event JSON object with `kind` `"board.deleted"`, and whose SSE id equals that object's `id`

### Requirement: Board deletes on the board filter and in the order
`GET /api/v1/events/stream?board=<key>` SHALL carry the `board.deleted` event of that board and no other board's. `board.deleted` events SHALL share the one sequence of ids with every other event kind: distinct, sorting as strings in emission order, and received by every subscriber in that order.

#### Scenario: Filtered subscriber of the deleted board
- **GIVEN** boards `alpha` and `beta` exist and a client is connected to `GET /api/v1/events/stream?board=alpha`
- **WHEN** a client deletes `alpha`
- **THEN** the client receives the `board.deleted` event for `alpha`

#### Scenario: Filtered subscriber of another board
- **GIVEN** boards `alpha` and `beta` exist and a client is connected to `GET /api/v1/events/stream?board=beta`
- **WHEN** a client deletes `alpha` and then creates a card on `beta`
- **THEN** the client receives the `card.moved` event of the `beta` card and no `board.deleted` event

#### Scenario: Move then delete
- **GIVEN** a subscriber is connected to the unfiltered stream and card `<id>` on `alpha` is in `inbox`
- **WHEN** a client moves `<id>` to `propose` and, after that response, deletes `alpha`
- **THEN** the subscriber receives the `card.moved` event and then the `board.deleted` event, and the second's `id` sorts after the first's

### Requirement: A filtered stream ends with its board
After a stream filtered to a board has sent that board's `board.deleted` event, the server SHALL end that response within one second, and SHALL send no further message on it. A stream filtered to another board, and an unfiltered stream, SHALL stay open.

#### Scenario: The filtered stream ends
- **GIVEN** a client is connected to `GET /api/v1/events/stream?board=alpha`
- **WHEN** a client deletes `alpha`
- **THEN** the stream client receives the `board.deleted` event and then the end of the response, within one second of the event

#### Scenario: Other streams stay open
- **GIVEN** one client is connected to `GET /api/v1/events/stream` and another to `GET /api/v1/events/stream?board=beta`
- **WHEN** a client deletes `alpha`, waits 2 seconds and then creates a card on `beta`
- **THEN** both connections are still open and each receives the `beta` card's `card.moved` event

#### Scenario: A new board with the same key
- **GIVEN** a client deleted `alpha` and then created a new board `alpha`
- **WHEN** a client connects to `GET /api/v1/events/stream?board=alpha` and a card is created on the new `alpha`
- **THEN** the connection answers 200 and receives that card's `card.moved` event
