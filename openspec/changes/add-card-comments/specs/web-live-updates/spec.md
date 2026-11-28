# Spec Delta

## ADDED Requirements

### Requirement: Comments made elsewhere
When the stream delivers a `card.commented` event for a card of the shown board, the page SHALL set that card's open questions from the event's `open_questions` and show or remove its `Question` marker within two seconds of the API's response, without reading the card or the card list. It SHALL NOT mark the card `updated`.

#### Scenario: Question asked elsewhere
- **GIVEN** the user is on `/boards/alpha` and card `<a>` has no comments
- **WHEN** a client adds a question to `<a>` through the API
- **THEN** within two seconds of the API's response `<a>` shows `Question`, and `<a>` is not marked `updated`

#### Scenario: Question answered elsewhere
- **GIVEN** the user is on `/boards/alpha` and card `<a>` shows `Question` for its open question `c1`
- **WHEN** a client answers `c1` through the API
- **THEN** within two seconds of the API's response `<a>` no longer shows `Question`

### Requirement: Comment events for other boards
A `card.commented` event for a board other than the shown one, or for a card the page does not hold, SHALL change nothing on the shown board.

#### Scenario: Question on another board
- **GIVEN** the user is on `/boards/alpha` and board `beta` has card `<b>`
- **WHEN** a client adds a question to `<b>` through the API
- **THEN** two seconds later no card on `/boards/alpha` shows `Question`
