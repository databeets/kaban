# Spec Delta

## ADDED Requirements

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
