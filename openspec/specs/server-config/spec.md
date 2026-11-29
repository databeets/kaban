# server-config Specification

## Purpose

Tells the server where and how to keep its data and where to listen, so it can be started against any data directory, with a chosen storage backend, and reached only from the same machine.

## Requirements

### Requirement: Data directory setting
The server SHALL keep all boards and cards in the directory named by the environment variable `KABAN_DATA_DIR`, creating it if it does not exist. When the variable is not set, it SHALL use `./data` relative to its working directory.

#### Scenario: Configured data directory
- **GIVEN** `KABAN_DATA_DIR` names an empty directory
- **WHEN** the server is started and a client creates board `alpha` and a card on it, getting the id `<id>`
- **THEN** the file `boards/alpha/cards/<id>.md` exists inside that directory

#### Scenario: Missing data directory is created
- **GIVEN** `KABAN_DATA_DIR` names a directory that does not exist
- **WHEN** the server is started and a client creates board `alpha`
- **THEN** that directory exists and contains `boards/alpha/board.md`

#### Scenario: Default data directory
- **GIVEN** `KABAN_DATA_DIR` is not set and the server's working directory is an empty directory `W`
- **WHEN** the server is started and a client creates board `alpha`
- **THEN** the file `W/data/boards/alpha/board.md` exists

### Requirement: Storage setting
The server SHALL select its storage backend from the environment variable `KABAN_STORAGE`. The only accepted value in this version SHALL be `markdown`, which is also the default when the variable is not set. Any other value SHALL make the server exit with a non-zero status without listening.

#### Scenario: Default storage
- **GIVEN** `KABAN_STORAGE` is not set
- **WHEN** the server is started and a client creates board `alpha`
- **THEN** the file `boards/alpha/board.md` exists in the data directory

#### Scenario: Unknown storage
- **GIVEN** `KABAN_STORAGE` is set to `sqlite`
- **WHEN** the server is started
- **THEN** the process exits with a non-zero status and no `GET /api/v1/boards` on `127.0.0.1` at the configured port succeeds

### Requirement: Port setting
The server SHALL listen for HTTP on the TCP port named by the environment variable `KABAN_PORT`, and on port 4100 when the variable is not set. When `KABAN_PORT` is set to anything other than an integer from 1 to 65535, the server SHALL exit with a non-zero status without listening.

#### Scenario: Configured port
- **GIVEN** `KABAN_PORT` is set to a free port
- **WHEN** the server is started
- **THEN** `GET /api/v1/boards` on `127.0.0.1` at that port answers 200

#### Scenario: Default port
- **GIVEN** `KABAN_PORT` is not set and port 4100 is free
- **WHEN** the server is started
- **THEN** `GET /api/v1/boards` on `127.0.0.1` at port 4100 answers 200

#### Scenario: Invalid port
- **GIVEN** `KABAN_PORT` is set to `notaport`
- **WHEN** the server is started
- **THEN** the process exits with a non-zero status without listening

#### Scenario: Port out of range
- **GIVEN** `KABAN_PORT` is set to `0`, and in a second run to `65536`
- **WHEN** the server is started
- **THEN** each run exits with a non-zero status without listening

### Requirement: API base path
Every API endpoint SHALL be served under the base path `/api/v1`. The API space is the path `/api` and every path beginning with `/api/`; a request there that matches no endpoint SHALL answer 404 with the JSON `{"error": ...}` body of the `cards` spec. Every other path is reserved for the web app: while `KABAN_WEB_DIR` is not set, any request to such a path SHALL answer 404 with that JSON body. Neither answer changes anything.

#### Scenario: Old root path is not the API
- **GIVEN** the server is running and `KABAN_WEB_DIR` is not set
- **WHEN** a client sends `GET /boards`
- **THEN** the response status is 404 and the body is a JSON object whose `error` is a non-empty string

