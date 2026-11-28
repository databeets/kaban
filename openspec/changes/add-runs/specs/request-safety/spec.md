# Spec Delta

## ADDED Requirements

### Requirement: Run refusals in the order of checks
In "Order of checks", an unknown run SHALL count as an unknown card (404, before the body is examined); an invalid claim or report body, including a `question` that names no question of the card, as body validation (400); the dispatcher check of a claim and the reporter check of a report as the workflow's rules (403); and every refusal with a `reason` as a conflict (409).

#### Scenario: Unknown run before body validation
- **GIVEN** card `<id>` on `alpha` is in `propose` with no runs
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards/<id>/runs/r1/report` with `{"state": "finished"}`
- **THEN** the response status is 404

#### Scenario: Body validation before the dispatcher check
- **GIVEN** card `<id>` on `alpha` is in `propose` at `lane_revision` 2
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards/<id>/runs` with `{"actor": "owner", "lane_revision": 0}`
- **THEN** the response status is 400

#### Scenario: Dispatcher check before the card's lane
- **GIVEN** card `<id>` on `alpha` is in `inbox` at `lane_revision` 1
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards/<id>/runs` with `{"actor": "agent:planner", "lane_revision": 1}`
- **THEN** the response status is 403, not 409

#### Scenario: Reporter check before an ended run
- **GIVEN** card `<id>` on `alpha` is in `propose` with run `r1`, claimed by `dispatcher` and ended `failed`
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards/<id>/runs/r1/report` with `{"actor": "agent:other", "state": "done"}`
- **THEN** the response status is 403, not 409

#### Scenario: Foreign origin on a claim
- **GIVEN** card `<id>` on `alpha` is in `propose` at `lane_revision` 2
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards/<id>/runs` with `Origin: https://evil.example` and `{"actor": "dispatcher", "lane_revision": 2}`
- **THEN** the response status is 403, the card has no runs, and no event is emitted

#### Scenario: Content type on a report
- **GIVEN** card `<id>` on `alpha` is in `propose` with the claimed run `r1`
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards/<id>/runs/r1/report` with `Content-Type: text/plain` and the body `{"actor": "dispatcher", "state": "done"}`
- **THEN** the response status is 415 and the run is still `claimed`

### Requirement: Order of the claim's conflicts
When a claim fails more than one of the conflicts of the `card-runs` spec, the server SHALL answer with the first in this order: `not-agent-lane`, `lane-revision`, `run-exists`, `blocked`, `runs-full`, `file-changed`.

#### Scenario: Wrong lane revision while another holds the card
- **GIVEN** card `<id>` on `alpha` is in `propose` at `lane_revision` 2 with the claimed run `r1`
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards/<id>/runs` with `{"actor": "dispatcher", "lane_revision": 1}`
- **THEN** the response status is 409 with `reason` `"lane-revision"`

#### Scenario: Held and blocked
- **GIVEN** card `<a>` on `alpha` is in `archive`; card `<id>` was created on `alpha` with `"depends_on": ["<a>"]`, moved to `propose` and claimed, so it has the open run `r1`; and `<a>` was then moved to `inbox`
- **WHEN** a client claims `<id>` again with its `lane_revision`
- **THEN** the response status is 409 with `reason` `"run-exists"`

### Requirement: A stale lane revision in the order of checks
In "Order of checks", a move's `lane_revision` that is not a positive JSON integer SHALL count as body validation (400), and a `lane_revision` that differs from the card's as a conflict (409), like a stale `revision`: after the workflow's rules and before a hand-edited file.

#### Scenario: Workflow's rules before a stale lane revision
- **GIVEN** board `docs` was created with the `document-review` example of the `board-workflows` spec and card `<id>` is in `drafted` at `lane_revision` 1
- **WHEN** a client sends `POST /api/v1/boards/docs/cards/<id>/move` with `{"lane": "open-for-comment", "actor": "agent:writer", "lane_revision": 7}`
- **THEN** the response status is 403

#### Scenario: Stale lane revision before a hand-edited file
- **GIVEN** the server is running, card `<id>` on `alpha` is in `propose` at `lane_revision` 2, and a person then changes the card file's title on disk
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards/<id>/move` with `{"lane": "approve", "actor": "owner", "lane_revision": 1}`
- **THEN** the response status is 409 with a JSON body holding `card`, and the card file still holds the person's change

### Requirement: Line breaks in a run's note
As an exception to "Characters in text" and "Single-line strings", a report's `note` SHALL be judged as the card `body` is: it MAY contain U+0009, U+000A, U+000D, U+2028 and U+2029, and every other control character in it SHALL be refused with 400. Every other string of a claim or report SHALL be single-line.

#### Scenario: Carriage return and tab in a note
- **GIVEN** card `<id>` on `alpha` is in `propose` with the claimed run `r1`
- **WHEN** a client reports `failed` on `r1` with `"note": "Line one\r\n\tLine two"`
- **THEN** the response status is 200 and `note` is `"Line one\r\n\tLine two"`

#### Scenario: Escape character in a note
- **GIVEN** card `<id>` on `alpha` is in `propose` with the claimed run `r1`
- **WHEN** a client reports `failed` on `r1` with `"note": "Red\u001b[31m"`
- **THEN** the response status is 400 and the run is still `claimed`

#### Scenario: Line break in a reporter
- **GIVEN** card `<id>` on `alpha` is in `propose` at `lane_revision` 2
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards/<id>/runs` with `{"actor": "dispatcher", "lane_revision": 2, "reporter": "agent:a\nb"}`
- **THEN** the response status is 400 and the card has no runs
