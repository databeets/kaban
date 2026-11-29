# cli-overview Specification

## Purpose

Gives a person or an agent with a shell the overview across all boards (what waits on the owner, which agents are working, what waits on the outside, what is stuck and what was recently done) through the server's HTTP API alone, as readable text or as the API's JSON, for every group, one group, or counts only. The conventions of the `cli-basics` spec hold: a server on port `P`, `KABAN_URL` and `KABAN_ACTOR=agent:test` set, "the API" and "a stand-in" as defined there. In these scenarios board `alpha` has the default workflow, cards are created and moved through the API, and "the overview" means the body of `GET /api/v1/overview` through the API.

## Requirements

### Requirement: Show the overview
`kaban overview` SHALL send exactly one request, `GET /api/v1/overview`, with `group=<id>` in the query when a group is given and `limit=0` when `--counts` is given, and no other parameter.

#### Scenario: Exactly the request
- **GIVEN** a stand-in on port `Q` records every request it receives and answers `GET /api/v1/overview` with 200 and an overview of five empty groups
- **WHEN** the checker runs `kaban overview --url http://127.0.0.1:Q`, then `kaban overview stuck --url http://127.0.0.1:Q`, then `kaban overview --counts --url http://127.0.0.1:Q`, then `kaban overview waiting-on-me --counts --url http://127.0.0.1:Q`
- **THEN** each run exits 0, and the stand-in received exactly four requests, each a `GET` with path `/api/v1/overview`, whose query parameters are, in turn, none; `group=stuck`; `limit=0`; and `group=waiting-on-me` with `limit=0`

### Requirement: Overview as JSON
With `--json`, `kaban overview` SHALL print the API's answer, unchanged as parsed JSON, on one line.

#### Scenario: The whole overview
- **GIVEN** card `<a>` is in `approve` and card `<x>` in `archive` on `alpha`
- **WHEN** the checker runs `kaban overview --json`
- **THEN** the exit code is 0, standard output is one line, and it parses as JSON equal to the overview apart from `at`

#### Scenario: One group as JSON
- **GIVEN** card `<a>` is in `approve` on `alpha`
- **WHEN** the checker runs `kaban overview waiting-on-me --counts --json`
- **THEN** the exit code is 0 and standard output parses as JSON whose `groups` is `[{"group": "waiting-on-me", "count": 1, "entries": []}]`

### Requirement: Group names
The group argument SHALL be read as lane names are ("Lane names" in `cli-basics`), so `Waiting_On_Me` means `waiting-on-me`, and SHALL then be one of `waiting-on-me`, `agents-working`, `waiting-outside`, `stuck` and `recently-done`. Any other value, or more than one group, SHALL exit 2 without a request.

#### Scenario: Forgiving names
- **GIVEN** a stand-in on port `Q` records every request it receives and answers `GET /api/v1/overview` with 200 and an overview holding only an empty group `recently-done`
- **WHEN** the checker runs `kaban overview "Recently done" --url http://127.0.0.1:Q`
- **THEN** the exit code is 0 and the stand-in received one request with the query parameter `group=recently-done`

#### Scenario: Unknown group
- **GIVEN** a stand-in on port `Q` records every request it receives
- **WHEN** the checker runs `kaban overview waiting --url http://127.0.0.1:Q`, then `kaban overview stuck recently-done --url http://127.0.0.1:Q`
- **THEN** each run exits 2 with a message on standard error and nothing on standard output, and the stand-in received no request

### Requirement: Overview as text
Without `--json`, `kaban overview` SHALL print, for each group of the answer in its order, one header line holding the group's id and its `count`, followed by one line per entry, in the answer's order, each starting with two spaces. With `--counts`, it SHALL print the header lines only.

#### Scenario: Headers and entries
- **GIVEN** cards `<a>` in `approve` and `<v>` in `verify` on `alpha`, and no other card
- **WHEN** the checker runs `kaban overview`
- **THEN** the exit code is 0 and standard output is exactly seven lines: a line holding `waiting-on-me` and `2`, two lines starting with two spaces that hold `<a>` and `<v>` as the overview orders them, then lines holding `agents-working` and `0`, `waiting-outside` and `0`, `stuck` and `0`, and `recently-done` and `0`, in that order

