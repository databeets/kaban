# Spec Delta

## ADDED Requirements

### Requirement: Run commands
Besides the commands "Command and help" and "Comment commands" list, the client SHALL have the commands `run claim`, `run start`, `run report`, `run list`, `run show` and `run open`, and `kaban --help` SHALL name all six on standard output.

#### Scenario: Help names the run commands
- **WHEN** the checker runs `kaban --help`
- **THEN** the exit code is 0 and standard output contains `run claim`, `run start`, `run report`, `run list`, `run show` and `run open`

### Requirement: Board and actor for runs
The six run commands SHALL act on the board as "Board setting" says, and exit 2 without a request when no board is set. `run claim`, `run start` and `run report` SHALL send the actor as "Actor" says, and exit 2 without a request when there is none, apart from what "A token stands in for the actor" allows. `run list`, `run show` and `run open` SHALL NOT need an actor.

#### Scenario: No board for the run commands
- **GIVEN** a stand-in on port `Q` records every request it receives
- **WHEN** the checker runs, each with `--url http://127.0.0.1:Q` and `KABAN_BOARD` unset, `kaban run claim task-0001 --lane-revision 2`, `kaban run start task-0001 r1`, `kaban run report task-0001 r1 done`, `kaban run list task-0001`, `kaban run show task-0001 r1` and `kaban run open`
- **THEN** each run exits 2 and the stand-in has received no request

#### Scenario: A report needs an actor
- **GIVEN** a stand-in on port `Q` records every request it receives
- **WHEN** the checker runs, each with `KABAN_ACTOR` unset and no token setting, `kaban run report task-0001 r1 done --board alpha --url http://127.0.0.1:Q`, then `kaban run claim task-0001 --lane-revision 2 --board alpha --url http://127.0.0.1:Q`, then `kaban run start task-0001 r1 --board alpha --url http://127.0.0.1:Q`
- **THEN** each run exits 2 and the stand-in has received no request

#### Scenario: Reading runs needs no actor
- **GIVEN** board `alpha` exists with a card `<id>`
- **WHEN** the checker runs `kaban run list <id> --board alpha` and `kaban run open --board alpha`, each with `KABAN_ACTOR` unset
- **THEN** each run exits 0

### Requirement: A run's note in text output
Without `--json`, the line feeds and tabs of the note that `run show` prints SHALL be written as they are, as an exception to "Control characters in text output"; every other character that requirement names SHALL still be escaped.

#### Scenario: Note keeps line feeds and tabs only
- **GIVEN** a stand-in on port `Q` answers `GET /api/v1/boards/alpha/cards/task-0001/runs/r1` with 200 and a run object with `id` `"r1"`, `card` `"task-0001"`, `state` `"failed"` and `note` `"one\n\ttwo\r\nZ\u001b[31m"` (JSON escapes, so the note holds a real line feed, tab, carriage return and ESC), every other key `null`
- **WHEN** the checker runs `kaban run show task-0001 r1 --board alpha --url http://127.0.0.1:Q`
- **THEN** the exit code is 0; standard output holds a line that is exactly `one`, followed by a line that is a real tab and `two` followed by the plain text `\u000d`; and it holds no U+000D and no U+001B character, but the plain text `Z\u001b[31m`
