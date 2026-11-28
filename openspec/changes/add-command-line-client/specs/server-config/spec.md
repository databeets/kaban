# Spec Delta

## ADDED Requirements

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
