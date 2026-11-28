# Spec Delta

## ADDED Requirements

### Requirement: Comment commands
Besides the commands "Command and help" lists, the client SHALL have the commands `card comments` and `card comment`, and `kaban --help` SHALL name both on standard output.

#### Scenario: Help names the comment commands
- **WHEN** the checker runs `kaban --help`
- **THEN** the exit code is 0 and standard output contains `card comments`, and also contains `card comment` at a place where the next character is not `s`, so that each command is named on its own

### Requirement: Board and actor for comments
`card comments` and `card comment` SHALL act on the board as "Board setting" says, and exit 2 without a request when no board is set. `card comment` SHALL send the actor as "Actor" says, and exit 2 without a request when there is none, except as "A token stands in for the actor" says. `card comments` SHALL NOT need an actor.

#### Scenario: No board for the comment commands
- **GIVEN** a stand-in on port `Q` records every request it receives
- **WHEN** the checker runs `kaban card comments task-0001 --url http://127.0.0.1:Q`, then `kaban card comment task-0001 --text x --url http://127.0.0.1:Q`, both with `KABAN_BOARD` unset
- **THEN** each run exits 2 and the stand-in has received no request

#### Scenario: A comment needs an actor
- **GIVEN** a stand-in on port `Q` records every request it receives
- **WHEN** the checker runs `kaban card comment task-0001 --text x --board alpha --url http://127.0.0.1:Q` with `KABAN_ACTOR` unset
- **THEN** the exit code is 2 and the stand-in has received no request

#### Scenario: A token stands in for the comment's actor
- **GIVEN** a stand-in on port `Q` records every request it receives and answers `POST /api/v1/boards/alpha/cards/task-0001/comments` with 201 and `{"id": "c1", "kind": "comment", "answers": null, "author": "dispatcher", "created": "2026-01-02T03:04:05Z", "text": "x"}`, and `KABAN_TOKEN` holds a token of the right form
- **WHEN** the checker runs `kaban card comment task-0001 --text x --board alpha --url http://127.0.0.1:Q` with `KABAN_ACTOR` unset
- **THEN** the exit code is 0 and the stand-in received one `POST` whose JSON body is exactly `{"text": "x"}`

#### Scenario: Listing comments needs no actor
- **GIVEN** a card `<id>` on board `alpha`
- **WHEN** the checker runs `kaban card comments <id> --board alpha` with `KABAN_ACTOR` unset
- **THEN** the exit code is 0

### Requirement: Comment text in text output
Without `--json`, the line feeds and tabs of a comment's text that `card comments` prints SHALL be written as they are, as an exception to "Control characters in text output"; every other character that requirement names SHALL still be escaped.

#### Scenario: Comment text keeps line feeds and tabs only
- **GIVEN** a stand-in on port `Q` answers `GET /api/v1/boards/alpha/cards/task-0001/comments` with status 200 and `{"comments": [{"id": "c1", "kind": "comment", "answers": null, "author": "owner", "created": "2026-01-02T03:04:05Z", "text": "one\n\ttwo\r\nZ\u001b[31m"}]}` (JSON escapes, so the text holds a real line feed, tab, carriage return and ESC)
- **WHEN** the checker runs `kaban card comments task-0001 --board alpha --url http://127.0.0.1:Q`
- **THEN** the exit code is 0; standard output holds a line that is exactly two spaces and `one`, followed by a line that is two spaces, a real tab and `two` followed by the plain text `\u000d`; and it holds no U+000D and no U+001B character, but the plain text `Z\u001b[31m`

#### Scenario: Separators and direction characters escaped in comments
- **GIVEN** a stand-in on port `Q` answers `GET /api/v1/boards/alpha/cards/task-0001/comments` with status 200 and `{"comments": [{"id": "c1", "kind": "comment", "answers": null, "author": "x\u202ey", "created": "2026-01-02T03:04:05Z", "text": "a\u2028b"}]}` (JSON escapes, so the author holds a real U+202E, RIGHT-TO-LEFT OVERRIDE, and the text a real U+2028)
- **WHEN** the checker runs `kaban card comments task-0001 --board alpha --url http://127.0.0.1:Q`
- **THEN** the exit code is 0; standard output holds no U+202E and no U+2028 character, but the plain texts `x\u202ey` and `a\u2028b`
