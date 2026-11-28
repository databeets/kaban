# web-board-workflow Specification

## Purpose

Lets the web board draw any board's workflow: it reads each board's workflow, draws the board only once it has it, offers only the moves that workflow allows the app, and follows a replaced workflow without a reload. In the web scenarios, board `docs` was created with the `document-review` example and board `build` with the `factory` example of the `board-workflows` spec (both shipped as `examples/workflows/document-review.yaml` and `examples/workflows/factory.yaml`); "the example in which ..." means that example with the stated change; board `alpha` has the default workflow; the live connection is up unless a scenario says otherwise.

## Requirements

### Requirement: Workflow read for each board
To show a board, the app SHALL read its workflow with `GET /api/v1/boards/<key>/workflow`. It SHALL show none of the board's lanes until it holds both that board's workflow and its cards, and SHALL show text containing `Loading` until then.

#### Scenario: The workflow is read
- **GIVEN** board `docs` exists
- **WHEN** the user opens `/boards/docs`
- **THEN** the API receives `GET /api/v1/boards/docs/workflow` from the page
- **AND** the page shows a lane named `Drafted`

#### Scenario: No lanes before the workflow
- **GIVEN** the page's `GET /api/v1/boards/docs/workflow` is held without an answer
- **WHEN** the user opens `/boards/docs`
- **THEN** the page shows text containing `Loading` and no lane, while `GET /api/v1/boards/docs/cards` has been answered
- **AND** once the workflow read is answered, the page shows lane `Drafted`

### Requirement: Workflow read without a usable answer
When the read of the shown board's workflow gets no usable answer (the connection fails, no answer arrives within 10 seconds, the answer is 502 or 504, or a success answer's body is not a workflow definition), the app SHALL show text containing `Could not reach the Kaban server`, a control named `Retry` that reads the workflow again, and no lanes.

#### Scenario: 502 on the workflow read
- **GIVEN** the API answers the page's first `GET /api/v1/boards/docs/workflow` with 502 and no JSON body, and later ones normally
- **WHEN** the user opens `/boards/docs`
- **THEN** the page shows text containing `Could not reach the Kaban server` and a control named `Retry`, and no lane
- **AND** when the user activates `Retry`, the API receives another `GET /api/v1/boards/docs/workflow` and the page shows lane `Drafted`

#### Scenario: Workflow answer that is not a workflow
- **GIVEN** the API answers every `GET /api/v1/boards/docs/workflow` from the page with 200 and the body `not json`
- **WHEN** the user opens `/boards/docs`
- **THEN** the page shows text containing `Could not reach the Kaban server` and a control named `Retry`, and no lane

### Requirement: Refused workflow read
When the read of the shown board's workflow is refused with any other non-success status except 403 (next requirement), the app SHALL show the API's `error` text, or the status when there is none, a control named `Retry`, and no lanes, and SHALL NOT say that the Kaban server cannot be reached. It SHALL read the workflow again on `Retry` and when the stream next connects after having been lost, and show the board once a read succeeds.

#### Scenario: Workflow read refused with 500
- **GIVEN** the API answers the page's first `GET /api/v1/boards/docs/workflow` with 500 and `{"error": "store failed"}`, and later ones normally
- **WHEN** the user opens `/boards/docs`
- **THEN** the page shows text containing `store failed`, a control named `Retry` and no lane, and does not show `Cannot reach the Kaban server` or `Could not reach the Kaban server`
- **AND** when the user activates `Retry`, the page shows lane `Drafted` and no longer shows `store failed`

#### Scenario: Read again when the stream connects
- **GIVEN** the API answers every `GET /api/v1/boards/docs/workflow` from the page with 500 and `{"error": "store failed"}`, and the page shows `store failed` for `/boards/docs`
- **WHEN** the API is allowed to answer normally and the page's stream connection is cut and allowed again
- **THEN** within 15 seconds of the stream being allowed, the page shows lane `Drafted`

