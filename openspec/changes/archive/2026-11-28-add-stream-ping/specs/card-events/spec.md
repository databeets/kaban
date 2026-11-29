# Spec Delta

## ADDED Requirements

### Requirement: Stream ping
Every open connection to `GET /api/v1/events/stream`, with or without a board filter, SHALL receive a `stream.ping` message 5 seconds after its response headers and every 5 seconds after that for as long as it is open, whether or not card events are being sent on it. Consecutive pings SHALL be between 4 and 6 seconds apart.

#### Scenario: Pings on a quiet stream
- **GIVEN** the server is running and no request changes anything
- **WHEN** a subscriber connects to `GET /api/v1/events/stream` and reads for 31 seconds after receiving the response headers
- **THEN** it has received at least 6 messages of event type `stream.ping`, the first between 4 and 6 seconds after the headers, and each one between 4 and 6 seconds after the one before

#### Scenario: Pings on a busy stream
- **GIVEN** a subscriber is connected to `GET /api/v1/events/stream` and board `alpha` exists
- **WHEN** a client creates a card on `alpha` every half second for 15 seconds
- **THEN** during those 15 seconds the subscriber receives a `stream.ping` message at least every 6 seconds, and it receives a `card.moved` event for every card created

#### Scenario: Pings on a filtered stream
- **GIVEN** boards `alpha` and `beta` exist and a subscriber is connected to `GET /api/v1/events/stream?board=alpha`
- **WHEN** 12 seconds pass while a client creates a card on `beta` every second
- **THEN** the subscriber has received at least 2 `stream.ping` messages and no event for a `beta` card

### Requirement: Ping message
A `stream.ping` message SHALL have event type `stream.ping`, no SSE `id` field, and as its data a JSON object with exactly the keys `kind` (`"stream.ping"`) and `at` (the server's time when it was sent, in the `cards` spec's timestamp form).

#### Scenario: Ping data
- **GIVEN** a subscriber is connected to `GET /api/v1/events/stream`
- **WHEN** it receives a message of event type `stream.ping`
- **THEN** the message's data parses as a JSON object with exactly the keys `kind` and `at`, `kind` is `"stream.ping"`, and `at` matches `^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$` and is within 2 seconds of the subscriber's clock on the same machine

#### Scenario: Ping has no id
- **GIVEN** a subscriber is connected to `GET /api/v1/events/stream` and reads the raw lines of the stream
- **WHEN** it receives a message of event type `stream.ping`
- **THEN** the lines of that message, up to the blank line that ends it, are one `event: stream.ping` line and one or more `data:` lines, and none starts with `id:`

### Requirement: Pings are not events
A ping SHALL NOT be a card event: it SHALL take no event id, and card events SHALL keep their ids, their order and their delivery as the other requirements of this spec state, whatever pings are sent between them.

#### Scenario: Events between pings keep their ids and order
- **GIVEN** a subscriber is connected to `GET /api/v1/events/stream` and reads every message for 14 seconds, and board `alpha` exists
- **WHEN** a client creates a card on `alpha` at once, moves it to `propose` 6 seconds later and to `approve` 11 seconds after the create, each after the previous response
- **THEN** the subscriber has received at least 2 `stream.ping` messages and exactly three messages with an `id` field, which are the three `card.moved` events in the order of the changes, with ids sorting in that order

#### Scenario: A client that keeps the last event id
- **GIVEN** a subscriber is connected to `GET /api/v1/events/stream` and a card is created, so its last received event id is that event's `id`
- **WHEN** the subscriber then reads for 12 seconds with no change on the server
- **THEN** it has received at least 2 `stream.ping` messages, and the last `id` field it has received is still that event's `id`
