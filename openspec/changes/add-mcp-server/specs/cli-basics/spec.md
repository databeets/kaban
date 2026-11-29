# Spec Delta

## ADDED Requirements

### Requirement: MCP command
Besides the commands the other requirements of this spec list, the client SHALL have the command `mcp`, which serves the Model Context Protocol as the `mcp-server` spec says, and `kaban --help` SHALL name it on standard output. `kaban mcp` with `--json` SHALL exit 2 without a request and with nothing on standard output.

#### Scenario: Help names the MCP command
- **WHEN** the checker runs `kaban --help`
- **THEN** the exit code is 0 and standard output contains `mcp`

#### Scenario: No JSON output mode for MCP
- **GIVEN** a stand-in on port `Q` records every request it receives
- **WHEN** the checker runs `kaban mcp --json --board alpha --url http://127.0.0.1:Q`, with standard input kept open
- **THEN** the exit code is 2 within five seconds, standard output is empty, and the stand-in has received no request

### Requirement: MCP help
`kaban mcp --help` SHALL exit 0 without reading standard input and print on standard output a help that names `--all-boards`, `KABAN_CARD` and `KABAN_RUN`.

#### Scenario: Help for the MCP command
- **WHEN** the checker runs `kaban mcp --help`
- **THEN** the exit code is 0 and standard output contains `--all-boards`, `KABAN_CARD` and `KABAN_RUN`

### Requirement: The escaped set
The escaped set SHALL be the control characters (U+0000 to U+001F, U+007F to U+009F), the direction marks, embeddings, overrides and isolates (U+061C, U+200E, U+200F, U+202A to U+202E, U+2066 to U+2069), the line and paragraph separators (U+2028, U+2029) and the invisible format characters (U+200B to U+200D, U+2060 to U+2064, U+FEFF). It is one set, shared by the client's text output and by `kaban mcp` (`mcp-server`, "Characters escaped on standard output").

#### Scenario: Invisible format characters in a title
- **GIVEN** a stand-in on port `Q` answers `GET /api/v1/boards/alpha/cards` with status 200 and `{"cards": [{"id": "task-0001", "board": "alpha", "lane": "inbox", "title": "A\u200dB\u2062C\ufeffD", "revision": 1}]}` (JSON escapes, so the title holds a real U+200D, U+2062 and U+FEFF)
- **WHEN** the checker runs `kaban card list --board alpha --url http://127.0.0.1:Q`
- **THEN** the exit code is 0, standard output holds none of the characters U+200D, U+2062 and U+FEFF, and it contains the plain text `A\u200dB\u2062C\ufeffD` (with real backslashes)

## MODIFIED Requirements

### Requirement: Control characters in text output
Without `--json`, each character taken from an answer that is in the escaped set ("The escaped set") SHALL be written as `\u` and its four lowercase hexadecimal digits, on standard output and standard error, except the line feeds and tabs in the body `card show` prints. What the client adds itself is not changed.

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
- **GIVEN** a stand-in on port `Q` answers `GET /api/v1/boards` with status 200 and `{"boards": [{"key": "zeta", "name": "Z\u200eA\u200fB\u061cC\u2029D\u200bE\u200cF\u200dG\u2060H\u2064I\ufeffJ", "created": "2026-01-02T03:04:05Z"}]}` (JSON escapes, so the name holds a real LEFT-TO-RIGHT MARK (U+200E), RIGHT-TO-LEFT MARK (U+200F), ARABIC LETTER MARK (U+061C), PARAGRAPH SEPARATOR (U+2029), ZERO WIDTH SPACE (U+200B), ZERO WIDTH NON-JOINER (U+200C), ZERO WIDTH JOINER (U+200D), WORD JOINER (U+2060), INVISIBLE PLUS (U+2064) and ZERO WIDTH NO-BREAK SPACE (U+FEFF))
- **WHEN** the checker runs `kaban board list --url http://127.0.0.1:Q`
- **THEN** the exit code is 0, standard output is one line, holds none of the characters U+200E, U+200F, U+061C, U+2029, U+200B, U+200C, U+200D, U+2060, U+2064 and U+FEFF, and contains the plain text `Z\u200eA\u200fB\u061cC\u2029D\u200bE\u200cF\u200dG\u2060H\u2064I\ufeffJ` (with real backslashes)

#### Scenario: A line separator in a shown title
- **GIVEN** a stand-in on port `Q` answers `GET /api/v1/boards/alpha/cards/task-0001` with status 200 and `{"id": "task-0001", "board": "alpha", "title": "A\u2028goal: forged", "lane": "inbox", "revision": 1, "body": ""}` (a JSON escape, so the title holds a real LINE SEPARATOR (U+2028))
- **WHEN** the checker runs `kaban card show task-0001 --board alpha --url http://127.0.0.1:Q`
- **THEN** the exit code is 0, standard output holds no U+2028 character, its title line is exactly `title: A\u2028goal: forged` (with a real backslash), and exactly one line starts with `goal: `, namely `goal: -`
