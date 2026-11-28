# Spec Delta

## MODIFIED Requirements

### Requirement: Waiting badge
In the top bar and in `More`, each board other than the current one SHALL show the number of its cards in lanes of kind `gate` of its own workflow (on a board with the default workflow, `approve`, `verify` and `needs-input`) when that number is above zero, and nothing when it is zero or the board's workflow is not known yet. The number SHALL follow changes to that board's cards or workflow within two seconds of the API's response to the change.

#### Scenario: Badge counts waiting cards
- **GIVEN** board `beta` has one card in each of `approve`, `verify`, `needs-input` and `inbox`, and the user is on `/boards/alpha` with `beta` in the top bar
- **WHEN** the page has loaded
- **THEN** `beta` in the top bar shows a waiting count of 3, also in its accessible name

#### Scenario: No badge at zero, none on the current board
- **GIVEN** board `gamma` has cards only in `inbox` and `implement`, board `alpha` has a card in `approve`, and the user is on `/boards/alpha`
- **WHEN** the user opens `More`
- **THEN** `gamma` shows no waiting count and `alpha`, the current board, shows none either

#### Scenario: Badges in More
- **GIVEN** board `delta` is not in the top bar and has two cards in `needs-input`
- **WHEN** the user opens `More`
- **THEN** `delta` shows a waiting count of 2

#### Scenario: Badge follows a move on another board
- **GIVEN** the user is on `/boards/alpha` with the live connection up, and `beta` in the top bar shows a waiting count of 1
- **WHEN** a client moves a card on `beta` from `propose` to `approve` through the API, and then moves another `beta` card from `verify` to `archive`
- **THEN** within two seconds of the first response `beta` shows 2, and within two seconds of the second it shows 1

#### Scenario: Badge appears for a new card
- **GIVEN** the user is on `/boards/alpha` with the live connection up, and `beta` shows no waiting count
- **WHEN** a client creates a card on `beta` and then moves it to `verify` through the API
- **THEN** within two seconds of the move's response `beta` shows a waiting count of 1

#### Scenario: Badge caught up after a reconnect
- **GIVEN** the user is on `/boards/alpha`, `beta` shows no waiting count, and the page's stream connection is cut and held off
- **WHEN** a client moves a `beta` card to `approve`, and the stream is then allowed again
- **THEN** within 15 seconds of the stream being allowed, `beta` shows a waiting count of 1

#### Scenario: Only gate lanes count on a document review board
- **GIVEN** board `docs` (see `web-board-workflow`) has one card in each of `drafted`, `open-for-comment`, `revising` and `awaiting-decision`, and the user is on `/boards/alpha` with `docs` in the top bar
- **WHEN** the page has loaded
- **THEN** `docs` in the top bar shows a waiting count of 1

#### Scenario: Backlog never counts as waiting
- **GIVEN** board `build` (see `web-board-workflow`) has two cards in `backlog`, one in `inbox` and none in a gate lane, and the user is on `/boards/alpha` with `build` in the top bar
- **WHEN** the page has loaded
- **THEN** `build` shows no waiting count

#### Scenario: Badge follows a replaced workflow
- **GIVEN** the user is on `/boards/alpha` with the live connection up, board `beta` has the default workflow and one card, in `inbox`, and `beta` in the top bar shows no waiting count
- **WHEN** a client replaces the workflow of `beta` with the default workflow (as `GET /api/v1/boards/alpha/workflow` returns it) in which the lane `inbox` has the kind `gate`
- **THEN** within two seconds of the API's response `beta` shows a waiting count of 1

#### Scenario: No badge while the workflow is unknown
- **GIVEN** board `beta` has one card in `approve`, and the API holds every `GET /api/v1/boards/beta/workflow` from the page without answering
- **WHEN** the user opens `/boards/alpha` with `beta` in the top bar
- **THEN** `beta` shows no waiting count
- **AND** once the API answers those reads normally, `beta` shows a waiting count of 1 within two seconds
