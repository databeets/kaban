# web-archive Specification

## Purpose

Keeps finished work out of the way without losing it: Archive takes little room as a rail that opens on demand, accepts dropped cards while closed, and shows only recently archived cards unless the user asks for older ones.

## Requirements

### Requirement: Archive rail
Every lane of kind `done` SHALL show its `<recent>/<total>` count (see `web-board-view`), and one whose display hint is `rail` SHALL be shown as a rail (see `web-lane-rails`), closed when the page loads. Opening it SHALL show its cards as a lane; a close control whose accessible name contains its visible text SHALL close it again.

Illustration only, not normative: [Archive opened](../../../../../design/board-mockup/archive-open-compact-light-1440.png).

#### Scenario: Rail starts closed
- **GIVEN** board `alpha` has three cards in `archive`
- **WHEN** the user opens `/boards/alpha`
- **THEN** the Archive rail shows `Archive` and `3/3`, and none of the three cards is shown

#### Scenario: Open and close the rail
- **GIVEN** the Archive rail of `/boards/alpha` is closed and holds card `<d>`, archived today
- **WHEN** the user activates the rail
- **THEN** card `<d>` is shown in the open Archive lane
- **AND** when the user activates its close control, `<d>` is no longer shown and the rail shows `1/1`

#### Scenario: Close control named by its text
- **GIVEN** the Archive rail of `/boards/alpha` is open
- **WHEN** the accessibility tree is read
- **THEN** the control that closes the rail has an accessible name that contains the control's visible text

#### Scenario: Decided rail of a document review board
- **GIVEN** board `docs` (see `web-board-workflow`) has two cards in `decided`, updated today
- **WHEN** the user opens `/boards/docs`
- **THEN** the last lane is a closed rail showing `Decided` and `2/2`, and neither card is shown

### Requirement: Drop on the closed rail
Dropping a card on the closed rail of a lane of kind `done` SHALL move it there like a drop on any lane, when the workflow allows that move, without opening the rail.

#### Scenario: Drop on the rail
- **GIVEN** card `<a>` is in `Implement` and the Archive rail is closed with `0/0`
- **WHEN** the user drags `<a>` onto the Archive rail
- **THEN** the API receives a move of `<a>` with body `{"lane": "archive", "actor": "owner"}`
- **AND** `<a>` is no longer shown in `Implement`, the rail stays closed, and it shows `1/1`

### Requirement: Older archived cards hidden
In every open lane of kind `done`, cards whose `updated` time is more than seven days before the page's current time SHALL be hidden by default. A control named `Show <n> older than a week` SHALL show them and then be named `Hide <n> older than a week`, which hides them again (`<n>` is their number). They SHALL be hidden whenever the page loads. Nothing is deleted.

#### Scenario: Old card hidden by default
- **GIVEN** card `<d1>` reached `archive` today and card `<d2>` reached `archive`, and the page's clock reads eight days after `<d2>`'s `updated`
- **WHEN** the user opens the Archive rail
- **THEN** `<d1>` is shown, `<d2>` is not, and a control named `Show 1 older than a week` is shown
- **AND** the Archive count reads `1/2`

#### Scenario: Show older cards
- **GIVEN** the open Archive lane hides `<d2>` as older than a week
- **WHEN** the user activates `Show 1 older than a week`
- **THEN** `<d2>` is shown in the Archive lane, in its place by card number
- **AND** when the user activates `Hide 1 older than a week`, `<d2>` is hidden

#### Scenario: Hiding deletes nothing
- **GIVEN** the open Archive lane hides `<d2>` as older than a week
- **WHEN** a client sends `GET /api/v1/boards/<board>/cards?lane=archive`
- **THEN** the response contains `<d2>`

#### Scenario: Old decided card hidden
- **GIVEN** on board `docs`, card `<d>` is in `decided`, and the page's clock reads eight days after `<d>`'s `updated`
- **WHEN** the user opens the `Decided` rail
- **THEN** `<d>` is not shown, a control named `Show 1 older than a week` is shown, and the rail's count reads `0/1`

### Requirement: Age is re-checked while open
The page SHALL re-check which cards in lanes of kind `done` are older than a week at least once a minute, so a card that passes the one-week mark while the page is open is hidden without a reload.

#### Scenario: Card ages out while the page is open
- **GIVEN** the open Archive lane shows card `<d>` whose `updated` is six days, 23 hours and 59 minutes before the page's clock, and older cards are hidden
- **WHEN** two minutes pass on the page's clock
- **THEN** `<d>` is no longer shown, a control named `Show 1 older than a week` is shown, and the Archive count reads `0/1`
