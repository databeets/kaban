# card-files Specification

## Purpose

Keeps every card as one human-readable Markdown file with Obsidian-compatible properties in the server's data directory, so a board's folder can be read, copied, backed up and opened in Obsidian, and survives a restart.

## Requirements

### Requirement: One file per card
Each card SHALL be stored as exactly one file `boards/<board>/cards/<id>.md` in the data directory, where `<board>` is its board key and `<id>` its id.

#### Scenario: Create writes one file
- **GIVEN** a board `alpha` was just created
- **WHEN** a client creates a card on it and gets the id `<id>` (for example `task-0001`)
- **THEN** the data directory contains `boards/alpha/cards/<id>.md` and no other file under `boards/alpha/cards/`

### Requirement: File format
A card file SHALL start with a line `---`, then YAML frontmatter, then a line `---`, then the card's Markdown body. The frontmatter SHALL hold the keys `id`, `board`, `title`, `lane`, `revision`, `lane_revision`, `created` and `updated`, plus each optional field that is set (`depends_on` only when not empty) and `previous_lane` when set, and no other keys. `revision`, `lane_revision`, `impact` and `urgency` SHALL be integers, `ai_budget_usd` a number, timestamps strings in the `cards` form.

#### Scenario: File matches the created card
- **WHEN** a client creates a card on `alpha` with `{"title": "Fix the login page", "actor": "owner", "goal": "g2", "urgency": 3, "body": "The button does nothing."}`
- **THEN** the file `boards/alpha/cards/<id>.md` parses as frontmatter with exactly the keys `id`, `board`, `title`, `lane`, `revision`, `lane_revision`, `created`, `updated`, `goal` and `urgency`
- **AND** each value equals the same field in the create response
- **AND** the text after the closing `---`, with leading and trailing whitespace removed, is `The button does nothing.`

#### Scenario: Unset fields are absent
- **WHEN** a client creates a card on `alpha` with only `title` and `actor`
- **THEN** its file's frontmatter has exactly the keys `id`, `board`, `title`, `lane`, `revision`, `lane_revision`, `created` and `updated`

#### Scenario: Budget is a number in the file
- **WHEN** a client creates a card on `alpha` with `"ai_budget_usd": 2.5`
- **THEN** its file's frontmatter value for `ai_budget_usd` parses as the number 2.5, not a string

#### Scenario: File after a move
- **GIVEN** a card `<id>` on `alpha` created with only `title` and `actor`
- **WHEN** a client moves it to `verify`
- **THEN** its file's frontmatter has exactly the keys `id`, `board`, `title`, `lane`, `revision`, `lane_revision`, `previous_lane`, `created` and `updated`, with `lane` `verify` and `previous_lane` `inbox`

### Requirement: Obsidian-compatible properties
Card and board frontmatter SHALL be valid Obsidian properties: a flat mapping whose values are each a string, a number or a list of strings, with no nested mappings. A list SHALL be written as a YAML block sequence, one `- <item>` line per item. No key SHALL be `tags`, `aliases` or `cssclasses`, which Obsidian reserves.

#### Scenario: Flat properties with a block list
- **GIVEN** card `<a>` exists on `alpha`
- **WHEN** a client creates a card on `alpha` with `"depends_on": ["<a>"]`
- **THEN** its file's frontmatter has a line `depends_on:` followed by a line `- <a>` (optionally indented)
- **AND** every frontmatter value is a string, a number or a list of strings

#### Scenario: No reserved keys
- **WHEN** a client creates board `alpha` and a card on it with every optional field set
- **THEN** neither `boards/alpha/board.md` nor the card's file has a frontmatter key `tags`, `aliases` or `cssclasses`

### Requirement: File is current when the response is sent
When the server answers a create, a move or an edit with success, the card file SHALL already hold the card as returned in that response.

#### Scenario: File matches after a move
- **GIVEN** a card in `inbox` at revision 1
- **WHEN** a client moves it to `implement` and receives the 200 response
- **THEN** the file's frontmatter has `lane: implement`, `revision: 2` and `updated` equal to the response's, and its body is unchanged

#### Scenario: File matches after an edit
- **GIVEN** a card `<id>` on `alpha` at revision 1
- **WHEN** a client sends `PATCH /api/v1/boards/alpha/cards/<id>` with `{"revision": 1, "actor": "owner", "title": "New", "body": "Done."}` and receives the 200 response
- **THEN** the file's frontmatter has `title: New`, `revision: 2` and `updated` equal to the response's, and the text after the closing `---`, trimmed, is `Done.`

