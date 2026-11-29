# Spec Delta

## ADDED Requirements

### Requirement: Numbers of deleted cards
The number of a card of a deleted board (`board-deletion`) SHALL never be given to a new card, also after a restart: at start, every file `deleted-boards/<folder>/cards/<name>.md` in the data directory whose `<name>` is a card id SHALL count, for "Card numbers are never reused", as a card created on the server with that number, also through a `<folder>` or `cards` that is a symbolic link. The server SHALL read nothing else of those files and write nothing there.

#### Scenario: Not reused after a restart
- **GIVEN** the last card created on the server has number `n` and is on board `alpha`; a client deleted `alpha`; and the server was stopped and started again on the same data directory
- **WHEN** a client creates a card on board `beta`
- **THEN** the card's number is `n+1`

#### Scenario: A card file put in the deleted place by hand
- **GIVEN** the last card created on the server has number `n`, the server is stopped, and a person writes the file `deleted-boards/old-20260101T000000Z/cards/task-<n+5>.md` (the number zero-padded to four digits) with the text `Mine`
- **WHEN** the server is started again and a client creates a card
- **THEN** the card's number is `n+6`, and the file still holds exactly the text `Mine`

#### Scenario: A board whose folder is a link
- **GIVEN** the server is stopped, a folder `P` outside the data directory holds a complete board folder for key `alpha` with one card, whose number `n` is the highest on the server, `boards/alpha` is a symbolic link to it, and the server is started
- **WHEN** a client deletes `alpha`, the server is stopped and started again, and a client creates board `alpha` and a card on it
- **THEN** the card's number is `n+1`

#### Scenario: Other files do not count
- **GIVEN** the last card created on the server has number `n`, the server is stopped, and a person writes the file `deleted-boards/old-20260101T000000Z/cards/notes-<n+5>.md` and the file `deleted-boards/task-<n+9>.md`
- **WHEN** the server is started again and a client creates a card
- **THEN** the card's number is `n+1`
