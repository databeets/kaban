# cards Specification

## Purpose

Lets a caller create, list and move cards on a board over HTTP, so that the board holds the factory's work items and each one sits in exactly one of the seven lanes.

## Requirements

### Requirement: Card fields
A card in the API SHALL be a JSON object with exactly the keys `id`, `board`, `title`, `lane`, `type`, `goal`, `impact`, `urgency`, `source`, `repo`, `change`, `depends_on`, `ai_budget_usd`, `external_ref`, `revision`, `lane_revision`, `previous_lane`, `created`, `updated`, `comment_count`, `open_questions`, `run`. An unset optional field SHALL be `null`, except `depends_on`, a list (`[]` when empty). The card answered by a create, a read of one card or an edit SHALL also have `body`.

#### Scenario: Created card has every field
- **GIVEN** a board `alpha` exists
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards` with `{"title": "Fix the login page", "actor": "owner"}`
- **THEN** the response body has exactly the keys `id`, `board`, `title`, `lane`, `type`, `goal`, `impact`, `urgency`, `source`, `repo`, `change`, `depends_on`, `ai_budget_usd`, `external_ref`, `revision`, `lane_revision`, `previous_lane`, `created`, `updated`, `comment_count`, `open_questions`, `run` and `body`
- **AND** `board` is `"alpha"`, `depends_on` is `[]`, `body` is `""`, `comment_count` is 0, `open_questions` is `[]`, and `type`, `goal`, `impact`, `urgency`, `source`, `repo`, `change`, `ai_budget_usd`, `external_ref`, `previous_lane` and `run` are `null`

### Requirement: Timestamps
`created` and `updated` SHALL be RFC 3339 timestamps in UTC with whole seconds, in exactly the form `YYYY-MM-DDTHH:MM:SSZ`.

#### Scenario: Timestamp form
- **WHEN** a client creates a card
- **THEN** its `created` and `updated` each match `^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$`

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

### Requirement: Card ids
Every card id SHALL match `^[a-z]{4}-[0-9]{4,}$`: a four-letter prefix, a hyphen and a number. In this version the prefix SHALL always be `task`. The number SHALL be written in decimal, zero-padded to four digits, with more digits only when needed (`task-0001`, `task-9999`, `task-10000`). One counter SHALL serve every board on the server.

#### Scenario: First card on a fresh server
- **GIVEN** the server is started on an empty data directory and board `alpha` is created
- **WHEN** a client creates a card on `alpha`
- **THEN** the card's `id` is `task-0001`

#### Scenario: Ids are shared across boards
- **GIVEN** boards `alpha` and `beta` exist and the last card created on the server has number `n`
- **WHEN** a client creates a card on `alpha`, then one on `beta`, then one on `alpha`
- **THEN** their ids carry the numbers `n+1`, `n+2` and `n+3`, each written as `task-` plus the number zero-padded to four digits

#### Scenario: Ids grow past four digits
- **GIVEN** 9999 cards have been created on a fresh server
- **WHEN** a client creates one more card
- **THEN** its `id` is `task-10000`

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

### Requirement: Optional field values
On create: `type` SHALL be `change`, `note` or `duty:<name>` as defined under "Duty type names"; `impact` and `urgency` SHALL be JSON integers from 1 to 3 (not booleans, decimals or strings); `ai_budget_usd` SHALL be a non-negative JSON number (not a boolean or string), meaning a budget in US dollars; `goal`, `source`, `repo`, `change` and `external_ref` SHALL be strings, with no check of their content. Any other value SHALL be refused.

#### Scenario: Goal accepts any string
- **WHEN** a client creates a card with `"goal": "sideways"`
- **THEN** the response status is 201 and `goal` is `"sideways"`

#### Scenario: AI budget is stored and returned
- **WHEN** a client creates a card with `"ai_budget_usd": 2.5`
- **THEN** the response status is 201 and `ai_budget_usd` is `2.5`

#### Scenario: Out-of-range impact is refused
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards` with `{"title": "A", "actor": "owner", "impact": 5}`
- **THEN** the response status is 400
- **AND** no file is added under `boards/alpha/cards/` in the data directory and no event is emitted

