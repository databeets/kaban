# Spec Delta

## MODIFIED Requirements

### Requirement: Board in the address
The app SHALL show board `<key>` at the path `/boards/<key>`, and at `/boards/<key>/cards/<id>` with the card panel open for card `<id>` (see `web-card-panel`). It SHALL keep the path equal to one of these two forms for the board shown. Opening or reloading either path SHALL show that board.

#### Scenario: Open a board by its path
- **GIVEN** boards `alpha` and `beta` exist
- **WHEN** the user opens `/boards/beta`
- **THEN** the page shows board `beta`, with its name visible
- **AND** the API receives `GET /api/v1/boards/beta/cards`

#### Scenario: Reload keeps the board
- **GIVEN** the user is on `/boards/beta`
- **WHEN** the user reloads the page
- **THEN** the page shows board `beta` again

#### Scenario: A card address opens its board
- **GIVEN** boards `alpha` and `beta` exist and card `<b>` is on `beta`
- **WHEN** the user opens `/boards/beta/cards/<b>`
- **THEN** the page shows board `beta`, marked as current in the top bar, with the card panel for `<b>` open
- **AND** after the panel is closed, opening `/` in this browser shows board `beta`
