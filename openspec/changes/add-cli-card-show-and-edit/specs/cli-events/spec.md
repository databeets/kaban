# Spec Delta

## ADDED Requirements

### Requirement: Edit events as text
Without `--json`, `watch` SHALL print a `card.updated` event as one line holding its time (`at`), board, card id, the word `updated`, the card's lane, the actor, and the names of the changed fields joined by `,`.

#### Scenario: An edit as a line
- **GIVEN** a card `<id>` in `inbox` on board `alpha`, and `kaban watch --board alpha` is running
- **WHEN** the card's title and goal are edited through the API with actor `agent:orchestrator`
- **THEN** within two seconds of the response the command has printed one more line, holding `<id>`, `updated`, `inbox`, `agent:orchestrator` and `goal,title`

### Requirement: Edit events as JSON
With `--json`, `watch` SHALL print a `card.updated` event as one line holding the event's JSON object, equal as parsed JSON to the `data` of the stream message, in the order the stream sent it among the `card.moved` events.

#### Scenario: Moves and edits in one order
- **GIVEN** a subscriber is connected to `GET /api/v1/events/stream` through the API, and `kaban watch --all-boards --json` is running
- **WHEN** a card is created, then edited, then moved through the API
- **THEN** the command prints exactly three lines, each parsing as a JSON object equal to the event the subscriber received, in the same order, the second with `kind` `"card.updated"`

### Requirement: Wait ignores edits
`card wait` SHALL act on `card.moved` events only and end only on the card reaching the lane, as "Wait for a lane" says. A `card.updated` event, for the awaited card or another, SHALL NOT end it, with any exit code, also when its data is malformed or holds keys the client does not know.

#### Scenario: An edit while waiting
- **GIVEN** a card `<id>` in `inbox` on board `alpha`, and `kaban card wait <id> propose --board alpha` has been running for two seconds
- **WHEN** the card's title is edited through the API, and two seconds later the card is moved to `propose`
- **THEN** the command is still running just before the move, and exits 0 within two seconds of the move's response, having printed a line holding `<id>` and `propose`

#### Scenario: A malformed edit event while waiting
- **GIVEN** a stand-in on port `Q` answers:
  - `GET /api/v1/events/stream?board=alpha` with 200, `Content-Type: text/event-stream` and a comment line at once; one second later a `card.updated` message whose data is `{oops`; then a `card.updated` message whose data is `{"id": "e1", "kind": "card.updated", "card": "task-0001", "lane": "propose", "mood": "odd"}`; then a `card.moved` message whose data is `{"id": "e2", "at": "2026-01-02T03:04:05Z", "source": "board", "kind": "card.moved", "board": "alpha", "card": "task-0001", "lane": "propose", "from": "inbox", "revision": 2, "key": "task-0001:propose:2", "actor": "owner"}`; and after that only a comment line every five seconds;
  - `GET /api/v1/boards/alpha/cards?lane=propose` with 200 and `{"cards": []}` until the `card.moved` message is sent, and with `{"cards": [{"id": "task-0001", "lane": "propose", "title": "A", "revision": 2}]}` after it;
  - `GET /api/v1/boards/alpha/cards` with 200 and `{"cards": [{"id": "task-0001", "lane": "inbox", "title": "A", "revision": 1}]}`
- **WHEN** the checker runs `kaban card wait task-0001 propose --board alpha --url http://127.0.0.1:Q`
- **THEN** the exit code is 0 within three seconds of the start, and standard output is one line holding `task-0001` and `propose`

## MODIFIED Requirements

### Requirement: Watch events
`kaban watch` SHALL open `GET /api/v1/events/stream`, with `?board=<board>` when a board is set by `--board` or `KABAN_BOARD`, unless `--all-boards` is given. It SHALL print each `card.moved` and `card.updated` event within one second of receiving it, one line per event, flushed at once, and print nothing for comment lines or for a message of any other event type. It SHALL check only the keys it prints as text, and an extra key in an event SHALL never be an error.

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
- **GIVEN** a stand-in on port `Q` answers `GET /api/v1/events/stream` with 200, `Content-Type: text/event-stream` and a comment line, then a message of event type `card.commented` whose data is `{"id": "e1", "kind": "card.commented", "board": "alpha", "card": "task-0001"}`, then a `card.moved` message whose data is `{"id": "e2", "at": "2026-01-02T03:04:05Z", "source": "board", "kind": "card.moved", "board": "alpha", "card": "task-0001", "lane": "propose", "from": "inbox", "revision": 2, "key": "task-0001:propose:2", "actor": "owner"}`, and then keeps the connection open
- **WHEN** the checker runs `kaban watch --all-boards --json --url http://127.0.0.1:Q`
- **THEN** within two seconds the command has printed exactly one line, parsing as JSON equal to the `card.moved` data, and it is still running
