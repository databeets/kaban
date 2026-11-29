# card-events Specification

## Purpose

Announces every lane change of a card as one `card.moved` event on a live stream, so a dispatcher, an app or a script can react to moves without asking the board repeatedly.

## Requirements

### Requirement: Event shape
A `card.moved` event SHALL be a JSON object with exactly these keys: `id` (string), `at` (timestamp in the `cards` spec's form), `source` (`"board"`), `kind` (`"card.moved"`), `board` (the board key), `card` (the card id), `lane` (the lane entered), `from` (the previous lane, or `null` on create), `revision` (the card's revision after the change), `key` (`<card>:<lane>:<revision>`) and `actor` (the actor named in the request).

#### Scenario: Event for a move
- **GIVEN** a subscriber is connected to the stream and card `<id>` on board `alpha` is in `inbox` at revision 1
- **WHEN** a client moves `<id>` to `propose` with actor `agent:triage`
- **THEN** the subscriber receives an event with exactly the eleven keys, `at` in the timestamp form, `kind` `"card.moved"`, `source` `"board"`, `board` `"alpha"`, `card` `"<id>"`, `lane` `"propose"`, `from` `"inbox"`, `revision` 2, `key` `"<id>:propose:2"` and `actor` `"agent:triage"`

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

### Requirement: Stream opens at once
Immediately after the response headers of `GET /api/v1/events/stream`, before any event, the server SHALL write at least one SSE comment line (a line starting with `:`). This lets clients that see a stream as open only once body bytes arrive see it open at once. The text of the comment is not part of the contract.

#### Scenario: Comment line before any event
- **GIVEN** the server is running and no request other than this one is made
- **WHEN** a subscriber connects to `GET /api/v1/events/stream`
- **THEN** within one second of receiving the response headers it has received at least one line starting with `:` and no event

### Requirement: Board filter
`GET /api/v1/events/stream?board=<key>` SHALL carry only the events of that board. A key that names no board SHALL answer 404.

#### Scenario: Filtered stream
- **GIVEN** boards `alpha` and `beta` exist and a client is connected to `GET /api/v1/events/stream?board=alpha`
- **WHEN** a card is created on `beta` and then a card is created on `alpha`
- **THEN** the client receives the `alpha` event and no `beta` event

#### Scenario: Filter on an unknown board
- **WHEN** a client sends `GET /api/v1/events/stream?board=nosuch` and no board `nosuch` exists
- **THEN** the response status is 404

### Requirement: Delivery within one second
An event SHALL reach every subscriber connected at the time of the change within one second of the server's response to the request that caused it. A subscriber counts as connected once it has received the response headers of `GET /api/v1/events/stream`.

#### Scenario: Prompt delivery
- **GIVEN** a subscriber is connected to the stream
- **WHEN** a client moves a card and receives the 200 response
- **THEN** the subscriber has received the event no later than one second after that response

#### Scenario: Every subscriber receives the event
- **GIVEN** two subscribers are connected to the stream
- **WHEN** a client moves a card to `verify`
- **THEN** each subscriber receives that event exactly once

### Requirement: Slow subscriber cap
When 1000 events are waiting in the server for one subscriber, not yet written to its connection, the server SHALL close that subscriber's connection within one second, without waiting for the subscriber to read. Other subscribers and the API SHALL be unaffected. Events already written to the connection, including those in network buffers, do not count towards the 1000.

#### Scenario: Subscriber that stops reading is dropped
- **GIVEN** subscriber A connects to `GET /api/v1/events/stream` and then stops reading, and subscriber B connects and keeps reading
- **WHEN** a client creates cards on `alpha` one after another, up to 20,000 cards
- **THEN** every create answers 201 and B receives an event for every card created
- **AND** when A resumes reading, it receives fewer events than the number of cards created and then the end of the stream

#### Scenario: Stalled connection is closed by the server
- **GIVEN** subscriber A connects to `GET /api/v1/events/stream` and then stops reading, without closing its end
- **WHEN** a client creates cards on `alpha` one after another, up to 20,000 cards, and then waits 5 seconds
- **THEN** the operating system's socket table shows the server's end of A's connection no longer in the `ESTABLISHED` state, while A has still not read

### Requirement: Event ids and order
Every event SHALL have a distinct `id`. Ids SHALL sort as strings in the order the events were emitted, across all boards, and a subscriber SHALL receive events in that order.

#### Scenario: Two moves in order
- **GIVEN** a subscriber is connected and a card is in `inbox`
- **WHEN** a client moves the card to `propose` and then, after that response, to `approve`
- **THEN** the subscriber receives the `propose` event before the `approve` event
- **AND** the two events have different ids and the `approve` event's id sorts after the `propose` event's id

#### Scenario: Ids across boards
- **GIVEN** a subscriber is connected to the unfiltered stream and boards `alpha` and `beta` exist
- **WHEN** a client creates a card on `alpha`, then one on `beta`, then one on `alpha`
- **THEN** the three events have distinct ids, each sorting after the one before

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

