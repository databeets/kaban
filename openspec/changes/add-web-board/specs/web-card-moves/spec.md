# Spec Delta

## Purpose

Lets the user move a card to another lane by dragging it or with the keyboard, asks before a card leaves one of the owner's two approval gates, shows the result at once, and makes sure the page ends up showing what the server holds when a move is refused or the server cannot be reached.

## ADDED Requirements

### Requirement: Drag a card to another lane
Dragging a card and dropping it on another lane SHALL send exactly one `POST /api/v1/boards/<board>/cards/<id>/move` with body `{"lane": <slug of the target lane>, "actor": "owner"}`, after the confirmation below when one is required.

#### Scenario: Drag from Inbox to Propose
- **GIVEN** card `<a>` is in `Inbox` on `/boards/alpha`
- **WHEN** the user drags `<a>` onto lane `Propose`
- **THEN** the API receives exactly one `POST /api/v1/boards/alpha/cards/<a>/move` with body `{"lane": "propose", "actor": "owner"}`
- **AND** after the 200 response, `<a>` is in lane `Propose` and not in `Inbox`, and `GET /api/v1/boards/alpha/cards?lane=propose` contains `<a>`

### Requirement: Drop on the same lane does nothing
Dropping a card on the lane it is already in, or outside any lane, SHALL send no request and leave the card where it was.

#### Scenario: Drop back on its own lane
- **GIVEN** card `<a>` is in `Inbox`
- **WHEN** the user drags `<a>` and drops it on lane `Inbox`
- **THEN** the API receives no move request and `<a>` is still in `Inbox`

#### Scenario: Drop outside the lanes
- **GIVEN** card `<a>` is in `Inbox`
- **WHEN** the user drags `<a>` and drops it on the top bar
- **THEN** the API receives no move request and `<a>` is still in `Inbox`

### Requirement: Confirm leaving a gate
Moving a card out of `Approve` or out of `Verify`, by drag or by keyboard, SHALL first show an in-page confirmation naming the card's id, its current lane and the target lane, with a confirm control (named as below) and `Cancel`, and SHALL send no request until the confirm control is chosen. Moves out of any other lane SHALL need no confirmation.

Illustration only, not normative: [leaving Approve](../../../../../design/board-mockup/gate-confirmation-compact-light-1440.png).

#### Scenario: Leaving Approve asks first
- **GIVEN** card `<a>` is in `Approve`
- **WHEN** the user drags `<a>` onto lane `Implement`
- **THEN** the page shows a confirmation containing `<a>`, `Approve` and `Implement`, with controls `Approve` and `Cancel`
- **AND** the API has received no move request and `<a>` is still shown in `Approve`

#### Scenario: Confirmed
- **GIVEN** the confirmation for moving `<a>` from `Approve` to `Implement` is shown
- **WHEN** the user activates the confirmation's `Approve`
- **THEN** the API receives one move with body `{"lane": "implement", "actor": "owner"}` and `<a>` is shown in `Implement`

#### Scenario: Cancelled
- **GIVEN** the confirmation for moving `<a>` from `Verify` to `Archive` is shown
- **WHEN** the user activates `Cancel`, or presses Escape
- **THEN** the confirmation closes, `<a>` is still in `Verify`, and the API receives no move request

#### Scenario: Leaving Verify by keyboard asks too
- **GIVEN** card `<a>` is in `Verify`
- **WHEN** the user chooses `Needs input` in `<a>`'s move control
- **THEN** the page shows the confirmation with `<a>`, `Verify` and `Needs input`, and the API has received no move request

#### Scenario: Entering a gate needs no confirmation
- **GIVEN** card `<a>` is in `Propose`
- **WHEN** the user drags `<a>` onto lane `Approve`
- **THEN** no confirmation is shown and the API receives the move at once

### Requirement: The confirm control names the decision
The confirm control SHALL be named by what the move means: out of `Approve`, `Approve` to `Implement`, `Send back` to `Propose` or `Inbox`, `Drop` to `Archive`, and `Move` otherwise; out of `Verify`, `Accept` to `Archive`, `Reject` to `Implement`, and `Move` otherwise.

#### Scenario: Names out of Approve
- **GIVEN** card `<a>` is in `Approve`
- **WHEN** the user starts moving it to `Implement`, `Propose`, `Inbox`, `Archive` and `Verify` in turn, cancelling each time
- **THEN** the confirm control is named `Approve`, `Send back`, `Send back`, `Drop` and `Move` respectively

#### Scenario: Names out of Verify
- **GIVEN** card `<a>` is in `Verify`
- **WHEN** the user starts moving it to `Archive`, `Implement` and `Needs input` in turn, cancelling each time
- **THEN** the confirm control is named `Accept`, `Reject` and `Move` respectively

### Requirement: Move with the keyboard
Each card SHALL be reachable with the Tab key and SHALL have a move control, operable by keyboard alone, that lists the six other lanes by name. Choosing a lane SHALL move the card as a drop on that lane does. After the move, keyboard focus SHALL be on the moved card.

#### Scenario: Keyboard-only move
- **GIVEN** card `<a>` is in `Inbox` on `/boards/alpha`
- **WHEN** the user, using only the keyboard, focuses `<a>`, opens its move control and chooses `Implement`
- **THEN** the API receives one move with body `{"lane": "implement", "actor": "owner"}`
- **AND** `<a>` is shown in lane `Implement` and has keyboard focus

