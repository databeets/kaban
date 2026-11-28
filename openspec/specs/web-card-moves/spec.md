# web-card-moves Specification

## Purpose

Lets the user move a card to another lane by dragging it or with the keyboard, asks before a card leaves one of the owner's two approval gates, shows the result at once, and makes sure the page ends up showing what the server holds when a move is refused or the server cannot be reached.

## Requirements

### Requirement: Drag a card to another lane
Dragging a card and dropping it on another lane that the board's workflow allows as a target for it (see `web-board-workflow`, "Moves the page offers") SHALL send exactly one `POST /api/v1/boards/<board>/cards/<id>/move` with body `{"lane": <slug of the target lane>, "actor": "owner"}`, after the confirmation below when one is required.

#### Scenario: Drag from Inbox to Propose
- **GIVEN** card `<a>` is in `Inbox` on `/boards/alpha`
- **WHEN** the user drags `<a>` onto lane `Propose`
- **THEN** the API receives exactly one `POST /api/v1/boards/alpha/cards/<a>/move` with body `{"lane": "propose", "actor": "owner"}`
- **AND** after the 200 response, `<a>` is in lane `Propose` and not in `Inbox`, and `GET /api/v1/boards/alpha/cards?lane=propose` contains `<a>`

#### Scenario: Drag on a document review board
- **GIVEN** card `<a>` is in `Drafted` on `/boards/docs` (see `web-board-workflow`)
- **WHEN** the user drags `<a>` onto lane `Open for comment`
- **THEN** the API receives exactly one move of `<a>` with body `{"lane": "open-for-comment", "actor": "owner"}`, and after the 200 response `<a>` is in lane `Open for comment`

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
Moving a card out of a `gate` lane other than `needs-input`, by drag or by keyboard, SHALL first show an in-page confirmation naming the card's id, its current lane and the target lane, with a confirm control (named as below) and `Cancel`, and SHALL send no request until the confirm control is chosen. Moves out of any other lane SHALL need no confirmation.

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

#### Scenario: Leaving Needs input needs no confirmation
- **GIVEN** card `<a>` on `alpha` is in `Needs input`
- **WHEN** the user drags `<a>` onto lane `Propose`
- **THEN** no confirmation is shown and the API receives the move with body `{"lane": "propose", "actor": "owner"}` at once

#### Scenario: Leaving a gate of a board's own workflow
- **GIVEN** card `<a>` on `docs` is in `Awaiting decision`
- **WHEN** the user chooses `Decided` in `<a>`'s move control
- **THEN** the page shows a confirmation containing `<a>`, `Awaiting decision` and `Decided`, with controls `Move` and `Cancel`, and the API has received no move request

#### Scenario: Leaving a waiting lane needs no confirmation
- **GIVEN** card `<a>` on `docs` is in `Open for comment`
- **WHEN** the user chooses `Revising` in `<a>`'s move control
- **THEN** no confirmation is shown and the API receives the move at once

### Requirement: Confirmation while disconnected
While the live connection is down, an open gate confirmation SHALL disable its confirm control and say that the move cannot be sent until the connection is back; neither activating the control nor Enter SHALL send anything, and `Cancel` SHALL still close it.

#### Scenario: Connection lost with the confirmation open
- **GIVEN** the confirmation for moving `<a>` from `Approve` to `Implement` is open
- **WHEN** the Kaban server is stopped
- **THEN** within five seconds the control `Approve` is disabled and the confirmation contains `until the connection is back`
- **AND** clicking `Approve` and pressing Enter send no move request

#### Scenario: Cancel still works while disconnected
- **GIVEN** the confirmation for moving `<a>` from `Verify` to `Archive` is open and the connection is down
- **WHEN** the user activates `Cancel`
- **THEN** the confirmation closes and `<a>` is still in `Verify`