#### Scenario: Web app paths are reserved
- **GIVEN** the server is running with `KABAN_WEB_DIR` not set, and board `factory` exists
- **WHEN** a client sends `GET /boards/factory`, and then `POST /boards` with `{"key": "other", "name": "Other", "actor": "owner"}`
- **THEN** both responses are 404 with a JSON `error` body
- **AND** `GET /api/v1/boards` lists no board `other`, and the data directory's `boards/` folder has the same entries as before

#### Scenario: Root without a web app folder
- **GIVEN** the server is running and `KABAN_WEB_DIR` is not set
- **WHEN** a client sends `GET /`
- **THEN** the response status is 404 with a JSON `error` body

#### Scenario: Unknown paths in the API space
- **GIVEN** the server is running
- **WHEN** a client sends `GET /api`, `GET /api/`, `GET /api/v1/nosuch` and `POST /api/nosuch` with `{"actor": "owner"}`
- **THEN** each response is 404 with a JSON `error` body

### Requirement: Loopback only
The server SHALL accept connections on the loopback address `127.0.0.1` only.

#### Scenario: Not reachable on another address
- **GIVEN** the server is running and the machine has a non-loopback IPv4 address
- **WHEN** a client connects to that address on the server's port
- **THEN** the connection is refused

### Requirement: Web app folder setting
The environment variable `KABAN_WEB_DIR` SHALL name the folder of built web app files that the server answers requests outside the API space with, as the `web-app-serving` spec says. A relative value SHALL be resolved against the server's working directory. When the variable is not set, the server SHALL serve no web app.

#### Scenario: Configured web app folder
- **GIVEN** a folder `W` holds an `index.html` file with the text `kaban-test-index`, and `KABAN_WEB_DIR` names `W` by its absolute path
- **WHEN** the server is started and a client sends `GET /`
- **THEN** the response status is 200 and the body is exactly the bytes of `W/index.html`

#### Scenario: Relative web app folder
- **GIVEN** the server's working directory `D` holds `site/index.html`, and `KABAN_WEB_DIR` is `site`
- **WHEN** the server is started and a client sends `GET /`
- **THEN** the response status is 200 and the body is exactly the bytes of `D/site/index.html`

#### Scenario: No setting, no app
- **GIVEN** `KABAN_WEB_DIR` is not set and the working directory holds an `index.html` file
- **WHEN** the server is started and a client sends `GET /` and `GET /index.html`
- **THEN** both responses are 404 with a JSON `error` body

### Requirement: Invalid web app folder
When `KABAN_WEB_DIR` is set but empty, names nothing, names something that is not a folder, or names a folder without a regular file `index.html` (after following symbolic links that stay inside the folder), the server SHALL exit with a non-zero status without listening.

#### Scenario: Empty setting
- **GIVEN** `KABAN_WEB_DIR` is set to the empty string
- **WHEN** the server is started
- **THEN** the process exits with a non-zero status and no `GET /api/v1/boards` on `127.0.0.1` at the configured port succeeds

#### Scenario: Folder does not exist
- **GIVEN** `KABAN_WEB_DIR` names a path where nothing exists
- **WHEN** the server is started
- **THEN** the process exits with a non-zero status without listening
- **AND** nothing has been created at that path

#### Scenario: Setting names a file
- **GIVEN** `KABAN_WEB_DIR` names a regular file
- **WHEN** the server is started
- **THEN** the process exits with a non-zero status without listening

#### Scenario: Folder without index.html
- **GIVEN** `KABAN_WEB_DIR` names a folder that holds `assets/app.js` but no `index.html`
- **WHEN** the server is started
- **THEN** the process exits with a non-zero status without listening

#### Scenario: index.html is a folder
- **GIVEN** `KABAN_WEB_DIR` names a folder in which `index.html` is itself a folder
- **WHEN** the server is started
- **THEN** the process exits with a non-zero status without listening

