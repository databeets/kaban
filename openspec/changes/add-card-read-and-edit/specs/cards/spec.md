# Spec Delta

## ADDED Requirements

### Requirement: Read one card
`GET /api/v1/boards/<board>/cards/<id>` SHALL answer 200 with the card: exactly the card field keys and `body`. It SHALL answer 404 when the board has no card with that id, including a card that exists on another board. It SHALL change nothing.

#### Scenario: Read a card with its body
- **GIVEN** a client created a card on `alpha` with `"body": "Steps:\n1. Look"` and got the create response
- **WHEN** the client sends `GET /api/v1/boards/alpha/cards/<id>`
- **THEN** the response status is 200, the body has exactly the keys `id`, `board`, `title`, `lane`, `type`, `goal`, `impact`, `urgency`, `source`, `repo`, `change`, `depends_on`, `ai_budget_usd`, `external_ref`, `revision`, `lane_revision`, `created`, `updated` and `body`, and it equals the create response

#### Scenario: Read reflects a move
- **GIVEN** a card `<id>` on `alpha` was moved to `verify`
- **WHEN** a client sends `GET /api/v1/boards/alpha/cards/<id>`
- **THEN** `lane` is `"verify"` and `revision` and `updated` equal the move response's

#### Scenario: Read of a card that does not exist
- **WHEN** a client sends `GET /api/v1/boards/alpha/cards/task-999999`
- **THEN** the response status is 404 with a JSON `error` body

#### Scenario: Read through another board
- **GIVEN** card `<b>` exists on board `beta`, and board `alpha` exists
- **WHEN** a client sends `GET /api/v1/boards/alpha/cards/<b>`
- **THEN** the response status is 404

### Requirement: Edit a card
`PATCH /api/v1/boards/<board>/cards/<id>` with a JSON body SHALL change the fields it names and answer 200 with the card, including `body`. The body SHALL contain `revision` (the revision the edit is based on, a positive JSON integer) and `actor`, and at least one of `title`, `body`, `type`, `goal`, `impact`, `urgency`, `source`, `repo`, `change`, `depends_on`, `ai_budget_usd`, `external_ref`. Fields it does not name SHALL keep their values.

#### Scenario: Edit the title
- **GIVEN** a card `<id>` on `alpha` at revision 1 with title `Old` and `impact` 2
- **WHEN** a client sends `PATCH /api/v1/boards/alpha/cards/<id>` with `{"revision": 1, "actor": "agent:orchestrator", "title": "New"}`
- **THEN** the response status is 200 with `title` `"New"`, `impact` 2, `revision` 2 and `lane_revision` 1, and the body has exactly the card field keys and `body`

#### Scenario: Edit the body
- **GIVEN** a card `<id>` on `alpha` at revision 1 with body `First draft`
- **WHEN** a client sends `PATCH /api/v1/boards/alpha/cards/<id>` with `{"revision": 1, "actor": "owner", "body": "Decision: use files."}`
- **THEN** the response status is 200 with `body` `"Decision: use files."`
- **AND** `GET /api/v1/boards/alpha/cards/<id>` returns the same `body`

#### Scenario: Edit without a changeable field
- **GIVEN** a card `<id>` on `alpha` at revision 1
- **WHEN** a client sends `PATCH /api/v1/boards/alpha/cards/<id>` with `{"revision": 1, "actor": "owner"}`
- **THEN** the response status is 400
- **AND** the card file is byte-for-byte unchanged and no event is emitted

### Requirement: What an edit changes
An edit that changes at least one value SHALL increase `revision` by exactly one and set `updated` to the time of the edit, and SHALL NOT change `id`, `board`, `lane`, `lane_revision` or `created`. An edit in which every named field already has the given value SHALL answer 200 with the card unchanged: same `revision`, same `updated`, no change to its file, and no event.

#### Scenario: Edit keeps identity and lane
- **GIVEN** a card `<id>` in `implement` on `alpha` at revision 3
- **WHEN** a client sends `PATCH /api/v1/boards/alpha/cards/<id>` with `{"revision": 3, "actor": "owner", "goal": "g1"}`
- **THEN** the response has the same `id`, `board`, `lane`, `lane_revision` and `created` as before, `revision` 4, and `updated` not earlier than before

