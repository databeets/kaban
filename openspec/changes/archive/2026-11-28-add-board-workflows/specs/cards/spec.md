# Spec Delta

## ADDED Requirements

### Requirement: Previous lane
Every card SHALL carry `previous_lane`: the lane it was in before it entered its current lane, or `null` if it has not changed lane since it was created. A move that changes the lane SHALL set it to the lane the card left; a move to the current lane and an edit SHALL NOT change it. A client SHALL NOT set it.

#### Scenario: New card has no previous lane
- **WHEN** a client creates a card on `alpha`
- **THEN** the response has `previous_lane` `null`

#### Scenario: A move records the lane left
- **GIVEN** a card `<id>` in `inbox` on `alpha`
- **WHEN** a client moves it to `propose` and then to `needs-input`
- **THEN** the first response has `previous_lane` `"inbox"` and the second `previous_lane` `"propose"`

#### Scenario: An edit keeps the previous lane
- **GIVEN** a card `<id>` on `alpha` was moved from `inbox` to `verify` and is at revision 2
- **WHEN** a client sends `PATCH /api/v1/boards/alpha/cards/<id>` with `{"revision": 2, "actor": "owner", "title": "New"}`
- **THEN** the response has `previous_lane` `"inbox"`

#### Scenario: Previous lane cannot be set on create
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards` with `{"title": "A", "actor": "owner", "previous_lane": "verify"}`
- **THEN** the response status is 400 and no file is added under `boards/alpha/cards/`

#### Scenario: Previous lane cannot be set by an edit
- **GIVEN** a card `<id>` on `alpha` at revision 1
- **WHEN** a client sends `PATCH /api/v1/boards/alpha/cards/<id>` with `{"revision": 1, "actor": "owner", "previous_lane": "verify"}`
- **THEN** the response status is 400
- **AND** the card file is byte-for-byte unchanged and no event is emitted

## MODIFIED Requirements

### Requirement: Card fields
A card returned by the API SHALL be a JSON object with exactly the keys `id`, `board`, `title`, `lane`, `type`, `goal`, `impact`, `urgency`, `source`, `repo`, `change`, `depends_on`, `ai_budget_usd`, `external_ref`, `revision`, `lane_revision`, `previous_lane`, `created`, `updated`. An unset optional field SHALL be `null`, except `depends_on`, which SHALL be a list (`[]` when empty). A card returned by a create, by reading one card or by an edit SHALL also have `body`.

#### Scenario: Created card has every field
- **GIVEN** a board `alpha` exists
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards` with `{"title": "Fix the login page", "actor": "owner"}`
- **THEN** the response body has exactly the keys `id`, `board`, `title`, `lane`, `type`, `goal`, `impact`, `urgency`, `source`, `repo`, `change`, `depends_on`, `ai_budget_usd`, `external_ref`, `revision`, `lane_revision`, `previous_lane`, `created`, `updated` and `body`
- **AND** `board` is `"alpha"`, `depends_on` is `[]`, `body` is `""`, and `type`, `goal`, `impact`, `urgency`, `source`, `repo`, `change`, `ai_budget_usd`, `external_ref` and `previous_lane` are `null`

### Requirement: Read one card
`GET /api/v1/boards/<board>/cards/<id>` SHALL answer 200 with the card: exactly the card field keys and `body`. It SHALL answer 404 when the board has no card with that id, including a card that exists on another board. It SHALL change nothing.

#### Scenario: Read a card with its body
- **GIVEN** a client created a card on `alpha` with `"body": "Steps:\n1. Look"` and got the create response
- **WHEN** the client sends `GET /api/v1/boards/alpha/cards/<id>`
- **THEN** the response status is 200, the body has exactly the keys `id`, `board`, `title`, `lane`, `type`, `goal`, `impact`, `urgency`, `source`, `repo`, `change`, `depends_on`, `ai_budget_usd`, `external_ref`, `revision`, `lane_revision`, `previous_lane`, `created`, `updated` and `body`, and it equals the create response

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

### Requirement: Lanes
A card's `lane` SHALL be the slug of one of the lanes of its board's workflow (see the `board-workflows` spec). On a board with the default workflow these are `inbox`, `propose`, `approve`, `implement`, `verify`, `needs-input` and `archive`. Any other value SHALL be refused wherever a lane is accepted.

#### Scenario: Card can be in every lane
- **GIVEN** a card on board `alpha`
- **WHEN** the client moves it in turn to `propose`, `approve`, `implement`, `verify`, `needs-input`, `archive` and `inbox`
- **THEN** each move answers 200 with `lane` equal to the requested slug

#### Scenario: Lane slugs are exact
- **GIVEN** a card `<id>` in `inbox` on `alpha`
- **WHEN** a client moves it with `{"lane": "Propose", "actor": "owner"}`
- **THEN** the response status is 400 and the card's `lane` is still `inbox`

#### Scenario: Lanes are the board's own
- **GIVEN** board `docs` was created with the `document-review` example of the `board-workflows` spec and card `<id>` is in `drafted`
- **WHEN** a client moves it with `{"lane": "propose", "actor": "owner"}`
- **THEN** the response status is 400 and the card's `lane` is still `drafted`

