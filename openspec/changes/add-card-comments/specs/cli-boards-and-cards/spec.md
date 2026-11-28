# Spec Delta

## ADDED Requirements

### Requirement: List a card's comments
`kaban card comments <id>` SHALL send `GET /api/v1/boards/<board>/cards/<id>/comments` and no other request. With `--json`, standard output SHALL be the API's answer, as "JSON output" in `cli-basics` says. When the board has no card with that id, it SHALL exit 4 with nothing on standard output.

#### Scenario: Comments as JSON
- **GIVEN** card `<id>` on board `alpha` has a comment and a question, added through the API
- **WHEN** the checker runs `kaban card comments <id> --board alpha --json`
- **THEN** the exit code is 0 and standard output parses as JSON equal to the body of `GET /api/v1/boards/alpha/cards/<id>/comments` through the API

#### Scenario: Only the comments are read
- **GIVEN** a stand-in on port `Q` records every request it receives and answers `GET /api/v1/boards/alpha/cards/task-0001/comments` with status 200 and `{"comments": []}`
- **WHEN** the checker runs `kaban card comments task-0001 --board alpha --url http://127.0.0.1:Q`
- **THEN** the exit code is 0 and the stand-in has received exactly one request, `GET /api/v1/boards/alpha/cards/task-0001/comments`

#### Scenario: Comments of an unknown card
- **GIVEN** a board `alpha` exists and card `<b>` exists on board `beta`
- **WHEN** the checker runs `kaban card comments task-999999 --board alpha`, then `kaban card comments <b> --board alpha`
- **THEN** both runs exit 4 and standard output is empty

### Requirement: Comment headers as text
Without `--json`, `card comments` SHALL print for each comment, oldest first, a header line of fields separated by one tab each, like the client's other text outputs: its id, `created`, author and kind, then `answers <question id>` for an answer and `open` for a question that has no answer in the list. Consecutive comments SHALL be separated by one empty line. No comments SHALL print nothing.

#### Scenario: Question, answer and an open question
- **GIVEN** card `<id>` on board `alpha` has, through the API, the question `c1` by `agent:writer`, its answer `c2` by `owner`, and the question `c3` by `agent:writer` without an answer
- **WHEN** the checker runs `kaban card comments <id> --board alpha`
- **THEN** the exit code is 0 and standard output holds three header lines, in order: exactly `c1`, a tab, `c1`'s `created` as the API lists it, a tab, `agent:writer`, a tab and `question`; exactly `c2`, a tab, `c2`'s `created`, a tab, `owner`, a tab, `answer`, a tab and `answers c1`; exactly `c3`, a tab, `c3`'s `created`, a tab, `agent:writer`, a tab, `question`, a tab and `open`

#### Scenario: Comments apart
- **GIVEN** card `<id>` on board `alpha` has exactly two comments, with the texts `one` and `two`
- **WHEN** the checker runs `kaban card comments <id> --board alpha`
- **THEN** standard output is exactly five lines: the header starting with `c1` and a tab, `  one`, an empty line, the header starting with `c2` and a tab, and `  two`

#### Scenario: No comments
- **GIVEN** a card `<id>` on board `alpha` with no comments
- **WHEN** the checker runs `kaban card comments <id> --board alpha`
- **THEN** the exit code is 0 and standard output is empty

### Requirement: Comment text as text
Without `--json`, `card comments` SHALL print a comment's whole text after its header line, never shortened or wrapped, each line of the text preceded by two spaces.

#### Scenario: Text under its header
- **GIVEN** card `<id>` on board `alpha` has exactly one comment, with the text `Steps:` followed by a line feed and `1. Look`
- **WHEN** the checker runs `kaban card comments <id> --board alpha`
- **THEN** standard output is exactly three lines: the header starting with `c1` and a tab, then `  Steps:`, then `  1. Look`

#### Scenario: Long text kept whole
- **GIVEN** card `<id>` on board `alpha` has exactly one comment, whose text is 5,000 characters `a` with no line break
- **WHEN** the checker runs `kaban card comments <id> --board alpha`
- **THEN** standard output is exactly two lines, the second being two spaces followed by the 5,000 characters `a`

### Requirement: Add a comment
`kaban card comment <id>` SHALL send `POST /api/v1/boards/<board>/cards/<id>/comments` with the actor and the text, and no `kind` or `answers` unless "Questions and answers" says otherwise. With `--json`, standard output SHALL be the comment as answered.

#### Scenario: Comment as JSON
- **GIVEN** a card `<id>` on board `alpha` with no comments
- **WHEN** the checker runs `kaban card comment <id> --text "Started." --board alpha --json`
- **THEN** the exit code is 0, the printed comment has `id` `"c1"`, `kind` `"comment"`, `author` `"agent:test"` and `text` `"Started."`, and it equals, as parsed JSON, the one comment that `GET /api/v1/boards/alpha/cards/<id>/comments` lists through the API

