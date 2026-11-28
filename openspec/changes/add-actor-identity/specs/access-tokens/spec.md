# Spec Delta

## Purpose

Lets the owner create, list and remove the tokens that prove an actor's name to the server, with a command of the server program that shows each new token once and keeps only a hash of it in a file outside the board data. In the scenarios of this spec, `F` is an existing folder outside the data directory, `T` is the path `F/tokens.json`, and every `kaban-server token` command is run as the server's documented start command with `token` and its arguments added, with `KABAN_TOKENS_FILE` set to `T`. "The server" is started the same way without those arguments, with the same `KABAN_TOKENS_FILE`. Board `alpha` exists with the default workflow.

## ADDED Requirements

### Requirement: Token form
A token SHALL be the text `kaban_` followed by 64 lowercase hexadecimal characters (`0` to `9`, `a` to `f`), 70 characters in all, made from 256 bits from a cryptographically secure random source. No two tokens created SHALL be equal.

#### Scenario: Form of a new token
- **WHEN** the checker runs `kaban-server token add owner`
- **THEN** the exit code is 0 and standard output is exactly one line matching `^kaban_[0-9a-f]{64}$`

#### Scenario: Every token is new
- **WHEN** the checker runs `kaban-server token add owner` twice
- **THEN** the two tokens printed differ

### Requirement: Add a token
`kaban-server token add <actor>` SHALL create a token for that actor, add its entry to the tokens file, write the token followed by one line break as the only output on standard output, write one line on standard error naming the new entry's `id` and the actor and saying the token is not shown again, and exit 0. It SHALL work whether or not the server is running.

#### Scenario: Token printed once, with its id on standard error
- **WHEN** the checker runs `kaban-server token add dispatcher`
- **THEN** the exit code is 0, standard output holds the token and nothing else, and standard error is one line that contains `dispatcher` and the `id` of the one entry in `T`

### Requirement: Tokens file format
The tokens file SHALL be one JSON object with exactly the keys `version` (the number 1) and `tokens`, a list of entries in the order they were added. Each entry SHALL have exactly `id` (8 lowercase hexadecimal characters, unique in the file), `actor`, `created` (a timestamp in the `cards` spec's form) and `sha256` (the SHA-256 of the token's text in UTF-8, as 64 lowercase hexadecimal characters). The file SHALL NOT hold any token.

#### Scenario: Only the hash is stored
- **GIVEN** `T` does not exist
- **WHEN** the checker runs `kaban-server token add owner` and gets the token `<O>`
- **THEN** `T` parses as JSON with exactly the keys `version` and `tokens`, `version` is 1, and `tokens` holds one entry with exactly the keys `id`, `actor`, `created` and `sha256`
- **AND** its `actor` is `owner`, its `id` matches `^[0-9a-f]{8}$`, its `sha256` equals the lowercase hexadecimal SHA-256 of `<O>`, and the text of `T` contains neither `<O>` nor its 64 hexadecimal characters

#### Scenario: A file written by hand is accepted
- **GIVEN** the checker writes `T` by hand, with permissions for its owner only, holding version 1 and one entry with actor `owner`, id `0a1b2c3d`, a `created` timestamp, and the `sha256` of `<X>`, a token of the right form it made up
- **WHEN** the server is started and a client sends `POST /api/v1/boards/alpha/cards` with `Authorization: Bearer <X>` and `{"title": "A"}`
- **THEN** the response status is 201

### Requirement: New tokens file is private
When the tokens file does not exist, `kaban-server token add` SHALL create it with read and write permission for its owner only. Every command that changes the file SHALL replace it as a whole, keeping those permissions, so that the file never holds a partial write.

#### Scenario: Created for the owner only
- **GIVEN** `T` does not exist
- **WHEN** the checker runs `kaban-server token add owner`
- **THEN** `T` is a regular file whose permission bits are exactly read and write for its owner (mode 600)

### Requirement: Actor of a new token
The actor given to `kaban-server token add` SHALL follow the rules for `actor` in a request: non-empty, not only whitespace, single-line, and without control characters, line separators or paragraph separators. Any other value SHALL exit 2 with a message on standard error, print nothing on standard output, and leave the tokens file as it was, or not create it.

#### Scenario: Empty actor
- **GIVEN** `T` does not exist
- **WHEN** the checker runs `kaban-server token add ""`
- **THEN** the exit code is 2, standard output is empty and `T` does not exist

#### Scenario: Actor with a line break
- **GIVEN** `T` holds one entry
- **WHEN** the checker runs `kaban-server token add` with the actor `a`, a line feed and `b`
- **THEN** the exit code is 2, standard output is empty and `T` is byte-for-byte unchanged

### Requirement: Several tokens for one actor
An actor MAY have any number of tokens. Each SHALL have its own entry and id, and each SHALL be valid on its own.

