# card-runs Specification

## Purpose

Records each agent attempt on a card as a run, so that a dispatcher can claim a card in an `agent` lane without another dispatcher taking it too, an agent can report progress and an outcome, and everyone can see which cards an agent is working on, while the server itself never starts an agent and never moves a card for an outcome. In the scenarios of this spec, board `alpha` has the default workflow (the `board-workflows` spec), whose `agent` lanes are `propose` and `implement`, whose `done` lane is `archive`, and whose dispatcher is the actor `dispatcher`. "Card `<id>` in `propose`" means a card created on `alpha` by `owner` and then moved to `propose` by `owner`, so it has `revision` 2 and `lane_revision` 2. "A client claims `<id>`" means `POST /api/v1/boards/alpha/cards/<id>/runs` with `{"actor": "dispatcher", "lane_revision": 2}`. "Reports `<state>` on `<run>`" means `POST /api/v1/boards/alpha/cards/<id>/runs/<run>/report` with `{"actor": "dispatcher", "state": "<state>"}` and the other keys the scenario names.

## Requirements

### Requirement: Run object
A run returned by the API SHALL be a JSON object with exactly the keys `id`, `board`, `card`, `lane`, `lane_revision`, `state`, `skill`, `runner`, `claimed_by`, `reporter`, `claimed`, `started`, `ended`, `end_reason`, `ended_by`, `cost_usd`, `question` and `note`. Timestamps SHALL be in the form of the `cards` spec, and a value that is not set SHALL be `null`. A run is open while its `state` is `claimed` or `running`.

#### Scenario: Keys of a claimed run
- **GIVEN** card `<id>` in `propose`
- **WHEN** a client claims `<id>`
- **THEN** the response body has exactly the eighteen keys of a run, `claimed` matches `^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$`, and `started`, `ended`, `end_reason`, `ended_by`, `cost_usd`, `question` and `note` are `null`

### Requirement: Claim a run
`POST /api/v1/boards/<board>/cards/<id>/runs` with a JSON body holding `actor` and `lane_revision`, and optionally `reporter`, SHALL create a run for that card and answer 201 with it: `state` `claimed`, the card's `lane` and `lane_revision`, the lane's `skill` and `runner` as the workflow names them at that moment, `claimed_by` the actor, `reporter` as given or `null`, and `claimed` the time of the claim.

#### Scenario: A dispatcher claims a card
- **GIVEN** card `<id>` in `propose`
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards/<id>/runs` with `{"actor": "dispatcher", "lane_revision": 2, "reporter": "agent:planner"}`
- **THEN** the response status is 201 with `id` `"r1"`, `board` `"alpha"`, `card` `"<id>"`, `lane` `"propose"`, `lane_revision` 2, `state` `"claimed"`, `skill` `null`, `runner` `null`, `claimed_by` `"dispatcher"` and `reporter` `"agent:planner"`

#### Scenario: The lane's skill and runner are recorded
- **GIVEN** board `build` was created with the `factory` example of the `board-workflows` spec, and card `<b>` was created on it and moved to `propose` by `owner`, so its `lane_revision` is 2
- **WHEN** a client sends `POST /api/v1/boards/build/cards/<b>/runs` with `{"actor": "dispatcher", "lane_revision": 2}`
- **THEN** the response status is 201 with `skill` `"openspec-propose"`, `runner` `"planner"` and `reporter` `null`

#### Scenario: Later workflow changes do not rewrite a run
- **GIVEN** board `build` and card `<b>` of the scenario above, with run `r1` claimed
- **WHEN** a client replaces the workflow of `build` with the `factory` example in which the lane `propose` has the runner `big-planner`, and then sends `GET /api/v1/boards/build/cards/<b>/runs/r1`
- **THEN** the run still has `runner` `"planner"`

### Requirement: Run ids
Run ids SHALL be `r1` for a card's first run and one more for each later run of the same card (`r2`, `r3`, ...), counted per card and never reused.

#### Scenario: Ids count per card
- **GIVEN** card `<id>` in `propose` has run `r1`, which ended `failed`, and was then moved to `inbox` and back to `propose`; and card `<c>` on `alpha` is in `implement` with no runs
- **WHEN** a client claims `<id>` with its new `lane_revision` 4, and then claims `<c>` with its `lane_revision`
- **THEN** the first answer has `id` `"r2"` and the second `id` `"r1"`

### Requirement: Only a dispatcher claims
A claim whose actor does not count as `dispatcher` under the board's workflow (`board-workflows`, "Actor kinds") SHALL be refused with 403 and the JSON error body, and SHALL create no run and emit no event.

#### Scenario: The owner cannot claim
- **GIVEN** card `<id>` in `propose`
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards/<id>/runs` with `{"actor": "owner", "lane_revision": 2}`
- **THEN** the response status is 403 with a JSON `error` body
- **AND** `GET /api/v1/boards/alpha/cards/<id>/runs` answers `{"runs": []}` and no event is emitted

