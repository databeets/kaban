# web-dependencies Specification

## Purpose

Shows which cards cannot be worked on yet because cards they depend on are unfinished, separates them from workable cards in Implement, and shows what each one waits for, so the owner sees at a glance what agents can actually pick up.

## Requirements

### Requirement: Blocked rule
A card SHALL count as blocked while at least one id in its `depends_on` names a card on the board whose current lane is not `archive`. The app SHALL work this out from the cards it holds, re-evaluating it whenever any card's lane changes on the page.

#### Scenario: One open dependency blocks
- **GIVEN** card `<a>` is in `approve` and card `<c>` in `implement` has `depends_on` `["<a>"]`
- **WHEN** the user opens the board
- **THEN** `<c>` is shown as blocked

#### Scenario: Archived dependencies do not block
- **GIVEN** cards `<a>` and `<b>` are in `archive` and card `<c>` in `implement` has `depends_on` `["<a>", "<b>"]`
- **WHEN** the user opens the board
- **THEN** `<c>` is not shown as blocked

### Requirement: Blocked section in Implement
Lane `Implement` SHALL show its workable cards first and, docked at its bottom, a section named `Blocked` holding exactly its blocked cards, with the section's count. Blocked cards SHALL NOT appear in the workable part.

Illustration only, not normative: [Implement with its Blocked section](../../../../../design/board-mockup/implement-blocked-light.png).

#### Scenario: Implement is split
- **GIVEN** cards `<w1>` and `<w2>` are in `implement` with no open dependencies, and `<b1>` is in `implement` depending on card `<a>` in `approve`
- **WHEN** the user opens the board
- **THEN** the workable part of `Implement` lists `<w1>` and `<w2>`, and the `Blocked` section lists `<b1>` only, with count 1

#### Scenario: Empty Blocked section
- **GIVEN** no card in `implement` has an open dependency
- **WHEN** the user opens the board
- **THEN** the `Blocked` section is shown with count 0 and no card

### Requirement: Implement header count
The header of lane `Implement` SHALL show the total number of its cards, workable and blocked, followed by the number of blocked cards; wherever else the Implement count appears, it SHALL be the same total.

#### Scenario: Total and blocked counts
- **GIVEN** `implement` holds five cards on the board, two of them blocked
- **WHEN** the user opens the board
- **THEN** the `Implement` header shows 5 and a blocked count of 2
- **AND** in a window 900 pixels wide, the lane navigator's Implement entry shows 5

### Requirement: What a blocked card shows
A blocked card SHALL show, for each of its dependencies not in Archive, the dependency's id and the name of its current lane. Dependencies already in Archive SHALL NOT be listed there.

#### Scenario: Two blockers, one done
- **GIVEN** card `<c>` in `implement` depends on `<a>` (in `approve`), `<b>` (in `verify`) and `<d>` (in `archive`)
- **WHEN** the user opens the board
- **THEN** `<c>` shows a blocker for `<a>` with lane `Approve` and one for `<b>` with lane `Verify`, and no blocker for `<d>`

### Requirement: Dependencies outside Implement
A card with dependencies in any lane other than `Implement` SHALL stay in its lane, and SHALL show each dependency's id marked either as open, with the dependency's lane name in its accessible name, or as done when it is in Archive.

#### Scenario: Open and done markers
- **GIVEN** card `<c>` in `approve` depends on `<a>` (in `propose`) and `<d>` (in `archive`)
- **WHEN** the user opens the board
- **THEN** `<c>` is in lane `Approve`, shows `<a>` marked open with `Propose` in its accessible name, and `<d>` marked done

### Requirement: Jump to a dependency
Activating a dependency marker or a blocker SHALL bring the dependency's card into view and move keyboard focus to it; when that card is in Archive, the rail SHALL open and show it even if it is older than a week.

#### Scenario: Jump to a card in another lane
- **GIVEN** card `<c>` is blocked by `<a>` in `approve`
- **WHEN** the user activates the blocker for `<a>` on `<c>`
- **THEN** card `<a>` in lane `Approve` is within the visible area and has keyboard focus

#### Scenario: Jump to an old archived card
- **GIVEN** card `<c>` in `propose` depends on `<d>`, which reached `archive` more than a week before the page's current time
- **WHEN** the user activates the marker for `<d>` on `<c>`
- **THEN** the Archive rail is open and card `<d>` is shown there with keyboard focus

