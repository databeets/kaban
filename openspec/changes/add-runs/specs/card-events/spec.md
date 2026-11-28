# Spec Delta

## ADDED Requirements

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
