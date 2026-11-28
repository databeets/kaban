# Spec Delta

## ADDED Requirements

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
