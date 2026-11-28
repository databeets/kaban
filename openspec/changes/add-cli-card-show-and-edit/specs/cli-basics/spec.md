# Spec Delta

## ADDED Requirements

### Requirement: A conflict carries the current card
For a refusal with status 409 whose body holds `card` as a JSON object, from any command, the client SHALL with `--json` add the key `card` to the JSON error object, equal as parsed JSON to that `card`, and without `--json` write one line holding the server's `error` text and the card's `revision`. Every other error object SHALL hold no `card` key. A 409 SHALL exit 5 with or without `card`.

#### Scenario: Conflict card as JSON
- **GIVEN** a stand-in on port `Q` answers `PATCH /api/v1/boards/alpha/cards/task-0001` with 409 and `{"error": "stale revision", "card": {"id": "task-0001", "board": "alpha", "title": "Now", "lane": "propose", "revision": 4, "lane_revision": 2, "body": "Text"}}`
- **WHEN** the checker runs `kaban card edit task-0001 --title X --revision 3 --board alpha --url http://127.0.0.1:Q --json`
- **THEN** the exit code is 5, standard output is empty, and standard error is one JSON object with exactly the keys `error`, `status` and `card`: `error` `"stale revision"`, `status` 409, and `card` equal to the stand-in's `card`

#### Scenario: Conflict card as text
- **GIVEN** the stand-in of "Conflict card as JSON"
- **WHEN** the checker runs `kaban card edit task-0001 --title X --revision 3 --board alpha --url http://127.0.0.1:Q`
- **THEN** the exit code is 5, standard output is empty, and standard error is one line containing `stale revision` and `revision 4`

#### Scenario: Conflict without a card
- **GIVEN** a card `<id>` on board `alpha` at revision 1, and the checker then changes the body in that card's file in the data directory
- **WHEN** the checker runs `kaban card edit <id> --title X --revision 1 --board alpha --json`
- **THEN** the exit code is 5, standard output is empty, and standard error is one JSON object with exactly the keys `error` and `status`, `status` being 409

#### Scenario: No card outside a 409
- **GIVEN** a stand-in on port `Q` answers every request with 400 and `{"error": "bad edit", "card": {"id": "task-0001", "board": "alpha", "title": "A", "lane": "inbox", "revision": 1, "body": ""}}`
- **WHEN** the checker runs `kaban card edit task-0001 --title X --revision 1 --board alpha --url http://127.0.0.1:Q --json`
- **THEN** the exit code is 1, standard output is empty, and standard error is one JSON object with exactly the keys `error` and `status`, `status` being 400

## MODIFIED Requirements

### Requirement: Command and help
The client SHALL be run as `kaban <command> [arguments] [options]`, with the commands `board list`, `board create`, `card list`, `card show`, `card add`, `card edit`, `card move`, `card wait` and `watch`. `kaban --help` SHALL exit 0 and name every command on standard output. An unknown command or option SHALL exit 2 with a message on standard error, nothing on standard output, and no request sent.

#### Scenario: Help names every command
- **WHEN** the checker runs `kaban --help`
- **THEN** the exit code is 0 and standard output contains `board list`, `board create`, `card list`, `card show`, `card add`, `card edit`, `card move`, `card wait` and `watch`

#### Scenario: Unknown command
- **WHEN** the checker runs `kaban card delete task-0001`
- **THEN** the exit code is 2, standard output is empty and standard error is not empty

#### Scenario: Unknown option sends nothing
- **GIVEN** a board `alpha` exists
- **WHEN** the checker runs `kaban card add "A" --board alpha --colour red`
- **THEN** the exit code is 2 and `GET /api/v1/boards/alpha/cards` through the API returns `{"cards": []}`

### Requirement: Board setting
`card list`, `card show`, `card add`, `card edit`, `card move` and `card wait` SHALL act on the board named by `--board`, else by the setting `KABAN_BOARD`. When neither is set, they SHALL exit 2 without a request.

#### Scenario: Board from the setting
- **GIVEN** a board `alpha` exists
- **WHEN** the checker runs `kaban card add "A"` with `KABAN_BOARD=alpha`
- **THEN** the exit code is 0 and `GET /api/v1/boards/alpha/cards` through the API lists one card titled `A`

#### Scenario: The flag wins over the setting
- **GIVEN** boards `alpha` and `beta` exist
- **WHEN** the checker runs `kaban card add "B" --board beta` with `KABAN_BOARD=alpha`
- **THEN** the card titled `B` is listed on `beta` and not on `alpha`