### Requirement: Create a card
`POST /api/v1/boards/<board>/cards` with a JSON body SHALL create a card on that board and answer 201 with it. The body SHALL contain `title` (a non-empty single-line string) and `actor` (a non-empty string), and MAY contain `body` (a string, default empty) and the optional fields. The new card SHALL be in the start lane of the board's workflow (`inbox` on a board with the default workflow) at revision 1, with `created` equal to `updated`.

#### Scenario: Create succeeds
- **GIVEN** a board `alpha` exists
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards` with `{"title": "Fix the login page", "actor": "owner", "body": "The button does nothing.", "impact": 2}`
- **THEN** the response status is 201
- **AND** the body has `title` `"Fix the login page"`, `board` `"alpha"`, `lane` `"inbox"`, `revision` 1, `impact` 2, `body` `"The button does nothing."`, and `created` equal to `updated`

#### Scenario: Create in the workflow's start lane
- **GIVEN** board `docs` was created with the `document-review` example of the `board-workflows` spec
- **WHEN** a client sends `POST /api/v1/boards/docs/cards` with `{"title": "Storage design review", "actor": "agent:writer"}`
- **THEN** the response status is 201 with `lane` `"drafted"`, `revision` 1, `lane_revision` 1 and `previous_lane` `null`

### Requirement: List cards
`GET /api/v1/boards/<board>/cards` SHALL answer 200 with a JSON object `{"cards": [...]}` holding every card on that board, each with the card fields and without `body`, in ascending order of card number (oldest first). With `?lane=<slug>` it SHALL hold exactly the board's cards in that lane, in the same order; a slug that is not a lane of the board's workflow SHALL answer 400.

#### Scenario: Created card is listed
- **GIVEN** a client created a card on `alpha` and got its `id`
- **WHEN** the client sends `GET /api/v1/boards/alpha/cards`
- **THEN** `cards` contains one entry with that `id`, equal to the create response without `body`, with exactly the card field keys

#### Scenario: Oldest first
- **GIVEN** a client created three cards on `alpha`, one after another
- **WHEN** the client sends `GET /api/v1/boards/alpha/cards`
- **THEN** `cards` lists them in the order they were created, with ascending numbers

#### Scenario: Cards stay on their board
- **GIVEN** one card on board `alpha` and one card on board `beta`
- **WHEN** a client sends `GET /api/v1/boards/alpha/cards`
- **THEN** `cards` holds exactly the `alpha` card

#### Scenario: Filter by lane
- **GIVEN** three cards in `inbox` and one card moved to `propose`, all on `alpha`
- **WHEN** a client sends `GET /api/v1/boards/alpha/cards?lane=inbox`
- **THEN** `cards` holds exactly the three `inbox` cards

#### Scenario: Unknown lane in filter
- **WHEN** a client sends `GET /api/v1/boards/alpha/cards?lane=done`
- **THEN** the response status is 400

#### Scenario: Lane filter keeps the order
- **GIVEN** a client created four cards on `alpha` one after another and moved the first and third to `propose`
- **WHEN** the client sends `GET /api/v1/boards/alpha/cards?lane=propose`
- **THEN** `cards` lists the first card, then the third

#### Scenario: Filter by a lane of the board's own workflow
- **GIVEN** board `docs` was created with the `document-review` example of the `board-workflows` spec, with two cards in `drafted` and one moved to `open-for-comment`
- **WHEN** a client sends `GET /api/v1/boards/docs/cards?lane=open-for-comment`, and then `GET /api/v1/boards/docs/cards?lane=inbox`
- **THEN** the first answers 200 with exactly the one card, and the second answers 400 with a JSON `error` body

### Requirement: Move a card
`POST /api/v1/boards/<board>/cards/<id>/move` with a JSON body `{"lane": <slug>, "actor": <string>}` SHALL put the card in that lane and answer 200 with the card: exactly the card field keys, without `body`. When the lane differs from the card's current lane, the move SHALL increase `revision` by exactly one, set `lane_revision` to it, `previous_lane` to the lane left and `updated` to the time of the move, and SHALL leave every other field and the body unchanged.

#### Scenario: Move changes lane and revision
- **GIVEN** a card in `inbox` at revision 1 on `alpha`
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards/<id>/move` with `{"lane": "propose", "actor": "agent:triage"}`
- **THEN** the response status is 200 with `lane` `"propose"`, `revision` 2, `lane_revision` 2 and `previous_lane` `"inbox"`, and the body has exactly the card field keys and no `body`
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
A move SHALL answer 404 when the board has no card with the given id (including a card that exists on another board), and 400 when the body is not a JSON object, `lane` is missing or not the slug of a lane of the board's workflow, or `actor` is missing, empty or only whitespace, or the body has a key other than `lane`, `actor` and `revision`, or `revision` is given but is not a positive JSON integer. A refused move SHALL leave every card file byte-for-byte unchanged and emit no event.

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
