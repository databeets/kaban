# Spec Delta

## ADDED Requirements

### Requirement: Edit emits card.updated
Each edit that changes at least one value SHALL emit exactly one event of kind `card.updated`, and no `card.moved` event. An edit that is refused or changes nothing SHALL emit no event. A move SHALL emit no `card.updated` event.

#### Scenario: One edit, one event
- **GIVEN** a subscriber is connected and card `<id>` on `alpha` is at revision 1
- **WHEN** a client edits its title and body in one request
- **THEN** the subscriber receives exactly one further event for that card within one second of the response, of kind `card.updated`

#### Scenario: Unchanged edit emits nothing
- **GIVEN** a subscriber is connected and card `<id>` on `alpha` has title `Same` at revision 1
- **WHEN** a client edits it with `"title": "Same"`
- **THEN** the subscriber receives no event for that card within 2 seconds

#### Scenario: Stale edit emits nothing
- **GIVEN** a subscriber is connected and card `<id>` on `alpha` is at revision 2
- **WHEN** a client edits it with `"revision": 1` and gets 409
- **THEN** the subscriber receives no event for that card within 2 seconds

### Requirement: card.updated shape
A `card.updated` event SHALL be a JSON object with exactly the keys `id`, `at`, `source` (`"board"`), `kind` (`"card.updated"`), `board`, `card`, `lane` (the card's current lane), `revision` (the card's revision after the edit), `fields` (the names of the fields whose value changed, in alphabetical order), `key` (`<card>:updated:<revision>`) and `actor`. It SHALL NOT carry field values; a listener that needs them reads the card.

#### Scenario: Event for an edit
- **GIVEN** a subscriber is connected and card `<id>` in `propose` on `alpha` is at revision 2 with `title` `Old` and no `goal`
- **WHEN** a client edits it with `{"revision": 2, "actor": "agent:orchestrator", "title": "New", "goal": "g1"}`
- **THEN** the subscriber receives an event with exactly those eleven keys, `at` in the timestamp form, `kind` `"card.updated"`, `source` `"board"`, `board` `"alpha"`, `card` `"<id>"`, `lane` `"propose"`, `revision` 3, `fields` `["goal", "title"]`, `key` `"<id>:updated:3"` and `actor` `"agent:orchestrator"`

#### Scenario: Only changed fields are listed
- **GIVEN** a subscriber is connected and card `<id>` on `alpha` at revision 1 has `impact` 2
- **WHEN** a client edits it with `"impact": 2, "urgency": 3`
- **THEN** the event's `fields` is `["urgency"]`

### Requirement: Edits on the board filter
`GET /api/v1/events/stream?board=<key>` SHALL carry the `card.updated` events of that board and no others, like `card.moved` events.

#### Scenario: Filtered edit events
- **GIVEN** boards `alpha` and `beta` each have a card, and a client is connected to `GET /api/v1/events/stream?board=alpha`
- **WHEN** a client edits the `beta` card and then the `alpha` card
- **THEN** the client receives the `alpha` card's `card.updated` event and no event for the `beta` card

### Requirement: Moves and edits share one order
`card.moved` and `card.updated` events SHALL share one sequence of ids: distinct, sorting as strings in emission order, and received by every subscriber in that order.

#### Scenario: Move then edit
- **GIVEN** a subscriber is connected and card `<id>` on `alpha` is in `inbox`
- **WHEN** a client moves it to `propose` and, after that response, edits its title
- **THEN** the subscriber receives the `card.moved` event and then the `card.updated` event, and the second's `id` sorts after the first's

## MODIFIED Requirements

### Requirement: Live stream
`GET /api/v1/events/stream` SHALL answer 200 with a server-sent events stream (`Content-Type: text/event-stream`) carrying the events of every board. Each event SHALL be sent as one message with event type equal to the event's `kind` (`card.moved` or `card.updated`), SSE id equal to the event's `id`, and the event JSON object as its data. The stream SHALL send an opening comment line (see "Stream opens at once") and MAY send further SSE comment lines, which carry no event.

#### Scenario: Stream message format
- **GIVEN** a client is connected to `GET /api/v1/events/stream`
- **WHEN** a card is created
- **THEN** the client receives a message whose event type is `card.moved`, whose data parses as the event JSON object, and whose SSE id equals that object's `id`

#### Scenario: Edit message format
- **GIVEN** a client is connected to `GET /api/v1/events/stream` and a card `<id>` on `alpha` is at revision 1
- **WHEN** a client edits the card's title
- **THEN** the stream client receives a message whose event type is `card.updated`, whose data parses as the event JSON object with `kind` `"card.updated"`, and whose SSE id equals that object's `id`
