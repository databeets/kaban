# cli-events Specification

## Purpose

Lets a shell script or an agent react to the board without polling: `watch` prints each `card.moved` event as it arrives, and `card wait` returns once a card is in a given lane. Both read the API's event stream and card list only. The scenarios use the setup described in the `cli-basics` spec; the checker runs the command in the background with its standard output connected to a pipe, changes the board through the API, and reads what the command prints, its exit code and when it ends.

## Requirements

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

### Requirement: Watch output as JSON
With `--json`, `watch` SHALL print each event as one line holding the event's JSON object, equal (as parsed JSON) to the `data` of the stream message.

#### Scenario: One event per line
- **GIVEN** a subscriber is connected to `GET /api/v1/events/stream` through the API, and `kaban watch --all-boards --json` is running
- **WHEN** a card is created and then moved through the API
- **THEN** the command prints exactly two lines, each parsing as a JSON object equal to the event the subscriber received, in the same order

### Requirement: Watch ends
`watch` SHALL run until it is interrupted, then exit 0. When the stream ends or the connection is lost, it SHALL exit 3. A board that does not exist SHALL exit 4.

#### Scenario: Interrupted
- **GIVEN** `kaban watch --all-boards` is running
- **WHEN** the checker sends it SIGINT
- **THEN** it exits 0 within two seconds

#### Scenario: Server stops
- **GIVEN** `kaban watch --all-boards` is running
- **WHEN** the server is stopped
- **THEN** the command exits 3 within five seconds

#### Scenario: Unknown board
- **WHEN** the checker runs `kaban watch --board nosuch`
- **THEN** the exit code is 4 and standard output is empty

### Requirement: Wait for a lane
`kaban card wait <id> <lane>` SHALL exit 0 once the card is in that lane: at once if it already is, otherwise within two seconds of the response to the change that moves it there. On success it SHALL print the card as the API lists it at that point: one line holding its id and lane, or with `--json` the card object. A card that has already left the awaited lane again is still a success, printed with its current lane.

#### Scenario: Already in the lane
- **GIVEN** a card `<id>` in `propose` on board `alpha`
- **WHEN** the checker runs `kaban card wait <id> propose --board alpha --json`
- **THEN** the exit code is 0 within two seconds, and standard output parses as a JSON object equal to the card's entry in `GET /api/v1/boards/alpha/cards` through the API

#### Scenario: Moved while waiting
- **GIVEN** a card `<id>` in `inbox` on board `alpha`, and `kaban card wait <id> approve --board alpha` has been running for two seconds
- **WHEN** the card is moved through the API to `propose`, and then to `approve`
- **THEN** the command is still running after the first move, and exits 0 within two seconds of the response to the second, having printed a line holding `<id>` and `approve`

#### Scenario: Forgiving lane name
- **GIVEN** a card `<id>` in `inbox` on board `alpha`, and `kaban card wait <id> Needs_Input --board alpha` is running
- **WHEN** the card is moved through the API to `needs-input`
- **THEN** the command exits 0 within two seconds of the response

#### Scenario: The card has moved on before it is printed
- **GIVEN** a stand-in on port `Q`, started afresh for each run, answers:
  - `GET /api/v1/events/stream?board=alpha` with 200, `Content-Type: text/event-stream` and a comment line at once, one second later a `card.moved` message whose data is `{"id": "e1", "at": "2026-01-02T03:04:05Z", "source": "board", "kind": "card.moved", "board": "alpha", "card": "task-0001", "lane": "propose", "from": "inbox", "revision": 2, "key": "task-0001:propose:2", "actor": "owner"}`, and after that only a comment line every five seconds;
  - `GET /api/v1/boards/alpha/cards?lane=propose` with 200 and `{"cards": []}`;
  - `GET /api/v1/boards/alpha/cards` with 200 and `{"cards": [{"id": "task-0001", "lane": "inbox", "title": "A", "revision": 1}]}` until that message is sent, and with the same card in `verify` at revision 3 after it