#### Scenario: Edit that changes nothing
- **GIVEN** a card `<id>` on `alpha` at revision 2 with title `Same`
- **WHEN** a client sends `PATCH /api/v1/boards/alpha/cards/<id>` with `{"revision": 2, "actor": "owner", "title": "Same"}`
- **THEN** the response status is 200 with `revision` 2 and the same `updated` as before
- **AND** the card file is byte-for-byte unchanged and no event is emitted

### Requirement: Stale edits are refused
When an edit's `revision` is not the card's current revision, the server SHALL refuse it with 409 and a JSON body holding `error` and `card`, the card as it is now including `body`, and SHALL change nothing.

#### Scenario: Edit based on an old revision
- **GIVEN** a card `<id>` on `alpha` was created (revision 1) and then moved to `propose` (revision 2)
- **WHEN** a client sends `PATCH /api/v1/boards/alpha/cards/<id>` with `{"revision": 1, "actor": "owner", "title": "Late"}`
- **THEN** the response status is 409, `error` is a non-empty string, and `card` equals what `GET /api/v1/boards/alpha/cards/<id>` returns, with `revision` 2
- **AND** the card file is byte-for-byte unchanged and no event is emitted

#### Scenario: Two clients edit the same revision
- **GIVEN** a card `<id>` on `alpha` at revision 1
- **WHEN** client A sends `PATCH /api/v1/boards/alpha/cards/<id>` with `{"revision": 1, "actor": "a", "title": "A"}` and, after that response, client B sends the same with `"title": "B"`
- **THEN** A gets 200 with `revision` 2 and B gets 409, and the card's title is `A`

#### Scenario: Revision from the future
- **GIVEN** a card `<id>` on `alpha` at revision 1
- **WHEN** a client sends `PATCH /api/v1/boards/alpha/cards/<id>` with `{"revision": 9, "actor": "owner", "title": "X"}`
- **THEN** the response status is 409
- **AND** the card file is byte-for-byte unchanged and no event is emitted

### Requirement: Invalid edit is refused without effect
An edit SHALL answer 404 when the board has no card with the given id, including a card on another board. It SHALL answer 400 when the body is not a JSON object, `revision` is missing or not a positive JSON integer, `actor` is missing, empty or only whitespace, a field breaks the rules a create applies to it, or the body has any other key, including `id`, `board`, `lane`, `lane_revision`, `created` and `updated`. A refused edit SHALL change nothing and emit no event.

#### Scenario: Edit that names the lane
- **GIVEN** a card `<id>` in `inbox` on `alpha` at revision 1
- **WHEN** a client sends `PATCH /api/v1/boards/alpha/cards/<id>` with `{"revision": 1, "actor": "owner", "lane": "verify"}`
- **THEN** the response status is 400
- **AND** the card file is byte-for-byte unchanged and no event is emitted

#### Scenario: Edit that names a bookkeeping field
- **GIVEN** a card `<id>` on `alpha` at revision 1
- **WHEN** a client sends `PATCH /api/v1/boards/alpha/cards/<id>` with `{"revision": 1, "actor": "owner", "created": "2020-01-01T00:00:00Z"}`
- **THEN** the response status is 400
- **AND** the card file is byte-for-byte unchanged and no event is emitted

#### Scenario: Edit without a revision
- **GIVEN** a card `<id>` on `alpha` at revision 1
- **WHEN** a client sends `PATCH /api/v1/boards/alpha/cards/<id>` with `{"actor": "owner", "title": "X"}`
- **THEN** the response status is 400
- **AND** the card file is byte-for-byte unchanged and no event is emitted

#### Scenario: Edit without an actor
- **GIVEN** a card `<id>` on `alpha` at revision 1
- **WHEN** a client sends `PATCH /api/v1/boards/alpha/cards/<id>` with `{"revision": 1, "title": "X"}`
- **THEN** the response status is 400
- **AND** the card file is byte-for-byte unchanged and no event is emitted

#### Scenario: Edit with a multi-line title
- **GIVEN** a card `<id>` on `alpha` at revision 1
- **WHEN** a client sends `PATCH /api/v1/boards/alpha/cards/<id>` with `{"revision": 1, "actor": "owner", "title": "A\nB"}`
- **THEN** the response status is 400
- **AND** the card file is byte-for-byte unchanged and no event is emitted