### Requirement: Cards survive a restart
On start, the server SHALL serve every card file it wrote earlier, with the same field values.

#### Scenario: Restart keeps cards
- **GIVEN** a card was created on `alpha` and moved to `verify`, and the server was then stopped
- **WHEN** the server is started again on the same data directory and a client sends `GET /api/v1/boards/alpha/cards`
- **THEN** `cards` holds that card with the same `id`, `lane`, `revision`, `depends_on`, `created` and `updated` as before the stop

### Requirement: Hidden entries are ignored
Files and folders whose name starts with a dot, anywhere under the data directory, SHALL be ignored at start, SHALL never be treated as boards or cards, and SHALL never be created, changed or removed by the server, except the lock file `.kaban.lock` at the top of the data directory, which the server creates when it is missing (the `server-config` spec, "One server per data directory"), and those in a deleted board's folder, which move with it (`board-deletion`, "The folder is moved whole").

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

### Requirement: Files without a lane revision
When the server starts, a card file without `lane_revision`, as written before this change, SHALL be read as having `lane_revision` equal to its `revision`. The server SHALL NOT rewrite such a file until the card is next changed.

#### Scenario: Old card file
- **GIVEN** the server is stopped and a card file in the data directory has `revision: 3` and no `lane_revision` key
- **WHEN** the server is started and a client reads that card
- **THEN** the card has `revision` 3 and `lane_revision` 3, and the file is byte-for-byte unchanged

### Requirement: Hand-edited file is not overwritten
When a card's file on disk differs from what the server last read or wrote for it, a move or an edit of that card, including one that would change nothing, SHALL be refused with 409 and the JSON error body, SHALL leave the file byte-for-byte unchanged, and SHALL emit no event. The server SHALL NOT pick up the hand edit in this version.

#### Scenario: Edit after a hand edit
- **GIVEN** the server is running, card `<id>` on `alpha` is at revision 1, and a person then changes the card file's body on disk
- **WHEN** a client sends `PATCH /api/v1/boards/alpha/cards/<id>` with `{"revision": 1, "actor": "owner", "title": "X"}`
- **THEN** the response status is 409 with a JSON `error` body
- **AND** the card file still holds the person's change and no event is emitted

#### Scenario: Move after a hand edit
- **GIVEN** the server is running, card `<id>` on `alpha` is in `inbox`, and a person then changes the card file's title on disk
- **WHEN** a client moves the card to `propose`
- **THEN** the response status is 409
- **AND** the card file still holds the person's change and no event is emitted

#### Scenario: Move to the same lane after a hand edit
- **GIVEN** the server is running, card `<id>` on `alpha` is in `inbox`, and a person then changes the card file's title on disk
- **WHEN** a client moves the card to `inbox`
- **THEN** the response status is 409 with a JSON `error` body
- **AND** the card file still holds the person's change and no event is emitted

#### Scenario: Edit that changes nothing after a hand edit
- **GIVEN** the server is running, card `<id>` on `alpha` is at revision 1, and a person then changes the card file's body on disk
- **WHEN** a client sends `PATCH /api/v1/boards/alpha/cards/<id>` with `revision` 1, an `actor`, and values that all equal the card's current ones
- **THEN** the response status is 409 with a JSON `error` body
- **AND** the card file still holds the person's change and no event is emitted

### Requirement: Missing or unreadable card file counts as changed
A card file that is missing, cannot be read, or is no longer a regular file SHALL count as differing from what the server last read or wrote for it. A move or an edit of that card SHALL then be refused with 409 and the JSON error body, SHALL write nothing, and SHALL emit no event.

#### Scenario: Card file replaced by a directory
- **GIVEN** the server is running, card `<id>` on `alpha` is in `inbox`, and a person replaces the card's file with a directory of the same name
- **WHEN** a client moves the card to `propose`
- **THEN** the response status is 409 with a JSON `error` body
- **AND** the directory is still there, no file was written in its place, and no event is emitted

#### Scenario: Card file deleted
- **GIVEN** the server is running, card `<id>` on `alpha` is at revision 1, and a person deletes the card's file
- **WHEN** a client sends `PATCH /api/v1/boards/alpha/cards/<id>` with `{"revision": 1, "actor": "owner", "title": "X"}`
- **THEN** the response status is 409 with a JSON `error` body
- **AND** the file was not recreated and no event is emitted

