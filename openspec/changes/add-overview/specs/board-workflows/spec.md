# Spec Delta

## ADDED Requirements

### Requirement: Aging limits
A workflow MAY name, per lane, how long a card may stay in it before it counts as stuck (`stuck_after`), and, for an `agent` lane, how long a run may stay open in it (`run_stuck_after`), as the `overview` spec uses them. `aging` SHALL be an object whose keys are lane slugs of the workflow, each value an object with exactly `stuck_after` and `run_stuck_after`, each a duration or `null`. A lane with neither set SHALL NOT appear in it.

#### Scenario: Limits are returned as given
- **WHEN** a client creates board `build` with the `factory` example plus `"aging": {"approve": {"stuck_after": "2d"}, "implement": {"stuck_after": "3d", "run_stuck_after": "4h"}}`
- **THEN** the response status is 201
- **AND** `GET /api/v1/boards/build/workflow` has `aging` `{"approve": {"stuck_after": "2d", "run_stuck_after": null}, "implement": {"stuck_after": "3d", "run_stuck_after": "4h"}}`

#### Scenario: A lane with no limit set is left out
- **WHEN** a client creates board `build` with the `factory` example plus `"aging": {"approve": {"stuck_after": "2d"}, "verify": {"stuck_after": null}}`
- **THEN** the response status is 201 and `GET /api/v1/boards/build/workflow` has `aging` `{"approve": {"stuck_after": "2d", "run_stuck_after": null}}`

#### Scenario: Limits for a lane that does not exist
- **WHEN** a client creates board `build` with the `factory` example plus `"aging": {"review": {"stuck_after": "2d"}}`
- **THEN** the response status is 400, `error` contains `aging.review`, and `GET /api/v1/boards` lists no board `build`

#### Scenario: Unknown key in a limit
- **WHEN** a client creates board `build` with the `factory` example plus `"aging": {"approve": {"nudge_after": "2d"}}`
- **THEN** the response status is 400 and `GET /api/v1/boards` lists no board `build`

### Requirement: Aging durations
A duration SHALL be a string of a whole number from 1, without leading zeros, followed by one unit: `m` for minutes, `h` for hours or `d` for days, and SHALL be at most 365 days (`525600m`, `8760h`, `365d`). It SHALL be returned exactly as given. Any other value SHALL be refused with 400, naming its path.

#### Scenario: Shortest and longest durations
- **WHEN** a client creates board `build` with the `factory` example plus `"aging": {"approve": {"stuck_after": "1m"}, "verify": {"stuck_after": "525600m"}, "needs-input": {"stuck_after": "365d"}, "implement": {"run_stuck_after": "8760h"}}`
- **THEN** the response status is 201 and `GET /api/v1/boards/build/workflow` returns each duration exactly as given

#### Scenario: Durations that are refused
- **WHEN** a client creates board `build` with the `factory` example plus `"aging": {"approve": {"stuck_after": D}}`, once for each `D` of `"0d"`, `"02d"`, `"366d"`, `"8761h"`, `"525601m"`, `"2D"`, `"2 d"`, `"1.5d"`, `"2w"`, `"d"`, `""`, `"P2D"` and `2`
- **THEN** each response status is 400, each `error` contains `aging.approve.stuck_after`, and `GET /api/v1/boards` lists no board `build`

### Requirement: Which lanes may age
`stuck_after` SHALL NOT be set for a lane of kind `done`, and `run_stuck_after` SHALL be set only for a lane of kind `agent`. A definition that breaks this SHALL be refused with 400, naming the limit's path.

#### Scenario: A done lane does not age
- **WHEN** a client creates board `build` with the `factory` example plus `"aging": {"archive": {"stuck_after": "30d"}}`
- **THEN** the response status is 400, `error` contains `aging.archive.stuck_after`, and `GET /api/v1/boards` lists no board `build`

#### Scenario: A run limit outside an agent lane
- **WHEN** a client creates board `build` with the `factory` example plus `"aging": {"approve": {"run_stuck_after": "4h"}}`
- **THEN** the response status is 400, `error` contains `aging.approve.run_stuck_after`, and `GET /api/v1/boards` lists no board `build`

#### Scenario: Limits on every other kind
- **WHEN** a client creates board `docs` with the `document-review` example plus `"aging": {"drafted": {"stuck_after": "14d"}, "open-for-comment": {"stuck_after": "5d"}, "revising": {"stuck_after": "2d", "run_stuck_after": "6h"}, "awaiting-decision": {"stuck_after": "2d"}}`
- **THEN** the response status is 201

