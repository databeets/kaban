# cli-runs Specification

## Purpose

Gives a dispatcher and an agent working from a shell the `kaban run` commands they need: claim a card's run, mark it running, report its outcome with a note and a cost, and list and show runs, through the server's HTTP API alone. The conventions of the `cli-basics` spec hold: a server on port `P`, `KABAN_URL` and `KABAN_ACTOR=agent:test` set, "the API" and "a stand-in" as defined there. In these scenarios board `alpha` has the default workflow, and "card `<id>` in `propose`" means a card created on `alpha` and moved to `propose` through the API, so its `lane_revision` is 2.

## Requirements

### Requirement: Claim a run
`kaban run claim <card> --lane-revision <n>` SHALL send `POST /api/v1/boards/<board>/cards/<card>/runs` with the actor and `lane_revision` as a JSON integer, and `reporter` only when `--reporter <actor>` is given, the value as given. With `--json`, standard output SHALL be the run as answered.

#### Scenario: Exactly the claim is sent
- **GIVEN** a stand-in on port `Q` records every request it receives and answers `POST /api/v1/boards/alpha/cards/task-0001/runs` with 201 and a run object with `id` `"r1"`, `card` `"task-0001"` and `state` `"claimed"`
- **WHEN** the checker runs `kaban run claim task-0001 --lane-revision 2 --reporter agent:planner --board alpha --actor dispatcher --url http://127.0.0.1:Q`
- **THEN** the exit code is 0 and the stand-in has received exactly one request, whose body parses as JSON equal to `{"actor": "dispatcher", "lane_revision": 2, "reporter": "agent:planner"}`

#### Scenario: Claim as JSON
- **GIVEN** card `<id>` in `propose`
- **WHEN** the checker runs `kaban run claim <id> --lane-revision 2 --board alpha --actor dispatcher --json`
- **THEN** the exit code is 0 and standard output parses as a JSON object equal to `GET /api/v1/boards/alpha/cards/<id>/runs/r1` through the API, with `state` `"claimed"` and `reporter` `null`

### Requirement: A claim names its lane revision
`run claim` SHALL exit 2 without a request when `--lane-revision` is missing or its value is not a positive whole number written in decimal digits.

#### Scenario: Missing or bad lane revision
- **GIVEN** a stand-in on port `Q` records every request it receives
- **WHEN** the checker runs `kaban run claim task-0001 --board alpha --url http://127.0.0.1:Q`, then the same with `--lane-revision 0`, then with `--lane-revision 1.5`, then with `--lane-revision two`
- **THEN** each run exits 2 with a message on standard error, and the stand-in has received no request

### Requirement: A refused claim
`run claim` SHALL exit 5 when the server refuses the claim with 409, 1 when it refuses with 403 or 400, and 4 when the card does not exist, each with the server's message on standard error and nothing on standard output.

#### Scenario: Someone else holds the card
- **GIVEN** card `<id>` in `propose` was claimed through the API with actor `dispatcher`
- **WHEN** the checker runs `kaban run claim <id> --lane-revision 2 --board alpha --actor dispatcher`
- **THEN** the exit code is 5, standard output is empty, standard error contains the `error` text the API answers for the same claim, and the card through the API has exactly one run

#### Scenario: The visit's run as JSON
- **GIVEN** card `<id>` in `propose` was claimed through the API with actor `dispatcher`, and `R` is the `run` of the API's 409 answer to the same claim
- **WHEN** the checker runs `kaban run claim <id> --lane-revision 2 --board alpha --actor dispatcher --json`
- **THEN** the exit code is 5, standard output is empty, and standard error is one JSON object with exactly the keys `error`, `status` and `run`: `status` 409 and `run` equal to `R`

#### Scenario: Not a dispatcher
- **GIVEN** card `<id>` in `propose`
- **WHEN** the checker runs `kaban run claim <id> --lane-revision 2 --board alpha --actor owner`
- **THEN** the exit code is 1, standard output is empty, and the card through the API has no runs

### Requirement: A refused claim names the visit's run
For a claim refused with 409 whose body holds `run` as a JSON object, `run claim` SHALL with `--json` add the key `run` to the JSON error object, equal to that `run`, as an exception to "Errors carry the server's message"; without `--json`, its one line on standard error SHALL also hold the run's id, state and `claimed_by`. No other error object SHALL hold `run`.

#### Scenario: The visit's run as text
- **GIVEN** card `<id>` in `propose` has run `r1`, claimed through the API by `dispatcher`, on which `failed` was reported
- **WHEN** the checker runs `kaban run claim <id> --lane-revision 2 --board alpha --actor dispatcher`
- **THEN** the exit code is 5, standard output is empty, and standard error is one line holding `r1`, `failed` and `dispatcher`

#### Scenario: No run in other refusals
- **GIVEN** card `<id>` is in `inbox` on `alpha` at `lane_revision` 1
- **WHEN** the checker runs `kaban run claim <id> --lane-revision 1 --board alpha --actor dispatcher --json`
- **THEN** the exit code is 5 and standard error is one JSON object with exactly the keys `error` and `status`

