# Spec Delta

## ADDED Requirements

### Requirement: Overview command
Besides the commands "Command and help", "Comment commands", "Run commands" and "Who am I command" list, the client SHALL have the command `overview`, and `kaban --help` SHALL name it on standard output.

#### Scenario: Help names the overview
- **WHEN** the checker runs `kaban --help`
- **THEN** the exit code is 0 and standard output contains `overview`

### Requirement: Board and actor for the overview
`overview` SHALL act on every board: it SHALL NOT need a board, and SHALL ignore `--board` and `KABAN_BOARD`. It SHALL NOT need an actor.

#### Scenario: No board, no actor
- **GIVEN** card `<a>` is in `approve` on board `alpha`, which has the default workflow
- **WHEN** the checker runs `kaban overview --json` with `KABAN_BOARD` and `KABAN_ACTOR` unset
- **THEN** the exit code is 0 and the printed answer's group `waiting-on-me` holds `<a>`

#### Scenario: A board setting does not narrow it
- **GIVEN** card `<a>` is in `approve` on board `alpha` and card `<b>` in `approve` on board `beta`, both with the default workflow
- **WHEN** the checker runs `kaban overview --json --board alpha` with `KABAN_BOARD=beta`
- **THEN** the exit code is 0 and the printed answer's group `waiting-on-me` holds both `<a>` and `<b>`
