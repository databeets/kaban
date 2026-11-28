# Spec Delta

## Purpose

Shows one board as lanes of cards, in a fixed order and a dense layout, so that one person can see every current card on the board, where it is and its key facts at a glance.

## ADDED Requirements

### Requirement: Lanes in fixed order
A shown board SHALL have the lanes `Inbox`, `Propose`, `Approve`, `Implement`, `Verify` and `Needs input` side by side in that order, followed by `Archive` as a rail, holding the cards whose `lane` is `inbox`, `propose`, `approve`, `implement`, `verify`, `needs-input` and `archive` respectively. Every lane SHALL be shown even when it has no cards.

#### Scenario: Lanes of an empty board
- **GIVEN** board `alpha` has no cards
- **WHEN** the user opens `/boards/alpha`
- **THEN** the page shows lanes named, in order, `Inbox`, `Propose`, `Approve`, `Implement`, `Verify`, `Needs input`, and then the `Archive` rail
- **AND** no card is shown

#### Scenario: Cards are in the lane the API reports
- **GIVEN** board `alpha` has card `<a>` in `inbox`, card `<b>` in `needs-input` and card `<c>` in `propose`
- **WHEN** the user opens `/boards/alpha`
- **THEN** `<a>` is in lane `Inbox`, `<b>` in lane `Needs input` and `<c>` in lane `Propose`, and no card appears in more than one lane

### Requirement: Lane counts
Each lane SHALL show the number of cards in it; Archive SHALL show `<recent>/<total>`, the number of its cards not older than a week (see `web-archive`) and the number of all its cards. The numbers SHALL change whenever a card enters or leaves the lane on the page.

#### Scenario: Counts match the cards
- **GIVEN** board `alpha` has three cards in `inbox`, one in `verify` and two in `archive`
- **WHEN** the user opens `/boards/alpha`
- **THEN** lane `Inbox` shows count 3, lane `Verify` count 1, the Archive rail `2/2`, and the other four lanes count 0

### Requirement: Lane navigator when lanes are off screen
Whenever any lane or the Archive rail lies outside the visible area, at any width and density, the page SHALL show a lane navigator with one entry per lane, in order, each with the lane's count; activating one SHALL bring that lane into view (for Archive, opening the rail). While every lane is visible it SHALL NOT be shown.

Illustration only, not normative: [the lane navigator at 900 px](../../../../../design/board-mockup/navigator-compact-light-900.png).

#### Scenario: Navigator on a narrow window
- **GIVEN** board `alpha` has three cards in `inbox` and one in `verify`
- **WHEN** the user opens `/boards/alpha` in a window 900 pixels wide
- **THEN** a lane navigator has seven entries whose accessible names contain, in order, `Inbox` and 3, `Propose` and 0, `Approve` and 0, `Implement` and 0, `Verify` and 1, `Needs input` and 0, `Archive` and `0/0`

#### Scenario: Navigator brings a lane into view
- **GIVEN** `/boards/alpha` is shown in a window 900 pixels wide, so lane `Needs input` is outside the visible area
- **WHEN** the user activates the navigator entry for `Needs input`
- **THEN** lane `Needs input`'s name is within the visible area

#### Scenario: Navigator opens the Archive rail
- **GIVEN** `/boards/alpha` is shown in a window 900 pixels wide and its closed Archive rail holds a card archived today
- **WHEN** the user activates the navigator entry for `Archive`
- **THEN** the rail is open and within the visible area, and that card is shown

#### Scenario: Navigator in Comfortable at full width
- **GIVEN** the density is Comfortable and the board is wider than a window 1440 pixels wide
- **WHEN** the user opens `/boards/alpha` in that window
- **THEN** the lane navigator is shown

#### Scenario: No navigator when everything fits
- **GIVEN** the density is Compact
- **WHEN** the user opens `/boards/alpha` in a window 1440 by 900 pixels
- **THEN** every lane and the Archive rail are within the visible area, and no lane navigator is shown

### Requirement: Cards shown are the board's cards
The page SHALL show exactly the cards that `GET /api/v1/boards/<board>/cards` returns for the board shown, except Archive cards hidden as described in the `web-archive` spec, and no card of another board.

#### Scenario: Only this board's cards
- **GIVEN** board `alpha` has a card titled `Alpha card` and board `beta` has a card titled `Beta card`
- **WHEN** the user opens `/boards/alpha`
- **THEN** the page shows `Alpha card` and does not show `Beta card`

### Requirement: Card face in Compact
In the Compact density, each card SHALL show its id's number, its title, its goal, an impact meter and an urgency meter, and when set: its type unless it is `change`, the part of `repo` after its last `/`, its dependencies (see `web-dependencies`), its AI budget, and an indicator for `source`. Unset fields other than the meters SHALL show nothing.

#### Scenario: Compact card with only a title
- **GIVEN** the density is Compact and card `task-0001` on `alpha` was created with only the title `Fix the login page`
- **WHEN** the user opens `/boards/alpha`
- **THEN** the card shows `0001` and `Fix the login page`, and two meters named `impact not set` and `urgency not set`
- **AND** the card shows no goal, type, repo, dependency, budget or source

