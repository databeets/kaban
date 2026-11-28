# Spec Delta

## Purpose

Announces every lane change of a card as one `card.moved` event on a live stream, so a dispatcher, an app or a script can react to moves without asking the board repeatedly.

## ADDED Requirements

### Requirement: Event shape
A `card.moved` event SHALL be a JSON object with exactly these keys: `id` (string), `at` (timestamp in the `cards` spec's form), `source` (`"board"`), `kind` (`"card.moved"`), `board` (the board key), `card` (the card id), `lane` (the lane entered), `from` (the previous lane, or `null` on create), `revision` (the card's revision after the change), `key` (`<card>:<lane>:<revision>`) and `actor` (the actor named in the request).

#### Scenario: Event for a move
- **GIVEN** a subscriber is connected to the stream and card `<id>` on board `alpha` is in `inbox` at revision 1
- **WHEN** a client moves `<id>` to `propose` with actor `agent:triage`
- **THEN** the subscriber receives an event with `kind` `"card.moved"`, `source` `"board"`, `board` `"alpha"`, `card` `"<id>"`, `lane` `"propose"`, `from` `"inbox"`, `revision` 2, `key` `"<id>:propose:2"` and `actor` `"agent:triage"`

### Requirement: Create emits an event
Creating a card SHALL count as the card entering `inbox` and SHALL emit one `card.moved` event with `lane` `"inbox"`, `from` `null` and `revision` 1. Creating a board SHALL emit no event.

#### Scenario: Event for a create
- **GIVEN** a subscriber is connected to the stream and board `alpha` exists
- **WHEN** a client creates a card on `alpha` with actor `owner` and gets the id `<id>`
- **THEN** the subscriber receives an event with `board` `"alpha"`, `card` `"<id>"`, `lane` `"inbox"`, `from` `null`, `revision` 1, `key` `"<id>:inbox:1"` and `actor` `"owner"`

### Requirement: One event per lane change
Each create and each move that changes a card's lane SHALL emit exactly one `card.moved` event. A request that is refused, or a move to the card's current lane, SHALL emit none.

#### Scenario: One move, one event
- **GIVEN** a subscriber is connected and has received the create event for a card
- **WHEN** a client moves the card to `implement`
- **THEN** the subscriber receives exactly one further event for that card, and its `lane` is `"implement"`

#### Scenario: Refused move emits nothing
- **GIVEN** a subscriber is connected and has received the create event for a card
- **WHEN** a client moves the card to `done` and gets 400
- **THEN** the subscriber receives no further event for that card within 2 seconds

### Requirement: Live stream
`GET /events/stream` SHALL answer 200 with a server-sent events stream (`Content-Type: text/event-stream`) carrying the events of every board. Each event SHALL be sent as one message with event type `card.moved`, SSE id equal to the event's `id`, and the event JSON object as its data. The stream MAY also send SSE comment lines, which carry no event.

#### Scenario: Stream message format
- **GIVEN** a client is connected to `GET /events/stream`
- **WHEN** a card is created
- **THEN** the client receives a message whose event type is `card.moved`, whose data parses as the event JSON object, and whose SSE id equals that object's `id`

### Requirement: Board filter
`GET /events/stream?board=<key>` SHALL carry only the events of that board. A key that names no board SHALL answer 404.

#### Scenario: Filtered stream
- **GIVEN** boards `alpha` and `beta` exist and a client is connected to `GET /events/stream?board=alpha`
- **WHEN** a card is created on `beta` and then a card is created on `alpha`
- **THEN** the client receives the `alpha` event and no `beta` event

#### Scenario: Filter on an unknown board
- **WHEN** a client sends `GET /events/stream?board=nosuch` and no board `nosuch` exists
- **THEN** the response status is 404

### Requirement: Delivery within one second
An event SHALL reach every subscriber connected at the time of the change within one second of the server's response to the request that caused it. A subscriber counts as connected once it has received the response headers of `GET /events/stream`.

#### Scenario: Prompt delivery
- **GIVEN** a subscriber is connected to the stream
- **WHEN** a client moves a card and receives the 200 response
- **THEN** the subscriber has received the event no later than one second after that response

#### Scenario: Every subscriber receives the event
- **GIVEN** two subscribers are connected to the stream
- **WHEN** a client moves a card to `verify`
- **THEN** each subscriber receives that event exactly once

### Requirement: Event ids and order
Every event SHALL have a distinct `id`. Ids SHALL sort as strings in the order the events were emitted, across all boards, and a subscriber SHALL receive events in that order.

#### Scenario: Two moves in order
- **GIVEN** a subscriber is connected and a card is in `inbox`
- **WHEN** a client moves the card to `propose` and then, after that response, to `approve`
- **THEN** the subscriber receives the `propose` event before the `approve` event
- **AND** the two events have different ids and the `approve` event's id sorts after the `propose` event's id
