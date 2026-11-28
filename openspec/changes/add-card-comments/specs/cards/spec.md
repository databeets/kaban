# Spec Delta

## MODIFIED Requirements

### Requirement: Card fields
A card in the API SHALL be a JSON object with exactly the keys `id`, `board`, `title`, `lane`, `type`, `goal`, `impact`, `urgency`, `source`, `repo`, `change`, `depends_on`, `ai_budget_usd`, `external_ref`, `revision`, `lane_revision`, `previous_lane`, `created`, `updated`, `comment_count`, `open_questions`. An unset optional field SHALL be `null`, except `depends_on`, which SHALL be a list (`[]` when empty). The card answered by a create, a read of one card or an edit SHALL also have `body`.

#### Scenario: Created card has every field
- **GIVEN** a board `alpha` exists
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards` with `{"title": "Fix the login page", "actor": "owner"}`
- **THEN** the response body has exactly the keys `id`, `board`, `title`, `lane`, `type`, `goal`, `impact`, `urgency`, `source`, `repo`, `change`, `depends_on`, `ai_budget_usd`, `external_ref`, `revision`, `lane_revision`, `previous_lane`, `created`, `updated`, `comment_count`, `open_questions` and `body`
- **AND** `board` is `"alpha"`, `depends_on` is `[]`, `body` is `""`, `comment_count` is 0, `open_questions` is `[]`, and `type`, `goal`, `impact`, `urgency`, `source`, `repo`, `change`, `ai_budget_usd`, `external_ref` and `previous_lane` are `null`

### Requirement: Read one card
`GET /api/v1/boards/<board>/cards/<id>` SHALL answer 200 with the card: exactly the card field keys and `body`. It SHALL answer 404 when the board has no card with that id, including a card that exists on another board. It SHALL change nothing.

#### Scenario: Read a card with its body
- **GIVEN** a client created a card on `alpha` with `"body": "Steps:\n1. Look"` and got the create response
- **WHEN** the client sends `GET /api/v1/boards/alpha/cards/<id>`
- **THEN** the response status is 200, the body has exactly the keys `id`, `board`, `title`, `lane`, `type`, `goal`, `impact`, `urgency`, `source`, `repo`, `change`, `depends_on`, `ai_budget_usd`, `external_ref`, `revision`, `lane_revision`, `previous_lane`, `created`, `updated`, `comment_count`, `open_questions` and `body`, and it equals the create response

#### Scenario: Read reflects a move
- **GIVEN** a card `<id>` on `alpha` was moved to `verify`
- **WHEN** a client sends `GET /api/v1/boards/alpha/cards/<id>`
- **THEN** `lane` is `"verify"` and `revision` and `updated` equal the move response's

#### Scenario: Read reflects comments
- **GIVEN** a card `<id>` on `alpha` got a comment and then a question, through the API
- **WHEN** a client sends `GET /api/v1/boards/alpha/cards/<id>`
- **THEN** `comment_count` is 2 and `open_questions` is `["c2"]`

#### Scenario: Read of a card that does not exist
- **WHEN** a client sends `GET /api/v1/boards/alpha/cards/task-999999`
- **THEN** the response status is 404 with a JSON `error` body

#### Scenario: Read through another board
- **GIVEN** card `<b>` exists on board `beta`, and board `alpha` exists
- **WHEN** a client sends `GET /api/v1/boards/alpha/cards/<b>`
- **THEN** the response status is 404
