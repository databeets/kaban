# Spec Delta

## ADDED Requirements

### Requirement: Files without a previous lane
A card file without `previous_lane`, as written before this change or for a card that has not changed lane, SHALL be read as `previous_lane` `null`. The server SHALL NOT rewrite such a file until the card is next changed.

#### Scenario: Old card file
- **GIVEN** the server is stopped and a card file in the data directory has `lane: verify`, `revision: 3` and no `previous_lane` key
- **WHEN** the server is started and a client reads that card
- **THEN** the card has `lane` `"verify"` and `previous_lane` `null`, and the file is byte-for-byte unchanged

#### Scenario: Previous lane is written on a move
- **GIVEN** a card `<id>` in `inbox` on `alpha` whose file has no `previous_lane` key
- **WHEN** a client moves it to `propose` and receives the 200 response
- **THEN** the file's frontmatter has `previous_lane: inbox`

## MODIFIED Requirements

### Requirement: File format
A card file SHALL start with a line `---`, then YAML frontmatter, then a line `---`, then the card's Markdown body. The frontmatter SHALL hold the keys `id`, `board`, `title`, `lane`, `revision`, `lane_revision`, `created` and `updated`, plus each optional field that is set (`depends_on` only when not empty) and `previous_lane` when set, and no other keys. `revision`, `lane_revision`, `impact` and `urgency` SHALL be integers, `ai_budget_usd` a number, timestamps strings in the `cards` form.

#### Scenario: File matches the created card
- **WHEN** a client creates a card on `alpha` with `{"title": "Fix the login page", "actor": "owner", "goal": "g2", "urgency": 3, "body": "The button does nothing."}`
- **THEN** the file `boards/alpha/cards/<id>.md` parses as frontmatter with exactly the keys `id`, `board`, `title`, `lane`, `revision`, `lane_revision`, `created`, `updated`, `goal` and `urgency`
- **AND** each value equals the same field in the create response
- **AND** the text after the closing `---`, with leading and trailing whitespace removed, is `The button does nothing.`

#### Scenario: Unset fields are absent
- **WHEN** a client creates a card on `alpha` with only `title` and `actor`
- **THEN** its file's frontmatter has exactly the keys `id`, `board`, `title`, `lane`, `revision`, `lane_revision`, `created` and `updated`

#### Scenario: Budget is a number in the file
- **WHEN** a client creates a card on `alpha` with `"ai_budget_usd": 2.5`
- **THEN** its file's frontmatter value for `ai_budget_usd` parses as the number 2.5, not a string

#### Scenario: File after a move
- **GIVEN** a card `<id>` on `alpha` created with only `title` and `actor`
- **WHEN** a client moves it to `verify`
- **THEN** its file's frontmatter has exactly the keys `id`, `board`, `title`, `lane`, `revision`, `lane_revision`, `previous_lane`, `created` and `updated`, with `lane` `verify` and `previous_lane` `inbox`
