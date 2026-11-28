# Spec Delta

## ADDED Requirements

### Requirement: Comments made elsewhere
When the stream delivers a `card.commented` event for a card of the shown board, the page SHALL set that card's open questions from the event's `open_questions` and show or remove its `Question` marker within two seconds of the API's response, without reading the card or the card list. It SHALL NOT mark the card `updated`.

#### Scenario: Question asked elsewhere
- **GIVEN** the user is on `/boards/alpha` and card `<a>` has no comments
- **WHEN** a client adds a question to `<a>` through the API
- **THEN** within two seconds of the API's response `<a>` shows `Question`, and `<a>` is not marked `updated`
- **AND** from the API's response until one second after `Question` is shown, the page sent no `GET` of `<a>` and no `GET /api/v1/boards/alpha/cards`

#### Scenario: Question answered elsewhere
- **GIVEN** the user is on `/boards/alpha` and card `<a>` shows `Question` for its open question `c1`
- **WHEN** a client answers `c1` through the API
- **THEN** within two seconds of the API's response `<a>` no longer shows `Question`

### Requirement: Comment keys follow the highest count
A card's `comment_count` only grows. Whenever the page replaces a card it holds (from a list read, a card read, the answer to a move or a save, or an event), it SHALL take `comment_count` and `open_questions` together from whichever of the two has the higher `comment_count`, and on a tie from the one that arrived last, so that an older read can never remove a `Question` marker.

#### Scenario: Card read older than the question
- **GIVEN** the user is on `/boards/alpha`, card `<a>` has no comments, and the checker passes the page's next `GET /api/v1/boards/alpha/cards/<a>` to the server and holds the server's answer
- **WHEN** the user opens the panel for `<a>`, a client then adds a question to `<a>` through the API, and once the page has received that question's `card.commented` event the checker releases the held answer
- **THEN** two seconds after the release, `<a>` on the board shows `Question` and the panel shows `Open question` for `c1`

#### Scenario: Reconnect with a question and a move
- **GIVEN** the user is on `/boards/alpha`, card `<a>` is in `Inbox` with no comments, and the page's stream connection is cut and held off while the API still answers other requests
- **WHEN** the stream is allowed to connect again, the checker passes the page's next `GET /api/v1/boards/alpha/cards` to the server and holds the server's answer, a client then adds a question to `<a>` and moves `<a>` to `propose` through the API, and once the page has received both events the checker releases the held answer
- **THEN** two seconds after the release, `<a>` is shown in `Propose` and shows `Question`

### Requirement: Comment events for other boards
A `card.commented` event for a board other than the shown one, or for a card the page does not hold, SHALL change nothing on the shown board.

#### Scenario: Question on another board
- **GIVEN** the user is on `/boards/alpha` and board `beta` has card `<b>`
- **WHEN** a client adds a question to `<b>` through the API
- **THEN** two seconds later no card on `/boards/alpha` shows `Question`

#### Scenario: Question on a card the page does not hold
- **GIVEN** cards `<a>` and `<b>` exist on `alpha`, the API answers every read of `GET /api/v1/boards/alpha/cards` by the page with `<a>` only, and the user is on `/boards/alpha`
- **WHEN** a client adds a question to `<b>` through the API
- **THEN** two seconds later the board shows no card `<b>` and no card shows `Question`