### Requirement: Aging limits in the workflow file
A workflow file SHALL hold a workflow's aging limits under the top-level key `aging` in the request form, each duration quoted, and none when the workflow has no limits. A file's limits SHALL be read at start like any other part of the definition, and an invalid one SHALL stop the start as "Invalid workflow data stops the start" says.

#### Scenario: Limits survive a restart
- **GIVEN** board `build` was created with the `factory` example plus `"aging": {"approve": {"stuck_after": "2d"}}`, its workflow was read with `GET`, and the server was then stopped
- **WHEN** the server is started again on the same data directory and a client sends `GET /api/v1/boards/build/workflow`
- **THEN** the body equals the one read before the stop, `boards/build/workflow.yaml` parses as YAML to a mapping with the key `aging`, and the scalar `2d` in it is quoted

#### Scenario: No block without limits
- **WHEN** a client creates board `docs` with the `document-review` example
- **THEN** `boards/docs/workflow.yaml` parses as YAML to a mapping without the key `aging`

#### Scenario: Unquoted duration in a hand-written file
- **GIVEN** the server is stopped and `boards/build/workflow.yaml` has been edited to add the lines `aging:`, `  approve:` and `    stuck_after: 2d`, with `2d` unquoted
- **WHEN** the server is started on that data directory
- **THEN** the process exits with a non-zero status without listening, its standard error contains `workflow.yaml`, and every file in the data directory is byte-for-byte unchanged

#### Scenario: Invalid limit in a file stops the start
- **GIVEN** the server is stopped and `boards/build/workflow.yaml` has been edited to add `aging: {archive: {stuck_after: "30d"}}`
- **WHEN** the server is started on that data directory
- **THEN** the process exits with a non-zero status without listening, and its standard error contains `workflow.yaml`

### Requirement: The server does not act on aging limits
The server SHALL use aging limits only in the overview (the `overview` spec). It SHALL NOT move a card, end or change a run, refuse or allow any request, or emit any event because of them. A replacement that adds, changes or removes limits SHALL change no card file and no run.

#### Scenario: Past a limit, nothing happens
- **GIVEN** board `build2` was created with the `factory` example plus `"aging": {"approve": {"stuck_after": "1m"}, "propose": {"run_stuck_after": "1m"}}`, card `<a>` on it is in `approve`, card `<p>` on it is in `propose` with an open claim `r1`, and a subscriber is connected to the stream
- **WHEN** 65 seconds pass with no request, and a client then moves `<a>` to `implement` with actor `owner`
- **THEN** the subscriber received no event during the 65 seconds, `<p>`'s `r1` still has `state` `"claimed"`, and the move answers 200 with `lane` `"implement"`

#### Scenario: Replacing limits leaves cards alone
- **GIVEN** board `build` was created with the `factory` example and has cards in `approve` and `propose`, one with an open run
- **WHEN** a client replaces its workflow with the `factory` example plus `"aging": {"approve": {"stuck_after": "2d"}}`
- **THEN** the response status is 200, every card file and runs file is byte-for-byte unchanged, and the open run is unchanged

## MODIFIED Requirements

### Requirement: Workflow definition shape
A workflow definition returned by the API SHALL be a JSON object with exactly the keys `start`, `lanes`, `transitions`, `actors`, `outcomes` and `aging`. `lanes` SHALL list the lanes in board order, each an object with exactly `slug`, `name`, `kind`, `display`, `skill` and `runner`. Each transition SHALL be an object with exactly `from`, `to` and `by`. `actors` SHALL be an object with exactly `owner` and `dispatcher`, each a list of strings. `outcomes` and `aging` SHALL be as "Outcomes" and "Aging limits" say.

#### Scenario: Keys of a returned definition
- **GIVEN** board `docs` was created with the `document-review` example
- **WHEN** a client sends `GET /api/v1/boards/docs/workflow`
- **THEN** the body has exactly the keys `start`, `lanes`, `transitions`, `actors`, `outcomes` and `aging`; every lane has exactly the keys `slug`, `name`, `kind`, `display`, `skill` and `runner`; every transition has exactly `from`, `to` and `by`; `actors` has exactly `owner` and `dispatcher`; `outcomes` is `{}`; and `aging` is `{}`

