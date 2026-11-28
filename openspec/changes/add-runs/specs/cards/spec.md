# Spec Delta

## ADDED Requirements

### Requirement: Optional lane revision on a move
A move MAY name `lane_revision`, the visit to its current lane that it is based on. When it does and the card's `lane_revision` differs, the server SHALL refuse the move with 409 and a JSON body holding `error` and `card` (the card as it is now, including `body`), as for a stale `revision`, whether or not the lane would change, and SHALL change nothing. An edit of the card SHALL NOT make it stale.

#### Scenario: The dispatcher's move after an edit
- **GIVEN** card `<id>` on `alpha` was moved to `propose` (revision 2, `lane_revision` 2) and its title was then edited (revision 3)
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards/<id>/move` with `{"lane": "approve", "actor": "dispatcher", "lane_revision": 2}`
- **THEN** the response status is 200 with `lane` `"approve"`, `revision` 4 and `lane_revision` 4

#### Scenario: The card has left the visit
- **GIVEN** card `<id>` on `alpha` was moved to `propose` (`lane_revision` 2), then to `inbox` and back to `propose` (`lane_revision` 4)
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards/<id>/move` with `{"lane": "approve", "actor": "dispatcher", "lane_revision": 2}`
- **THEN** the response status is 409, the body has exactly the keys `error` and `card`, and `card` has `lane` `"propose"`, `lane_revision` 4 and `body`
- **AND** the card file is byte-for-byte unchanged and no event is emitted

#### Scenario: A stale lane revision on a move to the current lane
- **GIVEN** card `<id>` on `alpha` is in `propose` at `lane_revision` 4
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards/<id>/move` with `{"lane": "propose", "actor": "owner", "lane_revision": 2}`
- **THEN** the response status is 409 and the card file is byte-for-byte unchanged

## MODIFIED Requirements

### Requirement: Card fields
A card in the API SHALL be a JSON object with exactly the keys `id`, `board`, `title`, `lane`, `type`, `goal`, `impact`, `urgency`, `source`, `repo`, `change`, `depends_on`, `ai_budget_usd`, `external_ref`, `revision`, `lane_revision`, `previous_lane`, `created`, `updated`, `comment_count`, `open_questions`, `run`. An unset optional field SHALL be `null`, except `depends_on`, a list (`[]` when empty). The card answered by a create, a read of one card or an edit SHALL also have `body`.

#### Scenario: Created card has every field
- **GIVEN** a board `alpha` exists
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards` with `{"title": "Fix the login page", "actor": "owner"}`
- **THEN** the response body has exactly the keys `id`, `board`, `title`, `lane`, `type`, `goal`, `impact`, `urgency`, `source`, `repo`, `change`, `depends_on`, `ai_budget_usd`, `external_ref`, `revision`, `lane_revision`, `previous_lane`, `created`, `updated`, `comment_count`, `open_questions`, `run` and `body`
- **AND** `board` is `"alpha"`, `depends_on` is `[]`, `body` is `""`, `comment_count` is 0, `open_questions` is `[]`, and `type`, `goal`, `impact`, `urgency`, `source`, `repo`, `change`, `ai_budget_usd`, `external_ref`, `previous_lane` and `run` are `null`

### Requirement: Read one card
`GET /api/v1/boards/<board>/cards/<id>` SHALL answer 200 with the card: exactly the card field keys and `body`. It SHALL answer 404 when the board has no card with that id, including a card that exists on another board. It SHALL change nothing.

#### Scenario: Read a card with its body
- **GIVEN** a client created a card on `alpha` with `"body": "Steps:\n1. Look"` and got the create response
- **WHEN** the client sends `GET /api/v1/boards/alpha/cards/<id>`
- **THEN** the response status is 200, the body has exactly the keys `id`, `board`, `title`, `lane`, `type`, `goal`, `impact`, `urgency`, `source`, `repo`, `change`, `depends_on`, `ai_budget_usd`, `external_ref`, `revision`, `lane_revision`, `previous_lane`, `created`, `updated`, `comment_count`, `open_questions`, `run` and `body`, and it equals the create response

#### Scenario: Read reflects a move
- **GIVEN** a card `<id>` on `alpha` was moved to `verify`
- **WHEN** a client sends `GET /api/v1/boards/alpha/cards/<id>`
- **THEN** `lane` is `"verify"` and `revision` and `updated` equal the move response's

#### Scenario: Read reflects comments
- **GIVEN** a card `<id>` on `alpha` got a comment and then a question, through the API
- **WHEN** a client sends `GET /api/v1/boards/alpha/cards/<id>`
- **THEN** `comment_count` is 2 and `open_questions` is `["c2"]`

