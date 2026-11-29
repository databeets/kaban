# board-workflows Specification

## Purpose

Gives each board its own workflow: its lanes in order with their kinds and display hints, the lane new cards start in, the moves allowed between lanes and which kind of actor may make each, so the server enforces one board's rules without building any lanes in. A board never given a workflow keeps today's seven lanes, with every move allowed.

## Requirements

### Requirement: Every board has one workflow
Every board SHALL have exactly one workflow: the one given when it was created or by its last replacement, or the default workflow if it was never given one. `GET /api/v1/boards/<key>/workflow` SHALL answer 200 with the board's workflow definition and change nothing. For a key that names no board it SHALL answer 404.

#### Scenario: Read a board's own workflow
- **GIVEN** a client created board `docs` with the `document-review` example
- **WHEN** the client sends `GET /api/v1/boards/docs/workflow`
- **THEN** the response status is 200, `start` is `"drafted"`, and the `slug` values of `lanes`, in order, are `drafted`, `open-for-comment`, `revising`, `awaiting-decision`, `decided`

#### Scenario: Workflow of an unknown board
- **WHEN** a client sends `GET /api/v1/boards/nosuch/workflow` and no board `nosuch` exists
- **THEN** the response status is 404 with a JSON `error` body

### Requirement: Example workflows
The example workflows `document-review` and `factory`, written out in full in this change's `design.md` ("Example workflows") and shipped as `examples/workflows/document-review.yaml` and `examples/workflows/factory.yaml`, SHALL be accepted as definitions. In this spec, "created with the `factory` example" means the create request's `workflow` is that file's content as JSON, and "the example in which ..." means that content with the stated change.

#### Scenario: Both examples are accepted
- **WHEN** a client creates board `docs` with the `document-review` example and board `build` with the `factory` example, each with actor `owner`
- **THEN** both responses are 201, each body has exactly the keys `key`, `name` and `created`, and `GET /api/v1/boards` lists both boards

### Requirement: Workflow definition shape
A workflow definition returned by the API SHALL be a JSON object with exactly the keys `start`, `lanes`, `transitions`, `actors`, `outcomes` and `aging`. `lanes` SHALL list the lanes in board order, each an object with exactly `slug`, `name`, `kind`, `display`, `skill` and `runner`. Each transition SHALL have exactly `from`, `to` and `by`. `actors` SHALL have exactly `owner` and `dispatcher`, each a list of strings. `outcomes` and `aging` SHALL be as "Outcomes" and "Aging limits" say.

#### Scenario: Keys of a returned definition
- **GIVEN** board `docs` was created with the `document-review` example
- **WHEN** a client sends `GET /api/v1/boards/docs/workflow`
- **THEN** the body has exactly the keys `start`, `lanes`, `transitions`, `actors`, `outcomes` and `aging`; every lane has exactly the keys `slug`, `name`, `kind`, `display`, `skill` and `runner`; every transition has exactly `from`, `to` and `by`; `actors` has exactly `owner` and `dispatcher`; `outcomes` is `{}`; and `aging` is `{}`

### Requirement: Lane fields
Each lane SHALL have a `slug`, a `name` (a non-empty single-line string of at most 40 code points, for people), a `kind` (`queue`, `agent`, `gate`, `waiting` or `done`) and a `display` hint (`column`, or `rail`: show the lane as a closed rail with its card count). `skill` and `runner` SHALL each be a non-empty single-line string of at most 100 code points, or `null`. The server SHALL store and return them and SHALL NOT interpret them.

#### Scenario: Lane fields are returned as given
- **GIVEN** board `docs` was created with the `document-review` example
- **WHEN** a client sends `GET /api/v1/boards/docs/workflow`
- **THEN** the lane `revising` is `{"slug": "revising", "name": "Revising", "kind": "agent", "display": "column", "skill": "revise-document", "runner": "writer"}`
- **AND** the lane `decided` has `kind` `"done"`, `display` `"rail"`, `skill` `null` and `runner` `null`

#### Scenario: Display hints of the factory example
- **GIVEN** board `build` was created with the `factory` example
- **WHEN** a client sends `GET /api/v1/boards/build/workflow`
- **THEN** the first lane is `backlog` with `kind` `"queue"` and `display` `"rail"`, the second is `inbox`, the last is `archive` with `kind` `"done"` and `display` `"rail"`, and every other lane has `display` `"column"`

#### Scenario: Unknown lane kind is refused
- **WHEN** a client creates board `docs` with the `document-review` example in which the lane `revising` has `kind` `"robot"`
- **THEN** the response status is 400 with a JSON `error` body
- **AND** `GET /api/v1/boards` lists no board `docs` and the data directory has no `boards/docs/` folder

