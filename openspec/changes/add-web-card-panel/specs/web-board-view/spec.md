# Spec Delta

## MODIFIED Requirements

### Requirement: Card description for assistive technology
A card's accessible name SHALL stay its full id followed by its title. Its accessible description SHALL state its current marks (`moving`, `updated`, `unblocked`, and for each open dependency of a blocked card `blocked by <id> in <lane name>`), that Enter opens the card, and the keyboard ways to move it (Shift with an arrow key, and its move control).

#### Scenario: Blocked card description
- **GIVEN** card `<c>` in `implement` is blocked by `<a>`, which is in `approve`
- **WHEN** the user opens the board
- **THEN** `<c>`'s accessible name starts with `<c>` followed by its title, and its accessible description contains `blocked by <a> in Approve`

#### Scenario: Moving card description
- **GIVEN** the API takes 3 seconds to answer the next move
- **WHEN** the user moves card `<a>` from `Inbox` to `Propose`
- **THEN** while the move is waiting, `<a>`'s accessible description contains `moving`

#### Scenario: Updated card description
- **GIVEN** the live connection is up
- **WHEN** a client outside the page moves card `<a>` to `verify`
- **THEN** within two seconds `<a>`'s accessible description contains `updated`

#### Scenario: Keyboard hint in the description
- **GIVEN** any card on the board
- **WHEN** the user opens the board
- **THEN** the card's accessible description contains `Shift`

#### Scenario: Open hint in the description
- **GIVEN** any card on the board
- **WHEN** the user opens the board
- **THEN** the card's accessible description contains `Enter` and `opens`
