# Spec Delta

## MODIFIED Requirements

### Requirement: Hidden entries are ignored
Files and folders whose name starts with a dot, anywhere under the data directory, SHALL be ignored at start, SHALL never be treated as boards or cards, and SHALL never be created, changed or removed by the server, except the lock file `.kaban.lock` at the top of the data directory, which the server creates when it is missing (the `server-config` spec, "One server per data directory"), and those in a deleted board's folder, which move with it (`board-deletion`, "The folder is moved whole").

#### Scenario: Hidden folder under boards
- **GIVEN** a data directory holding board `alpha` with one card, and the server stopped
- **WHEN** a folder `boards/.obsidian/` containing a file `app.json` is added and the server is started
- **THEN** the server starts, `GET /api/v1/boards` lists exactly `alpha`, and `GET /api/v1/boards/alpha/cards` lists the one card

#### Scenario: Hidden folder inside a board's folder
- **GIVEN** a data directory holding board `alpha` with one card, and the server stopped
- **WHEN** a folder `boards/alpha/.obsidian/` containing a file `app.json`, and a file `boards/alpha/.DS_Store`, are added and the server is started
- **THEN** the server starts and `GET /api/v1/boards/alpha/cards` lists exactly the one card

#### Scenario: Hidden folder inside cards
- **GIVEN** a data directory holding board `alpha` with one card, and the server stopped
- **WHEN** a folder `boards/alpha/cards/.trash/` containing a file `old.md` is added and the server is started
- **THEN** the server starts and `GET /api/v1/boards/alpha/cards` lists exactly the one card

#### Scenario: Hidden entries are left alone
- **GIVEN** the server was started with `boards/.obsidian/app.json` and `boards/alpha/.obsidian/app.json` present
- **WHEN** a client creates a card on `alpha` and moves it to `propose`
- **THEN** both hidden files are byte-for-byte unchanged and no other entry whose name starts with a dot, besides `.kaban.lock` at the top of the data directory, has appeared under the data directory
