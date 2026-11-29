# Spec Delta

## ADDED Requirements

### Requirement: Run events as text
Without `--json`, `watch` SHALL print a `run.changed` event as one line holding its time (`at`), board, card id, the word `run`, the run's id, its state, the run's lane and the actor.

#### Scenario: A claim as a line
- **GIVEN** card `<id>` on board `alpha` is in `propose` at `lane_revision` 2, and `kaban watch --board alpha` is running
- **WHEN** the card is claimed through the API with actor `dispatcher`
- **THEN** within two seconds of the response the command has printed one more line, holding `<id>`, `run`, `r1`, `claimed`, `propose` and `dispatcher`

### Requirement: Run events as JSON
With `--json`, `watch` SHALL print a `run.changed` event as one line holding the event's JSON object, equal as parsed JSON to the `data` of the stream message, in the order the stream sent it among the other events it prints.

#### Scenario: A dispatcher sees the outcome arrive
- **GIVEN** card `<id>` on board `alpha` is in `propose` with run `r1`, claimed by `dispatcher` with `"reporter": "agent:planner"`, and `kaban watch --board alpha --json` is running
- **WHEN** `done` is reported on `r1` through the API with actor `agent:planner`
- **THEN** within two seconds of the response the command has printed one more line, parsing as a JSON object with `kind` `"run.changed"`, `card` `"<id>"`, `run` `"r1"`, `state` `"done"` and `actor` `"agent:planner"`

#### Scenario: Run ended by a move, then the move
- **GIVEN** card `<id>` on board `alpha` is in `propose` with the claimed run `r1`, and `kaban watch --board alpha --json` is running
- **WHEN** the card is moved to `inbox` through the API
- **THEN** the command prints two more lines, the first with `kind` `"run.changed"` and `state` `"failed"`, the second with `kind` `"card.moved"` and `lane` `"inbox"`

### Requirement: Wait ignores runs
`card wait` SHALL end only on the card reaching the lane, as "Wait for a lane" says; a `run.changed` event, for the awaited card or another, SHALL NOT end it, with any exit code.

#### Scenario: A claim while waiting
- **GIVEN** card `<id>` on board `alpha` is in `propose` at `lane_revision` 2, and `kaban card wait <id> approve --board alpha` has been running for two seconds
- **WHEN** the card is claimed through the API, and two seconds later moved to `approve`
- **THEN** the command is still running just before the move, and exits 0 within two seconds of the move's response

## MODIFIED Requirements

### Requirement: Watch events
`kaban watch` SHALL open `GET /api/v1/events/stream`, with `?board=<board>` when a board is set by `--board` or `KABAN_BOARD`, unless `--all-boards` is given. It SHALL print each `card.moved`, `card.updated`, `card.commented` and `run.changed` event within one second of receiving it, one line per event, flushed at once, and print nothing for comment lines or for a message of any other event type. It SHALL check only the keys it prints as text; an extra key SHALL never be an error.

#### Scenario: Events as text
- **GIVEN** a board `alpha` exists and `kaban watch --board alpha` is running
- **WHEN** a card is created on `alpha` through the API with actor `owner` and then moved to `propose` with actor `agent:triage`
- **THEN** within two seconds of each response the command has printed one more line: the first holds the card's id, `inbox` and `owner`; the second holds the card's id, `inbox`, `propose` and `agent:triage`

#### Scenario: Board filter
- **GIVEN** boards `alpha` and `beta` exist and `kaban watch --json` is running with `KABAN_BOARD=alpha`
- **WHEN** a card is created through the API on `beta` and then one on `alpha`
- **THEN** the command prints one line, for the `alpha` card

#### Scenario: All boards despite the setting
- **GIVEN** boards `alpha` and `beta` exist and `kaban watch --all-boards --json` is running with `KABAN_BOARD=alpha`
- **WHEN** a card is created through the API on `beta` and then one on `alpha`
- **THEN** the command prints two lines, the `beta` event first

#### Scenario: Nothing printed while idle
- **GIVEN** `kaban watch --all-boards` is running
- **WHEN** 20 seconds pass with no change on the server
- **THEN** the command has printed nothing and is still running

#### Scenario: Extra keys in events
- **GIVEN** a stand-in on port `Q` answers `GET /api/v1/events/stream` with 200, `Content-Type: text/event-stream` and a comment line, then a `card.moved` message whose data is `{"id": "e2", "at": "2026-01-02T03:04:05Z", "source": "board", "kind": "card.moved", "board": "alpha", "card": "task-0001", "lane": "propose", "from": "inbox", "revision": 2, "key": "task-0001:propose:2", "actor": "owner", "note": "x"}`, then a `card.updated` message whose data is `{"id": "e3", "at": "2026-01-02T03:04:06Z", "source": "board", "kind": "card.updated", "board": "alpha", "card": "task-0001", "lane": "propose", "revision": 3, "fields": ["title"], "key": "task-0001:updated:3", "actor": "owner", "note": "y"}`, and then keeps the connection open
- **WHEN** the checker runs `kaban watch --all-boards --json --url http://127.0.0.1:Q`, and again without `--json`
- **THEN** within two seconds each run has printed exactly two lines and is still running; in the first run the lines parse as JSON equal to the two messages' data, in order; in the second the first line holds `task-0001` and `propose`, and the second `task-0001`, `updated` and `title`

#### Scenario: Other event types are skipped
- **GIVEN** a stand-in on port `Q` answers `GET /api/v1/events/stream` with 200, `Content-Type: text/event-stream` and a comment line, then a message of event type `card.archived` whose data is `{"id": "e1", "kind": "card.archived", "board": "alpha", "card": "task-0001"}`, then a `card.moved` message whose data is `{"id": "e2", "at": "2026-01-02T03:04:05Z", "source": "board", "kind": "card.moved", "board": "alpha", "card": "task-0001", "lane": "propose", "from": "inbox", "revision": 2, "key": "task-0001:propose:2", "actor": "owner"}`, and then keeps the connection open
- **WHEN** the checker runs `kaban watch --all-boards --json --url http://127.0.0.1:Q`
- **THEN** within two seconds the command has printed exactly one line, parsing as JSON equal to the `card.moved` data, and it is still running

#### Scenario: A comment is printed
- **GIVEN** a card `<id>` on board `alpha`, and `kaban watch --board alpha --json` is running
- **WHEN** a comment is added to the card through the API
- **THEN** within two seconds of the response the command has printed one more line, parsing as a JSON object with `kind` `"card.commented"` and `card` `"<id>"`

#### Scenario: A run change is printed
- **GIVEN** a card `<id>` on board `alpha` in `propose` at `lane_revision` 2, and `kaban watch --board alpha --json` is running
- **WHEN** the card is claimed through the API with actor `dispatcher`
- **THEN** within two seconds of the response the command has printed one more line, parsing as a JSON object with `kind` `"run.changed"` and `card` `"<id>"`
