# Spec Delta

## ADDED Requirements

### Requirement: Outcomes
A workflow MAY name, for each lane of kind `agent`, the lane a card goes to after each outcome of a run (the `card-runs` spec). `outcomes` SHALL be an object whose keys are slugs of `agent` lanes of the workflow, each value an object with exactly `done`, `needs-input` and `failed`, each a lane slug or `null`. A lane the workflow names no outcomes for SHALL NOT appear in it.

#### Scenario: Outcomes are returned as given
- **WHEN** a client creates board `build` with the `factory` example in which `outcomes` is `{"propose": {"done": "approve", "needs-input": "needs-input"}, "implement": {"done": "verify", "needs-input": "needs-input", "failed": "needs-input"}}`
- **THEN** the response status is 201
- **AND** `GET /api/v1/boards/build/workflow` has `outcomes` `{"propose": {"done": "approve", "needs-input": "needs-input", "failed": null}, "implement": {"done": "verify", "needs-input": "needs-input", "failed": "needs-input"}}`

#### Scenario: Outcomes for a lane that is not an agent lane
- **WHEN** a client creates board `build` with the `factory` example in which `outcomes` is `{"approve": {"done": "implement"}}`
- **THEN** the response status is 400, `error` contains `outcomes.approve`, and `GET /api/v1/boards` lists no board `build`

#### Scenario: Unknown outcome name
- **WHEN** a client creates board `build` with the `factory` example in which `outcomes` is `{"propose": {"finished": "approve"}}`
- **THEN** the response status is 400 and `GET /api/v1/boards` lists no board `build`

### Requirement: Outcomes of the example workflows
The `factory` example SHALL have the `outcomes` `{"propose": {"done": "approve", "needs-input": "needs-input", "failed": "needs-input"}, "implement": {"done": "verify", "needs-input": "needs-input", "failed": "needs-input"}}`, in its shipped file and wherever a spec says "the `factory` example", and its lanes, transitions and actors SHALL be as before. The `document-review` example SHALL have none.

#### Scenario: The factory example's outcomes read back
- **WHEN** a client creates board `build` with the `factory` example and sends `GET /api/v1/boards/build/workflow`
- **THEN** `outcomes` is exactly `{"propose": {"done": "approve", "needs-input": "needs-input", "failed": "needs-input"}, "implement": {"done": "verify", "needs-input": "needs-input", "failed": "needs-input"}}`

#### Scenario: The document review names no outcomes
- **WHEN** a client creates board `docs` with the `document-review` example and sends `GET /api/v1/boards/docs/workflow`
- **THEN** `outcomes` is exactly `{}`

#### Scenario: The shipped factory file holds the outcomes
- **WHEN** a checker reads `examples/workflows/factory.yaml` from the repository as YAML
- **THEN** it is a mapping whose `outcomes` is a mapping with exactly the keys `propose` and `implement`, `propose` holding exactly `done: approve`, `needs-input: needs-input` and `failed: needs-input`, and `implement` exactly `done: verify`, `needs-input: needs-input` and `failed: needs-input`

### Requirement: Outcome targets
Each outcome's target SHALL be a lane of the workflow other than the agent lane itself, and a move from the agent lane to it SHALL be one the workflow's transitions allow an actor of kind `dispatcher` (a transition whose `from` is that lane or `"*"`, whose `to` is the target or `"*"`, and whose `by` holds `dispatcher`). Otherwise the definition SHALL be refused with 400, naming the outcome's path.

#### Scenario: Target the dispatcher may not move to
- **WHEN** a client creates board `build` with the `factory` example in which `outcomes` is `{"propose": {"done": "implement"}}`, a move from `propose` that no transition allows
- **THEN** the response status is 400, `error` contains `outcomes.propose.done`, and `GET /api/v1/boards` lists no board `build`

#### Scenario: Target that is not a lane
- **WHEN** a client creates board `docs` with the `document-review` example plus `"outcomes": {"revising": {"done": "published"}}`
- **THEN** the response status is 400 and `GET /api/v1/boards` lists no board `docs`

#### Scenario: Outcomes of the document review
- **WHEN** a client creates board `docs` with the `document-review` example plus `"outcomes": {"revising": {"done": "awaiting-decision"}}`
- **THEN** the response status is 201

### Requirement: The server does not act on outcomes
The server SHALL store and return a workflow's outcomes and SHALL NOT move a card, or refuse or allow any move, because of them. A replacement that changes or removes outcomes SHALL NOT change any run.

#### Scenario: Outcomes stay data
- **GIVEN** board `build` was created with the `factory` example, whose `outcomes.propose.done` is `approve`, and card `<b>` on it is in `propose` with the open run `r1`
- **WHEN** a client reports `done` on `r1` and then moves `<b>` to `needs-input` with actor `dispatcher`
- **THEN** the report answers 200 with the card still in `propose`, and the move answers 200 with `lane` `"needs-input"`

### Requirement: Outcomes in the workflow file
A workflow file SHALL hold a workflow's outcomes under the top-level key `outcomes` in the request form, and none when the workflow has no outcomes. A file's outcomes SHALL be read at start like any other part of the definition.

#### Scenario: Outcomes survive a restart
- **GIVEN** board `build` was created with the `factory` example, its workflow was read with `GET`, and the server was then stopped
- **WHEN** the server is started again on the same data directory and a client sends `GET /api/v1/boards/build/workflow`
- **THEN** the body equals the one read before the stop, and `boards/build/workflow.yaml` parses as YAML to a mapping with the key `outcomes`