### Requirement: Workflow read refused for its address
When the read of the shown board's workflow is answered with 403, the app SHALL handle it as `web-app-shell`, "Address refused by the server", handles a refused address on any other read: it SHALL show the address advice and no lanes. Such an answer SHALL NOT count as a refused workflow read (previous requirement).

#### Scenario: Workflow read refused with 403
- **GIVEN** the page was loaded from port 4173 and the API answers every `GET /api/v1/boards/docs/workflow` from the page with 403 and `{"error": "origin not allowed"}`
- **WHEN** the user opens `/boards/docs`
- **THEN** the page shows text containing `http://127.0.0.1:4173` and `http://localhost:4173`, and no lane
- **AND** the page does not show `Could not reach the Kaban server`

### Requirement: The app's kind of actor
The app SHALL send `"actor": "owner"` on every write, and SHALL count on each board as the kind the board's workflow gives the name `owner`: `owner` when `actors.owner` lists it, `dispatcher` when `actors.dispatcher` lists it, and `agent` otherwise, matching letter case exactly. The moves it offers SHALL be those the workflow allows that kind.

#### Scenario: The name counts as a dispatcher
- **GIVEN** board `docs2` was created with the `document-review` example in which `actors` is `{"owner": ["desk"], "dispatcher": ["owner"]}`, and card `<a>` on it was moved to `open-for-comment` with actor `desk` and then to `revising` with actor `owner` through the API
- **WHEN** the user opens `/boards/docs2` and opens `<a>`'s move control
- **THEN** it offers exactly `Awaiting decision`
- **AND** when the user chooses it, the API receives a move of `<a>` with body `{"lane": "awaiting-decision", "actor": "owner"}` and answers 200

#### Scenario: The name counts as an agent
- **GIVEN** board `docs3` was created with the `document-review` example in which `actors` is `{"owner": ["desk"], "dispatcher": ["dispatcher"]}`, and card `<a>` on it is in `drafted`
- **WHEN** the user opens `/boards/docs3`
- **THEN** `<a>`'s control `Move <a>` is disabled

### Requirement: Moves the page offers
For a card in lane L, the app SHALL offer as targets exactly the other lanes T for which some transition has `from` L or `"*"`, has `to` T, `"*"`, or `"@previous"` when T is the card's `previous_lane`, and lists the app's kind in `by`. It SHALL offer them in the workflow's order, by their names, in the move control, as drop targets, and to Shift with an arrow key.

#### Scenario: Out of Drafted
- **GIVEN** card `<a>` on `docs` is in `drafted`
- **WHEN** the user opens `<a>`'s move control
- **THEN** it offers exactly `Open for comment`

#### Scenario: Out of Awaiting decision
- **GIVEN** card `<a>` on `docs` was moved through the API to `open-for-comment` by `owner`, to `revising` by `dispatcher` and to `awaiting-decision` by `dispatcher`
- **WHEN** the user opens `<a>`'s move control
- **THEN** it offers exactly `Open for comment`, `Revising` and `Decided`, in that order

#### Scenario: The way back from Needs input
- **GIVEN** card `<a>` on `build` was created, moved to `propose` by `owner` and to `needs-input` by `dispatcher` through the API
- **WHEN** the user opens `<a>`'s move control
- **THEN** it offers exactly `Propose` and `Archive`, in that order

### Requirement: Previous lane kept current
The app SHALL take each card's `previous_lane` from the card list, from the answer to its own moves, and, for a `card.moved` event, from the event's `from`, so that the way back it offers always names the lane the card left last.

#### Scenario: Way back after a move from elsewhere
- **GIVEN** card `<a>` on `build` was moved through the API to `propose` by `owner`, to `approve` by `dispatcher` and to `implement` by `owner`, and the user is on `/boards/build`
- **WHEN** a client outside the page moves `<a>` to `needs-input` with actor `dispatcher`
- **THEN** within two seconds of the API's response, `<a>` is in lane `Needs input` and its move control offers exactly `Implement` and `Archive`

### Requirement: Walking a card through a board's own workflow
Each move the page offers SHALL be made as `web-card-moves` describes, with the gate confirmation for a move out of a `gate` lane, so that the user can take a card along every path the workflow allows the app.