#### Scenario: Edit with an out-of-range impact
- **GIVEN** a card `<id>` on `alpha` at revision 1
- **WHEN** a client sends `PATCH /api/v1/boards/alpha/cards/<id>` with `{"revision": 1, "actor": "owner", "impact": 4}`
- **THEN** the response status is 400
- **AND** the card file is byte-for-byte unchanged and no event is emitted

#### Scenario: Edit of a card that does not exist
- **WHEN** a client sends `PATCH /api/v1/boards/alpha/cards/task-999999` with `{"revision": 1, "actor": "owner", "title": "X"}`
- **THEN** the response status is 404 and no event is emitted

#### Scenario: Edit through another board
- **GIVEN** card `<b>` exists on board `beta` at revision 1, and board `alpha` exists
- **WHEN** a client sends `PATCH /api/v1/boards/alpha/cards/<b>` with `{"revision": 1, "actor": "owner", "title": "X"}`
- **THEN** the response status is 404
- **AND** the file of `<b>` is byte-for-byte unchanged and no event is emitted

#### Scenario: Invalid body before a stale revision
- **GIVEN** a card `<id>` on `alpha` at revision 2
- **WHEN** a client sends `PATCH /api/v1/boards/alpha/cards/<id>` with `{"revision": 1, "actor": "owner", "impact": 4}`
- **THEN** the response status is 400, not 409

### Requirement: Null in an edit clears a field
In an edit, a documented optional field given as JSON `null` SHALL be cleared: it becomes unset, and `depends_on: null` becomes `[]`. A required field (`title`, `revision`, `actor`) given as `null` SHALL be refused with 400.

#### Scenario: Null clears a field in an edit
- **GIVEN** a card `<id>` on `alpha` at revision 1 with `impact` 2
- **WHEN** a client sends `PATCH /api/v1/boards/alpha/cards/<id>` with `{"revision": 1, "actor": "owner", "impact": null}`
- **THEN** the response status is 200 with `impact` `null`
- **AND** the card file's frontmatter has no `impact` key

#### Scenario: Null title in an edit
- **GIVEN** a card `<id>` on `alpha` at revision 1
- **WHEN** a client sends `PATCH /api/v1/boards/alpha/cards/<id>` with `{"revision": 1, "actor": "owner", "title": null}`
- **THEN** the response status is 400
- **AND** the card file is byte-for-byte unchanged and no event is emitted

### Requirement: Editing dependencies
In an edit, `depends_on` SHALL follow the create rules (ids of existing cards on the same board, no repeats) and SHALL NOT name the card itself or create a cycle, that is, a chain of dependencies that leads back to the edited card. Such an edit SHALL be refused with 400 and change nothing.

#### Scenario: Dependency replaced
- **GIVEN** cards `<a>`, `<b>` and `<c>` on `alpha`, with `<c>` at revision 1 depending on `<a>`
- **WHEN** a client sends `PATCH /api/v1/boards/alpha/cards/<c>` with `{"revision": 1, "actor": "owner", "depends_on": ["<b>"]}`
- **THEN** the response status is 200 with `depends_on` `["<b>"]`

#### Scenario: Self-dependency is refused
- **GIVEN** a card `<id>` on `alpha` at revision 1
- **WHEN** a client sends `PATCH /api/v1/boards/alpha/cards/<id>` with `{"revision": 1, "actor": "owner", "depends_on": ["<id>"]}`
- **THEN** the response status is 400
- **AND** the card file is byte-for-byte unchanged and no event is emitted

#### Scenario: Cycle is refused
- **GIVEN** cards `<a>` and `<b>` on `alpha`, where `<b>` depends on `<a>` and `<a>` is at revision 1
- **WHEN** a client sends `PATCH /api/v1/boards/alpha/cards/<a>` with `{"revision": 1, "actor": "owner", "depends_on": ["<b>"]}`
- **THEN** the response status is 400
- **AND** the file of `<a>` is byte-for-byte unchanged and no event is emitted

#### Scenario: Dependency on another board in an edit
- **GIVEN** card `<b>` on board `beta` and card `<id>` on `alpha` at revision 1
- **WHEN** a client sends `PATCH /api/v1/boards/alpha/cards/<id>` with `{"revision": 1, "actor": "owner", "depends_on": ["<b>"]}`
- **THEN** the response status is 400
- **AND** the card file is byte-for-byte unchanged and no event is emitted

