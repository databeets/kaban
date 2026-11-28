# Spec Delta

## RENAMED Requirements

- FROM: `### Requirement: Lanes in fixed order`
- TO: `### Requirement: Lanes in the workflow's order`

## MODIFIED Requirements

### Requirement: Lanes in the workflow's order
A shown board SHALL have the lanes of its workflow side by side in the workflow's order, each named by the lane's `name` and holding the cards whose `lane` is its slug; a lane whose display hint is `rail` is shown as a rail (see `web-lane-rails`). Every lane SHALL be shown even when it has no cards. On a board with the default workflow these are `Inbox`, `Propose`, `Approve`, `Implement`, `Verify` and `Needs input`, followed by the `Archive` rail.

#### Scenario: Lanes of an empty board
- **GIVEN** board `alpha` has no cards
- **WHEN** the user opens `/boards/alpha`
- **THEN** the page shows lanes named, in order, `Inbox`, `Propose`, `Approve`, `Implement`, `Verify`, `Needs input`, and then the `Archive` rail
- **AND** no card is shown

#### Scenario: Cards are in the lane the API reports
- **GIVEN** board `alpha` has card `<a>` in `inbox`, card `<b>` in `needs-input` and card `<c>` in `propose`
- **WHEN** the user opens `/boards/alpha`
- **THEN** `<a>` is in lane `Inbox`, `<b>` in lane `Needs input` and `<c>` in lane `Propose`, and no card appears in more than one lane

#### Scenario: Lanes of a document review board
- **GIVEN** board `docs` (see `web-board-workflow`) has card `<a>` in `drafted` and card `<b>` in `awaiting-decision`
- **WHEN** the user opens `/boards/docs`
- **THEN** the page shows lanes named, in order, `Drafted`, `Open for comment`, `Revising`, `Awaiting decision`, and then the rail `Decided`
- **AND** `<a>` is in lane `Drafted` and `<b>` in lane `Awaiting decision`

### Requirement: Lane counts
Each lane SHALL show the number of cards in it; a lane of kind `done` SHALL show `<recent>/<total>`, the number of its cards not older than a week (see `web-archive`) and the number of all its cards. The numbers SHALL change whenever a card enters or leaves the lane on the page.

#### Scenario: Counts match the cards
- **GIVEN** board `alpha` has three cards in `inbox`, one in `verify` and two in `archive`
- **WHEN** the user opens `/boards/alpha`
- **THEN** lane `Inbox` shows count 3, lane `Verify` count 1, the Archive rail `2/2`, and the other four lanes count 0

#### Scenario: Counts on a document review board
- **GIVEN** board `docs` has two cards in `drafted` and one in `decided`, updated today
- **WHEN** the user opens `/boards/docs`
- **THEN** lane `Drafted` shows count 2, the `Decided` rail `1/1`, and the other three lanes count 0

### Requirement: Lane navigator when lanes are off screen
Whenever any lane or rail lies outside the visible area, at any width and density, the page SHALL show a lane navigator with one entry per lane of the workflow, rails included, in order, each with the lane's count; activating one SHALL bring that lane into view, opening it first when it is a rail. While every lane is visible it SHALL NOT be shown.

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

#### Scenario: Navigator on the factory board
- **GIVEN** board `build` has one card in `backlog`
- **WHEN** the user opens `/boards/build` in a window 900 pixels wide and activates the navigator entry for `Backlog`
- **THEN** the navigator has eight entries, the first with `Backlog` and 1 in its accessible name and the last with `Archive`
- **AND** the `Backlog` rail is open, within the visible area, and shows its card

### Requirement: Empty lanes
A lane with no cards SHALL show count 0 and no card, and SHALL still accept a dropped card that the workflow allows to move there. When the board has no cards, its start lane SHALL show text containing `This board is empty`. Any other empty lane SHALL show text containing `<name> is empty`, except the lanes of the default workflow, which keep their own texts.

#### Scenario: Drop on an empty lane
- **GIVEN** lane `Needs input` on `/boards/alpha` has no cards and card `<a>` is in `Inbox`
- **WHEN** the user drags `<a>` onto lane `Needs input`
- **THEN** `<a>` is shown in lane `Needs input`, whose count is 1

#### Scenario: Empty lanes of a document review board
- **GIVEN** board `docs` has no cards
- **WHEN** the user opens `/boards/docs`
- **THEN** lane `Drafted` shows text containing `This board is empty`, and lane `Revising` shows text containing `Revising is empty`

### Requirement: Dense layout
In the Compact density, on a window 1440 by 900 pixels, the six lanes and the Archive rail of a board with the default workflow SHALL be visible side by side without scrolling sideways. A lane with more cards than fit SHALL scroll on its own, keeping lane names and counts visible.

