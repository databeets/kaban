# Spec Delta

## ADDED Requirements

### Requirement: Comment events as text
Without `--json`, `watch` SHALL print a `card.commented` event as one line holding its time (`at`), board, card id, the word `commented`, the comment's id and kind, `answers <question id>` when the comment is an answer, and the actor.

#### Scenario: An answer as a line
- **GIVEN** card `<id>` on board `alpha` has the question `c1`, and `kaban watch --board alpha` is running
- **WHEN** the question is answered through the API with actor `owner`
- **THEN** within two seconds of the response the command has printed one more line, holding `<id>`, `commented`, `c2`, `answer`, `answers c1` and `owner`

#### Scenario: Every part of a comment line
- **GIVEN** a stand-in on port `Q` answers `GET /api/v1/events/stream` with 200, `Content-Type: text/event-stream` and a comment line, then a `card.commented` message whose data is `{"id": "e5", "at": "2026-01-02T03:04:05Z", "source": "board", "kind": "card.commented", "board": "alpha", "card": "task-0001", "lane": "needs-input", "comment": "c2", "comment_kind": "answer", "answers": "c1", "comment_count": 2, "open_questions": [], "key": "task-0001:comment:c2", "actor": "owner"}`, and then keeps the connection open
- **WHEN** the checker runs `kaban watch --all-boards --url http://127.0.0.1:Q`
- **THEN** within two seconds the command has printed exactly one line, holding `2026-01-02T03:04:05Z`, `alpha`, `task-0001`, `commented`, `c2`, `answer`, `answers c1` and `owner`, and it is still running

### Requirement: Comment events as JSON
With `--json`, `watch` SHALL print a `card.commented` event as one line holding the event's JSON object, equal as parsed JSON to the `data` of the stream message, in the order the stream sent it among the other events it prints.

#### Scenario: An agent sees the answer arrive
- **GIVEN** card `<id>` on board `alpha` has the question `c1` asked by `agent:writer`, and `kaban watch --board alpha --json` is running
- **WHEN** the owner answers `c1` through the API
- **THEN** within two seconds of the response the command has printed one more line, parsing as a JSON object with `kind` `"card.commented"`, `card` `"<id>"`, `comment_kind` `"answer"`, `answers` `"c1"` and `open_questions` `[]`

#### Scenario: A comment among other events
- **GIVEN** a stand-in on port `Q` answers `GET /api/v1/events/stream` with 200, `Content-Type: text/event-stream` and a comment line, then the `card.moved` message of "Extra keys in events", then the `card.commented` message of "Every part of a comment line", then the `card.updated` message of "Extra keys in events", and then keeps the connection open
- **WHEN** the checker runs `kaban watch --all-boards --json --url http://127.0.0.1:Q`
- **THEN** within two seconds the command has printed exactly three lines, parsing as JSON equal to the three messages' data, in that order, and it is still running

### Requirement: Wait ignores comments
`card wait` SHALL end only on the card reaching the lane, as "Wait for a lane" says; a `card.commented` event, for the awaited card or another, SHALL NOT end it, with any exit code.

#### Scenario: A comment while waiting
- **GIVEN** cards `<id>` and `<c>` in `inbox` on board `alpha`, and `kaban card wait <id> propose --board alpha` has been running for two seconds
- **WHEN** a comment is added through the API to `<c>` and then to `<id>`, and two seconds later `<id>` is moved to `propose`
- **THEN** the command is still running just before the move, and exits 0 within two seconds of the move's response

## MODIFIED Requirements

### Requirement: Watch events
`kaban watch` SHALL open `GET /api/v1/events/stream`, with `?board=<board>` when a board is set by `--board` or `KABAN_BOARD`, unless `--all-boards` is given. It SHALL print each `card.moved`, `card.updated` and `card.commented` event within one second of receiving it, one line per event, flushed at once, and print nothing for comment lines or for a message of any other event type. It SHALL check only the keys it prints as text, and an extra key in an event SHALL never be an error.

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
