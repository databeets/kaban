# Spec Delta

## ADDED Requirements

### Requirement: Unavailable card
A card whose file was not a valid card file at start (`card-files`) is unavailable. It SHALL NOT be in any card list. A read, an edit or a move of it SHALL answer 409 with a JSON `error` that names its file and with no `card` key, after the 404 and 400 checks of "Order of checks"; it SHALL change nothing and emit no event.

#### Scenario: Unavailable card is not listed
- **GIVEN** the server was started with card `<b>`'s file on `alpha` holding the text `oops`, and card `<a>` on `alpha` is valid
- **WHEN** a client sends `GET /api/v1/boards/alpha/cards` and `GET /api/v1/boards/alpha/cards?lane=inbox`
- **THEN** each list holds `<a>`, if it is in that lane, and never `<b>`

#### Scenario: Read of an unavailable card
- **GIVEN** the server was started with card `<b>`'s file on `alpha` holding the text `oops`
- **WHEN** a client sends `GET /api/v1/boards/alpha/cards/<b>`
- **THEN** the response status is 409, the body is a JSON object with a non-empty `error` containing `<b>.md` and no key `card`

#### Scenario: Move of an unavailable card
- **GIVEN** the server was started with card `<b>`'s file on `alpha` holding the text `oops`, and a subscriber is connected to the stream
- **WHEN** a client moves `<b>` to `propose`
- **THEN** the response status is 409 with a JSON `error` body and no key `card`
- **AND** the file still holds exactly `oops` and no event is emitted

#### Scenario: Edit of an unavailable card
- **GIVEN** the server was started with card `<b>`'s file on `alpha` holding the text `oops`
- **WHEN** a client sends `PATCH /api/v1/boards/alpha/cards/<b>` with `{"revision": 1, "actor": "owner", "title": "X"}`
- **THEN** the response status is 409 with a JSON `error` body and no key `card`, and the file still holds exactly `oops`

#### Scenario: Malformed edit of an unavailable card
- **GIVEN** the server was started with card `<b>`'s file on `alpha` holding the text `oops`
- **WHEN** a client sends `PATCH /api/v1/boards/alpha/cards/<b>` with `{"revision": 1, "actor": "owner", "impact": 9}`
- **THEN** the response status is 400

#### Scenario: Unavailable card through another board
- **GIVEN** the server was started with card `<b>`'s file on `alpha` holding the text `oops`, and board `beta` exists
- **WHEN** a client sends `GET /api/v1/boards/beta/cards/<b>`
- **THEN** the response status is 404

### Requirement: Numbers of unavailable cards
A create SHALL never give a new card the number of an unavailable card's file.

#### Scenario: The last card's file is corrupt
- **GIVEN** the last card created on the server has number `n`, the server is stopped, and that card's file is replaced by the text `oops`
- **WHEN** the server is started and a client creates a card
- **THEN** the response status is 201 and the new card's number is `n+1`, and the corrupt file still holds exactly `oops`

### Requirement: Dependencies on an unavailable card
A card's stored dependency on an unavailable card SHALL be kept and returned as it is. A create or an edit whose `depends_on` names an unavailable card SHALL be refused with 400, as for an id of no card on that board.

#### Scenario: Stored dependency is kept
- **GIVEN** card `<c>` on `alpha` depends on card `<b>`, the server is stopped, and `<b>`'s file is replaced by the text `oops`
- **WHEN** the server is started and a client sends `GET /api/v1/boards/alpha/cards/<c>`
- **THEN** the response status is 200 and `depends_on` is `["<b>"]`

#### Scenario: New dependency on an unavailable card
- **GIVEN** the server was started with card `<b>`'s file on `alpha` holding the text `oops`
- **WHEN** a client creates a card on `alpha` with `"depends_on": ["<b>"]`
- **THEN** the response status is 400 and no file is added under `boards/alpha/cards/`

### Requirement: Comments and runs of an unavailable card
Listing or adding comments of an unavailable card, and claiming it, reporting on its runs or reading them, SHALL answer 409 as a read of it does, after the 404 and 400 checks, and SHALL change nothing. Its runs SHALL be in no open-runs list and the card in no group of the overview. At start its comments and runs files SHALL be judged as for any card, except "Runs agree with their card" (`card-files`), which needs the card.

#### Scenario: Comments of an unavailable card
- **GIVEN** card `<b>` on `alpha` has one comment, the server is stopped, and the whole content of `<b>`'s card file is replaced by the text `oops`
- **WHEN** the server is started, and a client sends `GET /api/v1/boards/alpha/cards/<b>/comments` and then adds a comment to `<b>`
- **THEN** both answer 409 with a JSON `error` body containing `<b>.md`, and `<b>`'s comments file is byte-for-byte unchanged

#### Scenario: Runs of an unavailable card
- **GIVEN** card `<b>` on `alpha` is in `propose` with the claimed run `r1`, the server is stopped, and the whole content of `<b>`'s card file is replaced by the text `oops`
- **WHEN** the server is started, and a client sends `GET /api/v1/boards/alpha/cards/<b>/runs`, reports `done` on `r1` with actor `dispatcher`, and sends `GET /api/v1/boards/alpha/open-runs` and `GET /api/v1/overview`
- **THEN** the server starts, the first two answer 409, the open runs hold no run of `<b>`, no group of the overview holds `<b>`, and `<b>`'s runs file is byte-for-byte unchanged

### Requirement: An unavailable card does not block a board delete
A board that holds an unavailable card SHALL be deleted as any other board is (`board-deletion`): the card, whether or not it has an open run, and its card, comments and runs files go with the board, and nothing is erased.

#### Scenario: Board with an unavailable card is deleted
- **GIVEN** card `<b>` on `alpha` is in `propose` with the claimed run `r1`, the server is stopped, the whole content of `<b>`'s card file is replaced by the text `oops`, and the server is started
- **WHEN** the owner deletes board `alpha` as `board-deletion` specifies
- **THEN** the response status is 200, `GET /api/v1/boards` does not list `alpha`, and under the folder the response names in `moved_to` the card file of `<b>` still holds `oops` and its runs file is byte-for-byte what it was
