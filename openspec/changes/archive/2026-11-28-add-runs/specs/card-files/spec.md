# Spec Delta

## ADDED Requirements

### Requirement: Runs file
A card's runs SHALL be stored in one file `boards/<board>/cards/<id>.runs.jsonl` in the data directory, beside the card's own file. The server SHALL create it with the card's first claim; a card that has never been claimed SHALL have no such file.

#### Scenario: No file before the first claim
- **WHEN** a client creates a card `<id>` on `alpha` and moves it to `propose`
- **THEN** the data directory has no file `boards/alpha/cards/<id>.runs.jsonl`

#### Scenario: First claim creates the file
- **GIVEN** card `<id>` on `alpha` is in `propose` with no runs
- **WHEN** a client claims it and receives the 201 response
- **THEN** the data directory has the regular file `boards/alpha/cards/<id>.runs.jsonl`

### Requirement: Runs file format
A runs file SHALL be UTF-8 text holding one line per run, oldest first, and nothing else. Each line SHALL be one JSON object equal to the run as the API returns it at that moment, with the keys in the order of "Run object" in the `card-runs` spec, and SHALL end with a line feed.

#### Scenario: File matches the runs
- **GIVEN** card `<id>` on `alpha` is in `propose` with no runs
- **WHEN** a client claims it, reports `failed` on `r1`, moves it to `inbox` and back to `propose`, and claims it again with its new `lane_revision` 4, receiving the responses
- **THEN** `boards/alpha/cards/<id>.runs.jsonl` ends with a line feed and holds exactly two lines, the first parsing as JSON equal to the report's response and the second equal to the second claim's response
- **AND** in each line the keys appear in the order `id`, `board`, `card`, `lane`, `lane_revision`, `state`, `skill`, `runner`, `claimed_by`, `reporter`, `claimed`, `started`, `ended`, `end_reason`, `ended_by`, `cost_usd`, `question`, `note`

### Requirement: One run per line
In a runs file, the only control character SHALL be the line feed that ends each line, and the file SHALL hold no raw U+2028 or U+2029. Such characters in a note SHALL be written as JSON escapes.

#### Scenario: Line breaks in a note
- **GIVEN** card `<id>` on `alpha` is in `propose` with the claimed run `r1` and no other run
- **WHEN** a client reports `failed` on `r1` with `"note": "one\ntwo\tthree\u2028four"` (JSON escapes, so the note holds a real line feed, tab and U+2028)
- **THEN** the runs file holds exactly one line, which contains no tab and no U+2028, and which parses as JSON whose `note` is exactly the note sent

### Requirement: Runs file is current when the response is sent
When the server answers a claim, a report or a move that ends a run with success, the runs file SHALL already hold the run as it is after that request.

#### Scenario: File holds the outcome
- **GIVEN** card `<id>` on `alpha` is in `propose` with the claimed run `r1`
- **WHEN** a client reports `done` on `r1` and receives the 200 response
- **THEN** the runs file's last line parses as JSON equal to that response

#### Scenario: File holds the run ended by a move
- **GIVEN** card `<id>` on `alpha` is in `propose` with the claimed run `r1`
- **WHEN** a client moves `<id>` to `inbox` and receives the 200 response
- **THEN** the runs file's last line parses as JSON with `state` `"failed"` and `end_reason` `"card-moved"`, and the card file has `lane: inbox`

### Requirement: Runs survive a restart
On start, the server SHALL serve every card's runs from its runs file with the same values, open runs still open and the card's `run` the same, and SHALL give the card's next run the id one above the highest id in the file.

#### Scenario: Restart with an open run
- **GIVEN** card `<id>` on `alpha` in `propose` had run `r1`, ended `failed`, was moved to `inbox` and back to `propose`, and has run `r2`, on which `running` was reported, and the server was then stopped
- **WHEN** the server is started again on the same data directory
- **THEN** `GET /api/v1/boards/alpha/cards/<id>/runs` answers the same two runs as before, `GET /api/v1/boards/alpha/open-runs` lists `r2`, and the card's `run` has `id` `"r2"` and `state` `"running"`
- **AND** a claim of `<id>` now is refused with `reason` `"run-exists"`, and after `failed` is reported on `r2` and the card leaves `propose` and comes back, the next claim gets the id `r3`

#### Scenario: A line written by hand is read at start
- **GIVEN** card `<id>` on `alpha` is in `propose` at `lane_revision` 2 with no runs, the server is stopped, and a person writes its runs file holding one line, a valid run `r1` of that card with `state` `"failed"`, `lane` `"propose"` and `lane_revision` 2, and a line feed
- **WHEN** the server is started again
- **THEN** the card's runs are exactly that `r1`, the card's `run` has `id` `"r1"` and `state` `"failed"`, and the runs file is byte-for-byte as the person left it

