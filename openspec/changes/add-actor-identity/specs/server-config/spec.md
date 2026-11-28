# Spec Delta

## ADDED Requirements

### Requirement: Tokens file setting
The environment variable `KABAN_TOKENS_FILE` SHALL name the tokens file of the `access-tokens` spec, resolved against the server's working directory when relative. When it is set, actor identity SHALL be on (the `actor-identity` spec). When it is not set, identity SHALL be off and no tokens file is read.

#### Scenario: Setting switches identity on
- **GIVEN** a valid tokens file `T` outside the data directory holds one token, and `KABAN_TOKENS_FILE` names `T` by its absolute path
- **WHEN** the server is started and a client sends `POST /api/v1/boards` with `{"key": "other", "name": "Other", "actor": "owner"}` and no `Authorization` header
- **THEN** the response status is 401 and `GET /api/v1/boards` answers 200 without listing `other`

#### Scenario: Relative setting
- **GIVEN** the server's working directory `D` holds a valid tokens file `keys/tokens.json` with the token `<O>` for `owner`, the data directory is elsewhere, and `KABAN_TOKENS_FILE` is `keys/tokens.json`
- **WHEN** the server is started and a client sends `POST /api/v1/boards` with `Authorization: Bearer <O>` and `{"key": "other", "name": "Other"}`
- **THEN** the response status is 201

#### Scenario: No setting, no identity
- **GIVEN** `KABAN_TOKENS_FILE` is not set
- **WHEN** the server is started and a client sends `POST /api/v1/boards` with `{"key": "other", "name": "Other", "actor": "owner"}` and no `Authorization` header
- **THEN** the response status is 201

### Requirement: Invalid tokens file stops the start
When `KABAN_TOKENS_FILE` is set but empty, or names something that does not exist, is not a regular file (a symbolic link included), cannot be read, allows any access by group or others, or is not valid by the `access-tokens` spec's "Tokens file format", the server SHALL exit with a non-zero status without listening, after one line on standard error that names the setting or the file, and SHALL leave the file unchanged.

#### Scenario: Empty setting
- **GIVEN** `KABAN_TOKENS_FILE` is set to the empty string
- **WHEN** the server is started
- **THEN** the process exits with a non-zero status and no `GET /api/v1/boards` on `127.0.0.1` at the configured port succeeds

#### Scenario: Missing tokens file
- **GIVEN** `KABAN_TOKENS_FILE` names a path in an existing folder where nothing exists
- **WHEN** the server is started
- **THEN** the process exits with a non-zero status without listening, its standard error contains that path, and nothing has been created at that path

#### Scenario: Tokens file readable by the group
- **GIVEN** `KABAN_TOKENS_FILE` names a valid tokens file whose permissions are read and write for its owner and read for its group (mode 640)
- **WHEN** the server is started
- **THEN** the process exits with a non-zero status without listening and the file is byte-for-byte unchanged with the same permissions

#### Scenario: Tokens file nobody may read
- **GIVEN** `KABAN_TOKENS_FILE` names a valid tokens file with no permissions at all (mode 000), and the server does not run with administrator rights
- **WHEN** the server is started
- **THEN** the process exits with a non-zero status without listening

#### Scenario: Tokens file is a symbolic link
- **GIVEN** `KABAN_TOKENS_FILE` names a symbolic link to a valid tokens file with mode 600
- **WHEN** the server is started
- **THEN** the process exits with a non-zero status without listening

#### Scenario: Tokens file is not valid
- **GIVEN** `KABAN_TOKENS_FILE` names a file with mode 600 holding `{"version": 1, "tokens": [{"id": "0a1b2c3d", "actor": "owner", "created": "2026-01-02T03:04:05Z", "sha256": "abc"}]}`
- **WHEN** the server is started
- **THEN** the process exits with a non-zero status without listening, its standard error names the file by the path `KABAN_TOKENS_FILE` gave, and the file is byte-for-byte unchanged