#### Scenario: Boolean impact is refused
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards` with `{"title": "A", "actor": "owner", "impact": true}`
- **THEN** the response status is 400 and no file is added under `boards/alpha/cards/`

#### Scenario: Negative budget is refused
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards` with `{"title": "A", "actor": "owner", "ai_budget_usd": -1}`
- **THEN** the response status is 400 and no file is added under `boards/alpha/cards/`

#### Scenario: Accepted type values
- **WHEN** a client creates three cards on `alpha` with `type` `"change"`, `"note"` and `"duty:triage"`
- **THEN** each answers 201 with that `type`

#### Scenario: Unknown type is refused
- **WHEN** a client creates a card on `alpha` with `"title": "A"`, `"actor": "owner"` and `"type": "bug"`
- **THEN** the response status is 400 and no file is added under `boards/alpha/cards/`

#### Scenario: Duty without a name is refused
- **WHEN** a client creates a card on `alpha` with `"title": "A"`, `"actor": "owner"` and `"type": "duty:"`
- **THEN** the response status is 400 and no file is added under `boards/alpha/cards/`

#### Scenario: Decimal impact is refused
- **WHEN** a client creates a card on `alpha` with `"title": "A"`, `"actor": "owner"` and `"impact": 2.5`
- **THEN** the response status is 400 and no file is added under `boards/alpha/cards/`

#### Scenario: String urgency is refused
- **WHEN** a client creates a card on `alpha` with `"title": "A"`, `"actor": "owner"` and `"urgency": "2"`
- **THEN** the response status is 400 and no file is added under `boards/alpha/cards/`

#### Scenario: Free-text fields must be strings
- **WHEN** a client sends five creates on `alpha`, each with `"title": "A"`, `"actor": "owner"` and one of `goal`, `source`, `repo`, `change` or `external_ref` set to the number `7`
- **THEN** each answers 400 and no file is added under `boards/alpha/cards/`

#### Scenario: String budget is refused
- **WHEN** a client creates a card on `alpha` with `"title": "A"`, `"actor": "owner"` and `"ai_budget_usd": "2.5"`
- **THEN** the response status is 400 and no file is added under `boards/alpha/cards/`

### Requirement: Null means unset
In a card create, a documented optional field given as JSON `null` SHALL be treated as not given: it is unset, and `depends_on: null` is an empty list. This applies to no other key: in a board create, a card create or a move, a key that is not documented for that request SHALL be refused with 400 whatever its value, `null` included, and a required field given as `null` SHALL be refused with 400.

#### Scenario: Null optional fields
- **WHEN** a client creates a card on `alpha` with `{"title": "A", "actor": "owner", "type": null, "impact": null, "depends_on": null}`
- **THEN** the response status is 201 with `type` `null`, `impact` `null` and `depends_on` `[]`
- **AND** the card file's frontmatter has no `type`, `impact` or `depends_on` key

#### Scenario: Null title
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards` with `{"title": null, "actor": "owner"}`
- **THEN** the response status is 400 and no file is added under `boards/alpha/cards/`

#### Scenario: Unknown null key on board create
- **WHEN** a client sends `POST /api/v1/boards` with `{"key": "beta", "name": "B", "actor": "owner", "lanes": null}`
- **THEN** the response status is 400 with a JSON `error` body
- **AND** `GET /api/v1/boards` lists no board `beta`

#### Scenario: Unknown null keys on card create
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards` with `{"title": "A", "actor": "owner", "lane": null, "id": null, "revision": null}`
- **THEN** the response status is 400 and no file is added under `boards/alpha/cards/`
- **AND** no event is emitted

