# Spec Delta

## MODIFIED Requirements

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
