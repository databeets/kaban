# Spec Delta

## MODIFIED Requirements

### Requirement: Lanes that hold cards stay
A replacement whose definition has no lane with the slug of a lane that holds at least one card, counting an unavailable card (`cards` spec) whose file's frontmatter names that lane, SHALL be refused with 409 and a JSON body holding `error` and `lanes`, the slugs of those lanes in the current workflow's order, and SHALL change nothing and emit no event. This refusal SHALL come before the refusal for a hand-edited workflow file.

#### Scenario: Replacement would remove lanes with cards
- **GIVEN** board `alpha` has the default workflow, one card in `implement`, one in `verify` and none in `approve`
- **WHEN** a client replaces its workflow with a definition that has no lanes `approve`, `implement` and `verify`
- **THEN** the response status is 409, `error` is a non-empty string and `lanes` is `["implement", "verify"]`
- **AND** `GET /api/v1/boards/alpha/workflow` still returns the default workflow, there is no `boards/alpha/workflow.yaml`, and no event is emitted

#### Scenario: An empty lane may go
- **GIVEN** board `docs` was created with the `document-review` example and no card is in `revising`
- **WHEN** a client replaces its workflow with the `document-review` example without the lane `revising` and without the three transitions that name it
- **THEN** the response status is 200 and the returned lanes do not include `revising`

#### Scenario: Lanes in use before a hand-edited file
- **GIVEN** the server is running, board `docs` was created with the `document-review` example, a card is in `drafted`, and a person then changes a lane name in `boards/docs/workflow.yaml`
- **WHEN** a client replaces its workflow, with actor `owner`, with the `document-review` example in which the lane `drafted` has the slug `draft`, also in `start` and in its transition
- **THEN** the response status is 409 with `lanes` `["drafted"]`, and the file still holds the person's change

#### Scenario: An unavailable card holds the lane its file names
- **GIVEN** the server was started with board `docs` created with the `document-review` example, no card in `revising` but card `<b>`'s file on `docs` holding `lane: revising` and `impact: 9`, so `<b>` is unavailable
- **WHEN** a client replaces the workflow of `docs`, with actor `owner`, with the `document-review` example without the lane `revising` and without the three transitions that name it
- **THEN** the response status is 409 with `lanes` `["revising"]`, and the workflow is unchanged

#### Scenario: An unreadable card file holds no lane
- **GIVEN** the server was started with board `docs` created with the `document-review` example, no card in `revising`, and card `<b>`'s file on `docs` holding only the text `oops`
- **WHEN** a client replaces the workflow of `docs`, with actor `owner`, with the `document-review` example without the lane `revising` and without the three transitions that name it
- **THEN** the response status is 200

### Requirement: Invalid workflow data stops the start
When a board's `workflow.yaml` cannot be read, or breaks a rule of this spec, including its form, the server SHALL exit with a non-zero status without listening, after writing a message on standard error that names the file, and SHALL change no file in the data directory.

#### Scenario: Invalid workflow file
- **GIVEN** the server is stopped and `boards/docs/workflow.yaml` has been edited so that no lane has kind `done`
- **WHEN** the server is started on that data directory
- **THEN** the process exits with a non-zero status without listening, its standard error contains `workflow.yaml`, and every file in the data directory is byte-for-byte unchanged

#### Scenario: Workflow file with an alias
- **GIVEN** the server is stopped and `boards/docs/workflow.yaml` has been edited so that the first lane carries the anchor `&first` and the alias `*first` is added as one more item at the end of `lanes`
- **WHEN** the server is started on that data directory
- **THEN** the process exits with a non-zero status without listening, its standard error contains `workflow.yaml`, and every file in the data directory is byte-for-byte unchanged

#### Scenario: Workflow file with a key that is not a string
- **GIVEN** the server is stopped and `boards/docs/workflow.yaml` has been edited to add the top-level entry `1: one`
- **WHEN** the server is started on that data directory
- **THEN** the process exits with a non-zero status without listening, and its standard error contains `workflow.yaml`

#### Scenario: Workflow file too large
- **GIVEN** the server is stopped and `boards/docs/workflow.yaml` has been padded with comment lines to 262,145 bytes, its definition unchanged
- **WHEN** the server is started on that data directory
- **THEN** the process exits with a non-zero status without listening, and its standard error contains `workflow.yaml`

#### Scenario: Card in a lane the board does not have
- **GIVEN** the server is stopped, board `alpha` has the default workflow and cards `<a>` and `<b>`, and `<b>`'s file has been edited to `lane: drafted`
- **WHEN** the server is started on that data directory and a client sends `GET /api/v1/boards/alpha/cards` and `GET /api/v1/boards/alpha/card-problems`
- **THEN** the server starts listening, its standard error names `<b>`'s file, the card list holds exactly `<a>`, `problems` holds one entry with `card` `"<b>"` whose `error` contains `drafted`, and `<b>`'s file is byte-for-byte unchanged