#### Scenario: index.html links outside the folder
- **GIVEN** `KABAN_WEB_DIR` names a folder whose `index.html` is a symbolic link to a regular file outside that folder
- **WHEN** the server is started
- **THEN** the process exits with a non-zero status without listening

### Requirement: Web app folder apart from the data
When the folder named by `KABAN_WEB_DIR` and the data directory are the same folder, or one lies inside the other (after following symbolic links), the server SHALL exit with a non-zero status without listening.

#### Scenario: Same folder for web app and data
- **GIVEN** a folder `F` holds an `index.html` file, and both `KABAN_WEB_DIR` and `KABAN_DATA_DIR` name `F`
- **WHEN** the server is started
- **THEN** the process exits with a non-zero status without listening

#### Scenario: Data directory inside the web app folder
- **GIVEN** a folder `W` holds an `index.html` file, `KABAN_WEB_DIR` names `W` and `KABAN_DATA_DIR` names `W/data`
- **WHEN** the server is started
- **THEN** the process exits with a non-zero status without listening

#### Scenario: Web app folder inside the data directory
- **GIVEN** a data directory `F` holds `web/index.html`, `KABAN_DATA_DIR` names `F` and `KABAN_WEB_DIR` names `F/web`
- **WHEN** the server is started
- **THEN** the process exits with a non-zero status without listening

#### Scenario: Sibling folders are accepted
- **GIVEN** a folder `P` holds `web/index.html` and an empty folder `data`, `KABAN_WEB_DIR` names `P/web` and `KABAN_DATA_DIR` names `P/data`
- **WHEN** the server is started
- **THEN** `GET /api/v1/boards` answers 200 and `GET /` answers 200 with the bytes of `P/web/index.html`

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
When the tokens file lies inside the data directory or inside the folder named by `KABAN_WEB_DIR`, the server SHALL exit with a non-zero status without listening. Inside SHALL be judged by the identity of the folders on the file system, not by the text of the paths: it holds whatever the letter case of a path as written, and through any symbolic link in the folders of either path.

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

#### Scenario: Web app folder named in another letter case
- **GIVEN** the folders below lie on a file system that ignores letter case in names (this scenario applies only there; a checker skips it on a file system that does not), a folder `P` holds an empty folder `data` and a folder `web` with an `index.html` file and a valid tokens file `tokens.json` with mode 600, `KABAN_DATA_DIR` names `P/data`, `KABAN_WEB_DIR` names `P/web` and `KABAN_TOKENS_FILE` names `P/WEB/tokens.json`
- **WHEN** the server is started
- **THEN** the process exits with a non-zero status without listening

#### Scenario: Tokens file reached through a link into the web app folder
- **GIVEN** a folder `P` holds an empty folder `data`, a folder `web` with an `index.html` file and a valid tokens file `tokens.json` with mode 600, and a symbolic link `keys` to `P/web`, `KABAN_DATA_DIR` names `P/data`, `KABAN_WEB_DIR` names `P/web` and `KABAN_TOKENS_FILE` names `P/keys/tokens.json`
- **WHEN** the server is started
- **THEN** the process exits with a non-zero status without listening

### Requirement: Tokens file with one link only
When the tokens file has more than one hard link, the server SHALL refuse it as it refuses an invalid tokens file: at start it SHALL exit with a non-zero status without listening, and while it runs a write SHALL be answered 503 (the `actor-identity` spec, "Tokens file unusable while running").

#### Scenario: A hard link to the tokens file in the web app folder
- **GIVEN** a folder `P` holds an empty folder `data`, a folder `web` with an `index.html` file, and a folder `keys` with a valid tokens file `tokens.json` with mode 600, and `P/web/t.json` is a hard link to `P/keys/tokens.json`; `KABAN_DATA_DIR` names `P/data`, `KABAN_WEB_DIR` names `P/web` and `KABAN_TOKENS_FILE` names `P/keys/tokens.json`
- **WHEN** the server is started
- **THEN** the process exits with a non-zero status without listening, and `P/keys/tokens.json` is byte-for-byte unchanged