### Requirement: Valid runs file
A runs file SHALL be valid when every line is a JSON object with exactly the run keys, each value follows the `card-runs` spec, `board` and `card` name the file's board and card, ids increase from line to line, no two runs have the same `lane_revision`, the runs agree with the card ("Runs agree with their card"), the file has at most 200 lines, and it ends with a line feed. An empty file SHALL be valid.

#### Scenario: Empty runs file
- **GIVEN** the server is stopped and a person creates an empty file `boards/alpha/cards/<id>.runs.jsonl` for an existing card `<id>` in `propose`
- **WHEN** the server is started and a client claims `<id>`
- **THEN** the server starts, and the claim answers 201 with `id` `"r1"`

#### Scenario: Two runs for one visit
- **GIVEN** the server is stopped, and the runs file of card `<id>` on `alpha`, in `propose` at `lane_revision` 2, holds two lines, `r1` with `state` `"failed"` and `r2` with `state` `"claimed"`, both otherwise valid, each with `lane` `"propose"` and `lane_revision` 2
- **WHEN** the server is started on that data directory
- **THEN** the process exits with a non-zero status without listening, and its standard error names that runs file

### Requirement: Runs agree with their card
In a valid runs file, no run's `lane_revision` SHALL be greater than the card's, a run whose `lane_revision` equals the card's SHALL have the card's `lane`, and every open run's `lane_revision` SHALL equal the card's. A file that breaks any of these SHALL stop the start ("Invalid runs file stops the start").

#### Scenario: Open run for a card that has moved
- **GIVEN** card `<id>` on `alpha` is in `propose` with the claimed run `r1`, the server is stopped, and a person changes the card file to `lane: inbox`
- **WHEN** the server is started on that data directory
- **THEN** the process exits with a non-zero status without listening, its standard error names the runs file, and every file in the data directory is byte-for-byte unchanged

#### Scenario: Run from a later visit
- **GIVEN** the server is stopped, card `<id>` on `alpha` is in `propose` at `lane_revision` 2, and a person writes its runs file holding one line, a run `r1` of that card, otherwise valid, with `state` `"failed"`, `lane` `"propose"` and `lane_revision` 3, and a line feed
- **WHEN** the server is started on that data directory
- **THEN** the process exits with a non-zero status without listening, its standard error names that runs file, and every file in the data directory is byte-for-byte unchanged

#### Scenario: Run of this visit in another lane
- **GIVEN** the server is stopped, card `<id>` on `alpha` is in `propose` at `lane_revision` 2, and a person writes its runs file holding one line, a run `r1` of that card, otherwise valid, with `state` `"failed"`, `lane` `"implement"` and `lane_revision` 2, and a line feed
- **WHEN** the server is started on that data directory
- **THEN** the process exits with a non-zero status without listening, its standard error names that runs file, and every file in the data directory is byte-for-byte unchanged

### Requirement: Runs lines in a person's form
At start, a line of a runs file SHALL also be accepted when a person wrote it with a carriage return before its line feed, or with spaces before or after its JSON object. The server SHALL write the whole file in its own form ("Runs file format") at its next write of it, and SHALL NOT rewrite it before then.

#### Scenario: Carriage returns and spaces from a person
- **GIVEN** card `<id>` on `alpha` was moved to `propose`, to `inbox` and back to `propose`, so its `lane_revision` is 4, with no runs; the server is stopped, and a person writes its runs file holding one line: two spaces, a valid run `r1` of that card with `state` `"failed"`, `lane` `"propose"` and `lane_revision` 2, one space, a carriage return and a line feed
- **WHEN** the server is started on that data directory and a client claims `<id>` with `lane_revision` 4
- **THEN** the server starts, the claim answers 201 with `id` `"r2"`, and the runs file then holds exactly two lines, each starting with `{` and ending with `}` and a line feed, with no carriage return anywhere, the first parsing as JSON equal to the person's run and the second equal to the claim's response

### Requirement: Invalid runs file stops the start
When a runs file is not a valid runs file, cannot be read, is not a regular file, or belongs to no card (no card file with the same id in the same folder), the server SHALL exit with a non-zero status without listening, after writing a message on standard error that names the file, and SHALL change no file in the data directory.

#### Scenario: A line that is not JSON
- **GIVEN** the server is stopped and a person appends the line `remember the milk` to the runs file of card `<id>` on `alpha`
- **WHEN** the server is started on that data directory
- **THEN** the process exits with a non-zero status without listening, its standard error names that runs file, and every file in the data directory is byte-for-byte unchanged

