# Spec Delta

## ADDED Requirements

### Requirement: Lane entry time in a card file
In addition to the keys "File format" names, a card file's frontmatter SHALL hold `lane_entered`, a timestamp string in the `cards` spec's form equal to the card's lane entry time (the `cards` spec), exactly when that time differs from the card's `updated`. The server SHALL write it after `updated`. A card file written for a create or for a move that changes the lane SHALL NOT hold it.

#### Scenario: Created and moved cards keep their keys
- **GIVEN** a client created card `<a>` on `alpha` with only `title` and `actor`, and moved it to `verify`
- **WHEN** the checker reads `<a>`'s file
- **THEN** its frontmatter has exactly the keys `id`, `board`, `title`, `lane`, `revision`, `lane_revision`, `previous_lane`, `created` and `updated`

#### Scenario: Written after an edit
- **GIVEN** card `<a>` on `alpha` was moved to `verify`, answering with `updated` `U`
- **WHEN** at least one second later a client edits `<a>`'s title with its revision and receives the 200 response
- **THEN** `<a>`'s file's frontmatter has `lane_entered` equal to `U`, a later `updated`, and the line `lane_entered` directly after the line `updated`

#### Scenario: Gone again after the next move
- **GIVEN** card `<a>` of the scenario above, whose file holds `lane_entered`
- **WHEN** a client moves `<a>` to `archive`
- **THEN** its file's frontmatter has no key `lane_entered`

### Requirement: Files without a lane entry time
A card file without `lane_entered` SHALL be read as having entered its lane at its `updated`. A card file whose `lane_entered` is not a timestamp string in the `cards` spec's form SHALL count as an invalid card file. The server SHALL NOT rewrite a file because of this key until the card is next changed.

#### Scenario: Old card file
- **GIVEN** the server is stopped and a card file of board `alpha`, which has the default workflow, has `lane: approve`, `revision: 3`, `lane_revision: 2`, `updated` 1 day before now, and no `lane_entered` key
- **WHEN** the server is started and a client sends `GET /api/v1/overview`
- **THEN** the card's entry in group `waiting-on-me` has `lane_entered` equal to the file's `updated`, and the file is byte-for-byte unchanged

#### Scenario: Lane entry time read from the file
- **GIVEN** the server is stopped and a card file of board `alpha` in `approve` has been edited to add `lane_entered` 3 days before now, after its `updated` line
- **WHEN** the server is started and a client sends `GET /api/v1/overview`
- **THEN** the card's entry has that `lane_entered`, and the file is byte-for-byte unchanged

#### Scenario: Lane entry time that is not a timestamp
- **GIVEN** the server is stopped and a card file of board `alpha` has been edited to add the line `lane_entered: soon`
- **WHEN** the server is started on that data directory
- **THEN** the process exits with a non-zero status without listening, its standard error names that card file, and every file in the data directory is byte-for-byte unchanged
