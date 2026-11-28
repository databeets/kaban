# Spec Delta

## ADDED Requirements

### Requirement: Move based on a lane revision
`card move` SHALL take `--lane-revision <n>` and send `n` as `lane_revision` in the move body, with or without `--revision`; the body SHALL then hold it besides what "Move based on a revision" names. A `--lane-revision` that is not a positive integer SHALL exit 2 without a request, and a refused stale move SHALL exit 5 with the card as "A conflict carries the current card" says. With `--lane-revision` given, that text line SHALL also name the card's `lane_revision` as `lane revision <n>`.

#### Scenario: Lane revision in the move
- **GIVEN** a stand-in on port `Q` records every request it receives and answers `POST /api/v1/boards/alpha/cards/task-0001/move` with 200 and `{"id": "task-0001", "board": "alpha", "title": "A", "lane": "approve", "revision": 4}`
- **WHEN** the checker runs `kaban card move task-0001 approve --lane-revision 2 --board alpha --actor dispatcher --url http://127.0.0.1:Q`
- **THEN** the exit code is 0 and the request's body parses as JSON equal to `{"lane": "approve", "actor": "dispatcher", "lane_revision": 2}`

#### Scenario: The card has left the visit
- **GIVEN** a card `<id>` on board `alpha` was moved through the API to `propose`, then to `inbox` and back to `propose`, so its `lane_revision` is 4
- **WHEN** the checker runs `kaban card move <id> approve --lane-revision 2 --board alpha --actor dispatcher --json`
- **THEN** the exit code is 5, standard output is empty, standard error is one JSON object whose `card` has `lane` `"propose"` and `lane_revision` 4, and the card through the API is still in `propose`

#### Scenario: The conflict names the lane revision
- **GIVEN** a stand-in on port `Q` answers `POST /api/v1/boards/alpha/cards/task-0001/move` with 409 and `{"error": "stale lane revision", "card": {"id": "task-0001", "board": "alpha", "title": "A", "lane": "propose", "revision": 6, "lane_revision": 4, "body": ""}}`
- **WHEN** the checker runs `kaban card move task-0001 approve --lane-revision 2 --board alpha --actor dispatcher --url http://127.0.0.1:Q`
- **THEN** the exit code is 5, standard output is empty, and standard error is one line containing `stale lane revision`, `revision 6` and `lane revision 4`

#### Scenario: Bad lane revisions
- **GIVEN** a stand-in on port `Q` records every request it receives
- **WHEN** the checker runs `kaban card move task-0001 approve --board alpha --url http://127.0.0.1:Q` with `--lane-revision 0`, then `--lane-revision 1.5`, then `--lane-revision two`
- **THEN** each run exits 2 and the stand-in has received no request
