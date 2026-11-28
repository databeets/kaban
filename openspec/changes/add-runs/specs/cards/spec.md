# Spec Delta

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

#### Scenario: Read reflects an open run
- **GIVEN** a card `<id>` on `alpha` was moved to `propose` and then claimed by `dispatcher` through the API (the `card-runs` spec)
- **WHEN** a client sends `GET /api/v1/boards/alpha/cards/<id>`
- **THEN** `run` has `id` `"r1"` and `state` `"claimed"`, and `revision` is 2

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