#### Scenario: Lane name too long
- **WHEN** a client creates board `docs` with the `document-review` example in which the lane `drafted` has a `name` of 41 code points
- **THEN** the response status is 400 and `GET /api/v1/boards` lists no board `docs`

#### Scenario: Lengths are counted in code points
- **WHEN** a client creates board `docs` with the `document-review` example in which the lane `drafted` has a `name` of 40 copies of the character U+1F600 (160 bytes in UTF-8) and the lane `revising` a `skill` of 100 copies of U+00E9
- **THEN** the response status is 201 and `GET /api/v1/boards/docs/workflow` returns that name and that skill unchanged

#### Scenario: Unknown display hint is refused
- **WHEN** a client creates board `docs` with the `document-review` example in which the lane `decided` has `display` `"hidden"`
- **THEN** the response status is 400 and `GET /api/v1/boards` lists no board `docs`

### Requirement: Lane slugs
A lane slug SHALL match `^[a-z][a-z0-9]*(-[a-z0-9]+)*$` and be 2 to 30 code points long: a lowercase letter, then lowercase letters and digits, in words joined by single hyphens. The slug `updated` SHALL NOT be used. Slugs SHALL be unique within a workflow, and a workflow SHALL have 2 to 20 lanes.

#### Scenario: Slug with an underscore
- **WHEN** a client creates board `docs` with the `document-review` example in which the lane `drafted` has the slug `first_draft`, also in `start` and in its transition
- **THEN** the response status is 400 and `GET /api/v1/boards` lists no board `docs`

#### Scenario: Reserved slug
- **WHEN** a client creates board `docs` with the `document-review` example in which the lane `drafted` has the slug `updated`, also in `start` and in its transition
- **THEN** the response status is 400 and `GET /api/v1/boards` lists no board `docs`

#### Scenario: Duplicate slugs
- **WHEN** a client creates board `docs` with the `document-review` example with one more lane at the end of `lanes`, `{"slug": "drafted", "name": "Drafted again", "kind": "queue"}`, and nothing else changed
- **THEN** the response status is 400 and `GET /api/v1/boards` lists no board `docs`

#### Scenario: Longest slug and most lanes are accepted
- **WHEN** a client creates board `wide` with a workflow of 20 lanes, the first with a slug of 30 code points and `kind` `"queue"`, the last of `kind` `"done"`, `start` naming the first, and one transition from the first to the last by `owner`
- **THEN** the response status is 201

#### Scenario: Too many lanes
- **WHEN** a client creates board `wide` with the workflow of the scenario above plus a 21st lane
- **THEN** the response status is 400 and `GET /api/v1/boards` lists no board `wide`

### Requirement: Start lane and done lane
`start` SHALL name a lane of the workflow whose kind is not `done`; it is the lane a new card is created in. A workflow SHALL have at least one lane of kind `done`.

#### Scenario: No done lane
- **WHEN** a client creates board `docs` with the `document-review` example in which the lane `decided` has `kind` `"queue"`
- **THEN** the response status is 400 and `GET /api/v1/boards` lists no board `docs`

#### Scenario: Start names a missing lane
- **WHEN** a client creates board `docs` with the `document-review` example with `start` `"inbox"`
- **THEN** the response status is 400 and `GET /api/v1/boards` lists no board `docs`

#### Scenario: Start is a done lane
- **WHEN** a client creates board `docs` with the `document-review` example with `start` `"decided"`
- **THEN** the response status is 400 and `GET /api/v1/boards` lists no board `docs`

### Requirement: Transitions
Each transition SHALL have `from` (a lane slug of the workflow, or `"*"` for every lane), `to` (a lane slug, `"*"` for every lane, or `"@previous"` for the lane the card was in before its current one) and `by` (a non-empty list of distinct actor kinds: `owner`, `dispatcher`, `agent`). `from` and `to` SHALL NOT be the same slug, no two transitions SHALL have the same `from` and `to`, and there SHALL be at most 200.

#### Scenario: Transition to a missing lane
- **WHEN** a client creates board `docs` with the `document-review` example plus a transition from `drafted` to `published` by `owner`
- **THEN** the response status is 400 and `GET /api/v1/boards` lists no board `docs`

#### Scenario: Unknown actor kind
- **WHEN** a client creates board `docs` with the `document-review` example in which the transition from `drafted` to `open-for-comment` has `by` `["reviewer"]`
- **THEN** the response status is 400 and `GET /api/v1/boards` lists no board `docs`

#### Scenario: Transition to its own lane
- **WHEN** a client creates board `docs` with the `document-review` example plus a transition from `drafted` to `drafted` by `owner`
- **THEN** the response status is 400 and `GET /api/v1/boards` lists no board `docs`