#### Scenario: Document review from draft to decision
- **GIVEN** the user is on `/boards/docs` and has added card `<a>`, shown in `Drafted`
- **WHEN** the user moves `<a>` with its move control to `Open for comment` and then to `Revising`, a client outside the page moves it to `awaiting-decision` with actor `dispatcher`, and the user then moves it to `Decided` and activates `Move` in the confirmation
- **THEN** the API received, in this order, moves of `<a>` with bodies `{"lane": "open-for-comment", "actor": "owner"}`, `{"lane": "revising", "actor": "owner"}` and `{"lane": "decided", "actor": "owner"}`, each answered 200
- **AND** while `<a>` was in `Revising` its control `Move <a>` was disabled, and at the end the closed `Decided` rail shows `1/1`

### Requirement: Each board with its own workflow
Switching to another board SHALL show that board with its own workflow's lanes, rules and names, and nothing of the previous board's.

#### Scenario: From a default board to a document review board
- **GIVEN** the user is on `/boards/alpha` and `docs` is shown in the top bar
- **WHEN** the user activates `docs` in the top bar
- **THEN** the page shows lanes named, in order, `Drafted`, `Open for comment`, `Revising`, `Awaiting decision` and the rail `Decided`, and no lane named `Inbox`, `Propose` or `Archive`
- **AND** when the user activates `alpha` again, the page shows lanes `Inbox`, `Propose`, `Approve`, `Implement`, `Verify`, `Needs input` and the rail `Archive`

### Requirement: Workflow replaced while the board is shown
When the stream delivers a `workflow.replaced` event for the shown board, the app SHALL read that board's workflow again and, within two seconds of the API's response to the replacement, show the board with the new workflow's lanes, rules and names, without reloading the page. Cards SHALL stay in their lanes.

#### Scenario: A default board adopts the factory example
- **GIVEN** the user is on `/boards/alpha` with card `<a>` in `Inbox`
- **WHEN** a client replaces the workflow of `alpha` with the `factory` example through the API, with actor `owner`
- **THEN** within two seconds of the API's response, without a reload of the page, a closed rail named `Backlog` is shown before lane `Inbox`, and `<a>` is still in `Inbox`
- **AND** `<a>`'s move control offers exactly `Backlog`, `Propose` and `Archive`

#### Scenario: A lane renamed
- **GIVEN** the user is on `/boards/docs`
- **WHEN** a client replaces the workflow of `docs` with the `document-review` example in which the lane `revising` has the name `Rewriting`
- **THEN** within two seconds of the API's response, the page shows a lane named `Rewriting` and no lane named `Revising`

### Requirement: What a replacement keeps
A replacement of the shown board's workflow SHALL keep an open card panel open with its unsaved changes, showing the card's lane by its new name and offering the new moves; SHALL keep an open composer open with what was typed, in the new start lane; and SHALL keep each lane that is a rail before and after open or closed as it was.

#### Scenario: Open card panel
- **GIVEN** the card panel for card `<a>` on `docs`, in `drafted`, is open and the user replaced `Goal` with `g2`
- **WHEN** a client replaces the workflow of `docs` with the `document-review` example in which the lane `drafted` has the name `First draft`
- **THEN** within two seconds of the API's response the dialog for `<a>` is still shown, `Lane` shows `First draft`, and `Goal` holds `g2`

#### Scenario: Open composer
- **GIVEN** the composer is open on `/boards/docs` with the title `Half typed`
- **WHEN** a client replaces the workflow of `docs` with the `document-review` example in which `start` is `"open-for-comment"`
- **THEN** within two seconds of the API's response the composer is shown in lane `Open for comment` and `Title` contains `Half typed`

#### Scenario: Open rail
- **GIVEN** the user is on `/boards/build` and has opened the `Backlog` rail
- **WHEN** a client replaces the workflow of `build` with the `factory` example in which the lane `inbox` has the name `Incoming`
- **THEN** within two seconds of the API's response, lane `Incoming` is shown and the `Backlog` rail is still open

