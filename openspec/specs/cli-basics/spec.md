# cli-basics Specification

## Purpose

A command-line client, `kaban`, lets people and agents work a Kaban board from any shell through the server's HTTP API alone, with settings that are set once, readable or JSON output, and exit codes a script can branch on. In the scenarios of the three `cli-*` specs, a Kaban server is running on a free port `P` with an empty data directory. The client is run with `KABAN_URL=http://127.0.0.1:P` and `KABAN_ACTOR=agent:test` and no other `KABAN_` variable, unless a scenario says otherwise. "The API" means HTTP requests sent directly to that server, and "a stand-in" is a small HTTP server written by the checker that answers as the scenario says. Every requirement is checked by running the command and looking at its exit code, its standard output and standard error, and the server's state through the API.

## Requirements

### Requirement: Command and help
The client SHALL be run as `kaban <command> [arguments] [options]`, with the commands `board list`, `board create`, `card list`, `card show`, `card add`, `card edit`, `card move`, `card wait`, `watch`, `workflow show` and `workflow replace`. `kaban --help` SHALL exit 0 and name every command on standard output. An unknown command or option SHALL exit 2 with a message on standard error, nothing on standard output, and no request sent.

#### Scenario: Help names every command
- **WHEN** the checker runs `kaban --help`
- **THEN** the exit code is 0 and standard output contains `board list`, `board create`, `card list`, `card show`, `card add`, `card edit`, `card move`, `card wait`, `watch`, `workflow show` and `workflow replace`

#### Scenario: Unknown command
- **WHEN** the checker runs `kaban card delete task-0001`
- **THEN** the exit code is 2, standard output is empty and standard error is not empty

#### Scenario: Unknown option sends nothing
- **GIVEN** a board `alpha` exists
- **WHEN** the checker runs `kaban card add "A" --board alpha --colour red`
- **THEN** the exit code is 2 and `GET /api/v1/boards/alpha/cards` through the API returns `{"cards": []}`

#### Scenario: Unknown workflow command
- **GIVEN** a stand-in on port `Q` records every request it receives
- **WHEN** the checker runs `kaban workflow edit --board alpha --url http://127.0.0.1:Q`, then `kaban workflow --board alpha --url http://127.0.0.1:Q`
- **THEN** each run exits 2, standard output is empty, standard error is not empty, and the stand-in has received no request

### Requirement: Help with JSON output
When `--json` is given as an option, asking for help with `--help` or `-h`, before or after a command, SHALL be a usage error: exit 2, nothing on standard output, one JSON error object on standard error, and no request sent. Without `--json`, help goes to standard output with exit 0.

#### Scenario: Help refused with JSON
- **WHEN** the checker runs `kaban --help --json`, then `kaban card add --help --json --board alpha`, then `kaban board list -h --json`
- **THEN** each run exits 2, standard output is empty, and standard error is one JSON object whose `error` is a non-empty string and whose `status` is `null`

#### Scenario: A help flag as a title creates nothing
- **GIVEN** a board `alpha` exists
- **WHEN** the checker runs `kaban card add "--help" --board alpha --json`
- **THEN** the exit code is 2, standard output is empty, and `GET /api/v1/boards/alpha/cards` through the API returns `{"cards": []}`

### Requirement: Option values are literal
The value of an option that takes one SHALL be the argument that follows the option after a space, or the text after `=` in `--option=value`, taken exactly as given, also when it starts with `-` or is the name of another option. Such a value SHALL never be read as an option. A short option glued to its value (`-balpha`) SHALL exit 2 without a request.

#### Scenario: Values that look like options
- **GIVEN** a board `alpha` exists
- **WHEN** the checker runs `kaban card add "A" --board alpha --body "-v" --json`, then `kaban card add "B" --board alpha --body "--help" --json`
- **THEN** each run exits 0 and prints a card object, the first with `body` `"-v"` and the second with `body` `"--help"`, and the API lists both cards

#### Scenario: A value named like a flag
- **GIVEN** a board `alpha` exists
- **WHEN** the checker runs `kaban card add "A" --board alpha --goal --json`
- **THEN** the exit code is 0, standard output starts with the new card's id, and the card's `goal` through the API is `"--json"`