#### Scenario: A second hard link outside both folders
- **GIVEN** a folder `P` holds an empty folder `data` and a folder `keys` with a valid tokens file `tokens.json` with mode 600 and a second hard link `copy.json` to it, `KABAN_DATA_DIR` names `P/data` and `KABAN_TOKENS_FILE` names `P/keys/tokens.json`
- **WHEN** the server is started
- **THEN** the process exits with a non-zero status without listening

### Requirement: A tokens path that is not a regular file never holds the start
When `KABAN_TOKENS_FILE` names a named pipe, a device, a folder or a symbolic link, the server SHALL exit with a non-zero status within 5 seconds of being started, without listening and without waiting for anything to be written to or read from that path.

#### Scenario: Tokens file is a named pipe
- **GIVEN** `KABAN_DATA_DIR` names an empty directory, `KABAN_PORT` is a free port `P`, and `KABAN_TOKENS_FILE` names a named pipe in a folder outside the data directory, which nothing writes to
- **WHEN** the server is started
- **THEN** within 5 seconds the process has exited with a non-zero status, and nothing listens on port `P`

#### Scenario: Tokens file is a folder
- **GIVEN** `KABAN_DATA_DIR` names an empty directory, `KABAN_PORT` is a free port `P`, and `KABAN_TOKENS_FILE` names a folder outside the data directory
- **WHEN** the server is started
- **THEN** within 5 seconds the process has exited with a non-zero status, and nothing listens on port `P`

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

### Requirement: One server per data directory
At start, before reading any board, the server SHALL take an exclusive advisory lock, without waiting, on the file `.kaban.lock` in the data directory, creating it empty when it is missing, and SHALL hold the lock until the process exits. When another process holds the lock, the server SHALL exit with a non-zero status without listening, after one line on standard error that names the data directory and says another Kaban server is using it, and SHALL change no file.

#### Scenario: A second server on a data directory in use
- **GIVEN** a server is running on the data directory `D` on port `P`, with board `alpha`
- **WHEN** a second server is started with `KABAN_DATA_DIR` naming `D` and `KABAN_PORT` a free port `P2`
- **THEN** within 10 seconds the second process has exited with a non-zero status after one line on standard error that contains the path of `D`, and nothing listens on port `P2`
- **AND** `GET /api/v1/boards` on port `P` still answers 200 listing `alpha`, and every file in `D` is byte-for-byte as before the second start

#### Scenario: The next server starts once the first has exited
- **GIVEN** a server was started on the data directory `D` and then stopped, and `D` still holds the file `.kaban.lock`
- **WHEN** a server is started on `D`
- **THEN** `GET /api/v1/boards` answers 200 within 10 seconds

#### Scenario: The lock goes with a killed server
- **GIVEN** a server running on the data directory `D` was killed with the signal `SIGKILL`, so it could do nothing before it ended, and `D` still holds `.kaban.lock`
- **WHEN** a server is started on `D`
- **THEN** `GET /api/v1/boards` answers 200 within 10 seconds

### Requirement: The lock file belongs to no board
`.kaban.lock` SHALL belong to no board: the server SHALL NOT list it, serve it, read it as data, write to it or delete it. Its creation SHALL NOT count as a change to the data directory where a spec says that a start which stops changes no file. When the file cannot be created or opened, or the lock fails for another reason than another holder, the server SHALL exit with a non-zero status without listening, after one line on standard error that names the file.

#### Scenario: The lock file in an empty data directory
- **GIVEN** `KABAN_DATA_DIR` names an empty directory `D`
- **WHEN** the server is started and a client creates board `alpha` and sends `GET /api/v1/boards`
- **THEN** `D` holds the empty regular file `.kaban.lock`, and `boards` lists exactly `alpha`