### Requirement: Mark a run running
`kaban run start <card> <run>` SHALL send `POST /api/v1/boards/<board>/cards/<card>/runs/<run>/report` with exactly the actor and `"state": "running"`. With `--json`, standard output SHALL be the run as answered.

#### Scenario: Start a claimed run
- **GIVEN** card `<id>` in `propose` has the run `r1`, claimed through the API by `dispatcher`
- **WHEN** the checker runs `kaban run start <id> r1 --board alpha --actor dispatcher --json`
- **THEN** the exit code is 0, the printed run has `state` `"running"`, and the run through the API has `state` `"running"`

### Requirement: Report an outcome
`kaban run report <card> <run> <outcome>` SHALL send `POST /api/v1/boards/<board>/cards/<card>/runs/<run>/report` with the actor and `state` the outcome, and `note`, `cost_usd` and `question` only when the command line gives them. The outcome SHALL be `done`, `needs-input` or `failed`, read as lane names are ("Lane names" in `cli-basics`); any other value SHALL exit 2 without a request.

#### Scenario: Exactly the outcome is sent
- **GIVEN** a stand-in on port `Q` records every request it receives and answers `POST /api/v1/boards/alpha/cards/task-0001/runs/r1/report` with 200 and a run object with `id` `"r1"` and `state` `"needs-input"`
- **WHEN** the checker runs `kaban run report task-0001 r1 Needs_Input --question c2 --cost-usd 0.25 --board alpha --url http://127.0.0.1:Q`
- **THEN** the exit code is 0 and the stand-in has received exactly one request, whose body parses as JSON equal to `{"actor": "agent:test", "state": "needs-input", "question": "c2", "cost_usd": 0.25}`

#### Scenario: Unknown outcome
- **GIVEN** a stand-in on port `Q` records every request it receives
- **WHEN** the checker runs `kaban run report task-0001 r1 finished --board alpha --url http://127.0.0.1:Q`, then the same with `running`
- **THEN** each run exits 2 and the stand-in has received no request

#### Scenario: An agent reports for itself
- **GIVEN** card `<id>` in `propose` has the run `r1`, claimed through the API by `dispatcher` with `"reporter": "agent:test"`
- **WHEN** the checker runs `kaban run report <id> r1 done --note "Proposal written." --board alpha`
- **THEN** the exit code is 0, and the run through the API has `state` `"done"`, `ended_by` `"agent:test"` and `note` `"Proposal written."`

### Requirement: Note of a report
`run report` SHALL take a note from at most one of `--note <text>` and `--note-file <path>`, where the path `-` means standard input, and send it unchanged. Both, a file that cannot be read, contents that are not valid UTF-8, empty contents, or more than 1,048,576 bytes read through `--note-file` SHALL exit 2 without a request.

#### Scenario: Note from standard input
- **GIVEN** card `<id>` in `propose` has the run `r1`, claimed through the API by `dispatcher` with `"reporter": "agent:test"`
- **WHEN** the checker runs `kaban run report <id> r1 failed --note-file - --board alpha` with `Tests fail.`, a line feed, a tab and `See log.` on standard input
- **THEN** the exit code is 0 and the run's `note` through the API is exactly `"Tests fail.\n\tSee log."`

#### Scenario: Refused note sources
- **GIVEN** a stand-in on port `Q` records every request it receives, and a file holds the bytes `FF FE`
- **WHEN** the checker runs `kaban run report task-0001 r1 done --board alpha --url http://127.0.0.1:Q` with both `--note x` and `--note-file <a readable file>`, then with `--note-file` naming a missing file, then naming the `FF FE` file, then with `--note-file -` and an empty standard input
- **THEN** each run exits 2 with a message on standard error, and the stand-in has received no request

### Requirement: Cost of a report
`run report` SHALL send the value of `--cost-usd` as a JSON number. A value that is not a decimal number (digits with at most one decimal point, optionally preceded by `-`) SHALL exit 2 without a request; a number the server refuses SHALL exit 1.

#### Scenario: Cost that is not a number
- **GIVEN** a stand-in on port `Q` records every request it receives
- **WHEN** the checker runs `kaban run report task-0001 r1 done --cost-usd 1e3 --board alpha --url http://127.0.0.1:Q`, then with `--cost-usd NaN`, then with `--cost-usd "$2"`
- **THEN** each run exits 2 and the stand-in has received no request

#### Scenario: Cost the server refuses
- **GIVEN** card `<id>` in `propose` has the run `r1`, claimed through the API by `dispatcher` with `"reporter": "agent:test"`
- **WHEN** the checker runs `kaban run report <id> r1 done --cost-usd -1 --board alpha`
- **THEN** the exit code is 1 and the run through the API is still `claimed`

### Requirement: Report refusals
`run start` and `run report` SHALL exit 5 when the server refuses with 409, 4 when the card or the run does not exist, and 1 when it refuses with 400 or 403, each with the server's message on standard error and nothing on standard output.

