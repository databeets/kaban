# Spec Delta

## ADDED Requirements

### Requirement: Card file problems in watch
As an exception to "Watch events", `watch` SHALL also print each `card.problem` event within one second of receiving it: as text, one line holding its time (`at`), board, card id (`-` when it is `null`), the word `problem`, its `state` and its `file`, every value escaped as "Control characters in text output" in `cli-basics` says; with `--json`, the event as received. `card wait` SHALL ignore it.

#### Scenario: A problem as text
- **GIVEN** card `<id>` exists on `alpha` and `kaban watch --board alpha` is running
- **WHEN** a person replaces the whole content of `<id>`'s file with the text `oops`
- **THEN** within 6 seconds the command has printed one line holding `alpha`, `<id>`, `problem`, `listed` and `boards/alpha/cards/<id>.md`, and it is still running

#### Scenario: A problem as JSON
- **GIVEN** a subscriber is connected to `GET /api/v1/events/stream` through the API, and `kaban watch --all-boards --json` is running
- **WHEN** a person replaces the whole content of card `<id>`'s file on `alpha` with the text `oops`
- **THEN** the command prints one line, parsing as a JSON object equal to the `card.problem` event the subscriber received