### Requirement: Definitions in a request
A definition in a request SHALL have the form returned by the API, except that `actors`, either of its lists, `outcomes`, each outcome, `aging`, each aging limit, and a lane's `display`, `skill` and `runner` MAY be left out or given as `null`: `display` then is `column`, `skill` and `runner` are unset, a missing list holds no names, and a missing outcome or limit is unset. A key the definition does not have, at any level, SHALL be refused whatever its value.

#### Scenario: Left-out keys are filled in
- **WHEN** a client creates board `small` with the workflow `{"start": "todo", "lanes": [{"slug": "todo", "name": "To do", "kind": "queue"}, {"slug": "done", "name": "Done", "kind": "done"}], "transitions": [{"from": "todo", "to": "done", "by": ["owner"]}]}`
- **THEN** the response status is 201
- **AND** `GET /api/v1/boards/small/workflow` answers `{"start": "todo", "lanes": [{"slug": "todo", "name": "To do", "kind": "queue", "display": "column", "skill": null, "runner": null}, {"slug": "done", "name": "Done", "kind": "done", "display": "column", "skill": null, "runner": null}], "transitions": [{"from": "todo", "to": "done", "by": ["owner"]}], "actors": {"owner": [], "dispatcher": []}, "outcomes": {}, "aging": {}}`

#### Scenario: Unknown key in a definition
- **WHEN** a client creates board `docs` with the `document-review` example plus the top-level key `nudges` with the value `{}`
- **THEN** the response status is 400 and `GET /api/v1/boards` lists no board `docs`

#### Scenario: Unknown key in a lane
- **WHEN** a client creates board `docs` with the `document-review` example in which the lane `drafted` has the extra key `color` with the value `null`
- **THEN** the response status is 400 and `GET /api/v1/boards` lists no board `docs`

#### Scenario: Null outcomes are left out
- **WHEN** a client creates board `docs` with the `document-review` example plus `"outcomes": {"revising": {"done": "awaiting-decision", "failed": null}}`
- **THEN** the response status is 201 and `GET /api/v1/boards/docs/workflow` has `outcomes` `{"revising": {"done": "awaiting-decision", "needs-input": null, "failed": null}}`

#### Scenario: Null aging is no aging
- **WHEN** a client creates board `docs` with the `document-review` example plus `"aging": null`
- **THEN** the response status is 201 and `GET /api/v1/boards/docs/workflow` has `aging` `{}`

### Requirement: The default workflow
A board never given a workflow SHALL have the default workflow: start `inbox`; the lanes `inbox`, `propose`, `approve`, `implement`, `verify`, `needs-input` and `archive`, in that order, with the kinds queue, agent, gate, agent, gate, gate and done; `display` `rail` for `archive` and `column` for the others; no skill or runner; one transition from every lane to every lane by all three kinds; owner `owner`, dispatcher `dispatcher`; no outcomes; no aging limits.

#### Scenario: Default workflow in full
- **GIVEN** a client created board `alpha` without a workflow
- **WHEN** the client sends `GET /api/v1/boards/alpha/workflow`
- **THEN** the response status is 200 and the body is `{"start": "inbox", "lanes": [{"slug": "inbox", "name": "Inbox", "kind": "queue", "display": "column", "skill": null, "runner": null}, {"slug": "propose", "name": "Propose", "kind": "agent", "display": "column", "skill": null, "runner": null}, {"slug": "approve", "name": "Approve", "kind": "gate", "display": "column", "skill": null, "runner": null}, {"slug": "implement", "name": "Implement", "kind": "agent", "display": "column", "skill": null, "runner": null}, {"slug": "verify", "name": "Verify", "kind": "gate", "display": "column", "skill": null, "runner": null}, {"slug": "needs-input", "name": "Needs input", "kind": "gate", "display": "column", "skill": null, "runner": null}, {"slug": "archive", "name": "Archive", "kind": "done", "display": "rail", "skill": null, "runner": null}], "transitions": [{"from": "*", "to": "*", "by": ["owner", "dispatcher", "agent"]}], "actors": {"owner": ["owner"], "dispatcher": ["dispatcher"]}, "outcomes": {}, "aging": {}}`

#### Scenario: Any actor makes any move on a default board
- **GIVEN** card `<id>` on board `alpha`, which has the default workflow, is in `archive`
- **WHEN** a client moves `<id>` to `inbox` with actor `agent:anything`
- **THEN** the response status is 200 with `lane` `"inbox"`
