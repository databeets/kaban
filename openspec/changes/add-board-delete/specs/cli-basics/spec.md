# Spec Delta

## ADDED Requirements

### Requirement: Board delete in the help
`kaban --help` SHALL also name the command `board delete`, and `kaban board delete --help` SHALL exit 0 and name `--confirm` on standard output.

#### Scenario: Help names board delete
- **WHEN** the checker runs `kaban --help`, and then `kaban board delete --help`
- **THEN** both exit 0, the first's standard output contains `board delete`, and the second's contains `--confirm`

### Requirement: Actor for a board delete
`board delete` SHALL send its actor as `board create` does: the value of `--actor`, else of `KABAN_ACTOR`, and with neither (nor a token that stands in for the actor) it SHALL exit 2 without a request. It SHALL send the token on its request as every write command does.

#### Scenario: Board delete without an actor
- **GIVEN** a stand-in on port `Q` records every request it receives
- **WHEN** the checker runs `kaban board delete alpha --confirm alpha --url http://127.0.0.1:Q` with `KABAN_ACTOR` unset
- **THEN** the exit code is 2 and the stand-in has received no request

#### Scenario: Actor reaches the delete event
- **GIVEN** a board `alpha` exists and a subscriber is connected to `GET /api/v1/events/stream` through the API
- **WHEN** the checker runs `kaban board delete alpha --confirm alpha --actor owner`
- **THEN** the exit code is 0 and the subscriber receives a `board.deleted` event whose `actor` is `owner`