#### Scenario: Unknown null key on move
- **GIVEN** a card `<id>` in `inbox` on `alpha`
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards/<id>/move` with `{"lane": "propose", "actor": "owner", "foo": null}`
- **THEN** the response status is 400
- **AND** the card file is byte-for-byte unchanged and no event is emitted

### Requirement: Duty type names
In `type: duty:<name>`, `<name>` SHALL be one or more characters, none of which has the Unicode White_Space property (this includes the space, U+00A0 and U+3000). Any other `duty:` value SHALL be refused with 400.

#### Scenario: Space in a duty name is refused
- **WHEN** a client creates a card on `alpha` with `"title": "A"`, `"actor": "owner"` and `"type": "duty:weekly review"`
- **THEN** the response status is 400 and no file is added under `boards/alpha/cards/`

#### Scenario: Leading space in a duty name is refused
- **WHEN** a client creates a card on `alpha` with `"title": "A"`, `"actor": "owner"` and `"type": "duty: triage"`
- **THEN** the response status is 400 and no file is added under `boards/alpha/cards/`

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

### Requirement: Invalid create is refused without effect
A create SHALL be refused with 400 when the body is not a JSON object, when `title` is missing, empty, only whitespace or contains a line break, when `actor` is missing, empty or only whitespace, or when the body has a key other than `title`, `actor`, `body`, `type`, `goal`, `impact`, `urgency`, `source`, `repo`, `change`, `depends_on`, `ai_budget_usd` and `external_ref`. A refused create SHALL write nothing and emit no event.

#### Scenario: Missing title
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards` with `{"actor": "owner"}`
- **THEN** the response status is 400
- **AND** no file is added under `boards/alpha/cards/`, `GET /api/v1/boards/alpha/cards` returns the same cards as before, and no event is emitted

#### Scenario: Missing actor on create
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards` with `{"title": "Fix the login page"}`
- **THEN** the response status is 400 and no file is added under `boards/alpha/cards/`

#### Scenario: Server-assigned field in a create
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards` with `{"title": "A", "actor": "owner", "lane": "implement"}`
- **THEN** the response status is 400 and no file is added under `boards/alpha/cards/`

#### Scenario: Empty title
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards` with `{"title": "", "actor": "owner"}`
- **THEN** the response status is 400 and no file is added under `boards/alpha/cards/`

#### Scenario: Whitespace-only title
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards` with `{"title": "   ", "actor": "owner"}`
- **THEN** the response status is 400 and no file is added under `boards/alpha/cards/`

#### Scenario: Multi-line title
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards` with `{"title": "A\nB", "actor": "owner"}`
- **THEN** the response status is 400 and no file is added under `boards/alpha/cards/`

#### Scenario: Empty actor on create
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards` with `{"title": "A", "actor": ""}`
- **THEN** the response status is 400 and no file is added under `boards/alpha/cards/`

#### Scenario: Card body that is not an object
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards` with `"Fix the login page"`
- **THEN** the response status is 400 and no file is added under `boards/alpha/cards/`

#### Scenario: Whitespace-only actor on create
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards` with `{"title": "A", "actor": "   "}`
- **THEN** the response status is 400 and no file is added under `boards/alpha/cards/`

### Requirement: Error responses
Every refused request SHALL answer with a JSON object containing a non-empty string `error` describing the reason. This includes 405 for a method an endpoint does not support.

#### Scenario: Refusal has an error message
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards` with `{"actor": "owner"}`
- **THEN** the response body is a JSON object whose `error` is a non-empty string

#### Scenario: Not found has an error message
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards/task-999999/move` with `{"lane": "propose", "actor": "owner"}`
- **THEN** the response status is 404 and the body is a JSON object whose `error` is a non-empty string

#### Scenario: Conflict has an error message
- **GIVEN** a board `alpha` exists
- **WHEN** a client sends `POST /api/v1/boards` with `{"key": "alpha", "name": "Again", "actor": "owner"}`
- **THEN** the response status is 409 and the body is a JSON object whose `error` is a non-empty string

#### Scenario: Wrong method has an error message
- **WHEN** a client sends `DELETE /api/v1/boards`
- **THEN** the response status is 405 and the body is a JSON object whose `error` is a non-empty string

#### Scenario: Bad query has an error message
- **WHEN** a client sends `GET /api/v1/boards/alpha/cards?lane=done`
- **THEN** the response status is 400 and the body is a JSON object whose `error` is a non-empty string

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

### Requirement: Move to the current lane changes nothing
A move to the lane the card is already in SHALL answer 200 with the card unchanged: same `revision`, same `updated`, no change to its file, and no event.

#### Scenario: Same-lane move
- **GIVEN** a card in `propose` at revision 2
- **WHEN** a client moves it to `propose`
- **THEN** the response status is 200 with `revision` 2 and the same `updated` as before
- **AND** the card file is byte-for-byte unchanged and no event is emitted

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

### Requirement: Lane entry time
The server SHALL keep for every card its lane entry time, the time it entered its current lane: its `created` when it is created, and the move's time, equal to the moved card's `updated`, on each move that changes its lane. It SHALL NOT be a key of the card object; the overview shows it as `lane_entered` (the `overview` spec).

