# Spec Delta

## MODIFIED Requirements

### Requirement: A stale lane revision in the order of checks
In "Order of checks", a move's `lane_revision` that is not a positive JSON integer SHALL count as body validation (400), and a `lane_revision` that differs from the card's as a conflict (409), like a stale `revision`: after the workflow's rules and before a hand-edited file.

#### Scenario: Workflow's rules before a stale lane revision
- **GIVEN** board `docs` was created with the `document-review` example of the `board-workflows` spec and card `<id>` is in `drafted` at `lane_revision` 1
- **WHEN** a client sends `POST /api/v1/boards/docs/cards/<id>/move` with `{"lane": "open-for-comment", "actor": "agent:writer", "lane_revision": 7}`
- **THEN** the response status is 403

#### Scenario: Stale lane revision before a hand-edited file
- **GIVEN** the server is running, card `<id>` on `alpha` is in `propose` at `lane_revision` 2, and a person then replaces the whole content of the card file with the text `oops`, which is not a valid hand edit (`card-files`)
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards/<id>/move` with `{"lane": "approve", "actor": "owner", "lane_revision": 1}`
- **THEN** the response status is 409 with a JSON body holding `card`, and the card file still holds exactly `oops`