### Requirement: Confirmation for a card that changed
A gate confirmation SHALL apply to the card as it was when it opened. If the card's lane or revision changes, or the card is gone, while the confirmation is open, the confirmation SHALL close without sending a request, a notice SHALL say that the card changed and the move was not sent, and, only if keyboard focus was inside the confirmation, focus SHALL go to the card if it still exists; focus elsewhere stays where it is.

#### Scenario: Card moved elsewhere while confirming
- **GIVEN** the live connection is up and the confirmation for moving `<a>` from `Approve` to `Implement` is open
- **WHEN** a client outside the page moves `<a>` to `propose` through the API
- **THEN** within two seconds the confirmation is closed, a notice containing `<a>` and `not sent` is shown, and `<a>` in `Propose` has keyboard focus
- **AND** the page sends no move request for `<a>`

#### Scenario: Card gone while confirming
- **GIVEN** the confirmation for moving `<a>` from `Verify` to `Archive` is open
- **WHEN** a re-read of the board's cards answers without `<a>`
- **THEN** the confirmation is closed, a notice containing `<a>` and `not sent` is shown, and the page sends no move request

#### Scenario: Focus elsewhere is left alone
- **GIVEN** the live connection is up, the composer is open, the confirmation for moving `<a>` from `Approve` to `Implement` is open, and the user has then put keyboard focus in the composer's `Title`
- **WHEN** a client outside the page moves `<a>` to `propose` through the API
- **THEN** within two seconds the confirmation is closed and a notice containing `<a>` and `not sent` is shown
- **AND** keyboard focus is still in `Title`

### Requirement: The confirm control names the decision
The confirm control SHALL be named by what the move means: out of the gate lane with slug `approve`, `Approve` to `implement`, `Send back` to `propose` or `inbox`, `Drop` to `archive`, and `Move` otherwise; out of the gate lane with slug `verify`, `Accept` to `archive`, `Reject` to `implement`, and `Move` otherwise; out of any other gate lane, `Move`.

#### Scenario: Names out of Approve
- **GIVEN** card `<a>` is in `Approve`
- **WHEN** the user starts moving it to `Implement`, `Propose`, `Inbox`, `Archive` and `Verify` in turn, cancelling each time
- **THEN** the confirm control is named `Approve`, `Send back`, `Send back`, `Drop` and `Move` respectively

#### Scenario: Names out of Verify
- **GIVEN** card `<a>` is in `Verify`
- **WHEN** the user starts moving it to `Archive`, `Implement` and `Needs input` in turn, cancelling each time
- **THEN** the confirm control is named `Accept`, `Reject` and `Move` respectively

### Requirement: Move with the keyboard
Each card SHALL be reachable with the Tab key and SHALL have a move control, operable by keyboard alone, that lists by name, in the workflow's order, the lanes the board's workflow allows as targets for the card (see `web-board-workflow`). Choosing a lane SHALL move the card as a drop on that lane does. After the move, keyboard focus SHALL be on the moved card, except after a move to a lane shown as a closed rail (see `web-lane-rails`, "Keyboard move onto a closed rail").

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

#### Scenario: Move control on the factory board
- **GIVEN** card `<a>` on `build` is in `Inbox`
- **WHEN** the user opens `<a>`'s move control
- **THEN** it offers exactly `Backlog`, `Propose` and `Archive`, in that order

### Requirement: Move to the next lane with Shift and an arrow key
With keyboard focus on a card, Shift with the right arrow key SHALL move it to the next lane after its own in the workflow's order that the workflow allows as a target for it, and Shift with the left arrow key to the nearest such lane before its own, as a drop on that lane does, including the confirmation. When there is no such lane, nothing SHALL happen. On a board with the default workflow, `Needs input` is followed by `Archive`.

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

#### Scenario: A lane the workflow does not allow is skipped
- **GIVEN** card `<a>` on `build` was moved through the API to `propose` by `owner`, to `approve` by `dispatcher`, to `implement` by `owner` and to `verify` by `dispatcher`, and `<a>` has keyboard focus
- **WHEN** the user presses Shift and the right arrow key
- **THEN** the confirmation for moving `<a>` from `Verify` to `Archive` is shown, with the confirm control `Accept`