- **WHEN** the checker runs `kaban card wait task-0001 propose --board alpha --url http://127.0.0.1:Q --json`, and again without `--json`
- **THEN** each run exits 0 within three seconds of its start; the first prints one JSON object with `id` `"task-0001"` and `lane` `"verify"`, the second one line holding `task-0001` and `verify`

### Requirement: Wait survives a reconnect
Once `card wait` has had an HTTP answer from the server, when the connection to the stream is lost it SHALL keep trying to reconnect until it succeeds or its time runs out, and after each reconnect SHALL check the card's lane again. Before its first answer, a server that cannot be reached SHALL end it with exit 3, as for every command (`cli-basics`, "Server unreachable"), with or without `--timeout`, unless the time limit passes first.

#### Scenario: Server restarted while waiting
- **GIVEN** a card `<id>` in `inbox` on board `alpha`, and `kaban card wait <id> verify --board alpha` is running
- **WHEN** the server is stopped for three seconds and started again on the same port and data directory, and five seconds later the card is moved through the API to `verify`
- **THEN** the command is still running before the move, and exits 0 within two seconds of the move's response

#### Scenario: Move made while the server was away from the client
- **GIVEN** a card `<id>` in `inbox` on board `alpha`, and `kaban card wait <id> verify --board alpha` is running
- **WHEN** the server is stopped and started again on the same port and data directory, and the card is moved through the API to `verify` before the command has reconnected
- **THEN** the command exits 0 within five seconds of the server's restart

#### Scenario: Unreachable at the start
- **GIVEN** nothing listens on port `Z`
- **WHEN** the checker runs `kaban card wait task-0001 propose --board alpha --url http://127.0.0.1:Z`, and again with `--timeout 60` added
- **THEN** each run exits 3 within 15 seconds of its start, standard output is empty and standard error contains `127.0.0.1:Z`

### Requirement: Wait time limit
With `--timeout <seconds>` (a positive number), `card wait` SHALL exit 7, printing nothing on standard output, when the card is not in the lane within that time. Without it, `card wait` SHALL wait without limit. A timeout that is not a positive number SHALL exit 2 without a request.

#### Scenario: Time runs out
- **GIVEN** a card `<id>` in `inbox` on board `alpha`
- **WHEN** the checker runs `kaban card wait <id> archive --board alpha --timeout 3`
- **THEN** the exit code is 7, between 3 and 6 seconds after the start, and standard output is empty

#### Scenario: Bad timeouts
- **WHEN** the checker runs `kaban card wait task-0001 archive --board alpha --timeout 0`, then with `--timeout -1`, then with `--timeout soon`
- **THEN** each run exits 2

### Requirement: The time limit is on the clock
`--timeout` SHALL limit the whole call, from the command's start: when the time passes, `card wait` SHALL exit 7 with nothing on standard output, whatever it is doing, also while the stream keeps sending comment lines or events that are not the awaited one, and while a request is still waiting for its answer. An exit for another reason before the limit (such as 3, 4 or 1) is not changed.

#### Scenario: A stream that keeps talking
- **GIVEN** a stand-in on port `Q` answers `GET /api/v1/events/stream?board=alpha` with 200, `Content-Type: text/event-stream`, and a comment line every 0.2 seconds for as long as the connection is open; `GET /api/v1/boards/alpha/cards?lane=archive` with 200 and `{"cards": []}`; and `GET /api/v1/boards/alpha/cards` with 200 and `{"cards": [{"id": "task-0001", "lane": "inbox", "title": "A", "revision": 1}]}`
- **WHEN** the checker runs `kaban card wait task-0001 archive --board alpha --url http://127.0.0.1:Q --timeout 3`
- **THEN** the exit code is 7, between 3 and 6 seconds after the start, and standard output is empty

