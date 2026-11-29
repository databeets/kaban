# Spec Delta

## ADDED Requirements

### Requirement: Shown board deleted elsewhere
When the stream delivers a `board.deleted` event for the shown board, other than through the page's own delete, the app SHALL within two seconds close the card panel and any open dialog or confirmation without sending, show `Board <key> not found` and no lanes (`No boards yet` instead when no board is left), drop the board from the top bar, and announce `Board <key> was deleted.`

#### Scenario: Deleted through the API
- **GIVEN** boards `alpha` and `beta` exist and the user is on `/boards/alpha` with the live connection up
- **WHEN** a client deletes `alpha` through the API
- **THEN** within two seconds of the API's response the page shows `Board alpha not found` and no lanes, the top bar shows `beta` and not `alpha`, and the status region holds an entry containing `Board alpha was deleted.`

#### Scenario: An open card panel closes
- **GIVEN** boards `alpha` and `beta` exist and the user is on `/boards/alpha/cards/<a>` with the card panel open and `Goal` changed
- **WHEN** a client deletes `alpha` through the API
- **THEN** within two seconds of the API's response no card panel is shown, the page shows `Board alpha not found`, and the API has received no `PATCH` from the page

#### Scenario: Last board deleted elsewhere
- **GIVEN** `alpha` is the only board and the user is on `/boards/alpha` with the live connection up
- **WHEN** a client deletes `alpha` through the API
- **THEN** within two seconds of the API's response the page shows `No boards yet` and the create-board form, does not show `Board alpha not found`, and shows no lanes

### Requirement: Another board deleted elsewhere
When the stream delivers a `board.deleted` event for a board that is not shown, the app SHALL within two seconds drop it from the top bar and `More`, filling the top bar by "Boards in the top bar", and SHALL show no waiting count for it.

#### Scenario: Deleted board leaves the top bar
- **GIVEN** boards `alpha`, `beta`, `gamma` and `delta` exist, the top bar shows `alpha`, `beta` and `gamma`, `beta` shows a waiting count of 1, and the user is on `/boards/alpha` with the live connection up
- **WHEN** a client deletes `beta` through the API
- **THEN** within two seconds of the API's response the top bar shows exactly `alpha`, `delta` and `gamma`, and `More`, when opened, does not list `beta`

### Requirement: A late answer never brings a deleted board back
Once the page has learned that a board was deleted, by its `board.deleted` event or by its own delete, an answer to a read of the board list or of that board's cards that was started before then SHALL NOT add the board or its cards again.

#### Scenario: A held board list lists the deleted board
- **GIVEN** boards `alpha`, `beta`, `gamma` and `delta` exist, the user is on `/boards/alpha` with the live connection up, and `More` lists `delta`
- **WHEN** the page's stream is cut and allowed again, the API holds the page's next `GET /api/v1/boards`, a client deletes `delta` through the API, the page shows `More` without `delta`, and the held answer, which lists `delta`, is then released
- **THEN** two seconds after the release, `More`, when opened, does not list `delta`

### Requirement: A deleted board's key used again
After a `board.deleted` event, the app SHALL keep nothing of that board: a board later created with the same key SHALL be shown with its own name, cards and workflow only.

#### Scenario: Same key, new board
- **GIVEN** the user is on `/boards/alpha` with the live connection up, and board `beta` holds a card titled `Old card`
- **WHEN** a client deletes `beta` through the API, creates board `beta` again with name `Beta again`, and creates a card titled `New card` on it, and the user then opens `More` and chooses `Beta again`
- **THEN** the path is `/boards/beta`, the page shows `New card` and does not show `Old card`