#### Scenario: No allowed lane on that side
- **GIVEN** card `<a>` on `build` was moved to `propose` by `owner` through the API, and `<a>` has keyboard focus
- **WHEN** the user presses Shift and the left arrow key
- **THEN** the API receives no move request, no confirmation is shown, and `<a>` stays in `Propose`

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
When the API answers a move with any status other than a success, 502 or 504 (for example 400, 403, 404, 409, 413, 415, or 500 even without a JSON body), the app SHALL put the card back where it was, show a notice containing the card's id and the API's `error` text when there is one, and re-read the board's cards. For 403 and 421 it SHALL also show the address advice of `web-app-shell`. For 403 and 409 it SHALL also re-read the board's workflow.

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

#### Scenario: Move refused with 500 and no JSON
- **GIVEN** card `<a>` is in `Inbox` and the API answers the next move with 500 and the plain-text body `Internal Server Error`
- **WHEN** the user moves `<a>` to `Propose`
- **THEN** `<a>` is shown in `Inbox` again and the page shows a notice containing `<a>` that does not contain `Could not reach the Kaban server`
- **AND** the API then receives `GET /api/v1/boards/alpha/cards`

#### Scenario: Move the workflow no longer allows
- **GIVEN** card `<a>` on `docs` is in `Drafted` and the API answers the next move with 409 and `{"error": "move not allowed"}`
- **WHEN** the user moves `<a>` to `Open for comment`
- **THEN** `<a>` is shown in `Drafted` again and the page shows a notice containing `<a>` and `move not allowed`
- **AND** the API then receives `GET /api/v1/boards/docs/cards` and `GET /api/v1/boards/docs/workflow` from the page

### Requirement: Server unreachable during a move
When a move gets no usable answer, because the connection fails, no answer arrives within 10 seconds, the answer is 502 or 504 from something in between, or a success answer's body is not the expected JSON, the app SHALL put the card back in the lane it was in and show a notice containing the card's id and `Could not reach the Kaban server`.

#### Scenario: Server stopped before the move
- **GIVEN** card `<a>` is in `Inbox`, and the API refuses connections for the next move while the live connection still shows `Live`
- **WHEN** the user drags `<a>` to `Propose`
- **THEN** `<a>` is shown in `Inbox` again and the page shows a notice containing `<a>` and `Could not reach the Kaban server`

#### Scenario: No answer within 10 seconds
- **GIVEN** card `<a>` is in `Inbox` and the API holds the next move without answering
- **WHEN** the user drags `<a>` to `Propose`
- **THEN** no later than 11 seconds after the drop, `<a>` is shown in `Inbox` again and a notice containing `<a>` and `Could not reach the Kaban server` is shown

#### Scenario: 502 from the proxy
- **GIVEN** card `<a>` is in `Inbox` and the next move is answered with 502 and no JSON body
- **WHEN** the user moves `<a>` to `Propose`
- **THEN** `<a>` is shown in `Inbox` again and a notice containing `<a>` and `Could not reach the Kaban server` is shown

#### Scenario: Success with a broken body
- **GIVEN** card `<a>` is in `Inbox` and the next move is answered with 200 and the body `not json`
- **WHEN** the user moves `<a>` to `Propose`
- **THEN** `<a>` is shown in `Inbox` again and a notice containing `<a>` and `Could not reach the Kaban server` is shown

### Requirement: Focus after a failed move
After a refused or unreachable move, keyboard focus SHALL be on the card in the lane it was put back in.

#### Scenario: Focus returns to the rolled-back card
- **GIVEN** card `<a>` is in `Inbox` and the API answers the next move with 400 and `{"error": "lane: invalid"}`
- **WHEN** the user, with the keyboard only, moves `<a>` to `Propose` with its move control
- **THEN** `<a>` is shown in `Inbox` again and has keyboard focus