#### Scenario: Previous lane as a source
- **WHEN** a client creates board `docs` with the `document-review` example plus a transition from `"@previous"` to `decided` by `owner`
- **THEN** the response status is 400 and `GET /api/v1/boards` lists no board `docs`

#### Scenario: Repeated transition
- **WHEN** a client creates board `docs` with the `document-review` example plus a second transition from `drafted` to `open-for-comment` by `dispatcher`
- **THEN** the response status is 400 and `GET /api/v1/boards` lists no board `docs`

### Requirement: Actor kinds
`actors` SHALL list, for `owner` and for `dispatcher`, the actor names that count as that kind: at most 50 each, each following the rules for `actor` and at most 100 code points long, and no name twice in the workflow. The actor of a request (with identity on, the token's actor, see `actor-identity`; otherwise its `actor`) SHALL count as the kind whose list holds exactly that name, letter case included, and as `agent` when neither does. With identity off this guards against mistakes only.

#### Scenario: An unlisted name counts as an agent
- **GIVEN** board `docs` was created with the `document-review` example and card `<id>` is in `drafted`
- **WHEN** a client moves `<id>` to `open-for-comment` with actor `Owner`
- **THEN** the response status is 403, the card's `lane` is still `drafted` and no event is emitted

#### Scenario: A listed name counts as its kind
- **GIVEN** board `docs` was created with the `document-review` example with `actors.owner` `["owner", "desk"]`, and card `<id>` is in `drafted`
- **WHEN** a client moves `<id>` to `open-for-comment` with actor `desk`
- **THEN** the response status is 200 with `lane` `"open-for-comment"`

#### Scenario: A name under two kinds
- **WHEN** a client creates board `docs` with the `document-review` example with `actors` `{"owner": ["owner"], "dispatcher": ["owner"]}`
- **THEN** the response status is 400 and `GET /api/v1/boards` lists no board `docs`

#### Scenario: Actor name too long
- **WHEN** a client creates board `docs` with the `document-review` example with `actors.owner` `["owner", <a name of 101 code points>]`
- **THEN** the response status is 400 and `GET /api/v1/boards` lists no board `docs`

#### Scenario: Agent names cannot be listed
- **WHEN** a client creates board `docs` with the `document-review` example with `actors` `{"owner": ["owner"], "agent": ["writer"]}`
- **THEN** the response status is 400 and `GET /api/v1/boards` lists no board `docs`

#### Scenario: The token's name decides the kind
- **GIVEN** identity is on, `kaban-server token add desk` created the token `<K>`, board `docs` was created with the `document-review` example with `actors.owner` `["owner", "desk"]`, and card `<id>` is in `drafted`
- **WHEN** a client sends `POST /api/v1/boards/docs/cards/<id>/move` with `Authorization: Bearer <K>` and `{"lane": "open-for-comment"}`
- **THEN** the response status is 200 with `lane` `"open-for-comment"`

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

### Requirement: Refusals name the place
When a definition is refused, in a request or in a workflow file, the `error` text (or the message on standard error) SHALL contain the path of the first value found wrong: keys joined by full stops, with each list position in square brackets counted from 0, such as `lanes[2].kind` for the kind of the third lane. The rest of the text is not part of the contract.

#### Scenario: Error names the lane and the field
- **WHEN** a client creates board `docs` with the `document-review` example in which the lane `revising`, the third lane, has `kind` `"robot"`
- **THEN** the response status is 400 and `error` contains `lanes[2].kind`

#### Scenario: Error names the transition
- **WHEN** a client creates board `docs` with the `document-review` example in which the first transition has `by` `["reviewer"]`
- **THEN** the response status is 400 and `error` contains `transitions[0].by`

### Requirement: The default workflow
A board never given a workflow SHALL have the default workflow: start `inbox`; the lanes `backlog`, `inbox`, `propose`, `approve`, `implement`, `verify`, `needs-input` and `archive`, in that order, with the kinds queue, queue, agent, gate, agent, gate, gate and done; `display` `rail` for `backlog` and `archive` and `column` for the others; no skill or runner; one transition from every lane to every lane by all three kinds; owner `owner`, dispatcher `dispatcher`; no outcomes; no aging limits.

#### Scenario: Default workflow in full
- **GIVEN** a client created board `alpha` without a workflow
- **WHEN** the client sends `GET /api/v1/boards/alpha/workflow`
- **THEN** the response status is 200 and the body is `{"start": "inbox", "lanes": [{"slug": "backlog", "name": "Backlog", "kind": "queue", "display": "rail", "skill": null, "runner": null}, {"slug": "inbox", "name": "Inbox", "kind": "queue", "display": "column", "skill": null, "runner": null}, {"slug": "propose", "name": "Propose", "kind": "agent", "display": "column", "skill": null, "runner": null}, {"slug": "approve", "name": "Approve", "kind": "gate", "display": "column", "skill": null, "runner": null}, {"slug": "implement", "name": "Implement", "kind": "agent", "display": "column", "skill": null, "runner": null}, {"slug": "verify", "name": "Verify", "kind": "gate", "display": "column", "skill": null, "runner": null}, {"slug": "needs-input", "name": "Needs input", "kind": "gate", "display": "column", "skill": null, "runner": null}, {"slug": "archive", "name": "Archive", "kind": "done", "display": "rail", "skill": null, "runner": null}], "transitions": [{"from": "*", "to": "*", "by": ["owner", "dispatcher", "agent"]}], "actors": {"owner": ["owner"], "dispatcher": ["dispatcher"]}, "outcomes": {}, "aging": {}}`

#### Scenario: Any actor makes any move on a default board
- **GIVEN** card `<id>` on board `alpha`, which has the default workflow, is in `archive`
- **WHEN** a client moves `<id>` to `inbox` with actor `agent:anything`
- **THEN** the response status is 200 with `lane` `"inbox"`

### Requirement: Moves follow the workflow
A move to a lane other than the card's current one SHALL be allowed only if a transition of the board's workflow matches it: its `from` is the card's lane or `"*"`, and its `to` is the requested lane, `"*"`, or `"@previous"` when the requested lane is the card's `previous_lane`. A move that no transition matches SHALL be refused with 409 and the JSON error body, change nothing and emit no event.

#### Scenario: Move the workflow does not list
- **GIVEN** board `docs` was created with the `document-review` example and card `<id>` is in `drafted` at revision 1
- **WHEN** a client sends `POST /api/v1/boards/docs/cards/<id>/move` with `{"lane": "decided", "actor": "owner"}`
- **THEN** the response status is 409 with a JSON `error` body
- **AND** the card file is byte-for-byte unchanged, `GET /api/v1/boards/docs/cards/<id>` shows `lane` `"drafted"` and `revision` 1, and no event is emitted

#### Scenario: Nothing leads into Backlog but Inbox
- **GIVEN** board `build` was created with the `factory` example and card `<id>` was created and moved to `propose` by `owner`
- **WHEN** a client moves `<id>` to `backlog` with actor `owner`
- **THEN** the response status is 409, the card file is byte-for-byte unchanged and no event is emitted

#### Scenario: Backlog leads only back to Inbox or to Archive
- **GIVEN** board `build` was created with the `factory` example and card `<id>` was created and moved to `backlog` by `owner`
- **WHEN** a client moves `<id>` to `propose` with actor `owner`, and then to `inbox` with actor `owner`
- **THEN** the first response status is 409 and the second is 200 with `lane` `"inbox"`

#### Scenario: Every lane to Archive by the owner
- **GIVEN** board `build` was created with the `factory` example and card `<id>` was created and moved to `propose` by `owner`
- **WHEN** a client moves `<id>` to `archive` with actor `owner`
- **THEN** the response status is 200 with `lane` `"archive"`

### Requirement: Moves by the right kind of actor
When transitions match a move but none lists the kind of the request's actor in `by`, the move SHALL be refused with 403 and the JSON error body, change nothing and emit no event.

#### Scenario: Agent makes an owner's move
- **GIVEN** board `docs` was created with the `document-review` example and card `<id>` is in `drafted`
- **WHEN** a client sends `POST /api/v1/boards/docs/cards/<id>/move` with `{"lane": "open-for-comment", "actor": "agent:writer"}`
- **THEN** the response status is 403 with a JSON `error` body
- **AND** the card file is byte-for-byte unchanged and no event is emitted

#### Scenario: Dispatcher makes the owner's decision
- **GIVEN** board `docs` was created with the `document-review` example and card `<id>` is in `awaiting-decision`
- **WHEN** a client moves `<id>` to `decided` with actor `dispatcher`
- **THEN** the response status is 403, the card's `lane` is still `awaiting-decision` and no event is emitted

#### Scenario: Agent moves a card into Backlog
- **GIVEN** board `build` was created with the `factory` example and card `<id>` is in `inbox`
- **WHEN** a client moves `<id>` to `backlog` with actor `agent:helper`
- **THEN** the response status is 403 and the card's `lane` is still `inbox`

### Requirement: Walking a card through a board's own workflow
A card on a board with its own workflow SHALL move along every transition the workflow allows to the actor making the move, with the effects every move has: a new revision, `lane_revision` and `previous_lane` set, the file written and one `card.moved` event.

#### Scenario: Document review from draft to decision
- **GIVEN** board `docs` was created with the `document-review` example, a subscriber is connected to `GET /api/v1/events/stream?board=docs`, and a client created card `<id>` on `docs` with actor `owner`
- **WHEN** the client moves `<id>` to `open-for-comment` with actor `owner`, to `revising` with actor `dispatcher`, to `awaiting-decision` with actor `dispatcher`, and to `decided` with actor `owner`
- **THEN** each move answers 200 with that lane, and the last has `revision` 5, `lane_revision` 5 and `previous_lane` `"awaiting-decision"`
- **AND** the subscriber received five `card.moved` events for `<id>`, with `lane` `drafted`, `open-for-comment`, `revising`, `awaiting-decision` and `decided` and `from` `null`, `drafted`, `open-for-comment`, `revising` and `awaiting-decision`

#### Scenario: Sent back for another round of comments
- **GIVEN** board `docs` was created with the `document-review` example and card `<id>` is in `awaiting-decision`
- **WHEN** a client moves `<id>` to `open-for-comment` with actor `owner`
- **THEN** the response status is 200 with `lane` `"open-for-comment"`

### Requirement: Back to the lane a card came from
A transition whose `to` is `"@previous"` SHALL allow a move only to the card's `previous_lane`, and none when it is `null`.

#### Scenario: Needs input goes back where it came from
- **GIVEN** board `build` was created with the `factory` example, and card `<id>` was created, moved to `propose` by `owner` and to `needs-input` by `dispatcher`
- **WHEN** a client moves `<id>` to `implement` with actor `owner`, and then to `propose` with actor `owner`
- **THEN** the first response status is 409 and the card is still in `needs-input`
- **AND** the second response status is 200 with `lane` `"propose"`

#### Scenario: Only the owner sends it back
- **GIVEN** board `build` was created with the `factory` example, and card `<id>` was created, moved to `propose` by `owner` and to `needs-input` by `dispatcher`
- **WHEN** a client moves `<id>` to `propose` with actor `dispatcher`
- **THEN** the response status is 403 and the card is still in `needs-input`

### Requirement: A move to the current lane is not a transition
A move to the lane the card is already in SHALL NOT be checked against the workflow's transitions or actor kinds: it SHALL answer 200 with the card unchanged, as on every board.

#### Scenario: Same-lane move on a strict board
- **GIVEN** board `docs` was created with the `document-review` example and card `<id>` is in `drafted` at revision 1
- **WHEN** a client moves `<id>` to `drafted` with actor `agent:writer`
- **THEN** the response status is 200 with `revision` 1
- **AND** the card file is byte-for-byte unchanged and no event is emitted

### Requirement: Replace a board's workflow
`PUT /api/v1/boards/<key>/workflow` with a JSON body holding exactly `actor` and `workflow` (a definition) SHALL make that definition the board's workflow and answer 200 with it in the form `GET` returns. Every card SHALL keep its lane, revision and file. Lanes, names, kinds, display hints, skills, runners, transitions, actors and the start lane MAY all change.

#### Scenario: Default board adopts the factory example
- **GIVEN** board `alpha` has the default workflow and cards in `inbox` and `propose`
- **WHEN** a client sends `PUT /api/v1/boards/alpha/workflow` with `{"actor": "owner", "workflow": <the factory example>}`
- **THEN** the response status is 200 and the body equals what `GET /api/v1/boards/alpha/workflow` then returns, whose first lane is `backlog`
- **AND** every card file is byte-for-byte unchanged and `GET /api/v1/boards/alpha/cards` returns the same cards as before

#### Scenario: New rules apply at once
- **GIVEN** board `alpha` had the default workflow, card `<id>` is in `inbox`, and a client replaced the workflow with the `factory` example
- **WHEN** a client moves `<id>` to `verify` with actor `owner`
- **THEN** the response status is 409 and the card is still in `inbox`

#### Scenario: Invalid replacement
- **GIVEN** board `docs` was created with the `document-review` example
- **WHEN** a client sends `PUT /api/v1/boards/docs/workflow` with `{"actor": "owner", "workflow": <the document-review example with no lane of kind done>}`
- **THEN** the response status is 400
- **AND** `GET /api/v1/boards/docs/workflow` returns the same as before, `boards/docs/workflow.yaml` is byte-for-byte unchanged and no event is emitted

#### Scenario: Replacement body without an actor
- **GIVEN** board `docs` was created with the `document-review` example
- **WHEN** a client sends `PUT /api/v1/boards/docs/workflow` with `{"workflow": <the document-review example>}`
- **THEN** the response status is 400 and `boards/docs/workflow.yaml` is byte-for-byte unchanged

#### Scenario: Replacement body with another key
- **GIVEN** board `docs` was created with the `document-review` example
- **WHEN** a client sends `PUT /api/v1/boards/docs/workflow` with `{"actor": "owner", "workflow": <the document-review example>, "force": true}`
- **THEN** the response status is 400 and `boards/docs/workflow.yaml` is byte-for-byte unchanged

#### Scenario: Replacement on an unknown board
- **WHEN** a client sends `PUT /api/v1/boards/nosuch/workflow` with `{"actor": "owner", "workflow": <the document-review example>}` and no board `nosuch` exists
- **THEN** the response status is 404 and the data directory has no `boards/nosuch/` folder

### Requirement: Lanes that hold cards stay
A replacement whose definition has no lane with the slug of a lane that holds at least one card SHALL be refused with 409 and a JSON body holding `error` and `lanes`, the slugs of those lanes in the current workflow's order, and SHALL change nothing and emit no event. This refusal SHALL come before the refusal for a hand-edited workflow file.

#### Scenario: Replacement would remove lanes with cards
- **GIVEN** board `alpha` has the default workflow, one card in `implement`, one in `verify` and none in `approve`
- **WHEN** a client replaces its workflow with a definition that has no lanes `approve`, `implement` and `verify`
- **THEN** the response status is 409, `error` is a non-empty string and `lanes` is `["implement", "verify"]`
- **AND** `GET /api/v1/boards/alpha/workflow` still returns the default workflow, there is no `boards/alpha/workflow.yaml`, and no event is emitted

#### Scenario: An empty lane may go
- **GIVEN** board `docs` was created with the `document-review` example and no card is in `revising`
- **WHEN** a client replaces its workflow with the `document-review` example without the lane `revising` and without the three transitions that name it
- **THEN** the response status is 200 and the returned lanes do not include `revising`

#### Scenario: Lanes in use before a hand-edited file
- **GIVEN** the server is running, board `docs` was created with the `document-review` example, a card is in `drafted`, and a person then changes a lane name in `boards/docs/workflow.yaml`
- **WHEN** a client replaces its workflow, with actor `owner`, with the `document-review` example in which the lane `drafted` has the slug `draft`, also in `start` and in its transition
- **THEN** the response status is 409 with `lanes` `["drafted"]`, and the file still holds the person's change

### Requirement: Only the owner replaces a workflow
A replacement whose `actor` does not count as `owner` under the board's current workflow SHALL be refused with 403 and the JSON error body, and SHALL change nothing and emit no event. Once the body is valid, this check SHALL come before every other judgement of the replacement: lanes that hold cards, a hand-edited file, and whether it changes anything.

#### Scenario: Agent replaces the rules
- **GIVEN** board `docs` was created with the `document-review` example
- **WHEN** a client sends `PUT /api/v1/boards/docs/workflow` with `{"actor": "agent:writer", "workflow": <the document-review example with every transition by all three kinds>}`
- **THEN** the response status is 403 with a JSON `error` body
- **AND** `GET /api/v1/boards/docs/workflow` returns the same as before and `boards/docs/workflow.yaml` is byte-for-byte unchanged

#### Scenario: Non-owner sending the same workflow
- **GIVEN** board `docs` was created with the `document-review` example
- **WHEN** a client replaces its workflow with the `document-review` example again, with actor `agent:writer`
- **THEN** the response status is 403 with a JSON `error` body

#### Scenario: Non-owner after a hand edit
- **GIVEN** the server is running, board `docs` was created with the `document-review` example, and a person then changes a lane name in `boards/docs/workflow.yaml`
- **WHEN** a client replaces its workflow with the `document-review` example, with actor `agent:writer`
- **THEN** the response status is 403 and the file still holds the person's change

### Requirement: Replacement that changes nothing
A replacement whose definition, in the form `GET` returns, equals the board's current workflow SHALL answer 200 with it, write nothing and emit no event.

#### Scenario: Same workflow again
- **GIVEN** board `docs` was created with the `document-review` example and a subscriber is connected to the stream
- **WHEN** a client replaces its workflow with the `document-review` example again, with actor `owner`
- **THEN** the response status is 200, `boards/docs/workflow.yaml` is byte-for-byte unchanged, and the subscriber receives no event within 2 seconds

### Requirement: Workflow file
A board given a workflow SHALL have it stored as `boards/<key>/workflow.yaml` in the data directory: one YAML document holding the definition in the form a request accepts, written with only mappings, lists and strings. The file SHALL be current when the response is sent. A board with the default workflow SHALL have no such file, and the server SHALL write none for it.

#### Scenario: Create writes the workflow file
- **WHEN** a client creates board `docs` with the `document-review` example
- **THEN** `boards/docs/workflow.yaml` exists next to `boards/docs/board.md`, parses as YAML to a mapping with the keys `start`, `lanes`, `transitions` and, optionally, `actors`, whose `start` is `drafted` and whose lane slugs are, in order, those of the example
- **AND** the file has the form required by "Workflow file form"

#### Scenario: Replacement rewrites the file
- **GIVEN** board `docs` was created with the `document-review` example
- **WHEN** a client replaces its workflow with the example in which the lane `revising` has the name `Rewriting`, and receives the 200 response
- **THEN** `boards/docs/workflow.yaml` parses to a definition whose lane `revising` has `name` `Rewriting`

#### Scenario: No file for the default workflow
- **WHEN** a client creates board `alpha` without a workflow and creates a card on it and moves it to `propose`
- **THEN** the folder `boards/alpha/` holds `board.md` and `cards/` and no `workflow.yaml`

### Requirement: Workflow file form
A workflow file SHALL be at most 262,144 bytes of UTF-8 holding one YAML document made only of mappings, lists and scalars, with no anchors, aliases, tags or merge keys. Every scalar, key or value, SHALL be a string: quoted with single or double quotes, or plain and following "Plain scalars in a workflow file". Comments are allowed. A file that breaks this is invalid. The server SHALL write only such files.

#### Scenario: Written file has the required form
- **WHEN** a client creates board `docs` with the `document-review` example and board `build` with the `factory` example
- **THEN** each `workflow.yaml` is at most 262,144 bytes, and read as a YAML node tree it holds only mappings, sequences and scalars, no anchor, alias or tag, and every plain scalar follows "Plain scalars in a workflow file"

### Requirement: Plain scalars in a workflow file
A plain (unquoted) scalar in a workflow file SHALL start with a letter, hold only letters, digits, spaces, hyphens, underscores and full stops, not end with a space, and not be, ignoring letter case, `y`, `n`, `yes`, `no`, `on`, `off`, `true`, `false` or `null`. A letter is a character of Unicode general category L (Lu, Ll, Lt, Lm or Lo), a digit one of category Nd. A plain scalar over several lines is judged on its folded value. Any other string SHALL be quoted; a file breaking this is invalid.

#### Scenario: Words that some readers take for booleans are quoted
- **WHEN** a client creates board `docs` with the `document-review` example in which the lane `drafted` has the name `No` and the lane `revising` the runner `y`
- **THEN** the response status is 201, and in `boards/docs/workflow.yaml` the scalars `No` and `y` are quoted

#### Scenario: A character that is neither letter nor digit
- **GIVEN** the server is stopped and `boards/docs/workflow.yaml` has been edited so that the lane `drafted` has as its name the plain scalar made of the word `Half` followed by the character U+00BD, VULGAR FRACTION ONE HALF (category No)
- **WHEN** the server is started on that data directory
- **THEN** the process exits with a non-zero status without listening, its standard error contains `workflow.yaml`, and every file in the data directory is byte-for-byte unchanged

#### Scenario: Unquoted boolean word in a hand-written file
- **GIVEN** the server is stopped and `boards/docs/workflow.yaml` has been edited so that the lane `drafted` has the plain scalar `off` as its name
- **WHEN** the server is started on that data directory
- **THEN** the process exits with a non-zero status without listening, and its standard error contains `workflow.yaml`

### Requirement: A leftover workflow file blocks a board create
A board create, with or without a workflow, SHALL be refused with 409 and the JSON error body, and SHALL write nothing, when `boards/<key>/workflow.yaml` already exists in the data directory for a board the server does not hold.

#### Scenario: Create without a workflow over a leftover file
- **GIVEN** the server is running, no board `gamma` exists, and a person writes `boards/gamma/workflow.yaml`
- **WHEN** a client sends `POST /api/v1/boards` with `{"key": "gamma", "name": "Gamma", "actor": "owner"}`
- **THEN** the response status is 409 with a JSON `error` body
- **AND** `GET /api/v1/boards` lists no board `gamma`, there is no `boards/gamma/board.md`, and the file is byte-for-byte unchanged

#### Scenario: Create with a workflow over a leftover file
- **GIVEN** the server is running, no board `gamma` exists, and a person writes `boards/gamma/workflow.yaml`
- **WHEN** a client creates board `gamma` with the `document-review` example
- **THEN** the response status is 409, there is no `boards/gamma/board.md`, and the file is byte-for-byte unchanged

### Requirement: Workflows survive a restart
On start, the server SHALL serve each board with the workflow in its `workflow.yaml`, and each board without that file with the default workflow. A file written by hand in the form a request accepts SHALL be read like one the server wrote.

#### Scenario: Restart keeps the workflow
- **GIVEN** board `docs` was created with the `document-review` example, its workflow was read with `GET`, and the server was then stopped
- **WHEN** the server is started again on the same data directory and a client sends `GET /api/v1/boards/docs/workflow`
- **THEN** the body equals the one read before the stop

#### Scenario: Hand-written workflow file is read at start
- **GIVEN** the server is stopped, board `alpha` exists with no workflow file and no cards, and a person copies `examples/workflows/document-review.yaml` to `boards/alpha/workflow.yaml`
- **WHEN** the server is started and a client sends `GET /api/v1/boards/alpha/workflow`
- **THEN** `start` is `"drafted"`, every lane has the keys `display`, `skill` and `runner`, the lane `drafted` has `display` `"column"`, `skill` `null` and `runner` `null`, and the lane `decided` has `display` `"rail"`

### Requirement: Invalid workflow data stops the start
When a board's `workflow.yaml` cannot be read, or breaks a rule of this spec, including its form, or a card file names a lane its board's workflow does not have, the server SHALL exit with a non-zero status without listening, after writing a message on standard error that names the file, and SHALL change no file in the data directory.

#### Scenario: Invalid workflow file
- **GIVEN** the server is stopped and `boards/docs/workflow.yaml` has been edited so that no lane has kind `done`
- **WHEN** the server is started on that data directory
- **THEN** the process exits with a non-zero status without listening, its standard error contains `workflow.yaml`, and every file in the data directory is byte-for-byte unchanged

#### Scenario: Workflow file with an alias
- **GIVEN** the server is stopped and `boards/docs/workflow.yaml` has been edited so that the first lane carries the anchor `&first` and the alias `*first` is added as one more item at the end of `lanes`
- **WHEN** the server is started on that data directory
- **THEN** the process exits with a non-zero status without listening, its standard error contains `workflow.yaml`, and every file in the data directory is byte-for-byte unchanged

#### Scenario: Workflow file with a key that is not a string
- **GIVEN** the server is stopped and `boards/docs/workflow.yaml` has been edited to add the top-level entry `1: one`
- **WHEN** the server is started on that data directory
- **THEN** the process exits with a non-zero status without listening, and its standard error contains `workflow.yaml`

#### Scenario: Workflow file too large
- **GIVEN** the server is stopped and `boards/docs/workflow.yaml` has been padded with comment lines to 262,145 bytes, its definition unchanged
- **WHEN** the server is started on that data directory
- **THEN** the process exits with a non-zero status without listening, and its standard error contains `workflow.yaml`

#### Scenario: Card in a lane the board does not have
- **GIVEN** the server is stopped, board `alpha` has the default workflow and a card file under `boards/alpha/cards/` has been edited to `lane: drafted`
- **WHEN** the server is started on that data directory
- **THEN** the process exits with a non-zero status without listening, its standard error names that card file, and every file in the data directory is byte-for-byte unchanged

### Requirement: Hand-edited workflow file is not overwritten
When a board's `workflow.yaml` differs from what the server last read or wrote for that board, including a file that appeared for a board with the default workflow or that was removed, a replacement SHALL be refused with 409 and the JSON error body, also one that would change nothing, SHALL leave the file as it is and emit no event. The server SHALL NOT pick up the change while it runs.

#### Scenario: Replacement after a hand edit
- **GIVEN** the server is running, board `docs` was created with the `document-review` example, and a person then changes a lane name in `boards/docs/workflow.yaml`
- **WHEN** a client replaces the workflow of `docs` with the `document-review` example, with actor `owner`
- **THEN** the response status is 409 with a JSON `error` body
- **AND** the file still holds the person's change, `GET /api/v1/boards/docs/workflow` returns the same as before the hand edit, and no event is emitted

#### Scenario: Same workflow after a hand edit
- **GIVEN** the server is running, board `docs` was created with the `document-review` example, and a person then changes a lane name in `boards/docs/workflow.yaml`
- **WHEN** a client replaces the workflow of `docs` with the `document-review` example, unchanged, with actor `owner`
- **THEN** the response status is 409 with a JSON `error` body and the file still holds the person's change

#### Scenario: Hand-made file on a default board
- **GIVEN** the server is running, board `alpha` has the default workflow, and a person then writes `boards/alpha/workflow.yaml`
- **WHEN** a client replaces the workflow of `alpha` with the `factory` example, with actor `owner`
- **THEN** the response status is 409 and the file still holds exactly what the person wrote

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