#### Scenario: An agent cannot claim
- **GIVEN** card `<id>` in `propose`
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards/<id>/runs` with `{"actor": "agent:planner", "lane_revision": 2}`
- **THEN** the response status is 403 and the card has no runs

### Requirement: Claim refusals say why
A claim refused because of the state of the card, its runs or its runs file SHALL answer 409 with a JSON body holding `error` (a non-empty string) and `reason`, one of `not-agent-lane`, `lane-revision`, `run-exists`, `blocked`, `runs-full` and `file-changed`, and no other key except `run` for `run-exists`. It SHALL create no run, write no file and emit no event.

#### Scenario: Shape of a refused claim
- **GIVEN** card `<id>` is in `inbox` on `alpha`
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards/<id>/runs` with `{"actor": "dispatcher", "lane_revision": 1}`
- **THEN** the response status is 409 and the body has exactly the keys `error` and `reason`, `error` a non-empty string
- **AND** the data directory has no file `boards/alpha/cards/<id>.runs.jsonl` and no event is emitted

### Requirement: A claim needs an agent lane
A claim for a card whose lane is not of kind `agent` in the board's workflow SHALL be refused with 409 and `reason` `not-agent-lane`.

#### Scenario: Card in a queue lane
- **GIVEN** card `<id>` is in `inbox` on `alpha`, at `lane_revision` 1
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards/<id>/runs` with `{"actor": "dispatcher", "lane_revision": 1}`
- **THEN** the response status is 409 with `reason` `"not-agent-lane"`

#### Scenario: Card in a done lane
- **GIVEN** card `<id>` was created on `alpha` and moved to `archive`, so its `lane_revision` is 2
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards/<id>/runs` with `{"actor": "dispatcher", "lane_revision": 2}`
- **THEN** the response status is 409 with `reason` `"not-agent-lane"` and the card has no runs

### Requirement: A claim names the card's lane revision
A claim whose `lane_revision` differs from the card's `lane_revision` SHALL be refused with 409 and `reason` `lane-revision`.