### Requirement: Tokens file without tokens
A valid tokens file whose `tokens` list is empty SHALL let the server start with identity on, so that every write is refused with 401 until a token is added.

#### Scenario: Empty list
- **GIVEN** `KABAN_TOKENS_FILE` names a file with mode 600 holding `{"version": 1, "tokens": []}`
- **WHEN** the server is started and a client sends `POST /api/v1/boards` with `{"key": "other", "name": "Other", "actor": "owner"}`
- **THEN** `GET /api/v1/boards` answers 200 and the create answers 401

### Requirement: Tokens file apart from the data and the web app
When the tokens file lies inside the data directory or inside the folder named by `KABAN_WEB_DIR` (after following symbolic links in the folders), the server SHALL exit with a non-zero status without listening.

#### Scenario: Tokens file in the data directory
- **GIVEN** `KABAN_DATA_DIR` names a folder `D` and `KABAN_TOKENS_FILE` names a valid tokens file `D/tokens.json` with mode 600
- **WHEN** the server is started
- **THEN** the process exits with a non-zero status without listening

#### Scenario: Tokens file in the web app folder
- **GIVEN** a folder `W` holds an `index.html` file and a valid tokens file `W/tokens.json` with mode 600, `KABAN_WEB_DIR` names `W` and `KABAN_TOKENS_FILE` names `W/tokens.json`
- **WHEN** the server is started
- **THEN** the process exits with a non-zero status without listening

#### Scenario: Tokens file beside the data directory
- **GIVEN** a folder `P` holds an empty folder `data` and a valid tokens file `tokens.json` with mode 600, `KABAN_DATA_DIR` names `P/data` and `KABAN_TOKENS_FILE` names `P/tokens.json`
- **WHEN** the server is started
- **THEN** `GET /api/v1/boards` answers 200

### Requirement: Arguments of the server command
`kaban-server token` with its subcommands SHALL manage tokens as the `access-tokens` spec says and SHALL NOT start the server. Any other argument SHALL make `kaban-server` exit 2 with a message on standard error, without listening.

#### Scenario: A token command starts no server
- **GIVEN** `KABAN_DATA_DIR` names an empty directory, `KABAN_PORT` is a free port `P`, and `KABAN_TOKENS_FILE` names a path in an existing folder
- **WHEN** the checker runs the server's documented start command followed by `token list`
- **THEN** within 10 seconds the process has exited with status 0, and nothing listens on port `P`

#### Scenario: An unknown argument starts nothing
- **GIVEN** `KABAN_DATA_DIR` names an empty directory and `KABAN_PORT` is a free port `P`
- **WHEN** the checker runs the server's documented start command followed by `serve`, and again followed by `token frobnicate`
- **THEN** each run exits 2 within 10 seconds with a message on standard error, and nothing listens on port `P`

## MODIFIED Requirements

### Requirement: Start command
The server SHALL be started by the command `kaban-server` with no arguments (see "Arguments of the server command"), configured only by the environment variables of this spec. The server's own installation SHALL NOT provide a command named `kaban`: that name belongs to the command-line client. Checked by running the server's documented start command, and the same command with `kaban` in place of `kaban-server`, and probing the port.

#### Scenario: Started by its command
- **GIVEN** `KABAN_DATA_DIR` names an empty directory and `KABAN_PORT` is a free port `P`
- **WHEN** the checker runs the server's documented start command, whose last word is `kaban-server`
- **THEN** `GET /api/v1/boards` on `127.0.0.1` at port `P` answers 200 within 10 seconds

#### Scenario: The old name starts no server
- **GIVEN** `KABAN_DATA_DIR` names an empty directory and `KABAN_PORT` is a free port `P`
- **WHEN** the checker runs the server's documented start command with its last word `kaban-server` replaced by `kaban`
- **THEN** within 10 seconds the process has exited with a non-zero status and a message on standard error, and nothing listens on port `P`
