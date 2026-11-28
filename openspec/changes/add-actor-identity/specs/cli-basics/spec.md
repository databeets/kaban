# Spec Delta

## ADDED Requirements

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
With a token set, a write command SHALL exit 2 without a request when the server address starts with `http://` and its host is not `127.0.0.1`, `localhost` or `[::1]`.

#### Scenario: Plain HTTP to a named host
- **WHEN** the checker runs `kaban card add "A" --board alpha --url http://kaban.example:4100` with `KABAN_TOKEN` holding a token of the right form
- **THEN** the exit code is 2 within 5 seconds, standard output is empty and standard error is not empty

#### Scenario: Plain HTTP to loopback is allowed
- **GIVEN** a stand-in on port `Q` records every request it receives and answers 201 with a card object
- **WHEN** the checker runs `kaban card add "A" --board alpha --url http://localhost:Q` with `KABAN_TOKEN` holding a token of the right form
- **THEN** the stand-in received one `POST` carrying the `Authorization` header

### Requirement: The token is never printed
The client SHALL NOT write the token, in whole or in part, to standard output or standard error, in any mode and on any outcome.

#### Scenario: Refused token as text and as JSON
- **GIVEN** the server runs with identity on and `<X>` is a token of the right form that the server does not know
- **WHEN** the checker runs `kaban card add "A" --board alpha` with `KABAN_TOKEN=<X>`, and again with `--json`
- **THEN** neither run's standard output or standard error contains `<X>` or its 64 hexadecimal characters

### Requirement: Refused access token
When the server answers a write with 401, the client SHALL exit 1. Without `--json`, standard error SHALL be one line holding the server's `error` text, then, when no token was sent, a hint naming `KABAN_TOKEN` and `KABAN_TOKEN_FILE`, or, when one was sent, the name of the setting it came from and the words `was refused`. With `--json`, the error object is as for any refusal, `status` being 401.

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

## MODIFIED Requirements

### Requirement: Actor
`board create`, `card add`, `card edit` and `card move` SHALL send as `actor` the value of `--actor`, else of the setting `KABAN_ACTOR`. When neither is set, or the value is empty, they SHALL exit 2 without a request, unless an access token is set ("Access token setting"): then they SHALL send no `actor`, and the server takes the token's actor. Commands that only read SHALL NOT need an actor.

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

#### Scenario: A token stands in for the actor
- **GIVEN** a stand-in on port `Q` records every request it receives and answers 200 with a card object, and `KABAN_TOKEN` holds a token of the right form
- **WHEN** the checker runs `kaban card move task-0001 propose --board alpha --url http://127.0.0.1:Q` with `KABAN_ACTOR` unset
- **THEN** the stand-in received one `POST` whose JSON body is exactly `{"lane": "propose"}`

#### Scenario: A token with an actor sends both
- **GIVEN** the server runs with identity on, `<D>` is the dispatcher's token, and board `alpha` exists
- **WHEN** the checker runs `kaban card add "A" --board alpha --actor owner` with `KABAN_TOKEN=<D>`
- **THEN** the exit code is 1, standard error contains `dispatcher`, and the API lists no card on `alpha`

### Requirement: Errors carry the server's message
When the server refuses a request, the client SHALL write nothing to standard output and SHALL write the server's `error` text to standard error: as one line of text, changed only as "Control characters in text output" says and extended only as "Refused access token" says, or with `--json` unchanged, as one JSON object `{"error": <text>, "status": <status>}`, plus `card` where "A conflict carries the current card" says. Every other error SHALL use the same JSON form with `--json`, with `status` as "Status in a JSON error" says.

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
