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
The server SHALL be started by the command `kaban-server`, configured only by the environment variables of this spec. The server's own installation SHALL NOT provide a command named `kaban`: that name belongs to the command-line client. Checked by running the server's documented start command, and the same command with `kaban` in place of `kaban-server`, and probing the port.

#### Scenario: Started by its command
- **GIVEN** `KABAN_DATA_DIR` names an empty directory and `KABAN_PORT` is a free port `P`
- **WHEN** the checker runs the server's documented start command, whose last word is `kaban-server`
- **THEN** `GET /api/v1/boards` on `127.0.0.1` at port `P` answers 200 within 10 seconds

#### Scenario: The old name starts no server
- **GIVEN** `KABAN_DATA_DIR` names an empty directory and `KABAN_PORT` is a free port `P`
- **WHEN** the checker runs the server's documented start command with its last word `kaban-server` replaced by `kaban`
- **THEN** within 10 seconds the process has exited with a non-zero status and a message on standard error, and nothing listens on port `P`