### Requirement: Files without a previous lane
A card file without `previous_lane`, as written before this change or for a card that has not changed lane, SHALL be read as `previous_lane` `null`. The server SHALL NOT rewrite such a file until the card is next changed.

#### Scenario: Old card file
- **GIVEN** the server is stopped and a card file in the data directory has `lane: verify`, `revision: 3` and no `previous_lane` key
- **WHEN** the server is started and a client reads that card
- **THEN** the card has `lane` `"verify"` and `previous_lane` `null`, and the file is byte-for-byte unchanged

#### Scenario: Previous lane is written on a move
- **GIVEN** a card `<id>` in `inbox` on `alpha` whose file has no `previous_lane` key
- **WHEN** a client moves it to `propose` and receives the 200 response
- **THEN** the file's frontmatter has `previous_lane: inbox`

### Requirement: Comments file
A card's comments SHALL be stored in one file `boards/<board>/cards/<id>.comments.jsonl` in the data directory, beside the card's own file. The server SHALL create it with the card's first comment; a card that has no comments SHALL have no such file.

#### Scenario: No file before the first comment
- **WHEN** a client creates a card `<id>` on `alpha`
- **THEN** the data directory has no file `boards/alpha/cards/<id>.comments.jsonl`

#### Scenario: First comment creates the file
- **GIVEN** a card `<id>` on `alpha` with no comments
- **WHEN** a client adds a comment to it and receives the 201 response
- **THEN** the data directory has the regular file `boards/alpha/cards/<id>.comments.jsonl`

### Requirement: Comments file format
A comments file SHALL be UTF-8 text holding one line per comment, in the order the comments were added, and nothing else. Each line SHALL be one JSON object equal to the comment as the API returns it, with the keys in the order `id`, `kind`, `answers`, `author`, `created`, `text`, and SHALL end with a line feed. The server SHALL write characters outside ASCII as they are, in UTF-8, except those "One comment per line" names.

#### Scenario: File matches the comments
- **GIVEN** a card `<id>` on `alpha` with no comments
- **WHEN** a client adds a question and then its answer, receiving the two 201 responses
- **THEN** `boards/alpha/cards/<id>.comments.jsonl` ends with a line feed and holds exactly two lines, the first parsing as JSON equal to the first response and the second equal to the second response
- **AND** in each line the keys appear in the order `id`, `kind`, `answers`, `author`, `created`, `text`

#### Scenario: Text outside ASCII as written
- **GIVEN** a card `<id>` on `alpha` with no comments
- **WHEN** a client adds a comment with `"text": "Café"`
- **THEN** the comments file's line holds the UTF-8 bytes of `Café` (the e with acute accent as the two bytes C3 A9) and no backslash

### Requirement: One comment per line
In a line the server writes, the only control character SHALL be the line feed that ends it, and the line SHALL hold no raw U+2028 or U+2029: such characters in a comment's text SHALL be written as JSON escapes. A line a person wrote SHALL be kept byte for byte when the server rewrites the file.

#### Scenario: Line breaks and separators in a comment
- **GIVEN** a card `<id>` on `alpha` with no comments
- **WHEN** a client adds a comment with `"text": "one\ntwo\tthree\u2028four"` (JSON escapes, so the text holds a real line feed, tab and U+2028)
- **THEN** the comments file holds exactly one line, which contains no tab and no U+2028, and which parses as JSON whose `text` is exactly the text sent

#### Scenario: A person's line kept as written
- **GIVEN** the server is stopped, card `<id>` on `alpha` has no comments, and a person creates its comments file holding one valid comment line `c1` whose text holds a raw U+2028 (the bytes E2 80 A8), and the server is started again
- **WHEN** a client adds a comment to `<id>` and receives the 201 response
- **THEN** the comments file's first line is byte for byte the person's line, and its second line holds no raw U+2028

### Requirement: Comments file is current when the response is sent
When the server answers an added comment with 201, the comments file SHALL already hold that comment as returned.

#### Scenario: File holds the new comment
- **GIVEN** card `<id>` on `alpha` has two comments
- **WHEN** a client adds a third and receives the 201 response
- **THEN** the comments file's third line parses as JSON equal to that response