#### Scenario: Events for other cards
- **GIVEN** cards `<id>` and `<other>` in `inbox` on board `alpha`, and the checker moves `<other>` through the API between `inbox` and `propose` every half second
- **WHEN** the checker runs `kaban card wait <id> archive --board alpha --timeout 3`
- **THEN** the exit code is 7, between 3 and 6 seconds after the start, and standard output is empty

#### Scenario: A silent server and a short limit
- **GIVEN** a stand-in on port `Q` accepts connections but never answers
- **WHEN** the checker runs `kaban card wait task-0001 propose --board alpha --url http://127.0.0.1:Q --timeout 3`
- **THEN** the exit code is 7, between 3 and 6 seconds after the start, and standard output is empty

### Requirement: Wait refusals
`card wait` SHALL exit 4 when the board does not exist or the card is not on it, and exit 1 when the server refuses the lane, before waiting.

#### Scenario: Unknown card
- **GIVEN** a board `alpha` exists and no card `task-999999` exists
- **WHEN** the checker runs `kaban card wait task-999999 propose --board alpha`
- **THEN** the exit code is 4 within five seconds

#### Scenario: Unknown lane
- **GIVEN** a card `<id>` in `inbox` on board `alpha`
- **WHEN** the checker runs `kaban card wait <id> done --board alpha`
- **THEN** the exit code is 1 within five seconds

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

### Requirement: Board deletes in watch
As an exception to "Watch events", `watch` SHALL also print each `board.deleted` event, within one second of receiving it: as text, one line holding the board's key, `deleted` and the actor; with `--json`, the event as received. With `--all-boards` it SHALL then keep running.

#### Scenario: A delete as text
- **GIVEN** boards `alpha` and `beta` exist and `kaban watch --all-boards` is running
- **WHEN** a client deletes `alpha` through the API with actor `owner`
- **THEN** within two seconds of the response the command has printed one line that holds `alpha`, `deleted` and `owner`, and it is still running

#### Scenario: A delete as JSON
- **GIVEN** a subscriber is connected to `GET /api/v1/events/stream` through the API, and `kaban watch --all-boards --json` is running
- **WHEN** a client deletes `alpha` through the API
- **THEN** the command prints one line, parsing as a JSON object equal to the `board.deleted` event the subscriber received

### Requirement: Watch of a deleted board ends
A `watch` that follows one board SHALL, after printing that board's `board.deleted` event, exit 4 with a message naming the board on standard error, rather than 3 for a lost stream.

#### Scenario: The followed board is deleted
- **GIVEN** a board `alpha` exists and `kaban watch --board alpha` is running
- **WHEN** a client deletes `alpha` through the API
- **THEN** within two seconds of the response the command has printed one line holding `alpha` and `deleted`, and has exited 4 with standard error containing `alpha`

#### Scenario: Another board is deleted
- **GIVEN** boards `alpha` and `beta` exist and `kaban watch --board beta` is running
- **WHEN** a client deletes `alpha` through the API
- **THEN** two seconds later the command has printed nothing and is still running

### Requirement: Wait ends when its board is deleted
`card wait` SHALL exit 4, with nothing on standard output and a message naming the board on standard error, when its board is deleted while it waits: on that board's `board.deleted` event, or when, after a reconnect, the board no longer exists.

#### Scenario: Board deleted while waiting
- **GIVEN** a card `<id>` in `inbox` on board `alpha`, and `kaban card wait <id> archive --board alpha` has been running for two seconds
- **WHEN** a client deletes `alpha` through the API
- **THEN** the command exits 4 within two seconds of the response, with standard output empty and standard error containing `alpha`

#### Scenario: Board deleted while the server was away
- **GIVEN** a card `<id>` in `inbox` on board `alpha`, and `kaban card wait <id> archive --board alpha` is running
- **WHEN** the server is stopped, the board's folder is moved from `boards/alpha` into the deleted place by hand, and the server is started again on the same port and data directory
- **THEN** the command exits 4 within fifteen seconds of the restart, with standard output empty
