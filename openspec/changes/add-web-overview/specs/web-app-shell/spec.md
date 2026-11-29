# Spec Delta

## ADDED Requirements

### Requirement: The top bar at every width
At every viewport width from 360 px up, no control of the top bar SHALL overlap another, and the brand `Kaban` SHALL stay in its first row.

#### Scenario: Three widths with four boards
- **GIVEN** boards `alpha`, `beta`, `gamma` and `delta` exist
- **WHEN** the user opens `/boards/alpha` in a viewport 360, then 800, then 1280 px wide
- **THEN** at each width the bounding boxes of the top bar's controls do not overlap one another, and `Kaban` is in the top bar's first row

## MODIFIED Requirements

### Requirement: Page not found
An address outside `/api/` that is neither `/`, `/index.html`, `/boards/<key>`, `/boards/<key>/cards/<id>`, `/overview` nor `/overview/boards/<key>/cards/<id>` SHALL show text containing `Page not found` and no lanes.

#### Scenario: Unknown page address
- **GIVEN** board `alpha` exists
- **WHEN** the user opens `/settings`
- **THEN** the page shows `Page not found` and no lane is shown

#### Scenario: Unknown address under a board
- **GIVEN** board `alpha` exists
- **WHEN** the user opens `/boards/alpha/settings`
- **THEN** the page shows `Page not found` and no lane is shown

#### Scenario: The overview is a page of the app
- **GIVEN** board `alpha` exists
- **WHEN** the user opens `/overview`, and then `/overview/boards/alpha/cards/task-0001`
- **THEN** neither shows `Page not found`

#### Scenario: Unknown address under the overview
- **GIVEN** board `alpha` exists
- **WHEN** the user opens `/overview/settings`, and then `/overview/boards/alpha`
- **THEN** each shows `Page not found`, no lane and no region `Waiting on me`