### Requirement: Focus when the workflow is replaced
When keyboard focus is on a card, or on a control of a card, in a lane that a replacement of the shown board's workflow turns into a closed rail, the app SHALL move focus to that rail's open control. When the replacement removes that lane, the app SHALL move focus to the heading of the board's first lane, or to its open control when that lane is a closed rail. Focus SHALL never be left on the page's body.

#### Scenario: Lane turned into a closed rail
- **GIVEN** the user is on `/boards/docs` and card `<a>`, the only card in `drafted`, has keyboard focus
- **WHEN** a client replaces the workflow of `docs` with the `document-review` example in which the lane `drafted` has the display `rail`
- **THEN** within two seconds of the API's response, the `Drafted` rail is closed and the control named `Open Drafted, 1` has keyboard focus

#### Scenario: Lane removed
- **GIVEN** the user is on `/boards/docs` and card `<a>`, moved to `open-for-comment` and then to `revising` by `owner` through the API, has keyboard focus
- **WHEN** a client replaces the workflow of `docs` with the `document-review` example in which the lane `revising` has the name `Rewriting`, and the API answers the page's later reads of `GET /api/v1/boards/docs/workflow` with the `document-review` example without the lane `revising` and without the transitions that name it
- **THEN** within two seconds of the API's response to the replacement, the heading named `Drafted` in lane `Drafted` has keyboard focus, and `<a>` is not shown

### Requirement: Focus that a replacement leaves alone
A replacement of the shown board's workflow SHALL leave keyboard focus where it is when it is in a lane that is still shown as before (not removed and not turned into a closed rail), in the card panel, or in the composer.

#### Scenario: Focus on a card in a lane that stays
- **GIVEN** the user is on `/boards/docs` and card `<a>` in `drafted` has keyboard focus
- **WHEN** a client replaces the workflow of `docs` with the `document-review` example in which the lane `revising` has the name `Rewriting`
- **THEN** within two seconds of the API's response, lane `Rewriting` is shown and `<a>` still has keyboard focus

#### Scenario: Focus in the card panel
- **GIVEN** the card panel for card `<a>` on `docs`, in `drafted`, is open with keyboard focus in `Goal`
- **WHEN** a client replaces the workflow of `docs` with the `document-review` example in which the lane `drafted` has the display `rail`
- **THEN** within two seconds of the API's response, the dialog for `<a>` is still shown and `Goal` has keyboard focus

### Requirement: Cards in a lane the workflow does not have
A card in a list answer whose `lane` is not a lane of the board's workflow as the page holds it SHALL be left out of the board and of every count, and the app SHALL then read the board's workflow again.

#### Scenario: Card in an unknown lane
- **GIVEN** the API answers the page's `GET /api/v1/boards/alpha/cards` with two valid cards in `inbox` and a valid card in `drafted`
- **WHEN** the user opens `/boards/alpha`
- **THEN** lane `Inbox` shows the two cards and count 2, the third card is not shown anywhere
- **AND** the API receives a second `GET /api/v1/boards/alpha/workflow` from the page

### Requirement: Lane names from the workflow
Wherever the app names a lane (lane headers and rails, the lane navigator, the move control, the gate confirmation, blockers and dependency markers, status messages and the card panel's `Lane`), it SHALL use that lane's `name` from the board's workflow.

#### Scenario: Move announced with the lane's name
- **GIVEN** card `<a>` on `docs` is in `drafted`
- **WHEN** the user moves `<a>` to `Open for comment` and the API answers 200
- **THEN** the page's status message contains `<a>` and `Open for comment`

#### Scenario: Blocker named with the lane's name
- **GIVEN** card `<b>` on `docs` is in `open-for-comment`, and card `<c>` on `docs` with `depends_on` `["<b>"]` was moved to `open-for-comment` by `owner` and to `revising` by `dispatcher` through the API
- **WHEN** the user opens `/boards/docs`
- **THEN** `<c>`'s accessible description contains `blocked by <b> in Open for comment`
