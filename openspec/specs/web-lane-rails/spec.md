# web-lane-rails Specification

## Purpose

Lets any lane of a board's workflow take little room: a lane whose display hint is `rail` is shown as a narrow rail with its name and count, closed each time the board is shown, opened on demand, and still able to take a dropped card while closed. Board names `docs`, `build` and `alpha` in the scenarios are as in the `web-board-workflow` spec.

## Requirements

### Requirement: Lanes shown as rails
Every lane whose display hint is `rail` SHALL be shown as a narrow rail in its place in the workflow's order, showing its name and its count (next requirement) and none of its cards, until the user opens it. Any number of lanes SHALL be able to be rails, at any place in the order.

#### Scenario: Backlog and Archive rails on the factory board
- **GIVEN** board `build` has two cards in `backlog`, one in `inbox` and one in `archive`, updated today
- **WHEN** the user opens `/boards/build`
- **THEN** the first lane shown is a closed rail showing `Backlog` and `2`, followed by lane `Inbox`, and the last is a closed rail showing `Archive` and `1/1`
- **AND** none of the three cards in those two rails is shown

### Requirement: Count on a rail
A rail of a lane of kind `done` SHALL show the count `<recent>/<total>` described in `web-archive`. A rail of any other kind SHALL show the number of all its cards.

#### Scenario: Backlog counts every card
- **GIVEN** board `build` has card `<a>` in `backlog` whose `updated` is eight days before the page's clock, and card `<b>` in `backlog` updated today
- **WHEN** the user opens `/boards/build`
- **THEN** the `Backlog` rail shows `2`

### Requirement: Rails start closed
Every rail SHALL be closed whenever the board is shown: when the page loads, and when the user switches to the board, including back to a board on which a rail was open.

#### Scenario: Closed again after switching boards
- **GIVEN** the user is on `/boards/build`, `alpha` is in the top bar, and the user has opened the `Backlog` rail
- **WHEN** the user activates `alpha` in the top bar and then `build`
- **THEN** the `Backlog` rail is closed

#### Scenario: Closed again after a reload
- **GIVEN** the user is on `/boards/build` and has opened the `Backlog` rail
- **WHEN** the user reloads the page
- **THEN** the `Backlog` rail is closed

### Requirement: Open and close a rail
Activating a closed rail SHALL open it as a lane showing its cards, ordered as in any lane. An open rail SHALL have a close control whose accessible name contains its visible text, which closes it again. A rail of a kind other than `done` SHALL show all its cards when open, however old.

#### Scenario: Open Backlog
- **GIVEN** board `build` has card `<a>` in `backlog` whose `updated` is eight days before the page's clock
- **WHEN** the user activates the closed `Backlog` rail
- **THEN** `<a>` is shown in the open `Backlog` lane and no control named `Show 1 older than a week` is shown
- **AND** when the user activates its close control, `<a>` is no longer shown and the rail shows `1`

### Requirement: Focus when a rail opens or closes
Activating a closed rail's open control SHALL move keyboard focus to that rail's close control, and activating an open rail's close control SHALL move keyboard focus to that rail's open control.

#### Scenario: Focus moves to the close control
- **GIVEN** board `build` has one card in `backlog` and the user is on `/boards/build` with the `Backlog` rail closed
- **WHEN** the user, using only the keyboard, focuses the control `Open Backlog, 1` and presses Enter
- **THEN** the `Backlog` rail is open and the control named `Close Backlog` has keyboard focus

#### Scenario: Focus moves back to the open control
- **GIVEN** board `build` has one card in `backlog` and the user has opened the `Backlog` rail on `/boards/build`
- **WHEN** the user, using only the keyboard, activates the control `Close Backlog`
- **THEN** the `Backlog` rail is closed and the control named `Open Backlog, 1` has keyboard focus

### Requirement: Keyboard move onto a closed rail
After a card on the board is moved with its move control or with Shift and an arrow key to a lane shown as a closed rail, the rail SHALL stay closed and keyboard focus SHALL be on that rail's open control. This is the exception to `web-card-moves`, "Move with the keyboard", which otherwise puts focus on the moved card.

#### Scenario: Moved to Backlog with the move control
- **GIVEN** card `<a>` on `build` is in `Inbox` and the `Backlog` rail is closed with `0`
- **WHEN** the user, using only the keyboard, opens `<a>`'s move control and chooses `Backlog`
- **THEN** the API receives a move of `<a>` with body `{"lane": "backlog", "actor": "owner"}`
- **AND** after the 200 answer the `Backlog` rail is closed and the control named `Open Backlog, 1` has keyboard focus

#### Scenario: Moved to Backlog with Shift and the left arrow key
- **GIVEN** card `<a>` on `build` is in `Inbox` and has keyboard focus, and the `Backlog` rail is closed with `0`
- **WHEN** the user presses Shift and the left arrow key
- **THEN** the API receives a move of `<a>` with body `{"lane": "backlog", "actor": "owner"}`
- **AND** after the 200 answer the `Backlog` rail is closed and the control named `Open Backlog, 1` has keyboard focus

### Requirement: Drop on a closed rail
Dropping a card on a closed rail SHALL move it as a drop on any lane does, when the workflow allows that move, without opening the rail. The rail's count SHALL then include the card.

#### Scenario: Inbox card dropped on Backlog
- **GIVEN** card `<a>` on `build` is in `Inbox` and the `Backlog` rail is closed with `0`
- **WHEN** the user drags `<a>` onto the `Backlog` rail
- **THEN** the API receives a move of `<a>` with body `{"lane": "backlog", "actor": "owner"}`
- **AND** `<a>` is no longer shown in `Inbox`, the rail stays closed and shows `1`

#### Scenario: Drop the workflow does not allow
- **GIVEN** card `<a>` on `build` was moved to `propose` by `owner` through the API, and the `Backlog` rail is closed
- **WHEN** the user drags `<a>` onto the `Backlog` rail
- **THEN** the API receives no move request, `<a>` is still in `Propose`, and the rail shows `0`

### Requirement: Rails for assistive technology
A rail SHALL be exposed as a labelled group named by its lane's name. While closed, it SHALL hold a control named `Open <name>, <count>`; while open, its close control SHALL be named `Close <name>`.

#### Scenario: Names of the Backlog rail
- **GIVEN** board `build` has one card in `backlog`
- **WHEN** the user opens `/boards/build`
- **THEN** the accessibility tree has a group named `Backlog` holding a control named `Open Backlog, 1`
- **AND** after the user activates it, the group holds a control named `Close Backlog`
