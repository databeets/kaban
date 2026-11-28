# Spec Delta

## RENAMED Requirements

- FROM: `### Requirement: Blocked section in Implement`
- TO: `### Requirement: Blocked section in agent lanes`

- FROM: `### Requirement: Implement header count`
- TO: `### Requirement: Agent lane header count`

- FROM: `### Requirement: Dependencies outside Implement`
- TO: `### Requirement: Dependencies outside agent lanes`

- FROM: `### Requirement: Dropping a blocked card on Implement`
- TO: `### Requirement: Dropping a blocked card on an agent lane`

## MODIFIED Requirements

### Requirement: Blocked rule
A card SHALL count as blocked while at least one id in its `depends_on` names a card on the board whose current lane is not of kind `done` in the board's workflow (on a board with the default workflow, not `archive`). The app SHALL work this out from the cards it holds, re-evaluating it whenever any card's lane or the board's workflow changes on the page.

#### Scenario: One open dependency blocks
- **GIVEN** card `<a>` is in `approve` and card `<c>` in `implement` has `depends_on` `["<a>"]`
- **WHEN** the user opens the board
- **THEN** `<c>` is shown as blocked

#### Scenario: Archived dependencies do not block
- **GIVEN** cards `<a>` and `<b>` are in `archive` and card `<c>` in `implement` has `depends_on` `["<a>", "<b>"]`
- **WHEN** the user opens the board
- **THEN** `<c>` is not shown as blocked

#### Scenario: A decided dependency does not block
- **GIVEN** on board `docs` (see `web-board-workflow`), card `<a>` is in `decided`, and card `<c>` with `depends_on` `["<a>"]` was moved to `open-for-comment` by `owner` and to `revising` by `dispatcher`
- **WHEN** the user opens `/boards/docs`
- **THEN** `<c>` is not shown as blocked

### Requirement: Blocked section in agent lanes
Every lane of kind `agent` SHALL show its blocked cards, never among its workable ones, in a section named `Blocked` docked at its bottom, with its count. The lane with the slug `implement` SHALL always show it, even when empty; any other agent lane, only while it holds a blocked card or while a card with open dependencies that may move there is dragged over it.

Illustration only, not normative: [Implement with its Blocked section](../../../../../design/board-mockup/implement-blocked-light.png).

#### Scenario: Implement is split
- **GIVEN** cards `<w1>` and `<w2>` are in `implement` with no open dependencies, and `<b1>` is in `implement` depending on card `<a>` in `approve`
- **WHEN** the user opens the board
- **THEN** the workable part of `Implement` lists `<w1>` and `<w2>`, and the `Blocked` section of `Implement` lists `<b1>` only, with count 1

#### Scenario: Empty Blocked section
- **GIVEN** no card in `implement` has an open dependency
- **WHEN** the user opens the board
- **THEN** the `Blocked` section of `Implement` is shown with count 0 and no card

#### Scenario: No Blocked section in Propose without a blocked card
- **GIVEN** card `<w>` on `alpha` is in `propose` with no dependencies, and no card in `propose` has an open dependency
- **WHEN** the user opens `/boards/alpha`
- **THEN** lane `Propose` lists `<w>` and contains no group named `Blocked`

#### Scenario: Blocked card in Propose
- **GIVEN** card `<a>` on `alpha` is in `approve`, card `<b>` is in `propose` depending on `<a>`, and card `<w>` is in `propose` with no dependencies
- **WHEN** the user opens `/boards/alpha`
- **THEN** lane `Propose` contains a group named `Blocked` that lists `<b>` only, with count 1, and its workable part lists `<w>` and not `<b>`

#### Scenario: Section gone once the dependency is finished
- **GIVEN** lane `Propose` on `/boards/alpha` shows a group named `Blocked` holding only card `<b>`, which is blocked only by `<a>`, in `approve`
- **WHEN** a client outside the page moves `<a>` to `archive` through the API
- **THEN** within two seconds of the API's response, `<b>` is in the workable part of `Propose`, marked `unblocked`, and lane `Propose` contains no group named `Blocked`

#### Scenario: Blocked section of a board's own workflow
- **GIVEN** on board `docs`, card `<a>` is in `drafted`, and card `<c>` with `depends_on` `["<a>"]` was moved to `open-for-comment` by `owner` and to `revising` by `dispatcher`
- **WHEN** the user opens `/boards/docs`
- **THEN** lane `Revising` contains a group named `Blocked` that lists `<c>`, and no other lane of `docs` contains a group named `Blocked`

#### Scenario: Blocked section shown while a blocked card is dragged over
- **GIVEN** on `/boards/alpha`, card `<a>` is in `approve`, card `<c>` in `inbox` depends on `<a>`, and no card in `propose` has an open dependency
- **WHEN** the user drags `<c>` over lane `Propose` without releasing it
- **THEN** lane `Propose` contains a group named `Blocked`, and the page shows text containing `Lands in Blocked`
- **AND** when the user drags `<c>` away from `Propose` and releases it outside any lane, lane `Propose` contains no group named `Blocked`

### Requirement: Agent lane header count
The header of every lane of kind `agent` that shows a Blocked section SHALL show the total number of its cards, workable and blocked, followed by the number of blocked cards; an agent lane without a Blocked section SHALL show its plain count. Wherever else that lane's count appears, it SHALL be the same total.

#### Scenario: Total and blocked counts
- **GIVEN** `implement` holds five cards on the board, two of them blocked
- **WHEN** the user opens the board
- **THEN** the `Implement` header shows 5 and a blocked count of 2
- **AND** in a window 900 pixels wide, the lane navigator's Implement entry shows 5