#### Scenario: Exactly the comment is sent
- **GIVEN** a stand-in on port `Q` records every request it receives and answers `POST /api/v1/boards/alpha/cards/task-0001/comments` with 201 and `{"id": "c1", "kind": "comment", "answers": null, "author": "agent:test", "created": "2026-01-02T03:04:05Z", "text": "Hi"}`
- **WHEN** the checker runs `kaban card comment task-0001 --text Hi --board alpha --url http://127.0.0.1:Q`
- **THEN** the exit code is 0 and the stand-in has received exactly one request, with a body that parses as JSON equal to `{"actor": "agent:test", "text": "Hi"}`

### Requirement: Questions and answers
`card comment` SHALL send `"kind": "question"` when given `--question`, and `"kind": "answer"` with `"answers": <value>` when given `--answers <value>`, the value as given. Giving both SHALL exit 2 without a request.

#### Scenario: An agent asks
- **GIVEN** a card `<id>` on board `alpha` with no comments
- **WHEN** the checker runs `kaban card comment <id> --question --text "Which store?" --board alpha --actor agent:writer --json`
- **THEN** the exit code is 0, the printed comment has `kind` `"question"`, and the card through the API has `open_questions` `["c1"]`

#### Scenario: The owner answers
- **GIVEN** card `<id>` on board `alpha` has the question `c1`
- **WHEN** the checker runs `kaban card comment <id> --answers c1 --text "Files." --board alpha --actor owner --json`
- **THEN** the exit code is 0, the printed comment has `kind` `"answer"` and `answers` `"c1"`, and the card through the API has `open_questions` `[]`

#### Scenario: The question id is sent as given
- **GIVEN** a stand-in on port `Q` records every request it receives and answers `POST /api/v1/boards/alpha/cards/task-0001/comments` with 400 and `{"error": "answers: no such question"}`
- **WHEN** the checker runs `kaban card comment task-0001 --answers C01 --text x --board alpha --url http://127.0.0.1:Q`
- **THEN** the exit code is 1 and the stand-in has received exactly one request, with a body that parses as JSON equal to `{"actor": "agent:test", "kind": "answer", "answers": "C01", "text": "x"}`

#### Scenario: Question and answer at once
- **GIVEN** a stand-in on port `Q` records every request it receives
- **WHEN** the checker runs `kaban card comment task-0001 --question --answers c1 --text x --board alpha --url http://127.0.0.1:Q`
- **THEN** the exit code is 2 and the stand-in has received no request

### Requirement: Text of a comment
`card comment` SHALL take the text from exactly one of `--text <text>` and `--text-file <path>`, where the path `-` means standard input, and send it unchanged. Neither or both, a file that cannot be read, contents that are not valid UTF-8, or empty contents read through `--text-file` SHALL exit 2 without a request.

#### Scenario: Text from standard input
- **GIVEN** a card `<id>` on board `alpha` with no comments
- **WHEN** the checker runs `kaban card comment <id> --text-file - --board alpha` with `Line one`, a line feed, a tab and `Line two` on standard input
- **THEN** the exit code is 0 and the comment's `text` through the API is exactly `"Line one\n\tLine two"`

#### Scenario: Refused text sources
- **GIVEN** a stand-in on port `Q` records every request it receives, and a file holds the bytes `FF FE`
- **WHEN** the checker runs `kaban card comment task-0001 --board alpha --url http://127.0.0.1:Q` with no text option, then with both `--text x` and `--text-file <a readable file>`, then with `--text-file` naming a missing file, then naming a directory, then naming the `FF FE` file, then with `--text-file -` and an empty standard input
- **THEN** each run exits 2 with a message on standard error, and the stand-in has received no request

### Requirement: Comment add output
Without `--json`, a successful `card comment` SHALL print one line holding the card's id, the new comment's id and its kind.

#### Scenario: One line for a question
- **GIVEN** a card `<id>` on board `alpha` with one comment
- **WHEN** the checker runs `kaban card comment <id> --question --text "Why?" --board alpha`
- **THEN** the exit code is 0 and standard output is one line holding `<id>`, `c2` and `question`

### Requirement: Comment refusals
`card comment` SHALL exit 4 when the card does not exist, 5 when the question already has an answer or the card's comments are full, and 1 when the server refuses the comment with 400, each with the server's message on standard error and nothing on standard output.

#### Scenario: Unknown card, answered question, unknown question
- **GIVEN** card `<id>` on board `alpha` has the question `c1` and its answer `c2`
- **WHEN** the checker runs `kaban card comment task-999999 --text x --board alpha`, then `kaban card comment <id> --answers c1 --text x --board alpha`, then `kaban card comment <id> --answers c9 --text x --board alpha`
- **THEN** the exit codes are 4, 5 and 1, standard output is empty each time, and the card through the API still has `comment_count` 2

#### Scenario: Comments full
- **GIVEN** a stand-in on port `Q` answers `POST /api/v1/boards/alpha/cards/task-0001/comments` with 409 and `{"error": "the card's comments are full"}`
- **WHEN** the checker runs `kaban card comment task-0001 --text x --board alpha --url http://127.0.0.1:Q`
- **THEN** the exit code is 5, standard output is empty, and standard error is one line containing `the card's comments are full`