### Requirement: Dropping a blocked card on Implement
While a card with open dependencies is dragged over `Implement`, the page SHALL show that it will land in `Blocked`, naming each open dependency's id and lane. After the drop, the move SHALL be sent to lane `implement` as any other move, and the card SHALL be shown in the `Blocked` section.

#### Scenario: Drag hint before release
- **GIVEN** card `<c>` in `inbox` depends on `<a>`, which is in `approve`
- **WHEN** the user drags `<c>` over lane `Implement` without releasing it
- **THEN** the page shows text containing `Lands in Blocked`, `<a>` and `Approve`

#### Scenario: Card lands in Blocked
- **GIVEN** card `<c>` in `inbox` depends on `<a>`, which is in `approve`
- **WHEN** the user drops `<c>` on lane `Implement`
- **THEN** the API receives a move of `<c>` with body `{"lane": "implement", "actor": "owner"}`
- **AND** `<c>` is shown in the `Blocked` section, not in the workable part, and the blocked count went up by one

### Requirement: Becoming unblocked
When the last open dependency of a blocked card in `Implement` reaches Archive, whether moved in the page or by a change from elsewhere, the card SHALL move from `Blocked` to the workable part, be marked `unblocked` for exactly two minutes (timed as for `updated` in `web-live-updates`), and be announced to assistive technology. Losing one of several blockers SHALL only remove that blocker.

#### Scenario: Last blocker archived in the page
- **GIVEN** card `<c>` in `implement` is blocked only by `<a>`, which is in `verify`
- **WHEN** the user moves `<a>` to `Archive`, confirms, and the move succeeds
- **THEN** `<c>` is in the workable part of `Implement`, marked `unblocked`, and the status message contains `<c>` and `unblocked`

#### Scenario: Last blocker archived elsewhere
- **GIVEN** the live connection is up and card `<c>` in `implement` is blocked only by `<a>`, which is in `verify`
- **WHEN** a client outside the page moves `<a>` to `archive` through the API
- **THEN** within two seconds of the API's response, `<c>` is in the workable part of `Implement`, marked `unblocked`

#### Scenario: One of two blockers archived
- **GIVEN** card `<c>` in `implement` is blocked by `<a>` (in `verify`) and `<b>` (in `approve`)
- **WHEN** `<a>` is moved to `archive`
- **THEN** `<c>` stays in `Blocked` and shows a blocker for `<b>` only

#### Scenario: Marker expires
- **GIVEN** card `<c>` was just marked `unblocked`
- **WHEN** two minutes pass on the page's clock
- **THEN** `<c>` is no longer marked `unblocked`

### Requirement: Unreadable dependencies block
A `depends_on` entry whose id does not match `^[a-z]{4}-[0-9]{4,}$` SHALL count as an open dependency that cannot be read: the card stays on the board, is blocked (in Implement it is in the `Blocked` section), and its blocker text and accessible description contain `unreadable dependency`. It SHALL stay blocked until a read of the board's cards no longer has that entry.

#### Scenario: Bad dependency id blocks
- **GIVEN** the API's list for `alpha` has card `<c>` in `implement` with `depends_on` `["not-an-id"]`
- **WHEN** the user opens `/boards/alpha`
- **THEN** `<c>` is shown in the `Blocked` section, its blocker text contains `unreadable dependency`, and its accessible description contains `unreadable dependency`

#### Scenario: Unblocked once the entry is gone
- **GIVEN** card `<c>` is shown in `Blocked` because of the unreadable entry `not-an-id`, and its other dependencies are in `archive`
- **WHEN** a later read of `alpha`'s cards answers with `<c>`'s `depends_on` no longer containing `not-an-id`
- **THEN** `<c>` is in the workable part of `Implement`, marked `unblocked`

### Requirement: Becoming blocked again
When a dependency leaves Archive, every card in `Implement` that depends on it SHALL move into the `Blocked` section.

#### Scenario: Dependency moved out of Archive
- **GIVEN** card `<c>` in `implement` depends only on `<a>`, which is in `archive`
- **WHEN** `<a>` is moved to `verify`
- **THEN** `<c>` is shown in the `Blocked` section with a blocker for `<a>` and lane `Verify`
