# Spec Delta

## Purpose

Tells the server where and how to keep its data and where to listen, so it can be started against any data directory, with a chosen storage backend, and reached only from the same machine.

## ADDED Requirements

### Requirement: Data directory setting
The server SHALL keep all boards and cards in the directory named by the environment variable `KABAN_DATA_DIR`, creating it if it does not exist. When the variable is not set, it SHALL use `./data` relative to its working directory.

#### Scenario: Configured data directory
- **GIVEN** `KABAN_DATA_DIR` names an empty directory
- **WHEN** the server is started and a client creates board `alpha` and a card on it, getting the id `<id>`
- **THEN** the file `boards/alpha/cards/<id>.md` exists inside that directory

### Requirement: Storage setting
The server SHALL select its storage backend from the environment variable `KABAN_STORAGE`. The only accepted value in this version SHALL be `markdown`, which is also the default when the variable is not set. Any other value SHALL make the server exit with a non-zero status without listening.

#### Scenario: Default storage
- **GIVEN** `KABAN_STORAGE` is not set
- **WHEN** the server is started and a client creates board `alpha`
- **THEN** the file `boards/alpha/board.md` exists in the data directory

#### Scenario: Unknown storage
- **GIVEN** `KABAN_STORAGE` is set to `sqlite`
- **WHEN** the server is started
- **THEN** the process exits with a non-zero status and no `GET /boards` on `127.0.0.1` at the configured port succeeds

### Requirement: Port setting
The server SHALL listen for HTTP on the TCP port named by the environment variable `KABAN_PORT`, and on port 4100 when the variable is not set. When `KABAN_PORT` is set to anything other than an integer from 1 to 65535, the server SHALL exit with a non-zero status without listening.

#### Scenario: Configured port
- **GIVEN** `KABAN_PORT` is set to a free port
- **WHEN** the server is started
- **THEN** `GET /boards` on `127.0.0.1` at that port answers 200

#### Scenario: Default port
- **GIVEN** `KABAN_PORT` is not set and port 4100 is free
- **WHEN** the server is started
- **THEN** `GET /boards` on `127.0.0.1` at port 4100 answers 200

#### Scenario: Invalid port
- **GIVEN** `KABAN_PORT` is set to `notaport`
- **WHEN** the server is started
- **THEN** the process exits with a non-zero status without listening

### Requirement: Loopback only
The server SHALL accept connections on the loopback address `127.0.0.1` only.

#### Scenario: Not reachable on another address
- **GIVEN** the server is running and the machine has a non-loopback IPv4 address
- **WHEN** a client connects to that address on the server's port
- **THEN** the connection is refused