#### Scenario: Invalid outcomes in a file stop the start
- **GIVEN** the server is stopped, board `build` was created with the `factory` example, and `boards/build/workflow.yaml` has been edited so that `outcomes` also holds `approve: {done: implement}`
- **WHEN** the server is started on that data directory
- **THEN** the process exits with a non-zero status without listening, and its standard error contains `workflow.yaml`

## MODIFIED Requirements

### Requirement: Workflow definition shape
A workflow definition returned by the API SHALL be a JSON object with exactly the keys `start`, `lanes`, `transitions`, `actors` and `outcomes`. `lanes` SHALL list the lanes in board order, each an object with exactly `slug`, `name`, `kind`, `display`, `skill` and `runner`. Each transition SHALL be an object with exactly `from`, `to` and `by`. `actors` SHALL be an object with exactly `owner` and `dispatcher`, each a list of strings. `outcomes` SHALL be as "Outcomes" says.

#### Scenario: Keys of a returned definition
- **GIVEN** board `docs` was created with the `document-review` example
- **WHEN** a client sends `GET /api/v1/boards/docs/workflow`
- **THEN** the body has exactly the keys `start`, `lanes`, `transitions`, `actors` and `outcomes`; every lane has exactly the keys `slug`, `name`, `kind`, `display`, `skill` and `runner`; every transition has exactly `from`, `to` and `by`; `actors` has exactly `owner` and `dispatcher`; and `outcomes` is `{}`

### Requirement: Definitions in a request
A definition in a request SHALL have the form returned by the API, except that `actors`, either of its lists, `outcomes`, each outcome, and a lane's `display`, `skill` and `runner` MAY be left out or given as `null`: `display` then is `column`, `skill` and `runner` are unset, a missing list holds no names, and a missing outcome is unset. A key the definition does not have, at any level, SHALL be refused whatever its value.

#### Scenario: Left-out keys are filled in
- **WHEN** a client creates board `small` with the workflow `{"start": "todo", "lanes": [{"slug": "todo", "name": "To do", "kind": "queue"}, {"slug": "done", "name": "Done", "kind": "done"}], "transitions": [{"from": "todo", "to": "done", "by": ["owner"]}]}`
- **THEN** the response status is 201
- **AND** `GET /api/v1/boards/small/workflow` answers `{"start": "todo", "lanes": [{"slug": "todo", "name": "To do", "kind": "queue", "display": "column", "skill": null, "runner": null}, {"slug": "done", "name": "Done", "kind": "done", "display": "column", "skill": null, "runner": null}], "transitions": [{"from": "todo", "to": "done", "by": ["owner"]}], "actors": {"owner": [], "dispatcher": []}, "outcomes": {}}`

#### Scenario: Unknown key in a definition
- **WHEN** a client creates board `docs` with the `document-review` example plus the top-level key `aging` with the value `{}`
- **THEN** the response status is 400 and `GET /api/v1/boards` lists no board `docs`

#### Scenario: Unknown key in a lane
- **WHEN** a client creates board `docs` with the `document-review` example in which the lane `drafted` has the extra key `color` with the value `null`
- **THEN** the response status is 400 and `GET /api/v1/boards` lists no board `docs`

#### Scenario: Null outcomes are left out
- **WHEN** a client creates board `docs` with the `document-review` example plus `"outcomes": {"revising": {"done": "awaiting-decision", "failed": null}}`
- **THEN** the response status is 201 and `GET /api/v1/boards/docs/workflow` has `outcomes` `{"revising": {"done": "awaiting-decision", "needs-input": null, "failed": null}}`

### Requirement: The default workflow
A board never given a workflow SHALL have the default workflow: start `inbox`; the lanes `inbox`, `propose`, `approve`, `implement`, `verify`, `needs-input` and `archive`, in that order, with the kinds queue, agent, gate, agent, gate, gate and done; `display` `rail` for `archive` and `column` for the others; no skill or runner; one transition from every lane to every lane by all three kinds; owner `owner`, dispatcher `dispatcher`; no outcomes.

#### Scenario: Default workflow in full
- **GIVEN** a client created board `alpha` without a workflow
- **WHEN** the client sends `GET /api/v1/boards/alpha/workflow`
- **THEN** the response status is 200 and the body is `{"start": "inbox", "lanes": [{"slug": "inbox", "name": "Inbox", "kind": "queue", "display": "column", "skill": null, "runner": null}, {"slug": "propose", "name": "Propose", "kind": "agent", "display": "column", "skill": null, "runner": null}, {"slug": "approve", "name": "Approve", "kind": "gate", "display": "column", "skill": null, "runner": null}, {"slug": "implement", "name": "Implement", "kind": "agent", "display": "column", "skill": null, "runner": null}, {"slug": "verify", "name": "Verify", "kind": "gate", "display": "column", "skill": null, "runner": null}, {"slug": "needs-input", "name": "Needs input", "kind": "gate", "display": "column", "skill": null, "runner": null}, {"slug": "archive", "name": "Archive", "kind": "done", "display": "rail", "skill": null, "runner": null}], "transitions": [{"from": "*", "to": "*", "by": ["owner", "dispatcher", "agent"]}], "actors": {"owner": ["owner"], "dispatcher": ["dispatcher"]}, "outcomes": {}}`

#### Scenario: Any actor makes any move on a default board
- **GIVEN** card `<id>` on board `alpha`, which has the default workflow, is in `archive`
- **WHEN** a client moves `<id>` to `inbox` with actor `agent:anything`
- **THEN** the response status is 200 with `lane` `"inbox"`