#### Scenario: No board
- **WHEN** the checker runs `kaban card list` with `KABAN_BOARD` unset and no `--board`
- **THEN** the exit code is 2 and standard error is not empty

#### Scenario: No board for show or edit
- **GIVEN** a stand-in on port `Q` records every request it receives
- **WHEN** the checker runs `kaban card show task-0001 --url http://127.0.0.1:Q`, then `kaban card edit task-0001 --title X --latest --url http://127.0.0.1:Q`, both with `KABAN_BOARD` unset
- **THEN** each run exits 2 and the stand-in has received no request

### Requirement: Actor
`board create`, `card add`, `card edit` and `card move` SHALL send as `actor` the value of `--actor`, else of the setting `KABAN_ACTOR`. When neither is set, or the value is empty, they SHALL exit 2 without a request. Commands that only read SHALL NOT need an actor.

#### Scenario: Actor reaches the event
- **GIVEN** a board `alpha` exists and a subscriber is connected to `GET /api/v1/events/stream` through the API
- **WHEN** the checker runs `kaban card add "A" --board alpha --actor agent:triage` with `KABAN_ACTOR=agent:test`
- **THEN** the subscriber receives a `card.moved` event whose `actor` is `agent:triage`

#### Scenario: Actor from the setting
- **GIVEN** a board `alpha` exists and a subscriber is connected to the stream through the API
- **WHEN** the checker runs `kaban card add "A" --board alpha`
- **THEN** the event's `actor` is `agent:test`

#### Scenario: No actor
- **WHEN** the checker runs `kaban board create other Other` with `KABAN_ACTOR` unset, and again with `KABAN_ACTOR` set to the empty string
- **THEN** each run exits 2, and `GET /api/v1/boards` through the API lists no board `other`

#### Scenario: Reads need no actor
- **WHEN** the checker runs `kaban board list` with `KABAN_ACTOR` unset
- **THEN** the exit code is 0

#### Scenario: An edit needs an actor
- **GIVEN** a stand-in on port `Q` records every request it receives
- **WHEN** the checker runs `kaban card edit task-0001 --title X --latest --board alpha --url http://127.0.0.1:Q` with `KABAN_ACTOR` unset, and again with `--revision 1` in place of `--latest`
- **THEN** each run exits 2 and the stand-in has received no request

#### Scenario: Show needs no actor
- **GIVEN** a card `<id>` on board `alpha`
- **WHEN** the checker runs `kaban card show <id> --board alpha` with `KABAN_ACTOR` unset
- **THEN** the exit code is 0

### Requirement: Control characters in text output
Without `--json`, each character taken from an answer that is a control character (U+0000 to U+001F, U+007F to U+009F), a direction mark, embedding, override or isolate (U+061C, U+200E, U+200F, U+202A to U+202E, U+2066 to U+2069) or a line or paragraph separator (U+2028, U+2029) SHALL be written as `\u` and its four lowercase hexadecimal digits, on standard output and standard error, except the line feeds and tabs in the body `card show` prints. What the client adds itself is not changed.