#### Scenario: Compact card with fields
- **GIVEN** the density is Compact and card `<c>` on `alpha` has `type` `note`, `goal` `g1`, `impact` 2, `urgency` 3, `repo` `someone/kaban`, `source` `chat`, `change` `add-web-board`, `external_ref` `ABC-123` and `ai_budget_usd` 8
- **WHEN** the user opens `/boards/alpha`
- **THEN** card `<c>` shows `note`, `g1`, `kaban` and `$8`, meters named `impact 2 of 3` and `urgency 3 of 3`, and an indicator whose accessible name contains `source` and `chat`
- **AND** it does not show `someone/`, `add-web-board`, `ABC-123` or the card's revision

#### Scenario: Type change is not shown
- **GIVEN** the density is Compact and a card on `alpha` has `type` `change`
- **WHEN** the user opens `/boards/alpha`
- **THEN** that card shows no type

#### Scenario: Budget with cents
- **GIVEN** a card on `alpha` has `ai_budget_usd` 2.5
- **WHEN** the user opens `/boards/alpha`
- **THEN** the card shows `$2.50`

### Requirement: Card face in Comfortable
In the Comfortable density, each card SHALL show its full id, its title, the impact and urgency meters with their numbers, every set optional field labelled with its field name (including the full `repo`, `change` and `external_ref`), and its `revision`, `created` and `updated`, each time carrying the API's exact timestamp as its machine-readable value.

#### Scenario: Comfortable card with fields
- **GIVEN** the density is Comfortable and card `<c>` on `alpha` has `impact` 2, `urgency` 3, `repo` `someone/kaban`, `change` `add-web-board`, `external_ref` `ABC-123` and revision 1
- **WHEN** the user opens `/boards/alpha`
- **THEN** card `<c>` shows its full id, `2`, `3`, `someone/kaban`, `add-web-board` and `ABC-123`, each labelled with its field name, and its revision `1`
- **AND** its created and updated times carry machine-readable values equal to the API's `created` and `updated`

### Requirement: Impact and urgency meters
Impact and urgency SHALL each be shown as a meter of three steps, with as many steps filled as the value (none when unset), and an accessible name of the form `impact <n> of 3` or `impact not set` (likewise for urgency).

#### Scenario: Meter values
- **GIVEN** a card on `alpha` has `impact` 1 and no `urgency`
- **WHEN** the user opens `/boards/alpha`
- **THEN** the card has a meter named `impact 1 of 3` with one of three steps filled and a meter named `urgency not set` with none filled

### Requirement: Full values stay available
When a title or field value is too long to show in full on the card face, the full text SHALL remain available to assistive technology, so nothing is lost by shortening.

#### Scenario: Long title
- **GIVEN** a card on `alpha` has a title of 300 characters
- **WHEN** the user opens `/boards/alpha`
- **THEN** the card's accessible name contains the full 300-character title

### Requirement: Order within a lane
Within each lane and within the Blocked section, cards SHALL be ordered by ascending card number (oldest first), the order in which the API lists them, regardless of when they entered the lane or where they were dropped.

#### Scenario: Oldest first in a lane
- **GIVEN** cards `task-0003`, `task-0001` and `task-0002` are all in `propose` on `alpha` (moved there in that order)
- **WHEN** the user opens `/boards/alpha`
- **THEN** lane `Propose` lists `task-0001`, `task-0002`, `task-0003`, in that order

#### Scenario: A moved card takes its place by number
- **GIVEN** lane `Propose` on `alpha` shows `task-0001` and `task-0003`, and `task-0002` is in `Inbox`
- **WHEN** `task-0002` is moved to `propose` (in the page or through the API)
- **THEN** lane `Propose` lists `task-0001`, `task-0002`, `task-0003`, in that order

### Requirement: Empty lanes
A lane with no cards SHALL show count 0, show no card, and still accept a dropped card.

#### Scenario: Drop on an empty lane
- **GIVEN** lane `Needs input` on `/boards/alpha` has no cards and card `<a>` is in `Inbox`
- **WHEN** the user drags `<a>` onto lane `Needs input`
- **THEN** `<a>` is shown in lane `Needs input`, whose count is 1

### Requirement: Dense layout
In the Compact density, on a window 1440 by 900 pixels, the six lanes and the Archive rail SHALL be visible side by side without scrolling sideways. A lane with more cards than fit SHALL scroll on its own, keeping lane names and counts visible.

#### Scenario: All lanes fit
- **GIVEN** the density is Compact and board `alpha` has cards in every lane
- **WHEN** the user opens `/boards/alpha` in a window 1440 by 900 pixels
- **THEN** the six lane names and the Archive rail are within the visible area and the page does not scroll sideways

#### Scenario: Long lane scrolls by itself
- **GIVEN** the density is Compact and board `alpha` has 60 cards in `inbox`, in a window 1440 by 900 pixels
- **WHEN** the user scrolls lane `Inbox` to its last card
- **THEN** the last card is visible, and the names and counts of all six lanes and the Archive rail are still visible

### Requirement: Structure for assistive technology
Each lane, the Archive rail and the Blocked section SHALL be exposed to assistive technology as a labelled group named by the lane (`Blocked` for the section), containing a list of its cards. Each card SHALL be a list item whose accessible name starts with its full id followed by its title.

#### Scenario: Lane and card names
- **GIVEN** card `task-0001` titled `Fix the login page` is in `inbox` on `alpha`
- **WHEN** the user opens `/boards/alpha`
- **THEN** the accessibility tree has a group named `Inbox` containing a list item whose name starts with `task-0001` and contains `Fix the login page`
