# Spec Delta

## ADDED Requirements

### Requirement: Run changes made elsewhere
When the stream delivers a `run.changed` event for a card the page shows on a board, the app SHALL read that card and show its run marker as the card now is within two seconds of the API's response to the change. The card SHALL NOT be marked `updated` for it.

#### Scenario: A claim appears
- **GIVEN** the user is on `/boards/alpha` with the live connection up, and card `<p>` is shown in `Propose` with no run marker
- **WHEN** a client outside the page claims `<p>` with actor `dispatcher`
- **THEN** within two seconds of the API's response, `<p>` shows `Claimed`, is not marked `updated`, and the API has received `GET /api/v1/boards/alpha/cards/<p>` from the page and no `GET /api/v1/boards/alpha/cards` caused by that event

#### Scenario: The run starts and ends
- **GIVEN** the user is on `/boards/alpha` with the live connection up, and card `<p>` in `Propose` shows `Claimed`
- **WHEN** a client reports `running` on its run, and then reports `done`
- **THEN** within two seconds of the first report's response `<p>` shows `Running`, and within two seconds of the second it shows `Waiting to be moved` and neither `Running` nor `Claimed`

#### Scenario: A failure appears
- **GIVEN** the user is on `/boards/alpha` with the live connection up, and card `<p>` in `Propose` shows `Running`
- **WHEN** a client outside the page reports `failed` on its run with actor `owner`
- **THEN** within two seconds of the API's response, `<p>` shows `Run failed` and not `Running`

#### Scenario: A move ends the run
- **GIVEN** the user is on `/boards/alpha` with the live connection up, and card `<p>` in `Propose` shows `Running`
- **WHEN** a client outside the page moves `<p>` to `inbox` with actor `owner`
- **THEN** within two seconds of the API's response, `<p>` is in `Inbox` and shows none of `Running`, `Claimed`, `Run failed` and `Waiting to be moved`

#### Scenario: Runs on another board
- **GIVEN** the user is on `/boards/alpha` with the live connection up, and card `<b>` on board `beta` is in `propose`
- **WHEN** a client claims `<b>`
- **THEN** the page sends no `GET /api/v1/boards/beta/cards/<b>` and no `GET /api/v1/boards/alpha/cards` caused by that event
