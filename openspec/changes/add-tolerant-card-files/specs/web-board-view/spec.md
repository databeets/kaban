# Spec Delta

## ADDED Requirements

### Requirement: Card file problems are shown
Each time the app reads the shown board's cards, it SHALL also read `GET /api/v1/boards/<key>/card-problems`. When that answer lists entries, the page SHALL show, above the lanes, a section headed `Card files with problems` that lists each entry's `file` and `error`; when it lists none, or the read fails or is malformed, the page SHALL show no such section and the board as usual.

#### Scenario: Corrupt card file named on the board
- **GIVEN** the server was started with card `<b>`'s file on `alpha` holding the text `oops`, and card `<a>` on `alpha` is in `Inbox`
- **WHEN** the user opens `/boards/alpha`
- **THEN** the page shows a section headed `Card files with problems` containing `boards/alpha/cards/<b>.md` and that entry's `error` text
- **AND** lane `Inbox` shows `<a>` and no card `<b>` is shown

#### Scenario: No section without problems
- **GIVEN** every card file of board `alpha` is valid
- **WHEN** the user opens `/boards/alpha`
- **THEN** the page shows no text `Card files with problems`

#### Scenario: Problems read refused
- **GIVEN** board `alpha` has card `<a>` in `Inbox`, and the API answers every `GET /api/v1/boards/alpha/card-problems` of the page (it reads them with each read of the board's cards, more than once while a board opens) with 500 and `{"error": "store failed"}`
- **WHEN** the user opens `/boards/alpha`
- **THEN** lane `Inbox` shows `<a>`, and the page shows neither `Card files with problems` nor `store failed`

#### Scenario: Problems of another board are not shown
- **GIVEN** the server was started with a corrupt card file on board `beta`, and board `alpha` has only valid card files
- **WHEN** the user opens `/boards/alpha`
- **THEN** the page shows no text `Card files with problems`

#### Scenario: Problems read again after reconnecting
- **GIVEN** the user is on `/boards/alpha`, the page shows `Card files with problems` for an invalid hand edit of card `<a>`, and the page's stream connection is then cut and held off
- **WHEN** a person fixes `<a>`'s file, and 5 seconds later the stream is allowed to connect again
- **THEN** within 15 seconds of the stream being allowed, the API has received a `GET /api/v1/boards/alpha/card-problems` after the reconnect, and the page no longer shows `Card files with problems`

### Requirement: Card file problems follow events
When the stream delivers a `card.problem` event for the shown board, the page SHALL read `GET /api/v1/boards/<key>/card-problems` again and show the section as that answer says, without a reconnect.

#### Scenario: A file broken while the page is open
- **GIVEN** the user is on `/boards/alpha` with the live connection up, card `<a>` is in `Inbox`, and the page shows no text `Card files with problems`
- **WHEN** a person replaces the whole content of `<a>`'s file with the text `oops`
- **THEN** within 5 seconds the page shows a section headed `Card files with problems` containing `boards/alpha/cards/<a>.md`

#### Scenario: The file mended while the page is open
- **GIVEN** the user is on `/boards/alpha` with the live connection up, and the page shows `Card files with problems` naming `<a>`'s file because a person set `impact: 9` in it
- **WHEN** the person changes it back to the card's own `impact` and saves
- **THEN** within 5 seconds the page no longer shows `Card files with problems`