#### Scenario: Read reflects the run of the current visit
- **GIVEN** a card `<id>` on `alpha` was moved to `propose` and then claimed by `dispatcher` through the API (the `card-runs` spec)
- **WHEN** a client sends `GET /api/v1/boards/alpha/cards/<id>`
- **THEN** `run` has `id` `"r1"`, `state` `"claimed"`, `claimed_by` `"dispatcher"` and `ended` `null`, and `revision` is 2

#### Scenario: Read of a card that does not exist
- **WHEN** a client sends `GET /api/v1/boards/alpha/cards/task-999999`
- **THEN** the response status is 404 with a JSON `error` body

#### Scenario: Read through another board
- **GIVEN** card `<b>` exists on board `beta`, and board `alpha` exists
- **WHEN** a client sends `GET /api/v1/boards/alpha/cards/<b>`
- **THEN** the response status is 404

### Requirement: Dependencies
On create, `depends_on` MAY be given as a JSON array of card ids. Each id SHALL name an existing card on the same board, and no id SHALL appear twice; otherwise the create SHALL be refused. The server SHALL store and return the list in the order given. It SHALL NOT refuse a move because of a card's dependencies. A card whose dependencies are not all in `done` lanes SHALL NOT be claimed for a run (the `card-runs` spec).

#### Scenario: Dependency is stored and returned
- **GIVEN** card `<a>` exists on board `alpha`
- **WHEN** a client creates a card on `alpha` with `"depends_on": ["<a>"]`
- **THEN** the response status is 201 and `depends_on` is `["<a>"]`
- **AND** `GET /api/v1/boards/alpha/cards` shows the new card with `depends_on` `["<a>"]`

#### Scenario: Dependency on a missing card is refused
- **GIVEN** no card `task-999999` exists
- **WHEN** a client creates a card on `alpha` with `"depends_on": ["task-999999"]`
- **THEN** the response status is 400 and no file is added under `boards/alpha/cards/`

#### Scenario: Dependency on another board is refused
- **GIVEN** card `<b>` exists on board `beta`
- **WHEN** a client creates a card on `alpha` with `"depends_on": ["<b>"]`
- **THEN** the response status is 400 and no file is added under `boards/alpha/cards/`

#### Scenario: Dependencies do not block moves
- **GIVEN** card `<c>` on `alpha` depends on card `<a>`, and `<a>` is in `inbox`
- **WHEN** a client moves `<c>` to `implement`
- **THEN** the response status is 200 with `lane` `"implement"`

#### Scenario: Dependencies block a claim
- **GIVEN** card `<c>` on `alpha` depends on card `<a>`, `<a>` is in `inbox`, and `<c>` was moved to `implement`
- **WHEN** a client claims `<c>` with actor `dispatcher` and its `lane_revision`
- **THEN** the response status is 409 with `reason` `"blocked"`

#### Scenario: Duplicate dependency is refused
- **GIVEN** card `<a>` exists on board `alpha`
- **WHEN** a client creates a card on `alpha` with `"depends_on": ["<a>", "<a>"]`
- **THEN** the response status is 400 and no file is added under `boards/alpha/cards/`

#### Scenario: Dependencies must be a list
- **GIVEN** card `<a>` exists on board `alpha`
- **WHEN** a client creates a card on `alpha` with `"depends_on": "<a>"`
- **THEN** the response status is 400 and no file is added under `boards/alpha/cards/`

### Requirement: Invalid move is refused without effect
A move SHALL answer 404 when the board has no card with the given id (including a card on another board), and 400 when the body is not a JSON object, `lane` is missing or not the slug of a lane of the board's workflow, or `actor` is missing, empty or only whitespace, or the body has a key other than `lane`, `actor`, `revision` and `lane_revision`, or either revision is given but is not a positive JSON integer. A refused move SHALL leave every card file byte-for-byte unchanged and emit no event.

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

#### Scenario: Move to a lane of another board's workflow
- **GIVEN** board `docs` was created with the `document-review` example of the `board-workflows` spec, and card `<id>` is in `inbox` on `alpha`, which has the default workflow
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards/<id>/move` with `{"lane": "drafted", "actor": "owner"}`
- **THEN** the response status is 400
- **AND** the card file is byte-for-byte unchanged and no event is emitted

#### Scenario: Move with a lane revision that is not an integer
- **GIVEN** a card `<id>` in `inbox` on `alpha` at `lane_revision` 1
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards/<id>/move` with `{"lane": "propose", "actor": "owner", "lane_revision": 1.5}`
- **THEN** the response status is 400
- **AND** the card file is byte-for-byte unchanged and no event is emitted