### Requirement: Run changes emit run.changed
Each claim, each report that changes a run, and each move that ends a run (the `card-runs` spec) SHALL emit exactly one event of kind `run.changed`. A refused claim or report, and a `running` report on a run that is already running, SHALL emit none.

#### Scenario: Claim, start and outcome
- **GIVEN** a subscriber is connected to the stream and card `<id>` on `alpha` is in `propose` at `lane_revision` 2
- **WHEN** a client claims it with actor `dispatcher`, reports `running` on `r1`, and reports `done` on `r1`, each after the previous response
- **THEN** within one second of the last response the subscriber has received exactly three `run.changed` events for `<id>`, with `state` `claimed`, `running` and `done`, in that order, and no `card.moved` or `card.updated` event for it

#### Scenario: Refused claim emits nothing
- **GIVEN** a subscriber is connected and card `<id>` on `alpha` is in `inbox`
- **WHEN** a client claims it with actor `dispatcher` and gets 409
- **THEN** the subscriber receives no event for that card within 2 seconds

### Requirement: run.changed shape
A `run.changed` event SHALL be a JSON object with exactly the keys `id`, `at`, `source` (`"board"`), `kind` (`"run.changed"`), `board`, `card`, `run` (the run's id), `lane` and `lane_revision` (the run's), `state`, `skill`, `runner`, `claimed_by`, `reporter`, `end_reason`, `cost_usd` and `question` (the run's values after the change), `key` (`<card>:run:<run id>:<state>`) and `actor`. It SHALL NOT carry the note.

#### Scenario: Event for an outcome
- **GIVEN** a subscriber is connected and card `<id>` on `alpha` is in `propose` with run `r1`, claimed by `dispatcher` with `"reporter": "agent:planner"`
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards/<id>/runs/r1/report` with `{"actor": "agent:planner", "state": "done", "note": "Wrote the proposal.", "cost_usd": 1.5}`
- **THEN** the subscriber receives an event with exactly those nineteen keys, `at` in the timestamp form, `source` `"board"`, `kind` `"run.changed"`, `board` `"alpha"`, `card` `"<id>"`, `run` `"r1"`, `lane` `"propose"`, `lane_revision` 2, `state` `"done"`, `skill` `null`, `runner` `null`, `claimed_by` `"dispatcher"`, `reporter` `"agent:planner"`, `end_reason` `"reported"`, `cost_usd` 1.5, `question` `null`, `key` `"<id>:run:r1:done"` and `actor` `"agent:planner"`
- **AND** no value in the event contains `Wrote the proposal.`

### Requirement: A move that ends a run emits two events
A move that ends a card's open run SHALL emit the `run.changed` event of that run, with `state` `failed`, `end_reason` `card-moved` and the move's actor, and then the move's `card.moved` event, with consecutive places in the one order.

#### Scenario: Run ends, then the card moves
- **GIVEN** a subscriber is connected and card `<id>` on `alpha` is in `propose` with the claimed run `r1`
- **WHEN** a client moves `<id>` to `inbox` with actor `owner`
- **THEN** the subscriber receives a `run.changed` event with `run` `"r1"`, `lane` `"propose"`, `state` `"failed"`, `end_reason` `"card-moved"` and `actor` `"owner"`, and then the `card.moved` event with `lane` `"inbox"`, with no event between them, and the second's `id` sorts after the first's

### Requirement: Runs on the board filter
`GET /api/v1/events/stream?board=<key>` SHALL carry the `run.changed` events of that board and no others, like `card.moved` events.

#### Scenario: Filtered run events
- **GIVEN** boards `alpha` and `beta` each have a card in `propose`, and a client is connected to `GET /api/v1/events/stream?board=alpha`
- **WHEN** a client claims the `beta` card and then the `alpha` card
- **THEN** the client receives the `alpha` card's `run.changed` event and no event for the `beta` card

### Requirement: Runs share the one order
`run.changed` events SHALL share the one sequence of event ids with every other kind: distinct, sorting as strings in emission order, and received by every subscriber in that order.

#### Scenario: Move, claim, comment
- **GIVEN** a subscriber is connected and card `<id>` on `alpha` is in `inbox`
- **WHEN** a client moves it to `propose`, then claims it, then adds a comment to it, each after the previous response
- **THEN** the subscriber receives `card.moved`, `run.changed` and `card.commented`, in that order, each `id` sorting after the one before

### Requirement: Run message format
On `GET /api/v1/events/stream`, each `run.changed` event SHALL be sent as one message with event type `run.changed`, SSE id equal to the event's `id`, and the event JSON object as its data.

#### Scenario: Run message
- **GIVEN** a client is connected to `GET /api/v1/events/stream` and card `<id>` on `alpha` is in `propose`
- **WHEN** a client claims it
- **THEN** the stream client receives a message whose event type is `run.changed`, whose data parses as the event JSON object with `kind` `"run.changed"`, and whose SSE id equals that object's `id`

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