#### Scenario: Counts as text
- **GIVEN** card `<a>` is in `approve` on `alpha`
- **WHEN** the checker runs `kaban overview --counts`
- **THEN** standard output is exactly five lines, the first holding `waiting-on-me` and `1`, and none starting with a space

### Requirement: An entry as text
Each entry line SHALL hold the card's board key (`card.board`, the value `--board` takes, not `board_name`), id and lane slug; then, for `agents-working`, the run's state, its runner (`-` when not set) and its `claimed`; for `stuck`, the entry's reasons joined by `,`; for every other group, the entry's `lane_entered`; then `question` when the card has an open question; and last the card's title.

#### Scenario: Waiting on me with a question
- **GIVEN** card `<a>` titled `Pick a store` is in `approve` on `alpha` and has an open question
- **WHEN** the checker runs `kaban overview waiting-on-me`
- **THEN** the second line holds `alpha`, `<a>`, `approve`, the entry's `lane_entered` from the overview, `question` and `Pick a store`

#### Scenario: An agent working
- **GIVEN** card `<p>` titled `Plan it` is in `propose` on `alpha` with a claim by `dispatcher`
- **WHEN** the checker runs `kaban overview agents-working`
- **THEN** the second line holds `alpha`, `<p>`, `propose`, `claimed`, `-`, the run's `claimed` from the overview and `Plan it`, and does not hold `question`

#### Scenario: Stuck with its reasons
- **GIVEN** a stand-in on port `Q` answers `GET /api/v1/overview` with 200 and an overview whose group `stuck` has `count` 1 and one entry for card `task-0007` on board `alpha` in `propose`, titled `Slow`, with `reasons` `["run-aged", "lane-aged"]`
- **WHEN** the checker runs `kaban overview stuck --url http://127.0.0.1:Q`
- **THEN** the exit code is 0 and the second line holds `alpha`, `task-0007`, `propose`, `run-aged,lane-aged` and `Slow`

### Requirement: Entries left out
When a group's `count` is larger than the number of its entries in the answer, and `--counts` is not given, the text output SHALL add, after that group's entry lines, one line starting with two spaces that holds `and <n> more`, where `<n>` is the difference.

#### Scenario: More than the server sent
- **GIVEN** board `alpha` has 103 cards in `approve`
- **WHEN** the checker runs `kaban overview waiting-on-me`
- **THEN** standard output is 102 lines: the header holding `waiting-on-me` and `103`, 100 entry lines, and a last line holding `and 3 more`

### Requirement: Refused or unusable overview
`kaban overview` SHALL exit as "Exit codes" in `cli-basics` says for its one request, and SHALL exit 6 with nothing on standard output when a success answer is not an overview: a JSON object with `at`, `last_event` and a `groups` list whose elements each have a `group`, a `count` and an `entries` list of objects with a `card` object. Without `--json`, an answer that lacks a key the text output prints, such as the `runner` of a run in `agents-working`, SHALL also count as not an overview.

#### Scenario: A server without the overview
- **GIVEN** a stand-in on port `Q` answers `GET /api/v1/overview` with 404 and `{"error": "not found"}`
- **WHEN** the checker runs `kaban overview --url http://127.0.0.1:Q`
- **THEN** the exit code is 4, standard output is empty, and standard error contains `not found`

#### Scenario: An answer that is not an overview
- **GIVEN** a stand-in on port `Q` answers `GET /api/v1/overview` with 200 and `{"boards": []}`
- **WHEN** the checker runs `kaban overview --url http://127.0.0.1:Q`, and again with `--json`
- **THEN** each run exits 6 with standard output empty, and the second run's standard error is one JSON object with `status` 200

#### Scenario: A run without its runner
- **GIVEN** a stand-in on port `Q` answers `GET /api/v1/overview` with 200 and an overview whose group `agents-working` has `count` 1 and one entry for card `task-0007` on board `alpha` in `propose`, titled `Slow`, whose `card.run` has `state` `"running"` and `claimed` but no key `runner`
- **WHEN** the checker runs `kaban overview agents-working --url http://127.0.0.1:Q`
- **THEN** the exit code is 6 and standard output is empty

#### Scenario: Nothing listens
- **GIVEN** nothing listens on port `Z`
- **WHEN** the checker runs `kaban overview --url http://127.0.0.1:Z`
- **THEN** the exit code is 3 and standard output is empty