### Requirement: Lane revision
Every card SHALL carry `lane_revision`, the revision at which it entered its current lane: 1 on create, and the move's new revision after each move that changes the lane. Edits SHALL NOT change it.

#### Scenario: Lane revision follows moves, not edits
- **GIVEN** a card `<id>` on `alpha` at revision 1
- **WHEN** a client moves it to `needs-input` (revision 2), then edits its body (revision 3)
- **THEN** `GET /api/v1/boards/alpha/cards/<id>` shows `revision` 3 and `lane_revision` 2

#### Scenario: Lane revision on create
- **WHEN** a client creates a card on `alpha`
- **THEN** the response has `revision` 1 and `lane_revision` 1

### Requirement: Optional revision on a move
A move MAY name `revision`, the revision it is based on. When it does and the card's current revision differs, the server SHALL refuse the move with 409 and a JSON body holding `error` and `card` (the card as it is now, including `body`), and SHALL change nothing. A move without `revision` SHALL behave as before.

#### Scenario: Move based on an old revision
- **GIVEN** a card `<id>` in `approve` on `alpha` at revision 4
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards/<id>/move` with `{"lane": "implement", "actor": "owner", "revision": 3}`
- **THEN** the response status is 409 and `card` has `revision` 4 and `lane` `"approve"`
- **AND** the card file is byte-for-byte unchanged and no event is emitted

#### Scenario: Move with the current revision
- **GIVEN** a card `<id>` in `approve` on `alpha` at revision 4
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards/<id>/move` with `{"lane": "implement", "actor": "owner", "revision": 4}`
- **THEN** the response status is 200 with `lane` `"implement"` and `revision` 5

## MODIFIED Requirements

### Requirement: Card fields
A card returned by the API SHALL be a JSON object with exactly the keys `id`, `board`, `title`, `lane`, `type`, `goal`, `impact`, `urgency`, `source`, `repo`, `change`, `depends_on`, `ai_budget_usd`, `external_ref`, `revision`, `lane_revision`, `created`, `updated`. An unset optional field SHALL be `null`, except `depends_on`, which SHALL be a list (`[]` when empty). A card returned by a create, by reading one card or by an edit SHALL also have `body`.

#### Scenario: Created card has every field
- **GIVEN** a board `alpha` exists
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards` with `{"title": "Fix the login page", "actor": "owner"}`
- **THEN** the response body has exactly the keys `id`, `board`, `title`, `lane`, `type`, `goal`, `impact`, `urgency`, `source`, `repo`, `change`, `depends_on`, `ai_budget_usd`, `external_ref`, `revision`, `lane_revision`, `created`, `updated` and `body`
- **AND** `board` is `"alpha"`, `depends_on` is `[]`, `body` is `""`, and `type`, `goal`, `impact`, `urgency`, `source`, `repo`, `change`, `ai_budget_usd` and `external_ref` are `null`

### Requirement: Move a card
`POST /api/v1/boards/<board>/cards/<id>/move` with a JSON body `{"lane": <slug>, "actor": <string>}` SHALL put the card in that lane and answer 200 with the card: exactly the card field keys, without `body`. When the lane differs from the card's current lane, the move SHALL increase `revision` by exactly one, set `lane_revision` to it and `updated` to the time of the move, and SHALL leave every other field and the body unchanged.

#### Scenario: Move changes lane and revision
- **GIVEN** a card in `inbox` at revision 1 on `alpha`
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards/<id>/move` with `{"lane": "propose", "actor": "agent:triage"}`
- **THEN** the response status is 200 with `lane` `"propose"`, `revision` 2 and `lane_revision` 2, and the body has exactly the card field keys and no `body`
- **AND** `GET /api/v1/boards/alpha/cards?lane=propose` contains the card and `GET /api/v1/boards/alpha/cards?lane=inbox` does not

#### Scenario: Move keeps other fields
- **GIVEN** a card created with `title`, `body`, `impact` and `depends_on` set
- **WHEN** it is moved to `implement`
- **THEN** the response has the same `id`, `board`, `title`, `impact`, `depends_on` and `created` as before, and `updated` is not earlier than before

