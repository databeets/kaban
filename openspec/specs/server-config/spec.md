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
Every API endpoint SHALL be served under the base path `/api/v1`. Every path outside `/api/` is reserved for the web app; in this version any request to such a path SHALL answer 404 with the JSON `{"error": ...}` body of the `cards` spec, and change nothing.

#### Scenario: Old root path is not the API
- **GIVEN** the server is running
- **WHEN** a client sends `GET /boards`
- **THEN** the response status is 404 and the body is a JSON object whose `error` is a non-empty string

#### Scenario: Web app paths are reserved
- **GIVEN** the server is running and board `factory` exists
- **WHEN** a client sends `GET /boards/factory`, and then `POST /boards` with `{"key": "other", "name": "Other", "actor": "owner"}`
- **THEN** both responses are 404 with a JSON `error` body
- **AND** `GET /api/v1/boards` lists no board `other`, and the data directory's `boards/` folder has the same entries as before

### Requirement: Loopback only
The server SHALL accept connections on the loopback address `127.0.0.1` only.

#### Scenario: Not reachable on another address
- **GIVEN** the server is running and the machine has a non-loopback IPv4 address
- **WHEN** a client connects to that address on the server's port
- **THEN** the connection is refused