### Requirement: Comments survive a restart
On start, the server SHALL serve every card's comments from its comments file, with the same values, the same `comment_count` and `open_questions` on the card, and SHALL give the card's next comment the id one above the highest id in the file.

#### Scenario: Restart keeps comments
- **GIVEN** card `<id>` on `alpha` has a comment and a question, and the server was then stopped
- **WHEN** the server is started again on the same data directory
- **THEN** `GET /api/v1/boards/alpha/cards/<id>/comments` answers the same two comments as before, and the card has `comment_count` 2 and `open_questions` `["c2"]`
- **AND** the next comment added to `<id>` gets the id `c3`

#### Scenario: A line written by hand is read at start
- **GIVEN** card `<id>` on `alpha` has the question `c1`, the server is stopped, and a person appends to its comments file the line `{"id": "c2", "kind": "answer", "answers": "c1", "author": "owner", "created": "2026-01-02T03:04:05Z", "text": "By hand."}` and a line feed
- **WHEN** the server is started again
- **THEN** the card's comments are `c1` and `c2`, with `c2`'s `text` `"By hand."`, and the card's `open_questions` is `[]`
- **AND** the comments file is byte-for-byte as the person left it

#### Scenario: Next id after a gap
- **GIVEN** the server is stopped, card `<id>` on `alpha` has no comments, and a person creates its comments file holding two valid comment lines with the ids `c1` and `c5`, in that order
- **WHEN** the server is started again
- **THEN** the card has `comment_count` 2 and the next comment added to it gets the id `c6`

### Requirement: Valid comments file
A comments file SHALL be valid when every line is a JSON object with exactly the six comment keys, each value follows the rules of `card-comments`, ids increase from line to line, each answer names a question on an earlier line that no earlier line answers, the file has at most 500 lines and 10 MiB of text, and ends with a line feed. An empty file SHALL be valid and hold no comments.

#### Scenario: Empty comments file
- **GIVEN** the server is stopped and a person creates an empty file `boards/alpha/cards/<id>.comments.jsonl` for an existing card `<id>`
- **WHEN** the server is started
- **THEN** the server starts, `<id>` has `comment_count` 0, and its next comment gets the id `c1`

#### Scenario: Ids that do not increase
- **GIVEN** the server is stopped, and the comments file of card `<id>` on `alpha` holds a line with `"id": "c2"` followed by a line with `"id": "c1"`, both otherwise valid
- **WHEN** the server is started on that data directory
- **THEN** the process exits with a non-zero status without listening, and its standard error names that comments file

#### Scenario: A line with a bad time
- **GIVEN** the server is stopped, and the comments file of card `<id>` on `alpha` holds one line that is a valid comment line except that `created` is `"yesterday"`
- **WHEN** the server is started on that data directory
- **THEN** the process exits with a non-zero status without listening, and its standard error names that comments file

#### Scenario: Second answer in the file
- **GIVEN** the server is stopped, and the comments file of card `<id>` on `alpha` holds three otherwise valid lines: the question `c1`, then `c2` and `c3`, both of kind `answer` with `answers` `"c1"`
- **WHEN** the server is started on that data directory
- **THEN** the process exits with a non-zero status without listening, and its standard error names that comments file

#### Scenario: More than 500 lines
- **GIVEN** the server is stopped, and the comments file of card `<id>` on `alpha` holds 501 valid comment lines with the ids `c1` to `c501`, each with the text `x`
- **WHEN** the server is started on that data directory
- **THEN** the process exits with a non-zero status without listening, and its standard error names that comments file

#### Scenario: More than 10 MiB of text
- **GIVEN** the server is stopped, and the comments file of card `<id>` on `alpha` holds eleven valid comment lines with the ids `c1` to `c11`, each with a text of 1,000,000 characters `a` (11,000,000 bytes of text in all)
- **WHEN** the server is started on that data directory
- **THEN** the process exits with a non-zero status without listening, and its standard error names that comments file

### Requirement: Invalid comments file stops the start
When a comments file is not a valid comments file, is larger than 33,554,432 bytes (judged without reading it whole), cannot be read, is not a regular file, or belongs to no card (no card file with the same id in the same folder, or a name ending in `.comments.jsonl` that does not begin with a card id), the server SHALL exit with a non-zero status without listening, after writing a message on standard error that names the file, and SHALL change no file in the data directory.