#### Scenario: Revisions count lane changes
- **GIVEN** a card at revision 4
- **WHEN** it is moved to a different lane
- **THEN** its `revision` is 5

### Requirement: Invalid move is refused without effect
A move SHALL answer 404 when the board has no card with the given id (including a card that exists on another board), and 400 when the body is not a JSON object, `lane` is missing or not one of the seven slugs, or `actor` is missing, empty or only whitespace, or the body has a key other than `lane`, `actor` and `revision`, or `revision` is given but is not a positive JSON integer. A refused move SHALL leave every card file byte-for-byte unchanged and emit no event.

#### Scenario: Move to an unknown lane
- **GIVEN** two cards on `alpha`, one of them `<id>` in `inbox`
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards/<id>/move` with `{"lane": "done", "actor": "owner"}`
- **THEN** the response status is 400
- **AND** every card file in the data directory is byte-for-byte unchanged and no event is emitted

#### Scenario: Move of a card that does not exist
- **GIVEN** no card has the id `task-999999`
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards/task-999999/move` with `{"lane": "propose", "actor": "owner"}`
- **THEN** the response status is 404
- **AND** no file is added under `boards/alpha/cards/` and no event is emitted

#### Scenario: Move of a card through another board
- **GIVEN** card `<b>` exists on board `beta`, and board `alpha` exists
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards/<b>/move` with `{"lane": "propose", "actor": "owner"}`
- **THEN** the response status is 404
- **AND** the file of `<b>` is byte-for-byte unchanged and no event is emitted

#### Scenario: Missing actor on move
- **GIVEN** a card in `inbox`
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards/<id>/move` with `{"lane": "propose"}`
- **THEN** the response status is 400
- **AND** the card file is byte-for-byte unchanged and no event is emitted

#### Scenario: Whitespace-only actor on move
- **GIVEN** a card `<id>` in `inbox` on `alpha`
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards/<id>/move` with `{"lane": "propose", "actor": " "}`
- **THEN** the response status is 400
- **AND** the card file is byte-for-byte unchanged and no event is emitted

#### Scenario: Move with a revision that is not an integer
- **GIVEN** a card `<id>` in `inbox` on `alpha` at revision 1
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards/<id>/move` with `{"lane": "propose", "actor": "owner", "revision": "1"}`
- **THEN** the response status is 400
- **AND** the card file is byte-for-byte unchanged and no event is emitted

### Requirement: Card numbers are never reused
Each new card's number SHALL be one more than that of the last card created on the server, including across restarts, except that a number for which a card file already exists on disk, in any board's cards directory, SHALL be skipped: the create takes the next number whose file does not exist. An existing file SHALL be left byte-for-byte unchanged, and a skipped number SHALL NOT be used later. A refused create SHALL NOT use up a number.

#### Scenario: Ids are not reused after a restart
- **GIVEN** the last card created on the server has number `n`, and the server was stopped and started again on the same data directory
- **WHEN** a client creates a card
- **THEN** the card's number is `n+1`

#### Scenario: Refused create uses no number
- **GIVEN** the last card created on the server has number `n`
- **WHEN** a create on `alpha` is refused with 400 and then a valid create on `alpha` succeeds
- **THEN** the new card's number is `n+1`

#### Scenario: Create skips a hand-made file
- **GIVEN** the server is running, the last card created on the server has number `n`, and a person writes a file `boards/alpha/cards/task-<n+1>.md` (the number zero-padded to four digits) with the text `Mine`
- **WHEN** a client creates a card on `alpha`
- **THEN** the response status is 201 and the card's number is `n+2`
- **AND** the file `task-<n+1>.md` still holds exactly the text `Mine`, and the file for the new card exists

#### Scenario: Create skips a hand-made file on another board
- **GIVEN** boards `alpha` and `beta` exist, the last card created on the server has number `n`, and a person writes a file `boards/beta/cards/task-<n+1>.md` with the text `Mine`
- **WHEN** a client creates a card on `alpha`
- **THEN** the card's number is `n+2`, and the file on `beta` still holds exactly the text `Mine`

#### Scenario: Skipped number is not used later
- **GIVEN** a person wrote a file for number `n+1` as in the scenario above, and a client then created a card, which got `n+2`
- **WHEN** the person deletes the hand-made file and a client creates another card
- **THEN** the new card's number is `n+3`

