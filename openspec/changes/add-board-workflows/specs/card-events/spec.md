# Spec Delta

## ADDED Requirements

### Requirement: Workflow replacement emits an event
Each replacement of a board's workflow that changes it SHALL emit exactly one event of kind `workflow.replaced`. A replacement that is refused or changes nothing SHALL emit none, and creating a board, with or without a workflow, SHALL emit none. A move, a create and an edit of a card SHALL emit no `workflow.replaced` event.

#### Scenario: One replacement, one event
- **GIVEN** a subscriber is connected to the stream and board `alpha` has the default workflow
- **WHEN** a client replaces the workflow of `alpha` with the `factory` example of the `board-workflows` spec, with actor `owner`, and gets 200
- **THEN** within one second of that response the subscriber receives exactly one event, of kind `workflow.replaced`

#### Scenario: Refused replacement emits nothing
- **GIVEN** a subscriber is connected to the stream and board `docs` was created with the `document-review` example
- **WHEN** a client sends a replacement for `docs` with actor `agent:writer` and gets 403
- **THEN** the subscriber receives no event within 2 seconds

### Requirement: workflow.replaced shape
A `workflow.replaced` event SHALL be a JSON object with exactly the keys `id`, `at` (timestamp in the `cards` spec's form), `source` (`"board"`), `kind` (`"workflow.replaced"`), `board` (the board key) and `actor` (the actor named in the request). It SHALL NOT carry the definition; a listener that needs it reads the board's workflow.

#### Scenario: Event for a replacement
- **GIVEN** a subscriber is connected to the stream and board `alpha` has the default workflow
- **WHEN** a client replaces the workflow of `alpha` with the `factory` example, with actor `owner`
- **THEN** the subscriber receives an event with exactly the keys `id`, `at`, `source`, `kind`, `board` and `actor`, `at` in the timestamp form, `source` `"board"`, `kind` `"workflow.replaced"`, `board` `"alpha"` and `actor` `"owner"`

### Requirement: Workflow events on the board filter and in the order
`GET /api/v1/events/stream?board=<key>` SHALL carry the `workflow.replaced` events of that board and no others. `workflow.replaced`, `card.moved` and `card.updated` events SHALL share one sequence of ids: distinct, sorting as strings in emission order, and received by every subscriber in that order.

#### Scenario: Filtered workflow events
- **GIVEN** boards `alpha` and `beta` have the default workflow and a client is connected to `GET /api/v1/events/stream?board=alpha`
- **WHEN** a client replaces the workflow of `beta` and then that of `alpha`, each with the `factory` example and actor `owner`
- **THEN** the client receives the `workflow.replaced` event for `alpha` and no event for `beta`

#### Scenario: Replacement then move
- **GIVEN** a subscriber is connected to the stream and card `<id>` on `alpha`, which has the default workflow, is in `inbox`
- **WHEN** a client replaces the workflow of `alpha` with the `factory` example and, after that response, moves `<id>` to `backlog` with actor `owner`
- **THEN** the subscriber receives the `workflow.replaced` event and then the `card.moved` event, and the second's `id` sorts after the first's

## MODIFIED Requirements

### Requirement: Create emits an event
Creating a card SHALL count as the card entering the start lane of its board's workflow (`inbox` on a board with the default workflow) and SHALL emit one `card.moved` event with that `lane`, `from` `null` and `revision` 1. Creating a board SHALL emit no event.

#### Scenario: Event for a create
- **GIVEN** a subscriber is connected to the stream and board `alpha` exists
- **WHEN** a client creates a card on `alpha` with actor `owner` and gets the id `<id>`
- **THEN** the subscriber receives an event with `board` `"alpha"`, `card` `"<id>"`, `lane` `"inbox"`, `from` `null`, `revision` 1, `key` `"<id>:inbox:1"` and `actor` `"owner"`

#### Scenario: Board create emits nothing
- **GIVEN** a subscriber is connected to the stream
- **WHEN** a client creates board `gamma` and then a card on board `alpha`
- **THEN** the first event the subscriber receives is the card's event, for board `alpha`

#### Scenario: Event for a create on a board's own workflow
- **GIVEN** a subscriber is connected to the stream and board `docs` was created with the `document-review` example of the `board-workflows` spec
- **WHEN** a client creates a card on `docs` with actor `owner` and gets the id `<id>`
- **THEN** the subscriber receives an event with `board` `"docs"`, `lane` `"drafted"`, `from` `null`, `revision` 1 and `key` `"<id>:drafted:1"`

#### Scenario: Board create with a workflow emits nothing
- **GIVEN** a subscriber is connected to the stream
- **WHEN** a client creates board `docs` with the `document-review` example and then a card on board `alpha`
- **THEN** the first event the subscriber receives is the card's event, for board `alpha`

### Requirement: Live stream
`GET /api/v1/events/stream` SHALL answer 200 with a server-sent events stream (`Content-Type: text/event-stream`) carrying the events of every board. Each event SHALL be sent as one message with event type equal to the event's `kind` (`card.moved`, `card.updated` or `workflow.replaced`), SSE id equal to the event's `id`, and the event JSON object as its data. The stream SHALL send an opening comment line (see "Stream opens at once") and MAY send further SSE comment lines, which carry no event.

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
