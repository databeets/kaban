# card-files Specification

## Purpose

Keeps every card as one human-readable Markdown file with Obsidian-compatible properties in the server's data directory, so a board's folder can be read, copied, backed up and opened in Obsidian, and survives a restart.

## Requirements

### Requirement: One file per card
Each card SHALL be stored as exactly one file `boards/<board>/cards/<id>.md` in the data directory, where `<board>` is its board key and `<id>` its id.

#### Scenario: Create writes one file
- **GIVEN** a board `alpha` was just created
- **WHEN** a client creates a card on it and gets the id `<id>` (for example `task-0001`)
- **THEN** the data directory contains `boards/alpha/cards/<id>.md` and no other file under `boards/alpha/cards/`

### Requirement: File format
A card file SHALL start with a line `---`, then YAML frontmatter, then a line `---`, then the card's Markdown body. The frontmatter SHALL hold the keys `id`, `board`, `title`, `lane`, `revision`, `created` and `updated`, plus each optional field that is set (`depends_on` only when not empty), and no other keys. `revision`, `impact` and `urgency` SHALL be integers, `ai_budget_usd` a number, and timestamps strings in the `cards` spec's form.

#### Scenario: File matches the created card
- **WHEN** a client creates a card on `alpha` with `{"title": "Fix the login page", "actor": "owner", "goal": "g2", "urgency": 3, "body": "The button does nothing."}`
- **THEN** the file `boards/alpha/cards/<id>.md` parses as frontmatter with exactly the keys `id`, `board`, `title`, `lane`, `revision`, `created`, `updated`, `goal` and `urgency`
- **AND** each value equals the same field in the create response
- **AND** the text after the closing `---`, with leading and trailing whitespace removed, is `The button does nothing.`

#### Scenario: Unset fields are absent
- **WHEN** a client creates a card on `alpha` with only `title` and `actor`
- **THEN** its file's frontmatter has exactly the keys `id`, `board`, `title`, `lane`, `revision`, `created` and `updated`

#### Scenario: Budget is a number in the file
- **WHEN** a client creates a card on `alpha` with `"ai_budget_usd": 2.5`
- **THEN** its file's frontmatter value for `ai_budget_usd` parses as the number 2.5, not a string

### Requirement: Obsidian-compatible properties
Card and board frontmatter SHALL be valid Obsidian properties: a flat mapping whose values are each a string, a number or a list of strings, with no nested mappings. A list SHALL be written as a YAML block sequence, one `- <item>` line per item. No key SHALL be `tags`, `aliases` or `cssclasses`, which Obsidian reserves.

#### Scenario: Flat properties with a block list
- **GIVEN** card `<a>` exists on `alpha`
- **WHEN** a client creates a card on `alpha` with `"depends_on": ["<a>"]`
- **THEN** its file's frontmatter has a line `depends_on:` followed by a line `- <a>` (optionally indented)
- **AND** every frontmatter value is a string, a number or a list of strings

#### Scenario: No reserved keys
- **WHEN** a client creates board `alpha` and a card on it with every optional field set
- **THEN** neither `boards/alpha/board.md` nor the card's file has a frontmatter key `tags`, `aliases` or `cssclasses`

### Requirement: File is current when the response is sent
When the server answers a create or a move with success, the card file SHALL already hold the card as returned in that response.

#### Scenario: File matches after a move
- **GIVEN** a card in `inbox` at revision 1
- **WHEN** a client moves it to `implement` and receives the 200 response
- **THEN** the file's frontmatter has `lane: implement`, `revision: 2` and `updated` equal to the response's, and its body is unchanged

### Requirement: Cards survive a restart
On start, the server SHALL serve every card file it wrote earlier, with the same field values.

#### Scenario: Restart keeps cards
- **GIVEN** a card was created on `alpha` and moved to `verify`, and the server was then stopped
- **WHEN** the server is started again on the same data directory and a client sends `GET /api/v1/boards/alpha/cards`
- **THEN** `cards` holds that card with the same `id`, `lane`, `revision`, `depends_on`, `created` and `updated` as before the stop

### Requirement: Hidden entries are ignored
Files and folders whose name starts with a dot, anywhere under the data directory, SHALL be ignored at start, SHALL never be treated as boards or cards, and SHALL never be created, changed or removed by the server.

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
- **THEN** both hidden files are byte-for-byte unchanged and no other entry whose name starts with a dot has appeared under the data directory