#### Scenario: Two tokens for the owner
- **GIVEN** the checker ran `kaban-server token add owner` twice and got `<O1>` and `<O2>`, and the server is running
- **WHEN** a client creates a card on `alpha` with `Authorization: Bearer <O1>` and `{"title": "A"}`, and another with `Authorization: Bearer <O2>` and `{"title": "B"}`
- **THEN** `T` holds two entries with actor `owner` and different ids, and both responses are 201

### Requirement: List tokens
`kaban-server token list` SHALL write one line per entry of the tokens file, in the file's order, each holding the `id`, a tab, the `actor`, a tab and `created`, and exit 0. It SHALL NOT write any token or hash. When the tokens file does not exist, it SHALL write nothing and exit 0.

#### Scenario: Listed in the order added
- **GIVEN** the checker ran `kaban-server token add owner` and then `kaban-server token add dispatcher`
- **WHEN** the checker runs `kaban-server token list`
- **THEN** the exit code is 0 and standard output is two lines, the first starting with the owner's entry `id`, a tab and `owner`, the second with the dispatcher's entry `id`, a tab and `dispatcher`
- **AND** standard output contains no `sha256` value of `T` and neither token

#### Scenario: No tokens file yet
- **GIVEN** `T` does not exist
- **WHEN** the checker runs `kaban-server token list`
- **THEN** the exit code is 0, standard output is empty and `T` still does not exist

### Requirement: Remove a token
`kaban-server token remove <id>` SHALL remove the entry with that `id` from the tokens file, leave every other entry as it was, write one line on standard error naming the id and its actor, and exit 0. For an id that is in no entry, it SHALL exit 1 with a message on standard error and leave the file byte-for-byte unchanged.

#### Scenario: Remove one of two
- **GIVEN** the checker added a token for `owner` and one for `dispatcher`, and `<i>` is the dispatcher's entry `id`
- **WHEN** the checker runs `kaban-server token remove <i>`
- **THEN** the exit code is 0 and `T` holds exactly the owner's entry, unchanged

#### Scenario: Unknown id
- **GIVEN** `T` holds one entry
- **WHEN** the checker runs `kaban-server token remove ffffffff`, an id that is in no entry
- **THEN** the exit code is 1, standard error is not empty, and `T` is byte-for-byte unchanged

### Requirement: Changes apply without a restart
A token added while the server is running SHALL be valid for the next write, and a token removed while it is running SHALL be refused from the next write on, with no restart.

#### Scenario: Token added while running
- **GIVEN** the server is running with a tokens file that holds only the owner's token
- **WHEN** the checker runs `kaban-server token add dispatcher`, gets `<D>`, and a client then creates a card on `alpha` with `Authorization: Bearer <D>` and `{"title": "A"}`
- **THEN** the response status is 201

#### Scenario: Token removed while running
- **GIVEN** the server is running and the checker created `<D>` for `dispatcher`, with entry `id` `<i>`, and a write with `<D>` has succeeded
- **WHEN** the checker runs `kaban-server token remove <i>` and a client then creates a card on `alpha` with `Authorization: Bearer <D>` and `{"title": "B"}`
- **THEN** the response status is 401 and no card titled `B` is listed on `alpha`

### Requirement: Token commands need the setting
Every `kaban-server token` command SHALL use the file named by `KABAN_TOKENS_FILE`, resolved against the working directory when relative. When the setting is unset or empty, or the folder it names a file in does not exist, the command SHALL exit 2 with a message on standard error and create nothing.

#### Scenario: Setting not set
- **WHEN** the checker runs `kaban-server token add owner` with `KABAN_TOKENS_FILE` unset
- **THEN** the exit code is 2, standard output is empty and standard error is not empty

#### Scenario: Folder does not exist
- **WHEN** the checker runs `kaban-server token add owner` with `KABAN_TOKENS_FILE` set to `F/missing/tokens.json`
- **THEN** the exit code is 2 and nothing exists at `F/missing`

### Requirement: Token commands refuse an unusable file
When the tokens file exists but is not a regular file (including a symbolic link), cannot be read, allows any access by group or others, or is not valid by "Tokens file format", every `kaban-server token` command SHALL exit 2 with a message on standard error that names the file by the path `KABAN_TOKENS_FILE` gave, print nothing on standard output, and leave the file byte-for-byte unchanged.

#### Scenario: File readable by others
- **GIVEN** `T` holds one entry and its permissions also allow reading by others
- **WHEN** the checker runs `kaban-server token add owner`, then `kaban-server token list`
- **THEN** each run exits 2 with standard output empty, and `T` is byte-for-byte unchanged

#### Scenario: Invalid file
- **GIVEN** `T` holds `{"version": 1, "tokens": [{"id": "0a1b2c3d", "actor": "owner"}]}` with permissions for its owner only
- **WHEN** the checker runs `kaban-server token add dispatcher`
- **THEN** the exit code is 2 and `T` is byte-for-byte unchanged

#### Scenario: Symbolic link
- **GIVEN** `T` is a symbolic link to a valid tokens file with permissions for its owner only
- **WHEN** the checker runs `kaban-server token list`
- **THEN** the exit code is 2 and the linked file is byte-for-byte unchanged