#### Scenario: Lane entry time of a new card
- **GIVEN** board `small` was created with the workflow `{"start": "ask", "lanes": [{"slug": "ask", "name": "Ask", "kind": "gate"}, {"slug": "done", "name": "Done", "kind": "done"}], "transitions": [{"from": "ask", "to": "done", "by": ["owner"]}]}`
- **WHEN** a client creates a card on `small` and then sends `GET /api/v1/overview`
- **THEN** the card's entry in group `waiting-on-me` has `lane_entered` equal to the create response's `created`

#### Scenario: Lane entry time after a move
- **GIVEN** card `<a>` on board `alpha`, which has the default workflow, is in `inbox`
- **WHEN** a client moves `<a>` to `approve`, the move answering with `updated` `U`, and then sends `GET /api/v1/overview`
- **THEN** the entry for `<a>` has `lane_entered` `U`

#### Scenario: Not a card field
- **GIVEN** card `<a>` on board `alpha` was moved to `approve`
- **WHEN** a client sends `GET /api/v1/boards/alpha/cards/<a>` and `GET /api/v1/boards/alpha/cards`
- **THEN** neither the card nor its list entry has a key `lane_entered`

### Requirement: What keeps the lane entry time
Only a create and a move that changes the card's lane SHALL set the lane entry time. An edit, a move to the card's current lane, a comment, a claim, a report, a workflow replacement and a restart SHALL leave it as it was.

#### Scenario: An edit leaves it
- **GIVEN** card `<a>` on board `alpha` was moved to `approve`, answering with `updated` `U`
- **WHEN** at least one second later a client edits `<a>`'s title with its revision, the edit answering with a later `updated`, and then sends `GET /api/v1/overview`
- **THEN** the entry for `<a>` has `lane_entered` `U`

#### Scenario: A move within the lane leaves it
- **GIVEN** card `<a>` on board `alpha` was moved to `approve`, answering with `updated` `U`
- **WHEN** a client moves `<a>` to `approve` again and then sends `GET /api/v1/overview`
- **THEN** the entry for `<a>` has `lane_entered` `U`

#### Scenario: A restart keeps it
- **GIVEN** card `<a>` on board `alpha` was moved to `approve`, answering with `updated` `U`, then edited one second later, and the server was then stopped
- **WHEN** the server is started on the same data directory and a client sends `GET /api/v1/overview`
- **THEN** the entry for `<a>` has `lane_entered` `U`

### Requirement: Numbers of deleted cards
The number of a card of a deleted board (`board-deletion`) SHALL never be given to a new card, also after a restart: at start, every file `deleted-boards/<folder>/cards/<name>.md` in the data directory whose `<name>` is a card id SHALL count, for "Card numbers are never reused", as a card created on the server with that number, also through a `<folder>` or `cards` that is a symbolic link. The server SHALL read nothing else of those files and write nothing there.

#### Scenario: Not reused after a restart
- **GIVEN** the last card created on the server has number `n` and is on board `alpha`; a client deleted `alpha`; and the server was stopped and started again on the same data directory
- **WHEN** a client creates a card on board `beta`
- **THEN** the card's number is `n+1`

#### Scenario: A card file put in the deleted place by hand
- **GIVEN** the last card created on the server has number `n`, the server is stopped, and a person writes the file `deleted-boards/old-20260101T000000Z/cards/task-<n+5>.md` (the number zero-padded to four digits) with the text `Mine`
- **WHEN** the server is started again and a client creates a card
- **THEN** the card's number is `n+6`, and the file still holds exactly the text `Mine`

#### Scenario: A board whose folder is a link
- **GIVEN** the server is stopped, a folder `P` outside the data directory holds a complete board folder for key `alpha` with one card, whose number `n` is the highest on the server, `boards/alpha` is a symbolic link to it, and the server is started
- **WHEN** a client deletes `alpha`, the server is stopped and started again, and a client creates board `alpha` and a card on it
- **THEN** the card's number is `n+1`

#### Scenario: Other files do not count
- **GIVEN** the last card created on the server has number `n`, the server is stopped, and a person writes the file `deleted-boards/old-20260101T000000Z/cards/notes-<n+5>.md` and the file `deleted-boards/task-<n+9>.md`
- **WHEN** the server is started again and a client creates a card
- **THEN** the card's number is `n+1`