#### Scenario: Runs file without a card
- **GIVEN** the server is stopped, no card `task-9999` exists, and a person creates `boards/alpha/cards/task-9999.runs.jsonl` holding one run line that would be valid for such a card
- **WHEN** the server is started on that data directory
- **THEN** the process exits with a non-zero status without listening, and its standard error names that file

#### Scenario: Last line cut short
- **GIVEN** the server is stopped and the runs file of card `<id>` on `alpha` ends with a valid run line that has no line feed after it
- **WHEN** the server is started on that data directory
- **THEN** the process exits with a non-zero status without listening, and its standard error names that runs file

### Requirement: Hand-edited runs file is not overwritten
When a card's runs file differs from what the server last read or wrote for it, including a file that was deleted, is no longer a regular file, or appeared for a card the server holds no runs for, a claim or report on that card, and a move that would end its open run, SHALL be refused with 409 and the JSON error body, SHALL leave every file as it is, and SHALL emit no event. The 409 body of a claim, a report or such a move SHALL then hold `reason` `file-changed`.

#### Scenario: Report after a hand edit
- **GIVEN** the server is running, card `<id>` on `alpha` is in `propose` with the claimed run `r1`, and a person then changes the `runner` value in its runs file
- **WHEN** a client reports `done` on `r1`
- **THEN** the response status is 409 with `reason` `"file-changed"`
- **AND** the runs file still holds the person's change and no event is emitted

#### Scenario: Runs file made by hand for a card without runs
- **GIVEN** the server is running, card `<id>` on `alpha` is in `propose` with no runs, and a person creates its runs file with one valid line
- **WHEN** a client claims `<id>`
- **THEN** the response status is 409 with `reason` `"file-changed"`, and the file still holds exactly the person's line

#### Scenario: A move that would end a run after a hand edit
- **GIVEN** the server is running, card `<id>` on `alpha` is in `propose` with the claimed run `r1`, and a person then deletes its runs file
- **WHEN** a client moves `<id>` to `inbox`
- **THEN** the response status is 409, and the body has exactly the keys `error` and `reason`, `error` a non-empty string and `reason` `"file-changed"`
- **AND** the card file is byte-for-byte unchanged, the runs file was not recreated, and no event is emitted

### Requirement: Runs hand edits are read at the next start only
While the server runs, it SHALL answer a card's runs, its `run` and the board's open runs from what it last read or wrote, whatever the runs file now holds.

#### Scenario: Reads after a hand edit
- **GIVEN** the server is running, card `<id>` on `alpha` is in `propose` with the claimed run `r1`, and a person then changes that line's `state` to `"done"` in its runs file
- **WHEN** a client sends `GET /api/v1/boards/alpha/cards/<id>/runs/r1` and `GET /api/v1/boards/alpha/cards/<id>`
- **THEN** the run has `state` `"claimed"` and the card's `run` has `id` `"r1"` and `state` `"claimed"`

## MODIFIED Requirements

### Requirement: Hidden entries are ignored
Files and folders whose name starts with a dot, anywhere under the data directory, SHALL be ignored at start, SHALL never be treated as boards or cards, and SHALL never be created, changed or removed by the server, except the lock file `.kaban.lock` at the top of the data directory, which the server creates when it is missing (the `server-config` spec, "One server per data directory").

#### Scenario: Hidden folder under boards
- **GIVEN** a data directory holding board `alpha` with one card, and the server stopped
- **WHEN** a folder `boards/.obsidian/` containing a file `app.json` is added and the server is started
- **THEN** the server starts, `GET /api/v1/boards` lists exactly `alpha`, and `GET /api/v1/boards/alpha/cards` lists the one card

#### Scenario: Hidden folder inside a board's folder
- **GIVEN** a data directory holding board `alpha` with one card, and the server stopped
- **WHEN** a folder `boards/alpha/.obsidian/` containing a file `app.json`, and a file `boards/alpha/.DS_Store`, are added and the server is started
- **THEN** the server starts and `GET /api/v1/boards/alpha/cards` lists exactly the one card

#### Scenario: Hidden folder inside cards
- **GIVEN** a data directory holding board `alpha` with one card, and the server stopped
- **WHEN** a folder `boards/alpha/cards/.trash/` containing a file `old.md` is added and the server is started
- **THEN** the server starts and `GET /api/v1/boards/alpha/cards` lists exactly the one card

#### Scenario: Hidden entries are left alone
- **GIVEN** the server was started with `boards/.obsidian/app.json` and `boards/alpha/.obsidian/app.json` present
- **WHEN** a client creates a card on `alpha` and moves it to `propose`
- **THEN** both hidden files are byte-for-byte unchanged and no other entry whose name starts with a dot, besides `.kaban.lock` at the top of the data directory, has appeared under the data directory

