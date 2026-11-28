# Spec Delta

## ADDED Requirements

### Requirement: Comment emits card.commented
Each added comment, question or answer SHALL emit exactly one event of kind `card.commented`, and no `card.moved` or `card.updated` event. A refused add SHALL emit no event.

#### Scenario: One comment, one event
- **GIVEN** a subscriber is connected and card `<id>` on `alpha` exists
- **WHEN** a client adds a comment to it
- **THEN** the subscriber receives exactly one further event for that card within one second of the response, of kind `card.commented`

#### Scenario: One answer, one event
- **GIVEN** a subscriber is connected and card `<id>` on `alpha` has the question `c1`
- **WHEN** a client answers `c1`
- **THEN** the subscriber receives exactly one further event for that card within one second of the response, of kind `card.commented`

#### Scenario: Refused comment emits nothing
- **GIVEN** a subscriber is connected and card `<id>` on `alpha` exists
- **WHEN** a client adds a comment with an empty `text` and gets 400
- **THEN** the subscriber receives no event for that card within 2 seconds

### Requirement: card.commented shape
A `card.commented` event SHALL be a JSON object with exactly the keys `id`, `at`, `source` (`"board"`), `kind` (`"card.commented"`), `board`, `card`, `lane` (the card's current lane), `comment` (the new comment's id), `comment_kind`, `answers`, `comment_count` and `open_questions` (the card's values after the comment), `key` (`<card>:comment:<comment id>`) and `actor`. It SHALL NOT carry the comment's text.

#### Scenario: Event for a question
- **GIVEN** a subscriber is connected and card `<id>` in `propose` on `alpha` has one comment, `c1`
- **WHEN** a client adds `{"actor": "agent:writer", "kind": "question", "text": "Which store?"}` to it
- **THEN** the subscriber receives an event with exactly those fourteen keys, `at` in the timestamp form, `kind` `"card.commented"`, `source` `"board"`, `board` `"alpha"`, `card` `"<id>"`, `lane` `"propose"`, `comment` `"c2"`, `comment_kind` `"question"`, `answers` `null`, `comment_count` 2, `open_questions` `["c2"]`, `key` `"<id>:comment:c2"` and `actor` `"agent:writer"`
- **AND** no value in the event contains `Which store?`

#### Scenario: Event for an answer
- **GIVEN** a subscriber is connected and card `<id>` on `alpha` has the question `c1` and no other comment
- **WHEN** a client adds `{"actor": "owner", "kind": "answer", "answers": "c1", "text": "Files."}` to it
- **THEN** the event has `comment` `"c2"`, `comment_kind` `"answer"`, `answers` `"c1"`, `comment_count` 2, `open_questions` `[]` and `actor` `"owner"`

### Requirement: Comments on the board filter
`GET /api/v1/events/stream?board=<key>` SHALL carry the `card.commented` events of that board and no others, like `card.moved` events.

#### Scenario: Filtered comment events
- **GIVEN** boards `alpha` and `beta` each have a card, and a client is connected to `GET /api/v1/events/stream?board=alpha`
- **WHEN** a client adds a comment to the `beta` card and then to the `alpha` card
- **THEN** the client receives the `alpha` card's `card.commented` event and no event for the `beta` card

### Requirement: Comments share the one order
`card.commented` events SHALL share the one sequence of event ids with every other kind: distinct, sorting as strings in emission order, and received by every subscriber in that order.

#### Scenario: Move, comment, edit
- **GIVEN** two subscribers are connected and card `<id>` on `alpha` is in `inbox`
- **WHEN** a client moves it to `propose`, then adds a comment, then edits its title, each after the previous response
- **THEN** each subscriber receives `card.moved`, `card.commented` and `card.updated`, in that order, each `id` sorting after the one before, and both receive the same three ids

## MODIFIED Requirements

### Requirement: Live stream
`GET /api/v1/events/stream` SHALL answer 200 with a server-sent events stream (`Content-Type: text/event-stream`) carrying the events of every board. Each event SHALL be sent as one message with event type equal to the event's `kind`, SSE id equal to the event's `id`, and the event JSON object as its data. The stream SHALL send an opening comment line (see "Stream opens at once") and MAY send further SSE comment lines, which carry no event.

#### Scenario: Stream message format
- **GIVEN** a client is connected to `GET /api/v1/events/stream`
- **WHEN** a card is created
- **THEN** the client receives a message whose event type is `card.moved`, whose data parses as the event JSON object, and whose SSE id equals that object's `id`

#### Scenario: Edit message format
- **GIVEN** a client is connected to `GET /api/v1/events/stream` and a card `<id>` on `alpha` is at revision 1
- **WHEN** a client edits the card's title
- **THEN** the stream client receives a message whose event type is `card.updated`, whose data parses as the event JSON object with `kind` `"card.updated"`, and whose SSE id equals that object's `id`

#### Scenario: Workflow message format
- **GIVEN** a client is connected to `GET /api/v1/events/stream` and board `alpha` has the default workflow
- **WHEN** a client replaces the workflow of `alpha` with the `factory` example
- **THEN** the stream client receives a message whose event type is `workflow.replaced`, whose data parses as the event JSON object with `kind` `"workflow.replaced"`, and whose SSE id equals that object's `id`

#### Scenario: Comment message format
- **GIVEN** a client is connected to `GET /api/v1/events/stream` and a card `<id>` exists on `alpha`
- **WHEN** a client adds a comment to the card
- **THEN** the stream client receives a message whose event type is `card.commented`, whose data parses as the event JSON object with `kind` `"card.commented"`, and whose SSE id equals that object's `id`