#### Scenario: Ended, unknown and not allowed
- **GIVEN** card `<id>` in `propose` has the run `r1`, claimed through the API by `dispatcher` and ended `failed`, and card `<c>` on `alpha` in `implement` has the run `r1`, claimed by `dispatcher` with no reporter
- **WHEN** the checker runs `kaban run report <id> r1 done --board alpha --actor dispatcher`, then `kaban run report <id> r9 done --board alpha --actor dispatcher`, then `kaban run report <c> r1 done --board alpha --actor agent:other`
- **THEN** the exit codes are 5, 4 and 1, standard output is empty each time, and `<c>`'s `r1` through the API is still `claimed`

### Requirement: Run command output
Without `--json`, a successful `run claim`, `run start` or `run report` SHALL print one line holding the card's id, the run's id and its state.

#### Scenario: One line for a claim
- **GIVEN** card `<id>` in `propose`
- **WHEN** the checker runs `kaban run claim <id> --lane-revision 2 --board alpha --actor dispatcher`
- **THEN** the exit code is 0 and standard output is one line holding `<id>`, `r1` and `claimed`

### Requirement: List a card's runs
`kaban run list <card>` SHALL send `GET /api/v1/boards/<board>/cards/<card>/runs` and no other request. With `--json`, standard output SHALL be the API's answer. Without `--json`, it SHALL print one line per run, newest first, holding its id, state, lane, runner (`-` when not set), `claimed_by` and `claimed`, and nothing for a card without runs. An unknown card SHALL exit 4.

#### Scenario: Runs as text
- **GIVEN** card `<id>` in `propose` had the run `r1`, claimed through the API by `dispatcher` and ended `failed`, was then moved to `inbox` and back to `propose`, and has the open run `r2`, claimed by `dispatcher`
- **WHEN** the checker runs `kaban run list <id> --board alpha`
- **THEN** the exit code is 0 and standard output is two lines, the first holding `r2`, `claimed`, `propose`, `-` and `dispatcher`, the second holding `r1` and `failed`

#### Scenario: Runs as JSON
- **GIVEN** card `<id>` in `propose` has the run `r1`
- **WHEN** the checker runs `kaban run list <id> --board alpha --json`
- **THEN** the exit code is 0 and standard output parses as JSON equal to the body of `GET /api/v1/boards/alpha/cards/<id>/runs` through the API

#### Scenario: No runs
- **GIVEN** card `<id>` in `propose` has no runs
- **WHEN** the checker runs `kaban run list <id> --board alpha`
- **THEN** the exit code is 0 and standard output is empty

### Requirement: Show a run
`kaban run show <card> <run>` SHALL send `GET /api/v1/boards/<board>/cards/<card>/runs/<run>` and no other request. With `--json`, standard output SHALL be the run as answered. An unknown card or run SHALL exit 4 with nothing on standard output.

#### Scenario: Run as JSON
- **GIVEN** card `<id>` in `propose` has the run `r1`
- **WHEN** the checker runs `kaban run show <id> r1 --board alpha --json`
- **THEN** the exit code is 0 and standard output parses as JSON equal to `GET /api/v1/boards/alpha/cards/<id>/runs/r1` through the API

#### Scenario: Unknown run
- **GIVEN** card `<id>` in `propose` has no runs
- **WHEN** the checker runs `kaban run show <id> r1 --board alpha`
- **THEN** the exit code is 4 and standard output is empty

### Requirement: A shown run as text
Without `--json`, `run show` SHALL print one line per run key except `note`, in the order of "Run object" in the `card-runs` spec, holding the key, `: ` and its value, `-` when it is `null`. When the note is set, it SHALL then print one empty line and the whole note, followed by a line feed unless it ends with one.

#### Scenario: A failed run with a note
- **GIVEN** card `<id>` in `propose` has the run `r1`, claimed through the API by `dispatcher`, on which `failed` was reported through the API by `dispatcher` with `"note": "Tests fail.\nSee log."`
- **WHEN** the checker runs `kaban run show <id> r1 --board alpha`
- **THEN** the exit code is 0, the first 17 lines of standard output start, in order, with `id: r1`, `board: alpha`, `card: <id>`, `lane: propose`, `lane_revision: 2`, `state: failed`, `skill: -`, `runner: -`, `claimed_by: dispatcher`, `reporter: -`, `claimed: `, `started: -`, `ended: `, `end_reason: reported`, `ended_by: dispatcher`, `cost_usd: -` and `question: -`
- **AND** they are followed by an empty line, a line `Tests fail.` and a line `See log.`, and nothing else

### Requirement: Open runs of a board
`kaban run open` SHALL send `GET /api/v1/boards/<board>/open-runs` and no other request. With `--json`, standard output SHALL be the API's answer. Without `--json`, it SHALL print one line per open run, in the API's order, holding the card's id, the run's id, its state, lane, runner (`-` when not set) and `claimed_by`.

#### Scenario: What a restarting dispatcher finds
- **GIVEN** card `<a>` in `propose` has the open run `r1`, claimed through the API by `dispatcher`, and card `<c>` on `alpha` is in `implement` with no runs
- **WHEN** the checker runs `kaban run open --board alpha`
- **THEN** the exit code is 0 and standard output is one line holding `<a>`, `r1`, `claimed`, `propose` and `dispatcher`
