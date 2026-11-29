# Spec Delta

## MODIFIED Requirements

### Requirement: A conflict carries the current card
For a refusal with status 409 whose body holds `card` as a JSON object, from any command, the client SHALL with `--json` add the key `card` to the JSON error object, equal as parsed JSON to that `card`, and without `--json` write one line holding the server's `error` text and the card's `revision`. Every other error object SHALL hold no `card` key. A 409 SHALL exit 5 with or without `card`.

#### Scenario: Conflict card as JSON
- **GIVEN** a stand-in on port `Q` answers `PATCH /api/v1/boards/alpha/cards/task-0001` with 409 and `{"error": "stale revision", "card": {"id": "task-0001", "board": "alpha", "title": "Now", "lane": "propose", "revision": 4, "lane_revision": 2, "body": "Text"}}`
- **WHEN** the checker runs `kaban card edit task-0001 --title X --revision 3 --board alpha --url http://127.0.0.1:Q --json`
- **THEN** the exit code is 5, standard output is empty, and standard error is one JSON object with exactly the keys `error`, `status` and `card`: `error` `"stale revision"`, `status` 409, and `card` equal to the stand-in's `card`

#### Scenario: Conflict card as text
- **GIVEN** the stand-in of "Conflict card as JSON"
- **WHEN** the checker runs `kaban card edit task-0001 --title X --revision 3 --board alpha --url http://127.0.0.1:Q`
- **THEN** the exit code is 5, standard output is empty, and standard error is one line containing `stale revision` and `revision 4`

#### Scenario: Conflict without a card
- **GIVEN** a card `<id>` on board `alpha` at revision 1, and the checker then replaces the whole content of that card's file in the data directory with the text `oops`, which is not a valid hand edit (`card-files`)
- **WHEN** the checker runs `kaban card edit <id> --title X --revision 1 --board alpha --json`
- **THEN** the exit code is 5, standard output is empty, and standard error is one JSON object with exactly the keys `error` and `status`, `status` being 409

#### Scenario: No card outside a 409
- **GIVEN** a stand-in on port `Q` answers every request with 400 and `{"error": "bad edit", "card": {"id": "task-0001", "board": "alpha", "title": "A", "lane": "inbox", "revision": 1, "body": ""}}`
- **WHEN** the checker runs `kaban card edit task-0001 --title X --revision 1 --board alpha --url http://127.0.0.1:Q --json`
- **THEN** the exit code is 1, standard output is empty, and standard error is one JSON object with exactly the keys `error` and `status`, `status` being 400
