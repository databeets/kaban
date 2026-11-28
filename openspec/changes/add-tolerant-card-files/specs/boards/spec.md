# Spec Delta

## ADDED Requirements

### Requirement: Invalid board file stops the start
When a board's `board.md` cannot be read or is not a valid board file, the server SHALL exit with a non-zero status without listening, after writing a message on standard error that names the file, and SHALL change no file in the data directory. Card files are judged one by one instead (`card-files`, "Invalid card file does not stop the start").

#### Scenario: Corrupt board file
- **GIVEN** the server is stopped and the content of `boards/alpha/board.md` is replaced by the text `oops`
- **WHEN** the server is started on that data directory
- **THEN** the process exits with a non-zero status without listening, its standard error contains `board.md`, and every file in the data directory is byte-for-byte unchanged

#### Scenario: Board file with an unknown key
- **GIVEN** the server is stopped and the line `colour: red` is added to the frontmatter of `boards/alpha/board.md`
- **WHEN** the server is started on that data directory
- **THEN** the process exits with a non-zero status without listening, and its standard error contains `board.md`