#### Scenario: Move control lists the other lanes
- **GIVEN** card `<a>` is in `Approve`
- **WHEN** the user opens `<a>`'s move control
- **THEN** it offers exactly `Inbox`, `Propose`, `Implement`, `Verify`, `Needs input` and `Archive`

#### Scenario: Closing the control moves nothing
- **GIVEN** the move control of card `<a>` is open
- **WHEN** the user presses Escape
- **THEN** the control closes, focus is on `<a>`, and the API receives no move request

### Requirement: Move to the next lane with Shift and an arrow key
With keyboard focus on a card, Shift with the right arrow key SHALL move it to the next lane in board order (`Needs input` is followed by `Archive`), and Shift with the left arrow key to the previous one, as a drop on that lane does, including the confirmation; at either end nothing SHALL happen.

#### Scenario: Shift and right arrow
- **GIVEN** card `<a>` in `Inbox` has keyboard focus
- **WHEN** the user presses Shift and the right arrow key
- **THEN** the API receives one move with body `{"lane": "propose", "actor": "owner"}` and `<a>` keeps keyboard focus in lane `Propose`

#### Scenario: Shift and left arrow out of Verify asks first
- **GIVEN** card `<a>` in `Verify` has keyboard focus
- **WHEN** the user presses Shift and the left arrow key
- **THEN** the confirmation for moving `<a>` from `Verify` to `Implement` is shown, with the confirm control `Reject`

#### Scenario: Nothing beyond Inbox
- **GIVEN** card `<a>` in `Inbox` has keyboard focus
- **WHEN** the user presses Shift and the left arrow key
- **THEN** the API receives no move request and `<a>` stays in `Inbox`

### Requirement: Move shown at once
When a move is sent, the card SHALL appear in the target lane at once, marked as moving until the API answers, and SHALL NOT be movable again until then. The lane counts SHALL reflect the card in its target lane.

#### Scenario: Slow answer
- **GIVEN** the API takes 3 seconds to answer the next move
- **WHEN** the user drags card `<a>` from `Inbox` to `Propose`
- **THEN** within 0.5 seconds `<a>` is in lane `Propose`, marked as moving, and offers no move control
- **AND** after the 200 response `<a>` is in `Propose` and no longer marked as moving

### Requirement: Move announced
After a move succeeds, the app SHALL announce it to assistive technology with a status message containing the card's id and the target lane name.

#### Scenario: Announcement after a move
- **GIVEN** card `<a>` is in `Inbox`
- **WHEN** the user moves `<a>` to `Implement` and the API answers 200
- **THEN** the page's status message contains `<a>` and `Implement`

### Requirement: Refused move
When the API answers a move with any status other than 200 (such as 400, 404, 413 or 415), the app SHALL put the card back in the lane it was in, show a notice containing the card's id and the API's `error` text, and re-read the board's cards. For 403 and 421 it SHALL also show the address advice of the `web-app-shell` spec.

#### Scenario: Move refused with 400
- **GIVEN** card `<a>` is in `Inbox` and the API answers the next move with 400 and `{"error": "lane: invalid"}`
- **WHEN** the user drags `<a>` to `Propose`
- **THEN** `<a>` is shown in `Inbox` again, and lane `Propose`'s count is what it was before
- **AND** the page shows a notice containing `<a>` and `lane: invalid`
- **AND** the API then receives `GET /api/v1/boards/alpha/cards`

#### Scenario: Card no longer on the board
- **GIVEN** card `<a>` is in `Inbox` and the API answers the next move with 404 and `{"error": "card not found"}`
- **WHEN** the user moves `<a>` to `Verify`
- **THEN** the page shows a notice containing `<a>` and `card not found`
- **AND** after the re-read, the page shows the cards the API lists for the board

#### Scenario: Move refused with 415
- **GIVEN** card `<a>` is in `Inbox` and the API answers the next move with 415 and `{"error": "content type must be application/json"}`
- **WHEN** the user moves `<a>` to `Propose`
- **THEN** `<a>` is shown in `Inbox` again and the page shows a notice containing `<a>` and `content type must be application/json`

### Requirement: Server unreachable during a move
When a move gets no answer, because the connection fails or no answer arrives within 10 seconds, the app SHALL put the card back in the lane it was in and show a notice containing the card's id and `Could not reach the Kaban server`.

#### Scenario: Server stopped before the move
- **GIVEN** card `<a>` is in `Inbox`, and the API refuses connections for the next move while the live connection still shows `Live`
- **WHEN** the user drags `<a>` to `Propose`
- **THEN** `<a>` is shown in `Inbox` again and the page shows a notice containing `<a>` and `Could not reach the Kaban server`

#### Scenario: No answer within 10 seconds
- **GIVEN** card `<a>` is in `Inbox` and the API holds the next move without answering
- **WHEN** the user drags `<a>` to `Propose`
- **THEN** no later than 11 seconds after the drop, `<a>` is shown in `Inbox` again and a notice containing `<a>` and `Could not reach the Kaban server` is shown

### Requirement: Notices stay until dismissed
A notice SHALL stay visible until the user dismisses it with its close control, and SHALL be shown within the page, not as a dialog.

#### Scenario: Dismiss a notice
- **GIVEN** the page shows a notice about a refused move
- **WHEN** 30 seconds pass
- **THEN** the notice is still shown
- **AND** when the user activates its close control, the notice is gone