### Requirement: Notices stay until dismissed
A notice SHALL stay visible until the user dismisses it with its close control, and SHALL be shown within the page, not as a dialog. Closing a notice about a card SHALL put keyboard focus on that notice's own card if it still exists; closing any other notice SHALL put focus back where it was before that notice took it.

#### Scenario: Dismiss a notice
- **GIVEN** the page shows a notice about a refused move
- **WHEN** 30 seconds pass
- **THEN** the notice is still shown
- **AND** when the user activates its close control, the notice is gone

#### Scenario: Focus after closing a notice
- **GIVEN** a refused keyboard move of `<a>` left `<a>` in `Inbox` with keyboard focus and a notice about it
- **WHEN** the user moves focus to the notice's close control and activates it with the keyboard
- **THEN** the notice is gone and keyboard focus is on `<a>`

#### Scenario: Each notice returns focus to its own card
- **GIVEN** cards `<a>` and `<b>` are in `Inbox` and the API answers the next two moves with 400 and `{"error": "lane: invalid"}`
- **WHEN** the user moves `<a>` to `Propose`, then `<b>` to `Propose`, and then closes the notice about `<a>` with the keyboard
- **THEN** keyboard focus is on `<a>`, not on `<b>`

### Requirement: Only allowed lanes take a drop
While a card is dragged, only the lanes the board's workflow allows as targets for it SHALL show that they would take it. Dropping it on any other lane, open or closed, SHALL send no request and leave the card where it was.

#### Scenario: Drop on a lane the workflow does not allow
- **GIVEN** card `<a>` on `docs` is in `Drafted`
- **WHEN** the user drags `<a>` over lane `Revising`, and drops it there
- **THEN** while it is over `Revising`, the page shows no text `Move to Revising`
- **AND** after the drop the API has received no move request and `<a>` is still in `Drafted`

#### Scenario: Hint on an allowed lane
- **GIVEN** card `<a>` on `docs` is in `Drafted`
- **WHEN** the user drags `<a>` over lane `Open for comment` without releasing it
- **THEN** the page shows text containing `Move to Open for comment`

### Requirement: A card with no allowed move
When the board's workflow allows no target for a card, its move control SHALL be disabled, and its accessible description SHALL contain `No moves allowed`.

#### Scenario: Card in Revising
- **GIVEN** card `<a>` on `docs` was moved to `open-for-comment` by `owner` and to `revising` by `owner` through the API
- **WHEN** the user opens `/boards/docs`
- **THEN** `<a>`'s control `Move <a>` is disabled and `<a>`'s accessible description contains `No moves allowed`
- **AND** when `<a>` has keyboard focus and the user presses Shift with the right arrow key, the API receives no move request

### Requirement: Confirmation when the workflow changes
When the shown board's workflow is replaced while a gate confirmation is open, and the replacement changes what the page draws or allows (the lanes, their names, kinds or display, the start lane, or the moves the workflow allows the app), the confirmation SHALL close without sending a request, and a notice SHALL say that the move was not sent, as when the card changes. A replacement that changes none of these SHALL leave the confirmation open.

#### Scenario: Workflow replaced while confirming
- **GIVEN** the confirmation for moving `<a>` on `docs` from `Awaiting decision` to `Decided` is open
- **WHEN** a client replaces the workflow of `docs` with the `document-review` example in which the lane `decided` has the name `Closed`
- **THEN** within two seconds of the API's response the confirmation is closed and a notice containing `<a>` and `not sent` is shown
- **AND** the page sends no move request for `<a>`

#### Scenario: Replacement that changes only a skill
- **GIVEN** the confirmation for moving `<a>` on `docs` from `Awaiting decision` to `Decided` is open
- **WHEN** a client replaces the workflow of `docs` with the `document-review` example in which the lane `revising` has the skill `revise-document-v2`
- **THEN** two seconds after the API's response the confirmation is still shown with its control `Move`, and no notice containing `not sent` is shown
- **AND** when the user activates `Move`, the API receives a move of `<a>` with body `{"lane": "decided", "actor": "owner"}`