#### Scenario: A line that is not JSON
- **GIVEN** the server is stopped and a person appends the line `remember the milk` to the comments file of card `<id>` on `alpha`
- **WHEN** the server is started on that data directory
- **THEN** the process exits with a non-zero status without listening, its standard error names that comments file, and every file in the data directory is byte-for-byte unchanged

#### Scenario: Comments file without a card
- **GIVEN** the server is stopped and no card `task-9999` exists, and a person creates `boards/alpha/cards/task-9999.comments.jsonl` holding one valid comment line
- **WHEN** the server is started on that data directory
- **THEN** the process exits with a non-zero status without listening, and its standard error names that file

#### Scenario: Comments file that is a directory
- **GIVEN** the server is stopped, and for an existing card `<id>` on `alpha` a person creates a directory named `boards/alpha/cards/<id>.comments.jsonl`
- **WHEN** the server is started on that data directory
- **THEN** the process exits with a non-zero status without listening, its standard error names that comments file, and the directory is still there

#### Scenario: Comments file that cannot be read
- **GIVEN** the server is stopped and will not run as the superuser, and the comments file of card `<id>` on `alpha` holds a valid line and has its permissions set so that nobody may read it (mode 000)
- **WHEN** the server is started on that data directory
- **THEN** the process exits with a non-zero status without listening, and its standard error names that comments file

#### Scenario: A comments file without a card id
- **GIVEN** the server is stopped and a person creates `boards/alpha/cards/notes.comments.jsonl` holding one valid comment line
- **WHEN** the server is started on that data directory
- **THEN** the process exits with a non-zero status without listening, and its standard error names that file

#### Scenario: A comments file too large to read
- **GIVEN** the server is stopped, and the comments file of card `<id>` on `alpha` is 33,554,433 bytes long (for example 33,554,432 characters `a` and a line feed)
- **WHEN** the server is started on that data directory
- **THEN** the process exits with a non-zero status without listening, and its standard error names that comments file

#### Scenario: Last line cut short
- **GIVEN** the server is stopped and the comments file of card `<id>` on `alpha` ends with a valid comment line that has no line feed after it
- **WHEN** the server is started on that data directory
- **THEN** the process exits with a non-zero status without listening, and its standard error names that comments file

### Requirement: Hand-edited comments file is not overwritten
When a card's comments file differs from what the server last read or wrote for it, including a file that was deleted, is no longer a regular file, or appeared for a card the server holds no comments for, adding a comment to that card SHALL be refused with 409 and the JSON error body, SHALL leave the file as it is, and SHALL emit no event.

#### Scenario: Line appended while the server runs
- **GIVEN** the server is running, card `<id>` on `alpha` has the comment `c1`, and a person then appends a valid line with id `c2` to its comments file
- **WHEN** a client adds a comment to `<id>`
- **THEN** the response status is 409 with a JSON `error` body
- **AND** the comments file still holds exactly the person's two lines and no event is emitted

#### Scenario: Comments file deleted
- **GIVEN** the server is running, card `<id>` on `alpha` has the comment `c1`, and a person deletes its comments file
- **WHEN** a client adds a comment to `<id>`
- **THEN** the response status is 409 and the comments file was not recreated

#### Scenario: Comments file made by hand for a card without comments
- **GIVEN** the server is running, card `<id>` on `alpha` has no comments, and a person creates its comments file with one valid line
- **WHEN** a client adds a comment to `<id>`
- **THEN** the response status is 409 and the file still holds exactly the person's line

#### Scenario: Comments file replaced by a directory
- **GIVEN** the server is running, card `<id>` on `alpha` has the comment `c1`, and a person replaces its comments file with an empty directory of the same name
- **WHEN** a client adds a comment to `<id>`
- **THEN** the response status is 409, the directory is still there and empty, and no event is emitted

### Requirement: Hand edits are read at the next start only
While the server runs, it SHALL answer a card's comments, `comment_count` and `open_questions` from what it last read or wrote, whatever the comments file now holds.

#### Scenario: Reads after a hand edit
- **GIVEN** the server is running, card `<id>` on `alpha` has the comment `c1`, and a person then appends a valid question line with id `c2` to its comments file
- **WHEN** a client sends `GET /api/v1/boards/alpha/cards/<id>/comments` and `GET /api/v1/boards/alpha/cards/<id>`
- **THEN** the comments are exactly `c1`, and the card has `comment_count` 1 and `open_questions` `[]`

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