#### Scenario: Plain count without a Blocked section
- **GIVEN** `propose` on `alpha` holds two cards, neither with an open dependency
- **WHEN** the user opens `/boards/alpha`
- **THEN** the `Propose` header shows 2 and no blocked count

### Requirement: What a blocked card shows
A blocked card SHALL show, for each of its dependencies not in a lane of kind `done`, the dependency's id and the name of its current lane. Dependencies already in a `done` lane SHALL NOT be listed there.

#### Scenario: Two blockers, one done
- **GIVEN** card `<c>` in `implement` depends on `<a>` (in `approve`), `<b>` (in `verify`) and `<d>` (in `archive`)
- **WHEN** the user opens the board
- **THEN** `<c>` shows a blocker for `<a>` with lane `Approve` and one for `<b>` with lane `Verify`, and no blocker for `<d>`

### Requirement: Dependencies outside agent lanes
A card with dependencies in any lane not of kind `agent` SHALL stay in its lane, and SHALL show each dependency's id marked either as open, with the dependency's lane name in its accessible name, or as done when it is in a lane of kind `done`.

#### Scenario: Open and done markers
- **GIVEN** card `<c>` in `approve` depends on `<a>` (in `propose`) and `<d>` (in `archive`)
- **WHEN** the user opens the board
- **THEN** `<c>` is in lane `Approve`, shows `<a>` marked open with `Propose` in its accessible name, and `<d>` marked done

### Requirement: Jump to a dependency
Activating a dependency marker or a blocker SHALL bring the dependency's card into view and move keyboard focus to it. When that card is in a rail, the rail SHALL open first; when it is in a lane of kind `done` and older than a week, it SHALL be shown even so.

#### Scenario: Jump to a card in another lane
- **GIVEN** card `<c>` is blocked by `<a>` in `approve`
- **WHEN** the user activates the blocker for `<a>` on `<c>`
- **THEN** card `<a>` in lane `Approve` is within the visible area and has keyboard focus

#### Scenario: Jump to an old archived card
- **GIVEN** card `<c>` in `propose` depends on `<d>`, which reached `archive` more than a week before the page's current time
- **WHEN** the user activates the marker for `<d>` on `<c>`
- **THEN** the Archive rail is open and card `<d>` is shown there with keyboard focus

#### Scenario: Jump into the Backlog rail
- **GIVEN** on board `build` (see `web-board-workflow`), card `<a>` is in `backlog`, the `Backlog` rail is closed, and card `<c>` in `inbox` depends on `<a>`
- **WHEN** the user activates the marker for `<a>` on `<c>`
- **THEN** the `Backlog` rail is open and card `<a>` is shown there with keyboard focus

### Requirement: Dropping a blocked card on an agent lane
While a card with open dependencies is dragged over a lane of kind `agent` that the workflow allows as its target, the page SHALL show that it will land in `Blocked`, naming each open dependency's id and lane. After the drop, the move SHALL be sent to that lane as any other move, and the card SHALL be shown in that lane's `Blocked` section.

#### Scenario: Drag hint before release
- **GIVEN** card `<c>` in `inbox` depends on `<a>`, which is in `approve`
- **WHEN** the user drags `<c>` over lane `Implement` without releasing it
- **THEN** the page shows text containing `Lands in Blocked`, `<a>` and `Approve`

#### Scenario: Card lands in Blocked
- **GIVEN** card `<c>` in `inbox` depends on `<a>`, which is in `approve`
- **WHEN** the user drops `<c>` on lane `Implement`
- **THEN** the API receives a move of `<c>` with body `{"lane": "implement", "actor": "owner"}`
- **AND** `<c>` is shown in the `Blocked` section of `Implement`, not in the workable part, and the blocked count went up by one

### Requirement: Becoming unblocked
When the last open dependency of a blocked card in a lane of kind `agent` reaches a lane of kind `done`, whether moved in the page or by a change from elsewhere, the card SHALL move from `Blocked` to the workable part (a section left empty goes as above), be marked `unblocked` for exactly two minutes (timed as for `updated` in `web-live-updates`), and be announced to assistive technology. Losing one of several blockers SHALL only remove that blocker.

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
A `depends_on` entry whose id does not match `^[a-z]{4}-[0-9]{4,}$` SHALL count as an open dependency that cannot be read: the card stays on the board, is blocked (in a lane of kind `agent` it is in the `Blocked` section), and its blocker text and accessible description contain `unreadable dependency`. It SHALL stay blocked until a read of the board's cards no longer has that entry.

#### Scenario: Bad dependency id blocks
- **GIVEN** the API's list for `alpha` has card `<c>` in `implement` with `depends_on` `["not-an-id"]`
- **WHEN** the user opens `/boards/alpha`
- **THEN** `<c>` is shown in the `Blocked` section of `Implement`, its blocker text contains `unreadable dependency`, and its accessible description contains `unreadable dependency`

#### Scenario: Unblocked once the entry is gone
- **GIVEN** card `<c>` is shown in `Blocked` because of the unreadable entry `not-an-id`, and its other dependencies are in `archive`
- **WHEN** a later read of `alpha`'s cards answers with `<c>`'s `depends_on` no longer containing `not-an-id`
- **THEN** `<c>` is in the workable part of `Implement`, marked `unblocked`

### Requirement: Becoming blocked again
When a dependency leaves the lanes of kind `done`, every card in a lane of kind `agent` that depends on it SHALL move into that lane's `Blocked` section, which is shown again if it was gone.

#### Scenario: Dependency moved out of Archive
- **GIVEN** card `<c>` in `implement` depends only on `<a>`, which is in `archive`
- **WHEN** `<a>` is moved to `verify`
- **THEN** `<c>` is shown in the `Blocked` section of `Implement` with a blocker for `<a>` and lane `Verify`