#### Scenario: Claim for an earlier visit to the lane
- **GIVEN** card `<id>` in `propose` was moved to `inbox` and back to `propose`, so its `lane_revision` is 4
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards/<id>/runs` with `{"actor": "dispatcher", "lane_revision": 2}`
- **THEN** the response status is 409 with `reason` `"lane-revision"` and the card has no runs

### Requirement: One run per visit to a lane
A card SHALL have at most one run for each `lane_revision`. A claim for a card that has a run with the card's current `lane_revision`, open or ended, SHALL be refused with 409, `reason` `run-exists`, and `run`, that run in the form of the card's `run` ("The card shows the run of its current visit"). Of any number of claims for one card and lane revision, exactly one SHALL succeed.

#### Scenario: Two claims one after the other
- **GIVEN** card `<id>` in `propose`
- **WHEN** a client claims `<id>` with actor `dispatcher` and, after that response, another client sends the same claim with actor `dispatcher`
- **THEN** the first response status is 201 and the second is 409 with exactly the keys `error`, `reason` and `run`, `reason` `"run-exists"`, and `run` equal to `{"id": "r1", "state": "claimed", "runner": null, "claimed_by": "dispatcher", "claimed": <the first response's claimed>, "started": null, "ended": null}`
- **AND** `GET /api/v1/boards/alpha/cards/<id>/runs` lists exactly one run

#### Scenario: Ten claims at once
- **GIVEN** card `<id>` in `propose`
- **WHEN** ten clients each send the same claim for `<id>`, all started before any of them has received an answer
- **THEN** exactly one response status is 201 and the other nine are 409 with `reason` `"run-exists"` and a `run` whose `id` is `"r1"`
- **AND** `GET /api/v1/boards/alpha/cards/<id>/runs` lists exactly one run, and a subscriber connected before the claims received exactly one `run.changed` event for `<id>`

#### Scenario: A lost claim answer is recognised
- **GIVEN** card `<id>` in `propose` was claimed by `dispatcher`, and that claim's answer was not read
- **WHEN** a client sends the same claim again with actor `dispatcher`
- **THEN** the response status is 409 with `reason` `"run-exists"`, and its `run` has `id` `"r1"`, `state` `"claimed"` and `claimed_by` `"dispatcher"`

#### Scenario: Claim after done before the move
- **GIVEN** card `<id>` in `propose` has run `r1`, on which `done` was reported, and the card has not been moved since
- **WHEN** a client claims `<id>`
- **THEN** the response status is 409 with `reason` `"run-exists"`, its `run` has `id` `"r1"` and `state` `"done"`, and the card has exactly one run

#### Scenario: A failed run blocks the rest of its visit
- **GIVEN** card `<id>` in `propose` has run `r1`, on which `failed` was reported
- **WHEN** a client claims `<id>`
- **THEN** the response status is 409 with `reason` `"run-exists"`, and its `run` has `id` `"r1"` and `state` `"failed"`

#### Scenario: A new visit allows a new attempt
- **GIVEN** card `<id>` in `propose` has run `r1`, on which `failed` was reported, and was then moved to `inbox` and back to `propose`, so its `lane_revision` is 4
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards/<id>/runs` with `{"actor": "dispatcher", "lane_revision": 4}`
- **THEN** the response status is 201 with `id` `"r2"` and `lane_revision` 4

### Requirement: A blocked card is not claimed
A claim for a card that depends on at least one card that is not in a lane of kind `done` SHALL be refused with 409 and `reason` `blocked`. A card whose dependencies are all in `done` lanes SHALL NOT be refused for them.

#### Scenario: Dependency not done
- **GIVEN** card `<a>` is in `inbox` on `alpha`, and card `<id>` was created on `alpha` with `"depends_on": ["<a>"]` and moved to `propose`
- **WHEN** a client claims `<id>` with its `lane_revision`
- **THEN** the response status is 409 with `reason` `"blocked"` and the card has no runs

#### Scenario: Dependency done
- **GIVEN** card `<a>` is in `archive` on `alpha`, and card `<id>` was created on `alpha` with `"depends_on": ["<a>"]` and moved to `propose`
- **WHEN** a client claims `<id>` with its `lane_revision`
- **THEN** the response status is 201

### Requirement: Runs per card
A card SHALL hold at most 200 runs. A claim for a card that holds 200 SHALL be refused with 409 and `reason` `runs-full`.

#### Scenario: The 201st claim
- **GIVEN** card `<id>` on `alpha` has 200 runs, each claimed through the API in a visit of its own to `propose` and ended `failed`, and the card was then moved to `inbox` and back to `propose`
- **WHEN** a client claims `<id>` with its current `lane_revision`
- **THEN** the response status is 409 with `reason` `"runs-full"` and `GET /api/v1/boards/alpha/cards/<id>/runs` lists 200 runs

### Requirement: Invalid claim is refused without effect
A claim SHALL answer 404 when the board has no card with that id, and 400 when the body is not a JSON object, `actor` is missing or breaks the rules for `actor`, `lane_revision` is missing or not a positive JSON integer, `reporter` is given and is not a string following the rules for `actor` of at most 100 code points, or the body has another key. `null` for `reporter` SHALL count as not given. Nothing SHALL change.

#### Scenario: Lane revision missing
- **GIVEN** card `<id>` in `propose`
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards/<id>/runs` with `{"actor": "dispatcher"}`
- **THEN** the response status is 400 and the card has no runs

#### Scenario: Lane revision as a string
- **GIVEN** card `<id>` in `propose`
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards/<id>/runs` with `{"actor": "dispatcher", "lane_revision": "2"}`
- **THEN** the response status is 400 and the card has no runs

#### Scenario: Unknown key in a claim
- **GIVEN** card `<id>` in `propose`
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards/<id>/runs` with `{"actor": "dispatcher", "lane_revision": 2, "skill": "other"}`
- **THEN** the response status is 400 and the card has no runs

#### Scenario: Reporter too long
- **GIVEN** card `<id>` in `propose`
- **WHEN** a client claims `<id>` with `"reporter"` a string of 101 code points
- **THEN** the response status is 400 and the card has no runs

#### Scenario: Claim for a card that does not exist
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards/task-999999/runs` with `{"actor": "dispatcher", "lane_revision": 2}`
- **THEN** the response status is 404 with a JSON `error` body

### Requirement: A run leaves the card unchanged
A claim and a report SHALL NOT change the card's fields, `revision`, `lane_revision`, `updated`, body or file.

#### Scenario: Claim and outcome leave the card file alone
- **GIVEN** card `<id>` in `propose`
- **WHEN** a client claims `<id>` and then reports `done` on `r1`
- **THEN** the card file is byte-for-byte as it was before the claim, and `GET /api/v1/boards/alpha/cards/<id>` shows `revision` 2 and the same `updated` as before

### Requirement: Mark a run running
`POST /api/v1/boards/<board>/cards/<id>/runs/<run>/report` with `{"actor", "state": "running"}` on a `claimed` run SHALL set `state` to `running` and `started` to the time of the report, and answer 200 with the run. On a `running` run it SHALL answer 200 with the run unchanged, write nothing and emit no event.

#### Scenario: The run starts
- **GIVEN** card `<id>` in `propose` has the claimed run `r1`
- **WHEN** a client reports `running` on `r1`
- **THEN** the response status is 200 with `state` `"running"`, `started` in the timestamp form, and `ended` `null`

#### Scenario: Running again changes nothing
- **GIVEN** card `<id>` in `propose` has run `r1`, on which `running` was reported, and a subscriber is connected
- **WHEN** a client reports `running` on `r1` again
- **THEN** the response status is 200 with the same `started` as before, and the subscriber receives no event within 2 seconds

### Requirement: Report an outcome
A report with `state` `done`, `needs-input` or `failed` on an open run SHALL end it and answer 200 with the run: that `state`, `ended` the time of the report, `end_reason` `reported`, `ended_by` the actor, and `note`, `cost_usd` and `question` as given or `null`. An outcome MAY be reported on a `claimed` run, which keeps `started` `null`.

#### Scenario: Done with a note and a cost
- **GIVEN** card `<id>` in `propose` has run `r1`, on which `running` was reported
- **WHEN** a client reports `done` on `r1` with `"note": "Proposal written.\nSee the card."` and `"cost_usd": 0.42`
- **THEN** the response status is 200 with `state` `"done"`, `ended` in the timestamp form, `end_reason` `"reported"`, `ended_by` `"dispatcher"`, `note` `"Proposal written.\nSee the card."` and `cost_usd` 0.42

#### Scenario: Failed before it started
- **GIVEN** card `<id>` in `propose` has the claimed run `r1`
- **WHEN** a client reports `failed` on `r1`
- **THEN** the response status is 200 with `state` `"failed"`, `started` `null` and `ended` in the timestamp form

### Requirement: An outcome does not move the card
Reporting an outcome SHALL leave the card in its lane. The lane the card goes to is the board's workflow's to name (`board-workflows`, "Outcomes"), and the move is an ordinary move by whoever the workflow allows.

#### Scenario: Done, then the dispatcher's move
- **GIVEN** board `build` was created with the `factory` example of the `board-workflows` spec, and card `<b>` on it is in `propose` at `lane_revision` 2 with the open run `r1`
- **WHEN** a client reports `done` on `r1`, reads `GET /api/v1/boards/build/cards/<b>`, reads `GET /api/v1/boards/build/workflow`, and then moves `<b>` to the lane under `outcomes.propose.done` with actor `dispatcher` and `"lane_revision": 2`
- **THEN** the card read shows `lane` `"propose"` and `run` with `state` `"done"`, the workflow's `outcomes.propose.done` is `"approve"`, and the move answers 200 with `lane` `"approve"`

### Requirement: Who may report
A report SHALL be accepted only from the run's `claimed_by` or, when set, its `reporter`, compared exactly, or, for `failed`, also from any actor of kind `owner` or `dispatcher` under the board's workflow. Any other report SHALL be refused with 403 and change nothing. With identity off this guards against mistakes; with identity on, the names are those the tokens prove.

#### Scenario: The named agent reports for itself
- **GIVEN** card `<id>` in `propose` has run `r1` claimed with `"reporter": "agent:planner"`
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards/<id>/runs/r1/report` with `{"actor": "agent:planner", "state": "done"}`
- **THEN** the response status is 200 with `state` `"done"` and `ended_by` `"agent:planner"`

#### Scenario: Another agent is refused
- **GIVEN** card `<id>` in `propose` has run `r1` claimed with `"reporter": "agent:planner"`
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards/<id>/runs/r1/report` with `{"actor": "agent:builder", "state": "done"}`
- **THEN** the response status is 403 with a JSON `error` body, the run is still `claimed`, and no event is emitted

#### Scenario: The owner clears a stuck run
- **GIVEN** card `<id>` in `propose` has run `r1`, on which `running` was reported
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards/<id>/runs/r1/report` with `{"actor": "owner", "state": "failed", "note": "Dispatcher gone."}`
- **THEN** the response status is 200 with `state` `"failed"` and `ended_by` `"owner"`

#### Scenario: The owner cannot report done
- **GIVEN** card `<id>` in `propose` has run `r1`, claimed by `dispatcher`
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards/<id>/runs/r1/report` with `{"actor": "owner", "state": "done"}`
- **THEN** the response status is 403 and the run is still `claimed`

#### Scenario: An agent's token reports only its own runs
- **GIVEN** identity is on, as the `actor-identity` spec describes, with the dispatcher's token `<D>` and a token `<A>` made by `kaban-server token add agent:planner`; card `<id>` in `propose` has run `r1` claimed with `<D>` and `"reporter": "agent:planner"`, and card `<c>` in `implement` has run `r1` claimed with `<D>` and no reporter
- **WHEN** a client reports `done` on `<id>`'s `r1` with `<A>` and the body `{"state": "done"}`, and then on `<c>`'s `r1` with `<A>` and the same body
- **THEN** the first response status is 200 and the second is 403, and `<c>`'s `r1` is still `claimed`

### Requirement: An ended run stays ended
A report on a run that has ended SHALL be refused with 409 and a JSON body holding `error` and `reason` `run-ended`, and SHALL change nothing. A run SHALL never be reopened. However it ended, a stuck run cleared by the owner included, a later attempt is a new run in a new visit to the lane.

#### Scenario: Report after the end
- **GIVEN** card `<id>` in `propose` has run `r1`, on which `failed` was reported
- **WHEN** a client reports `done` on `r1`
- **THEN** the response status is 409 with `reason` `"run-ended"`, and the run still has `state` `"failed"`

#### Scenario: Clearing a stuck run does not free the visit
- **GIVEN** card `<id>` in `propose` has run `r1`, on which `running` was reported by `dispatcher` and then `failed` by `owner`
- **WHEN** a client claims `<id>` with its `lane_revision` 2
- **THEN** the response status is 409 with `reason` `"run-exists"`, and the card's runs are still only `r1`

### Requirement: Note of a report
A report MAY give `note`: a string of 1 to 4,000 code points, holding at least one character that is not whitespace, with the character rules of the card body. `note` SHALL be refused with 400 on a `running` report. `null` SHALL count as not given.

#### Scenario: Note too long
- **GIVEN** card `<id>` in `propose` has the claimed run `r1`
- **WHEN** a client reports `done` on `r1` with a `note` of 4,001 code points
- **THEN** the response status is 400 and the run is still `claimed`

#### Scenario: Longest note in multi-byte characters
- **GIVEN** card `<id>` in `propose` has the claimed run `r1`
- **WHEN** a client reports `done` on `r1` with a `note` of 4,000 copies of U+1F600
- **THEN** the response status is 200 and `note` is that text unchanged

#### Scenario: Blank note
- **GIVEN** card `<id>` in `propose` has the claimed run `r1`
- **WHEN** a client reports `done` on `r1` with `"note": " \n"`
- **THEN** the response status is 400 and the run is still `claimed`

### Requirement: Cost of a report
An outcome report MAY give `cost_usd`: a JSON number from 0 to 100,000, not a boolean or string, meaning the run's cost in US dollars. It SHALL be refused with 400 on a `running` report or outside that range. `null` SHALL count as not given. A cost of negative zero SHALL be stored and answered as `0`.

#### Scenario: Negative cost
- **GIVEN** card `<id>` in `propose` has the claimed run `r1`
- **WHEN** a client reports `failed` on `r1` with `"cost_usd": -0.01`
- **THEN** the response status is 400 and the run is still `claimed`

#### Scenario: Negative zero is zero
- **GIVEN** card `<id>` in `propose` has the claimed run `r1`
- **WHEN** a client reports `failed` on `r1` with the body text `{"actor": "dispatcher", "state": "failed", "cost_usd": -0.0}`
- **THEN** the response status is 200 and `cost_usd` parses as 0, and neither the response's text nor the runs file holds `-0`

#### Scenario: Cost as a string
- **GIVEN** card `<id>` in `propose` has the claimed run `r1`
- **WHEN** a client reports `failed` on `r1` with `"cost_usd": "0.5"`
- **THEN** the response status is 400 and the run is still `claimed`

#### Scenario: Cost above the limit
- **GIVEN** card `<id>` in `propose` has the claimed run `r1`
- **WHEN** a client reports `failed` on `r1` with `"cost_usd": 100000.5`
- **THEN** the response status is 400 and the run is still `claimed`

### Requirement: Question of a needs-input report
A report with `state` `needs-input` MAY give `question`: the id of a comment of the same card whose `kind` is `question` (the `card-comments` spec). Any other value, and `question` on a report with another state, SHALL be refused with 400. `null` SHALL count as not given.

#### Scenario: Needs input names the question
- **GIVEN** card `<id>` in `propose` has the claimed run `r1`, and the question `c1` added by `dispatcher`
- **WHEN** a client reports `needs-input` on `r1` with `"question": "c1"`
- **THEN** the response status is 200 with `state` `"needs-input"` and `question` `"c1"`

#### Scenario: Question naming a plain comment
- **GIVEN** card `<id>` in `propose` has the claimed run `r1`, and the plain comment `c1`
- **WHEN** a client reports `needs-input` on `r1` with `"question": "c1"`
- **THEN** the response status is 400 and the run is still `claimed`

#### Scenario: Question with another outcome
- **GIVEN** card `<id>` in `propose` has the claimed run `r1`, and the question `c1`
- **WHEN** a client reports `done` on `r1` with `"question": "c1"`
- **THEN** the response status is 400 and the run is still `claimed`

### Requirement: Invalid report is refused without effect
A report SHALL answer 404 when the board has no card with that id or the card has no run with that id, and 400 when the body is not a JSON object, `actor` is missing or breaks its rules, `state` is missing or not one of `running`, `done`, `needs-input` and `failed`, or the body has a key other than `actor`, `state`, `note`, `cost_usd` and `question`. Nothing SHALL change.

#### Scenario: Claimed is not a report
- **GIVEN** card `<id>` in `propose` has run `r1`, on which `running` was reported
- **WHEN** a client reports `claimed` on `r1`
- **THEN** the response status is 400 and the run is still `running`

#### Scenario: Unknown run
- **GIVEN** card `<id>` in `propose` has the run `r1` only
- **WHEN** a client reports `done` on `r9`
- **THEN** the response status is 404 with a JSON `error` body and `r1` is still `claimed`

#### Scenario: Unknown key in a report
- **GIVEN** card `<id>` in `propose` has the claimed run `r1`
- **WHEN** a client reports `done` on `r1` with `"lane": "approve"`
- **THEN** the response status is 400 and the run is still `claimed`

### Requirement: Read a card's runs
`GET /api/v1/boards/<board>/cards/<id>/runs` SHALL answer 200 with `{"runs": [...]}`, every run of the card, newest first. `GET /api/v1/boards/<board>/cards/<id>/runs/<run>` SHALL answer 200 with that run. Either SHALL answer 404 for an unknown board, card or run, including a card on another board, and SHALL change nothing.

#### Scenario: Newest first
- **GIVEN** card `<id>` in `propose` had run `r1`, ended `failed`, was then moved to `inbox` and back to `propose`, and has the open run `r2`
- **WHEN** a client sends `GET /api/v1/boards/alpha/cards/<id>/runs`
- **THEN** the response status is 200 and `runs` holds exactly two runs, `r2` first and then `r1`, each with the eighteen keys of a run

#### Scenario: One run
- **GIVEN** card `<id>` in `propose` has the run `r1`, claimed through the API
- **WHEN** a client sends `GET /api/v1/boards/alpha/cards/<id>/runs/r1`
- **THEN** the response status is 200 and the body equals the claim's response

#### Scenario: Runs through another board
- **GIVEN** card `<b>` on board `beta` has a run, and board `alpha` exists
- **WHEN** a client sends `GET /api/v1/boards/alpha/cards/<b>/runs`, and then `GET /api/v1/boards/alpha/cards/<b>/runs/r1`
- **THEN** both responses are 404

### Requirement: Open runs of a board
`GET /api/v1/boards/<board>/open-runs` SHALL answer 200 with `{"runs": [...]}`, every open run of the board's cards, in ascending order of card number. An unknown board SHALL answer 404.

#### Scenario: Only open runs, by card
- **GIVEN** on `alpha`, the older card `<a>` in `propose` has the open run `r1`, the newer card `<c>` in `implement` has the open run `r2` (its `r1` ended `failed` in an earlier visit to `implement`), and card `<e>` in `propose` has only a run ended `failed`
- **WHEN** a client sends `GET /api/v1/boards/alpha/open-runs`
- **THEN** the response status is 200 and `runs` holds exactly two runs: `<a>`'s `r1`, then `<c>`'s `r2`

#### Scenario: Open runs of an unknown board
- **WHEN** a client sends `GET /api/v1/boards/nosuch/open-runs` and no board `nosuch` exists
- **THEN** the response status is 404

### Requirement: The card shows the run of its current visit
Every card object the API returns SHALL hold `run`: `null` when the card has no run with its current `lane_revision`, or else that run, open or ended, as an object with exactly `id`, `state`, `runner`, `claimed_by`, `claimed`, `started` and `ended`, equal to the run's. An agent is working on the card exactly when `run.state` is `claimed` or `running`.

#### Scenario: An agent is working on the card
- **GIVEN** board `build` was created with the `factory` example, and card `<b>` on it is in `propose` with run `r1`, claimed by `dispatcher`, on which `running` was reported
- **WHEN** a client sends `GET /api/v1/boards/build/cards`
- **THEN** the entry for `<b>` has `run` with exactly the keys `id`, `state`, `runner`, `claimed_by`, `claimed`, `started` and `ended`: `id` `"r1"`, `state` `"running"`, `runner` `"planner"`, `claimed_by` `"dispatcher"`, `claimed` and `started` equal to the run's, and `ended` `null`

#### Scenario: An ended attempt stays on the card for its visit
- **GIVEN** card `<id>` in `propose` has run `r1`, on which `failed` was reported
- **WHEN** a client sends `GET /api/v1/boards/alpha/cards/<id>`
- **THEN** `run` has `id` `"r1"`, `state` `"failed"`, `started` `null`, and `ended` equal to the run's `ended`

#### Scenario: Never tried in this visit
- **GIVEN** card `<id>` in `propose` has run `r1`, ended `failed`, and was then moved to `inbox` and back to `propose`
- **WHEN** a client sends `GET /api/v1/boards/alpha/cards?lane=propose`
- **THEN** the entry for `<id>` has `run` `null`

### Requirement: A move out of the lane ends the open run
A move that changes the lane of a card with an open run SHALL, in the same step, end that run as `failed` with `end_reason` `card-moved`, `ended_by` the move's actor and `ended` the move's time, writing the runs file first. If the card's file then cannot be written, the run SHALL stay ended, its `run.changed` SHALL be emitted, the move SHALL answer the error with the card left where it was, and the visit SHALL keep that run, so a claim in it is refused `run-exists`.

#### Scenario: The owner pulls a card back
- **GIVEN** card `<id>` in `propose` has run `r1`, on which `running` was reported
- **WHEN** a client moves `<id>` to `inbox` with actor `owner`, and then sends `GET /api/v1/boards/alpha/cards/<id>/runs/r1`
- **THEN** the move answers 200 with `lane` `"inbox"` and `run` `null`
- **AND** the run has `state` `"failed"`, `end_reason` `"card-moved"`, `ended_by` `"owner"` and `ended` equal to the moved card's `updated`

#### Scenario: A new visit is a new run
- **GIVEN** card `<id>` in `propose` had run `r1`, which ended `failed` with `end_reason` `card-moved` when the card was moved to `inbox`, and the card was then moved back to `propose`, so its `lane_revision` is 4
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards/<id>/runs` with `{"actor": "dispatcher", "lane_revision": 4}`
- **THEN** the response status is 201 with `id` `"r2"`, and `r1` still has `state` `"failed"`

### Requirement: A move within the lane keeps the run
A move to the card's current lane SHALL NOT change its runs.

#### Scenario: A move within the lane keeps the run
- **GIVEN** card `<id>` in `propose` has the claimed run `r1`
- **WHEN** a client moves `<id>` to `propose`
- **THEN** the response status is 200 and the run is still `claimed`

### Requirement: Another attempt in a new visit
A card that has left an `agent` lane and entered it again SHALL be claimable in that new visit, whatever runs it had in earlier visits, and the claim SHALL get the next run id. The way out and back is the board's workflow's: on the `factory` example, the `failed` outcome leads to `needs-input`, and the owner's move to `"@previous"` leads back.

#### Scenario: A failed attempt tried again on the factory example
- **GIVEN** board `build` was created with the `factory` example of the `board-workflows` spec, and card `<b>` was created on it by `owner` and moved to `propose` by `owner`, so its `lane_revision` is 2
- **WHEN** a client sends, each after the previous response:
  1. `POST /api/v1/boards/build/cards/<b>/runs` with `{"actor": "dispatcher", "lane_revision": 2}`;
  2. `POST /api/v1/boards/build/cards/<b>/runs/r1/report` with `{"actor": "dispatcher", "state": "failed"}`;
  3. `GET /api/v1/boards/build/workflow`;
  4. `POST /api/v1/boards/build/cards/<b>/move` with `{"lane": <the workflow's outcomes.propose.failed>, "actor": "dispatcher", "lane_revision": 2}`;
  5. `POST /api/v1/boards/build/cards/<b>/move` with `{"lane": "propose", "actor": "owner"}`;
  6. `POST /api/v1/boards/build/cards/<b>/runs` with `{"actor": "dispatcher", "lane_revision": 4}`
- **THEN** the claim answers 201 with `id` `"r1"`, the report 200 with `state` `"failed"`, and the workflow's `outcomes.propose.failed` is `"needs-input"`
- **AND** the first move answers 200 with `lane` `"needs-input"`, `lane_revision` 3, `previous_lane` `"propose"` and `run` `null`, and the second 200 with `lane` `"propose"`, `lane_revision` 4 and `run` `null`
- **AND** the last claim answers 201 with `id` `"r2"` and `lane_revision` 4, and `r1` still has `state` `"failed"`

### Requirement: Other writes leave runs alone
An edit of a card, a comment on it, and a replacement of its board's workflow SHALL NOT change its runs, also when they change the lane's kind, skill or runner. A run left open in a lane that is no longer of kind `agent` SHALL stay open, SHALL be marked running and reported as before, and SHALL stay the card's `run`.

#### Scenario: Workflow replaced under an open run
- **GIVEN** card `<id>` in `propose` on `alpha` has run `r1`, on which `running` was reported
- **WHEN** a client replaces the workflow of `alpha` with the `factory` example with actor `owner`, and then edits the card's title
- **THEN** both answer 200, `GET /api/v1/boards/alpha/cards/<id>/runs/r1` still has `state` `"running"`, and the card's `run` still has `id` `"r1"`

#### Scenario: An agent lane turned into a queue under an open run
- **GIVEN** card `<id>` in `propose` on `alpha` has the claimed run `r1`
- **WHEN** a client replaces the workflow of `alpha` with the default workflow in which the lane `propose` has `kind` `"queue"`, with actor `owner`; reads `GET /api/v1/boards/alpha/cards/<id>`; reports `running` on `r1`; and then reports `done` on `r1`
- **THEN** the replacement answers 200, the card read shows `lane` `"propose"` and `run` with `id` `"r1"` and `state` `"claimed"`, the first report answers 200 with `state` `"running"` and the second 200 with `state` `"done"`
- **AND** `GET /api/v1/boards/alpha/cards/<id>` then shows `lane` `"propose"` and `run` with `id` `"r1"` and `state` `"done"`

### Requirement: Runs do not time out
The server SHALL NOT end a run, or change it in any way, because of how long it has been open. Only a report or a move that changes the card's lane SHALL end a run.

#### Scenario: A run left alone stays open
- **GIVEN** card `<id>` in `propose` has the claimed run `r1`
- **WHEN** 10 seconds pass with no request
- **THEN** `GET /api/v1/boards/alpha/cards/<id>/runs/r1` answers the same run as the claim did