#### Scenario: A negative number is a value
- **GIVEN** a board `alpha` exists
- **WHEN** the checker runs `kaban card add "A" --board alpha --impact -1`
- **THEN** the exit code is 1 (the server's refusal, not a usage error) and `GET /api/v1/boards/alpha/cards` through the API returns `{"cards": []}`

#### Scenario: A short option glued to its value
- **GIVEN** a board `alpha` exists
- **WHEN** the checker runs `kaban card add "A" -balpha`, and again `kaban card add "A" --board=alpha`
- **THEN** the first run exits 2, standard output is empty, and `GET /api/v1/boards/alpha/cards` through the API then lists exactly one card, the one the second run created with exit 0

### Requirement: No command given
Run with no command, the client SHALL exit 2 without a request, write nothing to standard output, and write a usage message to standard error that names the commands and says that a server is started with `kaban-server`.

#### Scenario: Bare command
- **WHEN** the checker runs `kaban` with no arguments, with `KABAN_DATA_DIR` set as if to start a server
- **THEN** the exit code is 2, standard output is empty, standard error contains `kaban-server`, and the process has ended

### Requirement: HTTP API only
The client SHALL learn and change the board's state only through HTTP requests to the Kaban API under `/api/v1`, so it works the same against any server that answers that API.

#### Scenario: Works against a stand-in
- **GIVEN** a stand-in on a free port `Q` answers `GET /api/v1/boards` with status 200 and `{"boards": [{"key": "zeta", "name": "Zeta board", "created": "2026-01-02T03:04:05Z"}]}`
- **WHEN** the checker runs `kaban board list --url http://127.0.0.1:Q`
- **THEN** the exit code is 0 and standard output contains `zeta` and `Zeta board`

### Requirement: Server address
The client SHALL send its requests to the address given by `--url`, else by the setting `KABAN_URL`, else to `http://127.0.0.1:<KABAN_PORT>` when `KABAN_PORT` is set, else to `http://127.0.0.1:4100`. An address SHALL be `http://` or `https://`, a host, an optional port and an optional trailing `/`; anything else SHALL exit 2 without a request.

#### Scenario: Address from the setting
- **WHEN** the checker runs `kaban board list` with `KABAN_URL=http://127.0.0.1:P`
- **THEN** the exit code is 0

#### Scenario: The flag wins over the setting
- **GIVEN** nothing listens on port `Z`
- **WHEN** the checker runs `kaban board list --url http://127.0.0.1:P/` with `KABAN_URL=http://127.0.0.1:Z`
- **THEN** the exit code is 0

#### Scenario: Port setting when no address is set
- **WHEN** the checker runs `kaban board list` with `KABAN_URL` unset and `KABAN_PORT=P`
- **THEN** the exit code is 0

#### Scenario: Default address
- **GIVEN** the server runs on port 4100
- **WHEN** the checker runs `kaban board list` with neither `KABAN_URL` nor `KABAN_PORT` set
- **THEN** the exit code is 0

#### Scenario: Malformed address
- **WHEN** the checker runs `kaban board list --url ftp://127.0.0.1:P`, and again with `--url 127.0.0.1:P`, and again with `--url http://127.0.0.1:P/api/v1`
- **THEN** each run exits 2 with a message on standard error

### Requirement: Proxy settings are ignored
The client SHALL connect to the server directly, ignoring `HTTP_PROXY`, `HTTPS_PROXY`, `ALL_PROXY` and their lowercase forms.

#### Scenario: A dead proxy in the environment
- **GIVEN** nothing listens on port `Z`
- **WHEN** the checker runs `kaban board list` with `HTTP_PROXY`, `http_proxy`, `ALL_PROXY` and `all_proxy` all set to `http://127.0.0.1:Z`
- **THEN** the exit code is 0

### Requirement: Server unreachable
When no complete HTTP answer arrives, the client SHALL exit 3 with a message on standard error that names the address it tried. No answer means: nothing listens, the name does not resolve, or the whole answer (status line to last body byte; for the event stream, its status line and headers) is not in within 10 seconds of the request's start, on the clock, even while bytes keep arriving. `card wait` does this until its first answer (`cli-events` spec).

#### Scenario: Nothing listens
- **GIVEN** nothing listens on port `Z`
- **WHEN** the checker runs `kaban board list --url http://127.0.0.1:Z`
- **THEN** the exit code is 3 within 15 seconds, standard output is empty and standard error contains `127.0.0.1:Z`

#### Scenario: No answer in time
- **GIVEN** a stand-in on port `Q` accepts connections but never answers
- **WHEN** the checker runs `kaban board list --url http://127.0.0.1:Q`
- **THEN** the exit code is 3, between 10 and 15 seconds after the start

#### Scenario: An answer that trickles in
- **GIVEN** a stand-in on port `Q` answers `GET /api/v1/boards` with status 200, `Content-Type: application/json` and `Content-Length: 100`, and then sends one space character every second
- **WHEN** the checker runs `kaban board list --url http://127.0.0.1:Q`
- **THEN** the exit code is 3, between 10 and 15 seconds after the start, standard output is empty and standard error contains `127.0.0.1:Q`

### Requirement: Board setting
`card list`, `card show`, `card add`, `card edit`, `card move`, `card wait`, `workflow show` and `workflow replace` SHALL act on the board named by `--board`, else by the setting `KABAN_BOARD`. When neither is set, they SHALL exit 2 without a request.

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

#### Scenario: No board for the workflow commands
- **GIVEN** a stand-in on port `Q` records every request it receives
- **WHEN** the checker runs `kaban workflow show --url http://127.0.0.1:Q`, then `kaban workflow replace --example factory --actor owner --url http://127.0.0.1:Q`, both with `KABAN_BOARD` unset
- **THEN** each run exits 2, standard output is empty, and the stand-in has received no request

#### Scenario: Workflow board from the setting
- **GIVEN** board `docs` was created with the `document-review` example through the API
- **WHEN** the checker runs `kaban workflow show --json` with `KABAN_BOARD=docs`
- **THEN** the exit code is 0 and standard output parses as JSON equal to the body of `GET /api/v1/boards/docs/workflow` through the API

### Requirement: Actor
`board create`, `card add`, `card edit`, `card move` and `workflow replace` SHALL send as `actor` the value of `--actor`, else of the setting `KABAN_ACTOR`. When neither is set, or the value is empty, they SHALL exit 2 without a request. Commands that only read SHALL NOT need an actor.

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

#### Scenario: A replacement needs an actor
- **GIVEN** a stand-in on port `Q` records every request it receives
- **WHEN** the checker runs `kaban workflow replace --example factory --board alpha --url http://127.0.0.1:Q` with `KABAN_ACTOR` unset, and again with `KABAN_ACTOR` set to the empty string
- **THEN** each run exits 2, standard output is empty, and the stand-in has received no request

#### Scenario: Showing a workflow needs no actor
- **GIVEN** a board `alpha` exists
- **WHEN** the checker runs `kaban workflow show --board alpha` with `KABAN_ACTOR` unset
- **THEN** the exit code is 0

#### Scenario: The actor of a replacement
- **GIVEN** a stand-in on port `Q` records every request it receives and answers `PUT /api/v1/boards/alpha/workflow` with 200 and the body of `GET /api/v1/boards/alpha/workflow` of a board with the default workflow
- **WHEN** the checker runs `kaban workflow replace --example factory --board alpha --actor owner --url http://127.0.0.1:Q` with `KABAN_ACTOR=agent:test`
- **THEN** the exit code is 0 and the stand-in received one `PUT` whose JSON body's `actor` is `"owner"`

### Requirement: Lane names
Wherever the client takes a lane, it SHALL lowercase the value and replace each `_` and space with `-` before sending it. A value that is still not a lane is left for the server to refuse.

#### Scenario: Forgiving lane names on a move
- **GIVEN** a card `<id>` in `inbox` on board `alpha`
- **WHEN** the checker runs `kaban card move <id> needs_input --board alpha`, then `kaban card move <id> "Needs input" --board alpha`, then `kaban card move <id> PROPOSE --board alpha`
- **THEN** each run exits 0, and after the first and second the card's `lane` through the API is `needs-input`, and after the third `propose`

#### Scenario: Forgiving lane names in a filter
- **GIVEN** a card in `needs-input` and a card in `inbox` on board `alpha`
- **WHEN** the checker runs `kaban card list --lane Needs_Input --board alpha --json`
- **THEN** the output lists exactly the card in `needs-input`

#### Scenario: Unknown lane is the server's refusal
- **GIVEN** a card `<id>` in `inbox` on board `alpha`
- **WHEN** the checker runs `kaban card move <id> done --board alpha`
- **THEN** the exit code is 1 and the card's `lane` through the API is still `inbox`

### Requirement: Text is sent unchanged
Apart from lane names, the client SHALL send every text argument exactly as given, without trimming or other changes, and SHALL leave refusing text to the server. A positional argument that starts with `-` SHALL come after `--`, which is only allowed after the command. Before `--`, an argument that starts with `-` and is not an option's value is read as an option; an unknown one, or a `--` before the command, exits 2 without a request. The help says so.

#### Scenario: Accents and emoji
- **GIVEN** a board `alpha` exists
- **WHEN** the checker runs `kaban card add "Café déjà vu 👩‍💻" --board alpha`
- **THEN** the card's `title` through the API is exactly `Café déjà vu 👩‍💻`

#### Scenario: A line break in a title is the server's refusal
- **GIVEN** a board `alpha` exists
- **WHEN** the checker runs `kaban card add` with the title `A` followed by a line feed and `B`, and `--board alpha`
- **THEN** the exit code is 1 and `GET /api/v1/boards/alpha/cards` through the API returns `{"cards": []}`

#### Scenario: A title that starts with a dash
- **GIVEN** a board `alpha` exists
- **WHEN** the checker runs `kaban card add --board alpha -- "-WIP"`
- **THEN** the exit code is 0 and the card's `title` through the API is exactly `-WIP`

#### Scenario: Dash text before the separator
- **GIVEN** a board `alpha` exists
- **WHEN** the checker runs `kaban card add "-WIP" --board alpha`, then `kaban card add "-5" --board alpha`, then `kaban card add "-" --board alpha`
- **THEN** each run exits 2, standard output is empty, and `GET /api/v1/boards/alpha/cards` through the API returns `{"cards": []}`

#### Scenario: A separator before the command
- **GIVEN** a board `alpha` exists
- **WHEN** the checker runs `kaban -- card add --help --json`, then `kaban --board alpha -- card add "A"`
- **THEN** each run exits 2, standard output is empty, and `GET /api/v1/boards/alpha/cards` through the API returns `{"cards": []}`

#### Scenario: The help names the separator
- **WHEN** the checker runs `kaban --help`, then `kaban card add --help`
- **THEN** each run exits 0 and its standard output contains `kaban card add -- "-WIP"`

### Requirement: Arguments are UTF-8
Every argument, including the path given to `--body-file`, SHALL be valid UTF-8. An argument that is not SHALL be a usage error: exit 2, nothing on standard output, one line on standard error (one JSON error object with `--json`), and no request sent.

#### Scenario: A title that is not UTF-8
- **GIVEN** a board `alpha` exists
- **WHEN** the checker runs `kaban card add` with a title made of the bytes `41 FF` and `--board alpha`, then the same with `--json` added
- **THEN** each run exits 2 and standard output is empty; standard error is exactly one line, in the second run one JSON object with `status` `null`; and `GET /api/v1/boards/alpha/cards` through the API returns `{"cards": []}`

#### Scenario: A body file path that is not UTF-8
- **GIVEN** a board `alpha` exists
- **WHEN** the checker runs `kaban card add "A" --board alpha --body-file` with a path that holds the byte `FF`
- **THEN** the exit code is 2, standard output is empty, standard error is exactly one line, and `GET /api/v1/boards/alpha/cards` through the API returns `{"cards": []}`

#### Scenario: Nothing is sent
- **GIVEN** a stand-in on port `Q` records every request it receives
- **WHEN** the checker runs `kaban card list --url http://127.0.0.1:Q` with `--board` followed by an argument made of the bytes `61 FF`
- **THEN** the exit code is 2 and the stand-in has received no request

### Requirement: JSON output
With `--json`, on success, standard output SHALL be exactly one JSON value followed by a line break, equal (as parsed JSON) to the body of the API's response to the request the command made. `watch` is the exception described in the `cli-events` spec.

#### Scenario: Board list as JSON
- **GIVEN** boards `alpha` and `beta` exist
- **WHEN** the checker runs `kaban board list --json`
- **THEN** the exit code is 0 and standard output parses as JSON equal to the body of `GET /api/v1/boards` through the API

#### Scenario: Created card as JSON
- **GIVEN** a board `alpha` exists
- **WHEN** the checker runs `kaban card add "A" --board alpha --json`
- **THEN** standard output parses as a JSON object with exactly the card field keys of the `cards` spec plus `body`, with `title` `"A"` and `lane` `"inbox"`

### Requirement: Text output
Without `--json`, a successful command SHALL write readable text to standard output, with the content each command's requirement names, and nothing to standard error. Text output is for people and MAY change between versions; scripts use `--json`.

#### Scenario: Quiet standard error on success
- **WHEN** the checker runs `kaban board create alpha "Alpha project"`
- **THEN** the exit code is 0, standard output is not empty and standard error is empty

### Requirement: Errors carry the server's message
When the server refuses a request, the client SHALL write nothing to standard output and SHALL write the server's `error` text to standard error: as one line of text, changed only as "Control characters in text output" says, or with `--json` unchanged, as one JSON object `{"error": <text>, "status": <status>}`, plus `card` and `lanes` where the two "A conflict ..." requirements say. Every other error SHALL use the same JSON form with `--json`, with `status` as "Status in a JSON error" says.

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

### Requirement: Status in a JSON error
In a JSON error object, `status` SHALL be the HTTP status of the answer whenever an HTTP answer arrived, also when that answer was not the API's: a 3xx or 5xx status, a body that is not JSON, or JSON of the wrong shape. It SHALL be `null` only when no answer is concerned: the server could not be reached, a usage error, or `card wait` running out of time.

#### Scenario: Status of answers that are not the API's
- **GIVEN** a stand-in on port `Q` answers every request with 200, `Content-Type: text/html` and `<html></html>`; then, in a second run, with 200 and `{"something": 1}`; then with 500 and `{"error": "internal error"}`; then with 302 and `Location: http://127.0.0.1:P/api/v1/boards`
- **WHEN** the checker runs `kaban board list --url http://127.0.0.1:Q --json` against each
- **THEN** each run exits 6 with standard output empty, and standard error is one JSON object whose `status` is 200, 200, 500 and 302 in that order

#### Scenario: No status without an answer
- **WHEN** the checker runs `kaban card list --json` with `KABAN_BOARD` unset and no `--board`
- **THEN** the exit code is 2 and standard error is one JSON object whose `status` is `null`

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

### Requirement: JSON output is not escaped
With `--json`, the client SHALL pass on the API's JSON unchanged, control and direction characters included: the printed value SHALL be equal, as parsed JSON, to the answer's body.

#### Scenario: Escape sequences as JSON
- **GIVEN** the stand-in of "Escape sequences in a board name"
- **WHEN** the checker runs `kaban board list --url http://127.0.0.1:Q --json`
- **THEN** the exit code is 0 and standard output parses as JSON equal to the stand-in's body, the name holding its real ESC, BEL and U+202E

### Requirement: Numbers that are not JSON
An answer whose JSON holds `NaN`, `Infinity` or `-Infinity` SHALL count as an unexpected answer: exit 6, with nothing on standard output, with or without `--json`. The same SHALL hold for a message on the event stream.

#### Scenario: NaN and infinities in an answer
- **GIVEN** a stand-in on port `Q` answers `GET /api/v1/boards` with status 200 and `{"boards": [{"key": "zeta", "name": "Z", "created": "2026-01-02T03:04:05Z", "n": NaN}]}`; then, in later runs, the same with `Infinity` and with `-Infinity` in place of `NaN`
- **WHEN** the checker runs `kaban board list --url http://127.0.0.1:Q` against each, and again with `--json`
- **THEN** each run exits 6 and its standard output is empty

#### Scenario: NaN in a stream message
- **GIVEN** a stand-in on port `Q` answers `GET /api/v1/events/stream` with status 200, `Content-Type: text/event-stream`, a comment line, and then one `card.moved` message whose data is a `card.moved` event object with `"revision": NaN`
- **WHEN** the checker runs `kaban watch --all-boards --json --url http://127.0.0.1:Q`
- **THEN** the exit code is 6 within five seconds and standard output is empty

### Requirement: Exit codes
The client SHALL exit with 0 on success; 1 when the server refuses with any 4xx status other than 404 and 409; 2 on a usage error, before any request; 3 when the server cannot be reached; 4 on 404; 5 on 409; 6 on any other answer, including a 3xx or 5xx status and a body that is not the JSON the API defines; and 7 when `card wait` runs out of time.

#### Scenario: Refused, not found and conflict
- **GIVEN** a board `alpha` exists
- **WHEN** the checker runs `kaban card add "A" --board alpha --impact 5`, then `kaban card list --board nosuch`, then `kaban board create alpha Again`
- **THEN** the exit codes are 1, 4 and 5

#### Scenario: Other refusals count as refused
- **GIVEN** a stand-in on port `Q` answers every request with 421 and `{"error": "wrong host"}`
- **WHEN** the checker runs `kaban board list --url http://127.0.0.1:Q`
- **THEN** the exit code is 1 and standard error contains `wrong host`

#### Scenario: Server error
- **GIVEN** a stand-in on port `Q` answers every request with 500 and `{"error": "internal error"}`
- **WHEN** the checker runs `kaban board list --url http://127.0.0.1:Q`
- **THEN** the exit code is 6

#### Scenario: Not the API's JSON
- **GIVEN** a stand-in on port `Q` answers every request with 200, `Content-Type: text/html` and `<html></html>`
- **WHEN** the checker runs `kaban board list --url http://127.0.0.1:Q`
- **THEN** the exit code is 6

#### Scenario: Redirects are not followed
- **GIVEN** a stand-in on port `Q` answers every request with 302 and `Location: http://127.0.0.1:P/api/v1/boards`
- **WHEN** the checker runs `kaban board list --url http://127.0.0.1:Q`
- **THEN** the exit code is 6 and standard output is empty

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

### Requirement: Access token setting
Write commands SHALL take an access token from the setting `KABAN_TOKEN`, or else from the file named by `KABAN_TOKEN_FILE`, whose whole content is the token with at most one line break at its end. An empty setting SHALL count as unset. There SHALL be no command-line option for the token. `kaban --help` SHALL name both settings.

#### Scenario: Token from the setting
- **GIVEN** the server runs with identity on (the `actor-identity` spec), `<O>` is the owner's token, and board `alpha` exists
- **WHEN** the checker runs `kaban card add "A" --board alpha` with `KABAN_TOKEN=<O>` and `KABAN_ACTOR` unset
- **THEN** the exit code is 0 and `GET /api/v1/boards/alpha/cards` through the API lists one card titled `A`

#### Scenario: Token from a file
- **GIVEN** the server runs with identity on, board `alpha` exists, and a file `K` holds `<O>` followed by one line feed
- **WHEN** the checker runs `kaban card add "A" --board alpha` with `KABAN_TOKEN_FILE` naming `K` and `KABAN_ACTOR` unset
- **THEN** the exit code is 0 and the API lists one card titled `A` on `alpha`

#### Scenario: No option for the token
- **GIVEN** a stand-in on port `Q` records every request it receives
- **WHEN** the checker runs `kaban card add "A" --board alpha --token kaban_0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef --url http://127.0.0.1:Q`
- **THEN** the exit code is 2 and the stand-in has received no request

#### Scenario: Help names the settings
- **WHEN** the checker runs `kaban --help`
- **THEN** the exit code is 0 and standard output contains `KABAN_TOKEN` and `KABAN_TOKEN_FILE`

### Requirement: Unusable token setting
A write command SHALL exit 2 without a request when both token settings are set, when the file named by `KABAN_TOKEN_FILE` cannot be read, or when the token does not have the form of the `access-tokens` spec. Read commands SHALL NOT look at either setting.

#### Scenario: Both settings
- **GIVEN** a stand-in on port `Q` records every request it receives, and a file `K` holds a token of the right form
- **WHEN** the checker runs `kaban card move task-0001 propose --board alpha --url http://127.0.0.1:Q` with `KABAN_TOKEN` set to a token of the right form and `KABAN_TOKEN_FILE` naming `K`
- **THEN** the exit code is 2 and the stand-in has received no request

#### Scenario: Token file missing
- **GIVEN** a stand-in on port `Q` records every request it receives
- **WHEN** the checker runs `kaban card add "A" --board alpha --url http://127.0.0.1:Q` with `KABAN_TOKEN_FILE` naming a path where nothing exists
- **THEN** the exit code is 2, standard error contains that path, and the stand-in has received no request

#### Scenario: Not a token
- **GIVEN** a stand-in on port `Q` records every request it receives
- **WHEN** the checker runs `kaban card add "A" --board alpha --url http://127.0.0.1:Q` with `KABAN_TOKEN=kaban_secret-typo`
- **THEN** the exit code is 2, standard error does not contain `secret-typo`, and the stand-in has received no request

#### Scenario: Reads ignore the settings
- **WHEN** the checker runs `kaban board list` with `KABAN_TOKEN=nonsense`
- **THEN** the exit code is 0

### Requirement: Token sent on writes only
With a token set, the client SHALL send the header `Authorization: Bearer <token>` on every POST, PATCH and PUT it makes, and SHALL send no `Authorization` header on any GET, including the event stream and the read `card edit --latest` makes first.

#### Scenario: Header on a move, none on a read
- **GIVEN** a stand-in on port `Q` records every request and answers `GET /api/v1/boards/alpha/cards/task-0001` with a card at revision 3 and `PATCH` with that card at revision 4, and `KABAN_TOKEN` holds a token `<T>` of the right form
- **WHEN** the checker runs `kaban card edit task-0001 --title X --latest --board alpha --url http://127.0.0.1:Q`
- **THEN** the stand-in received a `GET` with no `Authorization` header and then a `PATCH` whose `Authorization` header is exactly `Bearer <T>`

### Requirement: No token in clear text to another host
With a token set, a write command SHALL exit 2 without a request when the server address starts with `http://` and its host is neither `127.0.0.1` nor `localhost`; `[::1]` is refused like any other host. An address that starts with `https://` is not limited by this rule.

#### Scenario: Plain HTTP to a named host
- **WHEN** the checker runs `kaban card add "A" --board alpha --url http://kaban.example:4100` with `KABAN_TOKEN` holding a token of the right form
- **THEN** the exit code is 2 within 5 seconds, standard output is empty and standard error is not empty

#### Scenario: Plain HTTP to the IPv6 loopback address
- **GIVEN** a listener of the checker's on `[::1]:Q` records every connection it accepts
- **WHEN** the checker runs `kaban card add "A" --board alpha --url http://[::1]:Q` with `KABAN_TOKEN` holding a token of the right form
- **THEN** the exit code is 2, standard output is empty, standard error is not empty, and the listener has accepted no connection

#### Scenario: Plain HTTP to 127.0.0.1 is allowed
- **GIVEN** a stand-in on `127.0.0.1:Q` records every request it receives and answers 201 with a card object
- **WHEN** the checker runs `kaban card add "A" --board alpha --url http://127.0.0.1:Q` with `KABAN_TOKEN` holding a token of the right form
- **THEN** the stand-in received one `POST` carrying the `Authorization` header

### Requirement: A token to localhost goes to 127.0.0.1
With a token set, when the server address is `http://localhost` with or without a port, a write command SHALL connect to `127.0.0.1` at that port and to no other address, whatever `localhost` resolves to on the machine. In particular it SHALL NOT connect to `[::1]`.

#### Scenario: localhost reaches 127.0.0.1 and not the IPv6 loopback address
- **GIVEN** a stand-in on `127.0.0.1:Q` records every request it receives and answers 201 with a card object, and a second listener of the checker's on `[::1]:Q` records every connection it accepts and every byte it receives
- **WHEN** the checker runs `kaban card add "A" --board alpha --url http://localhost:Q` with `KABAN_TOKEN` holding a token of the right form
- **THEN** the stand-in on `127.0.0.1:Q` received one `POST` carrying the `Authorization` header
- **AND** the listener on `[::1]:Q` has accepted no connection and received no byte

### Requirement: The token is never printed
The client SHALL NOT write the token, in whole or in part, to standard output or standard error, in any mode and on any outcome.

#### Scenario: Refused token as text and as JSON
- **GIVEN** the server runs with identity on and `<X>` is a token of the right form that the server does not know
- **WHEN** the checker runs `kaban card add "A" --board alpha` with `KABAN_TOKEN=<X>`, and again with `--json`
- **THEN** neither run's standard output or standard error contains `<X>` or its 64 hexadecimal characters

### Requirement: Refused access token
When the server answers a write with 401, the client SHALL exit 1. Without `--json`, standard error SHALL be the one line of "Errors carry the server's message", holding the server's `error` text, then, when no token was sent, a hint naming `KABAN_TOKEN` and `KABAN_TOKEN_FILE`, or, when one was sent, the name of the setting it came from and the words `was refused`. With `--json`, the error object is as for any refusal, `status` being 401.

#### Scenario: No token for a server that needs one
- **GIVEN** the server runs with identity on and board `alpha` exists
- **WHEN** the checker runs `kaban card add "A" --board alpha` with no token setting
- **THEN** the exit code is 1, standard output is empty, and standard error is one line containing the `error` text of the server's 401 answer, `KABAN_TOKEN` and `KABAN_TOKEN_FILE`

#### Scenario: Token refused
- **GIVEN** the server runs with identity on and `<X>` is a token of the right form that the server does not know
- **WHEN** the checker runs `kaban card add "A" --board alpha` with `KABAN_TOKEN=<X>`
- **THEN** the exit code is 1 and standard error is one line containing `KABAN_TOKEN` and `was refused`

#### Scenario: Refused token as JSON
- **GIVEN** the server runs with identity on and board `alpha` exists
- **WHEN** the checker runs `kaban card add "A" --board alpha --json` with no token setting
- **THEN** the exit code is 1, standard output is empty, and standard error is one JSON object with exactly the keys `error` and `status`, `status` being 401

### Requirement: A token stands in for the actor
When an access token is set ("Access token setting"), a write command SHALL NOT exit 2 for want of an actor, although "Actor" says so: it SHALL send `--actor` or `KABAN_ACTOR` as `actor` when one is given, and otherwise send no `actor`, and the server takes the token's actor.

#### Scenario: A token stands in for the actor
- **GIVEN** a stand-in on port `Q` records every request it receives and answers 200 with a card object, and `KABAN_TOKEN` holds a token of the right form
- **WHEN** the checker runs `kaban card move task-0001 propose --board alpha --url http://127.0.0.1:Q` with `KABAN_ACTOR` unset
- **THEN** the stand-in received one `POST` whose JSON body is exactly `{"lane": "propose"}`

#### Scenario: A token with an actor sends both
- **GIVEN** the server runs with identity on, `<D>` is the dispatcher's token, and board `alpha` exists
- **WHEN** the checker runs `kaban card add "A" --board alpha --actor owner` with `KABAN_TOKEN=<D>`
- **THEN** the exit code is 1, standard error contains `dispatcher`, and the API lists no card on `alpha`

### Requirement: A conflict names the lanes that hold cards
For a refusal with status 409 whose body holds `lanes` as a list of strings, from any command, the client SHALL with `--json` add the key `lanes` to the JSON error object, equal to that list, and without `--json` write one line holding the server's `error` text and each of those lanes. Every other error object SHALL hold no `lanes` key. Such a refusal SHALL exit 5.

#### Scenario: Lanes in use as JSON
- **GIVEN** a stand-in on port `Q` answers `PUT /api/v1/boards/alpha/workflow` with 409 and `{"error": "lanes still hold cards", "lanes": ["implement", "verify"]}`
- **WHEN** the checker runs `kaban workflow replace --example document-review --board alpha --actor owner --url http://127.0.0.1:Q --json`
- **THEN** the exit code is 5, standard output is empty, and standard error is one JSON object with exactly the keys `error`, `status` and `lanes`: `error` `"lanes still hold cards"`, `status` 409 and `lanes` `["implement", "verify"]`

#### Scenario: Lanes in use as text
- **GIVEN** the stand-in of "Lanes in use as JSON"
- **WHEN** the checker runs `kaban workflow replace --example document-review --board alpha --actor owner --url http://127.0.0.1:Q`
- **THEN** the exit code is 5, standard output is empty, and standard error is one line containing `lanes still hold cards`, `implement` and `verify`

#### Scenario: Lanes in use on a real server
- **GIVEN** board `alpha` has the default workflow, one card in `implement` and one in `verify`
- **WHEN** the checker runs `kaban workflow replace --example document-review --board alpha --actor owner --json`
- **THEN** the exit code is 5, standard error is one JSON object whose `lanes` is `["implement", "verify"]`, and `GET /api/v1/boards/alpha/workflow` through the API still returns the default workflow

#### Scenario: A conflict without lanes
- **GIVEN** a stand-in on port `Q` answers `PUT /api/v1/boards/alpha/workflow` with 409 and `{"error": "the workflow file was changed by hand"}`; in a second run with 409 and `{"error": "x", "lanes": "implement"}`
- **WHEN** the checker runs `kaban workflow replace --example factory --board alpha --actor owner --url http://127.0.0.1:Q --json` against each
- **THEN** each run exits 5 and standard error is one JSON object with exactly the keys `error` and `status`, `status` being 409

#### Scenario: No lanes outside a 409
- **GIVEN** a stand-in on port `Q` answers every request with 400 and `{"error": "bad workflow", "lanes": ["inbox"]}`
- **WHEN** the checker runs `kaban workflow replace --example factory --board alpha --actor owner --url http://127.0.0.1:Q --json`
- **THEN** the exit code is 1 and standard error is one JSON object with exactly the keys `error` and `status`, `status` being 400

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

### Requirement: Run commands
Besides the commands "Command and help" and "Comment commands" list, the client SHALL have the commands `run claim`, `run start`, `run report`, `run list`, `run show` and `run open`, and `kaban --help` SHALL name all six on standard output.

#### Scenario: Help names the run commands
- **WHEN** the checker runs `kaban --help`
- **THEN** the exit code is 0 and standard output contains `run claim`, `run start`, `run report`, `run list`, `run show` and `run open`

### Requirement: Board and actor for runs
The six run commands SHALL act on the board as "Board setting" says, and exit 2 without a request when no board is set. `run claim`, `run start` and `run report` SHALL send the actor as "Actor" says, and exit 2 without a request when there is none, apart from what "A token stands in for the actor" allows. `run list`, `run show` and `run open` SHALL NOT need an actor.

#### Scenario: No board for the run commands
- **GIVEN** a stand-in on port `Q` records every request it receives
- **WHEN** the checker runs, each with `--url http://127.0.0.1:Q` and `KABAN_BOARD` unset, `kaban run claim task-0001 --lane-revision 2`, `kaban run start task-0001 r1`, `kaban run report task-0001 r1 done`, `kaban run list task-0001`, `kaban run show task-0001 r1` and `kaban run open`
- **THEN** each run exits 2 and the stand-in has received no request

#### Scenario: A report needs an actor
- **GIVEN** a stand-in on port `Q` records every request it receives
- **WHEN** the checker runs, each with `KABAN_ACTOR` unset and no token setting, `kaban run report task-0001 r1 done --board alpha --url http://127.0.0.1:Q`, then `kaban run claim task-0001 --lane-revision 2 --board alpha --url http://127.0.0.1:Q`, then `kaban run start task-0001 r1 --board alpha --url http://127.0.0.1:Q`
- **THEN** each run exits 2 and the stand-in has received no request

#### Scenario: Reading runs needs no actor
- **GIVEN** board `alpha` exists with a card `<id>`
- **WHEN** the checker runs `kaban run list <id> --board alpha` and `kaban run open --board alpha`, each with `KABAN_ACTOR` unset
- **THEN** each run exits 0

### Requirement: A run's note in text output
Without `--json`, the line feeds and tabs of the note that `run show` prints SHALL be written as they are, as an exception to "Control characters in text output"; every other character that requirement names SHALL still be escaped.

#### Scenario: Note keeps line feeds and tabs only
- **GIVEN** a stand-in on port `Q` answers `GET /api/v1/boards/alpha/cards/task-0001/runs/r1` with 200 and a run object with `id` `"r1"`, `card` `"task-0001"`, `state` `"failed"` and `note` `"one\n\ttwo\r\nZ\u001b[31m"` (JSON escapes, so the note holds a real line feed, tab, carriage return and ESC), every other key `null`
- **WHEN** the checker runs `kaban run show task-0001 r1 --board alpha --url http://127.0.0.1:Q`
- **THEN** the exit code is 0; standard output holds a line that is exactly `one`, followed by a line that is a real tab and `two` followed by the plain text `\u000d`; and it holds no U+000D and no U+001B character, but the plain text `Z\u001b[31m`

### Requirement: Who am I command
The client SHALL have the command `whoami`, named by `kaban --help`. It SHALL send `GET /api/v1/whoami` and no other request, and need no board and no actor. With `--json`, standard output SHALL be the API's answer. Without `--json`, it SHALL print one line: `identity off`, or `identity on` and the answer's `actor`.

#### Scenario: Help names whoami
- **WHEN** the checker runs `kaban --help`
- **THEN** the exit code is 0 and standard output contains `whoami`

#### Scenario: Identity off as text
- **GIVEN** the server runs with identity off
- **WHEN** the checker runs `kaban whoami` with `KABAN_ACTOR` and `KABAN_BOARD` unset
- **THEN** the exit code is 0 and standard output is one line holding `identity off`

#### Scenario: The dispatcher's token as JSON
- **GIVEN** the server runs with identity on (the `actor-identity` spec) and `<D>` is the dispatcher's token
- **WHEN** the checker runs `kaban whoami --json` with `KABAN_TOKEN=<D>`
- **THEN** the exit code is 0 and standard output parses as JSON equal to `{"identity": true, "actor": "dispatcher"}`

### Requirement: Who am I sends the token
As an exception to "Token sent on writes only" and to read commands not looking at the token settings ("Unusable token setting"), `whoami` SHALL take the token as a write command does and send it as `Authorization: Bearer <token>`, with the same usage errors (exit 2, no request) and the same refusal of plain `http://` to another host. Without a token it SHALL send no `Authorization` header.

#### Scenario: Header on whoami
- **GIVEN** a stand-in on port `Q` records every request and answers `GET /api/v1/whoami` with 200 and `{"identity": true, "actor": "owner"}`, and `KABAN_TOKEN` holds a token `<T>` of the right form
- **WHEN** the checker runs `kaban whoami --url http://127.0.0.1:Q`
- **THEN** the exit code is 0, standard output holds `owner`, and the stand-in received one `GET` whose `Authorization` header is exactly `Bearer <T>`

#### Scenario: Not a token
- **GIVEN** a stand-in on port `Q` records every request it receives
- **WHEN** the checker runs `kaban whoami --url http://127.0.0.1:Q` with `KABAN_TOKEN=kaban_secret-typo`
- **THEN** the exit code is 2, standard error does not contain `secret-typo`, and the stand-in has received no request

### Requirement: Who am I refused
When the server answers `whoami` with 401, the client SHALL exit 1 with standard error as "Refused access token" says for a write; any other answer SHALL take the usual exit codes.

#### Scenario: No token for a server that needs one
- **GIVEN** the server runs with identity on
- **WHEN** the checker runs `kaban whoami` with no token setting
- **THEN** the exit code is 1, standard output is empty, and standard error is one line containing `KABAN_TOKEN` and `KABAN_TOKEN_FILE`

### Requirement: Overview command
Besides the commands "Command and help", "Comment commands", "Run commands" and "Who am I command" list, the client SHALL have the command `overview`, and `kaban --help` SHALL name it on standard output.

#### Scenario: Help names the overview
- **WHEN** the checker runs `kaban --help`
- **THEN** the exit code is 0 and standard output contains `overview`

### Requirement: Board and actor for the overview
`overview` SHALL act on every board: it SHALL NOT need a board, and SHALL ignore `--board` and `KABAN_BOARD`. It SHALL NOT need an actor.

#### Scenario: No board, no actor
- **GIVEN** card `<a>` is in `approve` on board `alpha`, which has the default workflow
- **WHEN** the checker runs `kaban overview --json` with `KABAN_BOARD` and `KABAN_ACTOR` unset
- **THEN** the exit code is 0 and the printed answer's group `waiting-on-me` holds `<a>`

#### Scenario: A board setting does not narrow it
- **GIVEN** card `<a>` is in `approve` on board `alpha` and card `<b>` in `approve` on board `beta`, both with the default workflow
- **WHEN** the checker runs `kaban overview --json --board alpha` with `KABAN_BOARD=beta`
- **THEN** the exit code is 0 and the printed answer's group `waiting-on-me` holds both `<a>` and `<b>`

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

### Requirement: Board delete in the help
`kaban --help` SHALL also name the command `board delete`, and `kaban board delete --help` SHALL exit 0 and name `--confirm` on standard output.

#### Scenario: Help names board delete
- **WHEN** the checker runs `kaban --help`, and then `kaban board delete --help`
- **THEN** both exit 0, the first's standard output contains `board delete`, and the second's contains `--confirm`

### Requirement: Actor for a board delete
`board delete` SHALL send its actor as `board create` does: the value of `--actor`, else of `KABAN_ACTOR`, and with neither (nor a token that stands in for the actor) it SHALL exit 2 without a request. It SHALL send the token on its request as every write command does.

#### Scenario: Board delete without an actor
- **GIVEN** a stand-in on port `Q` records every request it receives
- **WHEN** the checker runs `kaban board delete alpha --confirm alpha --url http://127.0.0.1:Q` with `KABAN_ACTOR` unset
- **THEN** the exit code is 2 and the stand-in has received no request

#### Scenario: Actor reaches the delete event
- **GIVEN** a board `alpha` exists and a subscriber is connected to `GET /api/v1/events/stream` through the API
- **WHEN** the checker runs `kaban board delete alpha --confirm alpha --actor owner`
- **THEN** the exit code is 0 and the subscriber receives a `board.deleted` event whose `actor` is `owner`