#### Scenario: All lanes fit
- **GIVEN** the density is Compact and board `alpha` has cards in every lane
- **WHEN** the user opens `/boards/alpha` in a window 1440 by 900 pixels
- **THEN** the six lane names and the Archive rail are within the visible area and the page does not scroll sideways

#### Scenario: Long lane scrolls by itself
- **GIVEN** the density is Compact and board `alpha` has 60 cards in `inbox`, in a window 1440 by 900 pixels
- **WHEN** the user scrolls lane `Inbox` to its last card
- **THEN** the last card is visible, and the names and counts of all six lanes and the Archive rail are still visible

### Requirement: Structure for assistive technology
Each lane, each rail and each Blocked section SHALL be exposed to assistive technology as a labelled group named by the lane (`Blocked` for a Blocked section), containing a list of its cards. Each card SHALL be a list item whose accessible name starts with its full id followed by its title.

#### Scenario: Lane and card names
- **GIVEN** card `task-0001` titled `Fix the login page` is in `inbox` on `alpha`
- **WHEN** the user opens `/boards/alpha`
- **THEN** the accessibility tree has a group named `Inbox` containing a list item whose name starts with `task-0001` and contains `Fix the login page`

#### Scenario: Lane of a board's own workflow
- **GIVEN** card `<a>` titled `Storage design review` is in `open-for-comment` on `docs`
- **WHEN** the user opens `/boards/docs`
- **THEN** the accessibility tree has a group named `Open for comment` containing a list item whose name starts with `<a>` and contains `Storage design review`

## ADDED Requirements

### Requirement: Boards with many lanes
When a board's lanes are wider than the window, the board area SHALL scroll sideways while the page itself does not, closed rails SHALL stay narrow in their place, and the lane navigator SHALL be shown.

#### Scenario: Twelve lanes in a wide window
- **GIVEN** board `wide` was created with the workflow whose `start` is `l01`, whose lanes are `l01` to `l12` named `Lane 1` to `Lane 12`, all of kind `queue` except `l12`, of kind `done` with display `rail`, and with `l06` also of display `rail`, and whose one transition is from `"*"` to `"*"` by `owner`
- **WHEN** the user opens `/boards/wide` in a window 1440 by 900 pixels in Compact
- **THEN** the page does not scroll sideways, the lane navigator is shown with twelve entries, and lane `Lane 12` is outside the visible area of the board
- **AND** the closed rails `Lane 6` and `Lane 12` are each no wider than 64 pixels
- **AND** after the user scrolls the board sideways to its end, the rail `Lane 12` is within the visible area

### Requirement: Names isolated for text direction
Wherever the app shows a name that comes from the server (a lane's or a board's name, or a card's title) inside a sentence or beside other text, such as in confirmations, notices, status announcements, lane navigator entries and the visible text of a rail's controls, it SHALL isolate the name for text direction, so that direction-control characters in it cannot reorder the text around it. Accessible names SHALL stay plain text.

#### Scenario: Lane name isolated in the confirmation
- **GIVEN** board `rtl` was created with the `document-review` example in which the lane `awaiting-decision` has as its name the code point U+202E (RIGHT-TO-LEFT OVERRIDE) followed by `Gate`, and card `<a>` on it was moved through the API to `open-for-comment` by `owner`, to `revising` by `owner` and to `awaiting-decision` by `dispatcher`
- **WHEN** the user opens `/boards/rtl` and chooses `Decided` in `<a>`'s move control
- **THEN** inside the confirmation's sentence, the element whose text is exactly that name is a `bdi` element or has a computed `unicode-bidi` of `isolate` or `isolate-override`
- **AND** the text content of that sentence has that name before `Decided`

#### Scenario: Lane name isolated on a rail
- **GIVEN** board `rtl` was created with the `document-review` example in which the lane `decided` has as its name the code point U+202E (RIGHT-TO-LEFT OVERRIDE) followed by `Done`
- **WHEN** the user opens `/boards/rtl`
- **THEN** in the visible text of the closed rail's open control, the element whose text is exactly that name is a `bdi` element or has a computed `unicode-bidi` of `isolate` or `isolate-override`

#### Scenario: Accessible names stay plain
- **GIVEN** board `rtl` was created with the `document-review` example in which the lane `decided` has as its name the code point U+202E (RIGHT-TO-LEFT OVERRIDE) followed by `Done`, and holds no card
- **WHEN** the user opens `/boards/rtl`
- **THEN** the accessibility tree has a control whose accessible name is exactly `Open `, then U+202E, then `Done, 0/0` (the count of a rail of kind `done`, as "Count on a rail" writes it), with no other code point added, such as U+2066 to U+2069
