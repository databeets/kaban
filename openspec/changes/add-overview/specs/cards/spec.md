# Spec Delta

## ADDED Requirements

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