#### Scenario: Escape sequences in a board name
- **GIVEN** a stand-in on port `Q` answers `GET /api/v1/boards` with status 200 and `{"boards": [{"key": "zeta", "name": "Z\u001b]0;x\u0007\u202eY", "created": "2026-01-02T03:04:05Z"}]}` (JSON escapes, so the name holds a real ESC (U+001B), BEL (U+0007) and the character U+202E, RIGHT-TO-LEFT OVERRIDE)
- **WHEN** the checker runs `kaban board list --url http://127.0.0.1:Q`
- **THEN** the exit code is 0, standard output holds none of the characters U+001B, U+0007 and U+202E, and it contains the plain text `Z\u001b]0;x\u0007\u202eY` (with real backslashes, the six characters `\`, `u`, `2`, `0`, `2`, `e` standing for U+202E)

#### Scenario: A tab in a title stays in its column
- **GIVEN** a stand-in on port `Q` answers `GET /api/v1/boards/alpha/cards` with status 200 and `{"cards": [{"id": "task-0001", "lane": "inbox", "title": "A\tB", "revision": 1}]}` (a JSON escape, so the title holds a real tab)
- **WHEN** the checker runs `kaban card list --board alpha --url http://127.0.0.1:Q`
- **THEN** the exit code is 0 and standard output is one line holding exactly two tab characters and the plain text `A\u0009B`

#### Scenario: Escape sequences in an error
- **GIVEN** a stand-in on port `Q` answers every request with 400 and `{"error": "bad\u001b[31m"}` (a real ESC in the text)
- **WHEN** the checker runs `kaban board list --url http://127.0.0.1:Q`, then the same with `--json`
- **THEN** both runs exit 1; the first one's standard error holds no ESC character and contains the plain text `bad\u001b[31m`; the second one's standard error is one JSON object whose `error` is the server's text with its real ESC

#### Scenario: A shown body keeps its line feeds and tabs only
- **GIVEN** a stand-in on port `Q` answers `GET /api/v1/boards/alpha/cards/task-0001` with status 200 and a card object with `id` `task-0001`, `lane` `inbox`, `revision` 1, `title` `T` and a `body` that is `one\n\ttwo\r\nZ\u001b[31m` in JSON escapes (a real line feed, tab, carriage return (U+000D) and ESC)
- **WHEN** the checker runs `kaban card show task-0001 --board alpha --url http://127.0.0.1:Q`
- **THEN** the exit code is 0; standard output holds a line that is exactly `one`, followed by a line that starts with a real tab and `two`; and it holds no U+000D and no U+001B character, but the plain texts `\u000d` and `Z\u001b[31m`

#### Scenario: Direction marks and separators in a board name
- **GIVEN** a stand-in on port `Q` answers `GET /api/v1/boards` with status 200 and `{"boards": [{"key": "zeta", "name": "Z\u200eA\u200fB\u061cC\u2029D", "created": "2026-01-02T03:04:05Z"}]}` (JSON escapes, so the name holds a real LEFT-TO-RIGHT MARK (U+200E), RIGHT-TO-LEFT MARK (U+200F), ARABIC LETTER MARK (U+061C) and PARAGRAPH SEPARATOR (U+2029))
- **WHEN** the checker runs `kaban board list --url http://127.0.0.1:Q`
- **THEN** the exit code is 0, standard output is one line, holds none of the characters U+200E, U+200F, U+061C and U+2029, and contains the plain text `Z\u200eA\u200fB\u061cC\u2029D` (with real backslashes)

#### Scenario: A line separator in a shown title
- **GIVEN** a stand-in on port `Q` answers `GET /api/v1/boards/alpha/cards/task-0001` with status 200 and `{"id": "task-0001", "board": "alpha", "title": "A\u2028goal: forged", "lane": "inbox", "revision": 1, "body": ""}` (a JSON escape, so the title holds a real LINE SEPARATOR (U+2028))
- **WHEN** the checker runs `kaban card show task-0001 --board alpha --url http://127.0.0.1:Q`
- **THEN** the exit code is 0, standard output holds no U+2028 character, its title line is exactly `title: A\u2028goal: forged` (with a real backslash), and exactly one line starts with `goal: `, namely `goal: -`

### Requirement: Errors carry the server's message
When the server refuses a request, the client SHALL write nothing to standard output and SHALL write the server's `error` text to standard error: as one line of text, changed only as "Control characters in text output" says, or with `--json` unchanged, as one JSON object `{"error": <text>, "status": <status>}`, plus `card` where "A conflict carries the current card" says. Every other error SHALL use the same JSON form with `--json`, with `status` as "Status in a JSON error" says.

#### Scenario: Server's text on a refusal
- **GIVEN** a board `alpha` exists, and `E` is the `error` text of the API's 404 answer to `POST /api/v1/boards/alpha/cards/task-999999/move` with `{"lane": "propose", "actor": "agent:test"}`
- **WHEN** the checker runs `kaban card move task-999999 propose --board alpha`
- **THEN** standard output is empty and standard error contains `E`

#### Scenario: Refusal as JSON
- **GIVEN** a board `alpha` exists
- **WHEN** the checker runs `kaban board create alpha Again --json`
- **THEN** standard output is empty and standard error is one JSON object with `status` 409 and `error` equal to the `error` the API answers for the same request

#### Scenario: Unreachable as JSON
- **GIVEN** nothing listens on port `Z`
- **WHEN** the checker runs `kaban board list --url http://127.0.0.1:Z --json`
- **THEN** standard error is one JSON object whose `error` is a non-empty string and whose `status` is `null`
