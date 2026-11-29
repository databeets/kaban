# web-overview Specification

## Purpose

Gives the owner one page in the web app that shows, across all boards, what waits on him, which agents are working, what waits on the outside, what is stuck and why, and what was recently done, kept current without a reload, and lets him decide on a card there, in the list or in the same card panel as on a board. In the scenarios, board `build` was created with the `factory` example and board `docs` with the `document-review` example of the `board-workflows` spec, board `alpha` has the default workflow, cards are created and moved through the API by an actor the workflow allows, "the overview page" is the app at `/overview`, the live connection is up unless a scenario says otherwise, and "the API answers the next ..." means the checker intercepts that request, as in the other web specs. "Group `<name>`" is the page's region of that name, and "the answer" is the body of `GET /api/v1/overview`.

## Requirements

### Requirement: The overview page
At the path `/overview` the app SHALL show a heading `Overview` and the overview of all boards, read with exactly `GET /api/v1/overview`, without query parameters, and no lanes. It SHALL make the first read once its stream is connected, at once if it already is, and show text containing `Loading` until the first answer.

#### Scenario: Opened by its address
- **GIVEN** boards `build` and `docs` exist and this browser has never opened the app
- **WHEN** the user opens `/overview`
- **THEN** the page shows a heading `Overview` and no lane, and the API receives `GET /api/v1/overview` from the page with no query string

#### Scenario: First read after the stream connects
- **GIVEN** the page's first `GET /api/v1/events/stream` is held without an answer
- **WHEN** the user opens `/overview`
- **THEN** the page shows text containing `Loading` and the API has received no `GET /api/v1/overview`
- **AND** once the stream is allowed to connect, the API receives `GET /api/v1/overview` from the page and the page shows the region `Waiting on me`

#### Scenario: Reload keeps the overview
- **GIVEN** the user is on `/overview`
- **WHEN** the user reloads the page
- **THEN** the page shows the heading `Overview` again and the path is `/overview`

### Requirement: Overview in the top bar
The top bar SHALL have a link named `Overview`, on every board and on the overview page. Activating it SHALL show the overview page at `/overview` and add a history entry. On the overview page the link SHALL be marked as the current page to assistive technology; elsewhere it SHALL NOT be.

#### Scenario: From a board to the overview
- **GIVEN** the user is on `/boards/build`
- **WHEN** the user activates the link `Overview` in the top bar
- **THEN** the path is `/overview`, the page shows the heading `Overview`, and the link `Overview` is marked as the current page
- **AND** going back in the browser history shows board `build` at `/boards/build`

#### Scenario: Not current on a board
- **WHEN** the user opens `/boards/docs`
- **THEN** the top bar has a link named `Overview` that is not marked as the current page

### Requirement: Top bar on the overview page
On the overview page the top bar SHALL show up to three boards: those opened most recently in this browser, topped up with other boards in key order, in key order, with none marked as current, and each with its waiting badge as "Waiting badge" in `web-boards` says. Opening the overview page SHALL NOT change which board `/` opens.

#### Scenario: Recent boards, none current
- **GIVEN** boards `alpha`, `build`, `docs` and `gamma` exist, and this browser opened `/boards/gamma` and then `/boards/docs`
- **WHEN** the user opens `/overview`
- **THEN** the top bar shows exactly the boards `alpha`, `docs` and `gamma`, none marked as current

#### Scenario: Every board shows its badge
- **GIVEN** board `build` has one card in `approve`, and this browser last opened `/boards/build`
- **WHEN** the user opens `/overview`
- **THEN** `build` in the top bar shows a waiting count of 1

#### Scenario: The default board stays a board
- **GIVEN** this browser last opened `/boards/docs` and then `/overview`
- **WHEN** the user opens `/`
- **THEN** the page shows board `docs` and the path is `/boards/docs`

### Requirement: The five groups
The overview page SHALL show the answer's groups in its order as regions with the accessible names `Waiting on me`, `Agents working`, `Waiting on the outside`, `Stuck` and `Recently done`, for the ids `waiting-on-me`, `agents-working`, `waiting-outside`, `stuck` and `recently-done`. Each region SHALL have a heading holding its name and its group's `count`, and a list of its entries in the answer's order.

#### Scenario: Groups in order with their counts
- **GIVEN** cards `<a>` in `approve` and `<v>` in `verify` on `build`, and `<e>` in `open-for-comment` on `docs`
- **WHEN** the user opens `/overview`
- **THEN** the page shows, in this order, regions named `Waiting on me`, `Agents working`, `Waiting on the outside`, `Stuck` and `Recently done`
- **AND** the heading of `Waiting on me` holds `2`, that of `Waiting on the outside` holds `1`, and that of each other region holds `0`

#### Scenario: Entries in the answer's order
- **GIVEN** the API answers the page's `GET /api/v1/overview` with group `waiting-on-me` holding entries for `<v>` and then `<a>`
- **WHEN** the user opens `/overview`
- **THEN** the list of `Waiting on me` holds two items, the first named starting with `<v>` and the second with `<a>`

### Requirement: An entry
Each entry SHALL be a list item whose accessible name starts with the card's full id followed by its title, and SHALL show the card's title, the entry's `board_name` and its `lane_name`, both from the answer. It SHALL show `Question` when the card's `open_questions` is not empty. A name from the server in an entry's text, the text its accessible description is read from included, SHALL be isolated for text direction as "Names isolated for text direction" in `web-board-view` says.

#### Scenario: Board, title and lane
- **GIVEN** board `docs` has the name `Document reviews`, and card `<f>` titled `Storage design review` is in `awaiting-decision` on it
- **WHEN** the user opens `/overview`
- **THEN** `Waiting on me` holds an item whose name starts with `<f>` and contains `Storage design review`, showing `Document reviews` and `Awaiting decision`

#### Scenario: Open question
- **GIVEN** card `<a>` in `approve` on `build` has the open question `c1`, and card `<v>` in `verify` has none
- **WHEN** the user opens `/overview`
- **THEN** the entry of `<a>` shows `Question` and the entry of `<v>` does not

#### Scenario: Lane name isolated in an entry
- **GIVEN** board `rtl` was created with the `document-review` example in which the lane `awaiting-decision` has as its name the code point U+202E (RIGHT-TO-LEFT OVERRIDE) followed by `Gate`, and card `<a>` on it was moved through the API to `open-for-comment` by `owner`, to `revising` by `owner` and to `awaiting-decision` by `dispatcher`
- **WHEN** the user opens `/overview`
- **THEN** in the text of the entry of `<a>` in `Waiting on me`, the element whose text is exactly that name is a `bdi` element or has a computed `unicode-bidi` of `isolate` or `isolate-override`

### Requirement: Times in entries
Every time an entry shows SHALL carry the answer's timestamp as its machine-readable value. Entries in `Waiting on me`, `Waiting on the outside` and `Stuck` SHALL show the entry's `lane_entered`, and entries in `Recently done` SHALL show it as the time the card was done.

#### Scenario: Since when it waits
- **GIVEN** card `<a>` in `approve` on `build`, whose entry in the answer has `lane_entered` `T`
- **WHEN** the user opens `/overview`
- **THEN** the entry of `<a>` in `Waiting on me` shows a time whose machine-readable value is `T`

#### Scenario: When it was done
- **GIVEN** card `<h>` was moved to `decided` on `docs`, and its entry in the answer has `lane_entered` `T`
- **WHEN** the user opens `/overview`
- **THEN** the entry of `<h>` in `Recently done` shows `Done` and a time whose machine-readable value is `T`

### Requirement: Agents working
An entry in `Agents working` SHALL show the run's state as `Claimed` or `Running`, the run's `runner` or, when it is `null`, `No runner`, and a time whose machine-readable value is the run's `started` when set, otherwise its `claimed`.

#### Scenario: A running agent
- **GIVEN** card `<p>` in `propose` on `build` has a claim on which `running` was reported, with `started` `S`
- **WHEN** the user opens `/overview`
- **THEN** the entry of `<p>` in `Agents working` shows `Running`, `planner` and a time whose machine-readable value is `S`

#### Scenario: A claim without a runner
- **GIVEN** card `<p>` in `propose` on `alpha` has a claim with `claimed` `C`, and the lane has no runner
- **WHEN** the user opens `/overview`
- **THEN** the entry of `<p>` shows `Claimed`, `No runner` and a time whose machine-readable value is `C`

### Requirement: Why a card is stuck
An entry SHALL show, for each of its `reasons` in the answer's order, `Run failed` for `run-failed` and `Waiting to be moved` for `outcome-not-moved`, each with a time whose machine-readable value is `card.run.ended`; `Run open too long` for `run-aged`; and `In <lane name> too long` for `lane-aged`. An entry outside `Stuck` whose `reasons` is not empty SHALL also show `Stuck`.

#### Scenario: A failed run
- **GIVEN** card `<r>` in `revising` on `docs` has a claim `r1`, on which `failed` was reported, ending at `E`
- **WHEN** the user opens `/overview`
- **THEN** the entry of `<r>` in `Stuck` shows `Run failed` and a time whose machine-readable value is `E`

#### Scenario: Waiting too long
- **GIVEN** the API answers the page's `GET /api/v1/overview` with card `<a>` of `build`, `lane_name` `Approve`, in both `waiting-on-me` and `stuck`, each entry with `reasons` `["lane-aged"]`
- **WHEN** the user opens `/overview`
- **THEN** the entry of `<a>` in `Stuck` shows `In Approve too long`, and its entry in `Waiting on me` shows `Stuck`

#### Scenario: Both reasons
- **GIVEN** the API answers the page's `GET /api/v1/overview` with one entry in `stuck` for card `<p>` of `build`, `lane_name` `Propose`, with `reasons` `["run-aged", "lane-aged"]`
- **WHEN** the user opens `/overview`
- **THEN** the entry shows `Run open too long` and `In Propose too long`, in that order

#### Scenario: An outcome nobody moved
- **GIVEN** the API answers the page's `GET /api/v1/overview` with one entry in `stuck` for card `<p>` of `build`, `lane_name` `Propose`, with `reasons` `["outcome-not-moved"]` and `card.run` with `state` `"done"` and `ended` `E`
- **WHEN** the user opens `/overview`
- **THEN** the entry shows `Waiting to be moved` and a time whose machine-readable value is `E`, and does not show `Run failed`

### Requirement: Empty and cut groups
A group whose `count` is 0 SHALL show `Nothing here` and no entry. A group whose `count` is larger than the number of its entries SHALL show `<n> more not shown` after its entries, `<n>` being the difference.

#### Scenario: Nothing waits
- **GIVEN** board `build` has cards only in `inbox`
- **WHEN** the user opens `/overview`
- **THEN** each of the five regions shows `Nothing here` and its heading holds `0`

#### Scenario: More than the server sent
- **GIVEN** board `alpha` has 102 cards in `approve`
- **WHEN** the user opens `/overview`
- **THEN** the heading of `Waiting on me` holds `102`, its list holds 100 items, and it shows `2 more not shown`

#### Scenario: No boards at all
- **GIVEN** the server has no boards
- **WHEN** the user opens `/overview`
- **THEN** the page shows the heading `Overview`, each region shows `Nothing here`, and the top bar shows no board

### Requirement: Entries follow the latest answer
The overview page SHALL show exactly the entries of the latest answer it accepted, with nothing kept from earlier answers. An answer whose `last_event` sorts before that of the answer shown SHALL NOT replace it.

#### Scenario: A card leaves the group
- **GIVEN** the user is on `/overview` and `Waiting on me` holds `<a>`, in `approve` on `build`
- **WHEN** a client outside the page moves `<a>` to `implement` with actor `owner`
- **THEN** within two seconds of the API's response, `Waiting on me` holds no item for `<a>`

#### Scenario: An older answer arrives late
- **GIVEN** the user is on `/overview`, and the API answers the page's next `GET /api/v1/overview` 3 seconds late with the overview as it was when the request arrived
- **WHEN** a client moves card `<a>` on `build` from `propose` to `approve` with actor `dispatcher`, and, while that read waits, moves card `<b>` on `build` from `propose` to `approve` too, and the page's later read is answered at once
- **THEN** after the late answer has arrived, `Waiting on me` holds both `<a>` and `<b>`

### Requirement: Read again after events
When the stream delivers a message that carries an `id`, of any kind, one the page knows or not, whose `id` sorts after the shown answer's `last_event`, or any such message while that is `null`, the page SHALL read the overview again (a `stream.ping` message carries no `id` and does not count), so that the change shows within two seconds of the API's response to it. It SHALL run at most one overview read at a time and start no two less than one second apart.

#### Scenario: A run starts on another board
- **GIVEN** the user is on `/overview`, and card `<r>` is in `revising` on `docs` with no run
- **WHEN** a client claims `<r>` with actor `dispatcher`
- **THEN** within two seconds of the API's response, `Agents working` holds `<r>` showing `Claimed` and `writer`

#### Scenario: A burst of events
- **GIVEN** the user is on `/overview`
- **WHEN** a client creates 20 cards on `alpha` one after another without pause and moves each to `approve`
- **THEN** no two `GET /api/v1/overview` from the page start less than one second apart
- **AND** two seconds after the last move, the heading of `Waiting on me` holds `20`

#### Scenario: An event already reflected
- **GIVEN** a client moved card `<a>` on `build` to `approve`, and no change is made after that
- **WHEN** the user opens `/overview`, the page shows `<a>` in `Waiting on me`, and 2 seconds pass
- **THEN** the page has sent exactly one `GET /api/v1/overview`

### Requirement: Read again for aging
While the overview page is visible and the indicator shows `Live`, the page SHALL read the overview again between 60 and 62 seconds after its last read, by the page's own timer. While the page is hidden it SHALL NOT read it on a timer, and it SHALL read it again when the page becomes visible.

#### Scenario: A minute later
- **GIVEN** the user is on `/overview`, the page is visible, and nothing changes on the server
- **WHEN** the page's clock advances by 65 seconds with its timers running
- **THEN** the API has received at least two `GET /api/v1/overview` from the page

#### Scenario: Stuck by time alone
- **GIVEN** board `build2` was created with the `factory` example plus `"aging": {"approve": {"stuck_after": "1m"}}`, and the user is on `/overview` with card `<a>` of `build2` just moved to `approve` and shown in `Waiting on me` without `Stuck`
- **WHEN** 140 seconds pass with no request from outside the page
- **THEN** `Stuck` holds `<a>` showing `In Approve too long`, without a reload of the page

#### Scenario: Hidden page waits
- **GIVEN** the user is on `/overview` and the page is then hidden
- **WHEN** the page's clock advances by 10 minutes while it stays hidden, and the page is then shown again
- **THEN** during the 10 minutes the page sent no `GET /api/v1/overview`, and within two seconds of being shown it sent at least one

### Requirement: Caught up after reconnecting
Each time the stream connects after having been lost, the overview page SHALL read the overview again and show exactly what it answers.

#### Scenario: Move missed while disconnected
- **GIVEN** the user is on `/overview`, `Waiting on me` holds no item for `<a>`, card `<a>` is in `propose` on `build`, and the page's stream connection is cut and held off while the API still answers other requests
- **WHEN** a client moves `<a>` to `approve` with actor `dispatcher`, and the stream is then allowed again
- **THEN** within 15 seconds of the stream being allowed, `Waiting on me` holds `<a>`

### Requirement: Overview read without a usable answer
When the overview read gets no usable answer (the connection fails, no answer arrives within 10 seconds, the answer is 502 or 504, or a success answer's body is not an overview), the page SHALL show text containing `Could not reach the Kaban server` and a control named `Retry` that reads it again. With no answer shown yet, it SHALL show no group; with one shown, it SHALL keep it.

#### Scenario: 502 on the first read
- **GIVEN** the API answers the page's first `GET /api/v1/overview` with 502 and no JSON body, and later ones normally
- **WHEN** the user opens `/overview`
- **THEN** the page shows text containing `Could not reach the Kaban server`, a control named `Retry`, and no region `Waiting on me`
- **AND** when the user activates `Retry`, the API receives another `GET /api/v1/overview` and the page shows the five regions

#### Scenario: Not an overview
- **GIVEN** the API answers every `GET /api/v1/overview` from the page with 200 and `{"boards": []}`
- **WHEN** the user opens `/overview`
- **THEN** the page shows text containing `Could not reach the Kaban server` and a control named `Retry`, and no region `Waiting on me`

### Requirement: Refused overview read
When the overview read is refused with any other non-success status, the page SHALL show the API's `error` text, or the status when there is none, and a control named `Retry`, and SHALL NOT say that the Kaban server cannot be reached. It SHALL read again on `Retry` and when the stream next connects.

#### Scenario: Read refused with 500
- **GIVEN** the API answers the page's first `GET /api/v1/overview` with 500 and `{"error": "store failed"}`, and later ones normally
- **WHEN** the user opens `/overview`
- **THEN** the page shows text containing `store failed` and a control named `Retry`, and neither `Cannot reach the Kaban server` nor `Could not reach the Kaban server`
- **AND** when the user activates `Retry`, the page shows the five regions and no longer shows `store failed`

#### Scenario: A server without the overview
- **GIVEN** the API answers every `GET /api/v1/overview` from the page with 404 and `{"error": "not found"}`
- **WHEN** the user opens `/overview`
- **THEN** the page shows text containing `not found` and a control named `Retry`

### Requirement: Lost stream on the overview page
While the stream is lost, the overview page SHALL show the connection indicator, the out-of-date banner and the announcements of `web-live-updates`, SHALL keep the last answer shown, and SHALL disable every decision button.

#### Scenario: Server stops
- **GIVEN** the user is on `/overview`, `Waiting on me` holds `<a>`, and the indicator shows `Live`
- **WHEN** the Kaban server is stopped
- **THEN** within five seconds the page shows a banner containing `may be out of date`, `Waiting on me` still holds `<a>`, and every decision button of `<a>` is disabled

### Requirement: Decision buttons
Each entry in `Waiting on me` SHALL have one button for each lane the card's board's workflow allows the app as a target for that card (`web-board-workflow`, "Moves the page offers", with the card's `lane` and `previous_lane` from the entry), in the workflow's order, with the lane's name as its text and the accessible name `Move <id> to <lane name>`. An entry with no allowed target SHALL show `No moves allowed` instead.

#### Scenario: Out of Approve
- **GIVEN** card `<a>` is in `approve` on `build`
- **WHEN** the user opens `/overview`
- **THEN** the entry of `<a>` has exactly the buttons `Move <a> to Propose`, `Move <a> to Implement` and `Move <a> to Archive`, in that order

#### Scenario: Out of Awaiting decision
- **GIVEN** card `<f>` is in `awaiting-decision` on `docs`
- **WHEN** the user opens `/overview`
- **THEN** the entry of `<f>` has exactly the buttons `Move <f> to Open for comment`, `Move <f> to Revising` and `Move <f> to Decided`, in that order

#### Scenario: The way back from Needs input
- **GIVEN** card `<n>` on `build` was moved to `propose` by `owner` and to `needs-input` by `dispatcher`
- **WHEN** the user opens `/overview`
- **THEN** the entry of `<n>` has exactly the buttons `Move <n> to Propose` and `Move <n> to Archive`

#### Scenario: No move for the app
- **GIVEN** board `docs3` was created with the `document-review` example in which `actors` is `{"owner": ["desk"], "dispatcher": ["dispatcher"]}`, and card `<f>` on it is in `awaiting-decision`
- **WHEN** the user opens `/overview`
- **THEN** the entry of `<f>` shows `No moves allowed` and has no button whose name starts with `Move <f>`

#### Scenario: Only waiting on me has buttons
- **GIVEN** card `<e>` is in `open-for-comment` on `docs`
- **WHEN** the user opens `/overview`
- **THEN** the entry of `<e>` in `Waiting on the outside` has no button whose name starts with `Move <e>`

### Requirement: Workflows for the decisions
The page SHALL read the workflow of each board that has an entry in `Waiting on me` with `GET /api/v1/boards/<key>/workflow`, and again when the stream delivers that board's `workflow.replaced` event or a decision on it is refused with 403 or 409. Until it holds a board's workflow, that board's entries SHALL show no decision button.

#### Scenario: Buttons wait for the workflow
- **GIVEN** card `<a>` is in `approve` on `build`, and the API holds every `GET /api/v1/boards/build/workflow` from the page without answering
- **WHEN** the user opens `/overview`
- **THEN** `Waiting on me` holds `<a>` with no button whose name starts with `Move <a>`
- **AND** once the API answers that read normally, the entry shows `Move <a> to Implement` within two seconds

#### Scenario: Workflow replaced
- **GIVEN** the user is on `/overview` and card `<f>` in `awaiting-decision` on `docs` shows the button `Move <f> to Decided`
- **WHEN** a client replaces the workflow of `docs` with the `document-review` example in which the lane `decided` has the name `Closed`
- **THEN** within two seconds of the API's response, the entry of `<f>` shows the button `Move <f> to Closed` and no button `Move <f> to Decided`

### Requirement: Deciding from the list
Activating a decision button SHALL move the card as the board's move control does (`web-card-moves`), including the gate confirmation with its decision names and its rules while disconnected or when the card changes, and SHALL send `POST /api/v1/boards/<key>/cards/<id>/move` with `{"lane": <slug>, "actor": "owner", "revision": <the entry's card.revision>}`.

#### Scenario: Approve from the overview
- **GIVEN** card `<a>` is in `approve` on `build` at revision 3
- **WHEN** the user opens `/overview`, activates `Move <a> to Implement`, and activates `Approve` in the confirmation
- **THEN** the page showed a confirmation containing `<a>`, `Approve` and `Implement` before sending anything
- **AND** the API received exactly one `POST /api/v1/boards/build/cards/<a>/move` with body `{"lane": "implement", "actor": "owner", "revision": 3}` (key order aside), answered 200

#### Scenario: Cancelled
- **GIVEN** the user is on `/overview` and card `<v>` in `verify` on `build` shows `Move <v> to Archive`
- **WHEN** the user activates it and then `Cancel`
- **THEN** the confirmation closes, the API received no move request, and `Waiting on me` still holds `<v>`

#### Scenario: Sending back from Needs input asks nothing
- **GIVEN** card `<n>` on `build` was moved to `propose` by `owner` and to `needs-input` by `dispatcher`
- **WHEN** the user opens `/overview` and activates `Move <n> to Propose`
- **THEN** no confirmation is shown and the API receives the move with `"lane": "propose"` at once

#### Scenario: The card changed while confirming
- **GIVEN** the user is on `/overview` with the confirmation for `Move <a> to Implement` open, `<a>` being in `approve` on `build`
- **WHEN** a client outside the page moves `<a>` to `propose` with actor `owner`
- **THEN** within two seconds the confirmation is closed, a notice containing `<a>` and `not sent` is shown, and the page sends no move request for `<a>`

### Requirement: A blocked card's decision
When a decision would move a card with open dependencies into a lane of kind `agent`, its confirmation SHALL say, as the board's confirmation does, that the card will wait in `Blocked` in that lane until its open dependencies reach a done lane, naming each open dependency's id.

#### Scenario: A blocked card's confirmation
- **GIVEN** card `<d>` is in `inbox` on `build`, and card `<a>`, which depends on `<d>`, is in `approve` on `build`
- **WHEN** the user opens `/overview` and activates `Move <a> to Implement`
- **THEN** the confirmation contains `<a>`, `Approve`, `Implement`, `Blocked` and `<d>`, and the API has received no move request

### Requirement: After a decision
After a decision succeeds, the page SHALL announce it as `web-card-moves` "Move announced" says, read the overview again at once, and show the card's new state within two seconds of the API's response. While a card's decision waits for its answer, that card's decision buttons SHALL be disabled. After its move has succeeded, they SHALL stay disabled until an overview answer arrives in which the card's `revision` or `lane` differs from the entry's, or the entry is gone.

#### Scenario: The entry follows
- **GIVEN** card `<f>` is in `awaiting-decision` on `docs`
- **WHEN** the user opens `/overview`, activates `Move <f> to Decided`, confirms with `Move`, and the API answers 200
- **THEN** within two seconds `Waiting on me` holds no item for `<f>`, `Recently done` holds `<f>`, and the page's status region holds an entry containing `<f>` and `Decided`

#### Scenario: Slow answer
- **GIVEN** card `<n>` on `build` is in `needs-input` with `previous_lane` `propose`, and the API takes 3 seconds to answer the next move
- **WHEN** the user opens `/overview` and activates `Move <n> to Propose`
- **THEN** while the move waits, `Move <n> to Archive` is disabled

#### Scenario: Disabled until the list shows the move
- **GIVEN** card `<n>` on `build` is in `needs-input` with `previous_lane` `propose`, and the API holds the page's next `GET /api/v1/overview` after the decision
- **WHEN** the user opens `/overview`, activates `Move <n> to Propose`, the move is answered 200, and the held read is then released
- **THEN** while the read is held, `Move <n> to Archive` is disabled, and once it is released `Waiting on me` holds no item for `<n>`

### Requirement: Focus when an entry goes away
The page SHALL move keyboard focus only when the element that had it was itself removed while it had it, never when focus was elsewhere or on the page body. When a decision or a change removes the focused entry from its group, focus SHALL go to the next entry of that group, or the previous one if it was the last, or to that group's heading if the group is now empty. Closing the panel keeps its own rule.

#### Scenario: Focus to the next entry
- **GIVEN** `Waiting on me` holds, in order, `<a>`, `<b>` and `<c>`, all in `verify` on `build`, and keyboard focus is on the entry of `<a>`
- **WHEN** the user, by keyboard alone, moves with Tab to `Move <a> to Archive`, presses Enter, presses Enter on the confirmation's `Accept`, and the move succeeds
- **THEN** within two seconds `Waiting on me` holds `<b>` and `<c>` only, and keyboard focus is on the entry of `<b>`

#### Scenario: Focus to the group's heading
- **GIVEN** `Waiting on me` holds only `<v>`, in `verify` on `build`, and keyboard focus is on the entry of `<v>`
- **WHEN** the user, by keyboard alone, moves with Tab to `Move <v> to Archive`, presses Enter, presses Enter on the confirmation's `Accept`, and the move succeeds
- **THEN** within two seconds `Waiting on me` shows `Nothing here` and keyboard focus is on its heading

#### Scenario: Focus elsewhere stays
- **GIVEN** `Waiting on me` holds `<a>`, in `approve` on `build`, and keyboard focus is on the page body
- **WHEN** a client outside the page moves `<a>` to `implement` with actor `owner`
- **THEN** within two seconds `Waiting on me` holds no item for `<a>`, and keyboard focus is still on the page body

### Requirement: Refused decision
When the API refuses a decision with any status other than a success, 502 or 504, the page SHALL show a notice containing the card's id and the API's `error` text when there is one, and read the overview again; for 403 and 409 it SHALL also read that board's workflow again, and for 403 and 421 show the address advice of `web-app-shell`. A decision without a usable answer SHALL show a notice containing the card's id and `Could not reach the Kaban server`.

#### Scenario: The card moved on
- **GIVEN** card `<a>` is in `approve` on `build`, and the API answers the next move with 409 and `{"error": "the card is at revision 4, not the revision sent", "card": <the card>}`
- **WHEN** the user opens `/overview`, activates `Move <a> to Implement` and confirms with `Approve`
- **THEN** the page shows a notice containing `<a>` and `not the revision sent`
- **AND** the API then receives `GET /api/v1/overview` and `GET /api/v1/boards/build/workflow` from the page

#### Scenario: No answer
- **GIVEN** card `<n>` on `build` is in `needs-input` with `previous_lane` `propose`, and the next move is answered with 502 and no JSON body
- **WHEN** the user opens `/overview` and activates `Move <n> to Propose`
- **THEN** the page shows a notice containing `<n>` and `Could not reach the Kaban server`, and `Waiting on me` still holds `<n>`

### Requirement: Open a card from the overview
Clicking an entry anywhere except on its decision buttons, or pressing Enter while the entry has keyboard focus, SHALL open the card panel for that card over the overview page, with the path `/overview/boards/<key>/cards/<id>` and a new history entry.

#### Scenario: Click opens the panel
- **GIVEN** the user is on `/overview` and `Waiting on me` holds `<f>`, titled `Storage design review`, on `docs`
- **WHEN** the user clicks the title of `<f>`
- **THEN** a dialog whose accessible name starts with `<f>` and contains `Storage design review` is shown, the path is `/overview/boards/docs/cards/<f>`, and the heading `Overview` is still shown behind it

#### Scenario: Enter opens the panel
- **GIVEN** the user is on `/overview` and the entry of `<a>` has keyboard focus
- **WHEN** the user presses Enter
- **THEN** a dialog whose accessible name starts with `<a>` is shown

#### Scenario: A decision button does not open the panel
- **GIVEN** the user is on `/overview` and the entry of `<a>` in `approve` on `build` is shown
- **WHEN** the user clicks `Move <a> to Implement`
- **THEN** the gate confirmation is shown and no dialog for `<a>` is shown

### Requirement: The panel's address over the overview
Opening or reloading `/overview/boards/<key>/cards/<id>` SHALL show the overview page with the panel open for card `<id>` of board `<key>`. When board `<key>` does not exist, the page SHALL show the overview page, text containing `Board <key> not found`, and no dialog.

#### Scenario: Reload keeps the panel
- **GIVEN** the panel for `<a>` of `build` is open over the overview page
- **WHEN** the user reloads the page
- **THEN** the page shows the heading `Overview` and a dialog whose accessible name starts with `<a>`

#### Scenario: Opened by its address
- **GIVEN** this browser has never opened the app and card `<a>` exists on `build`
- **WHEN** the user opens `/overview/boards/build/cards/<a>`
- **THEN** the page shows the heading `Overview` behind a dialog whose accessible name starts with `<a>`, and the API receives `GET /api/v1/boards/build/cards/<a>`

#### Scenario: Unknown board in the address
- **GIVEN** no board `nosuch` exists
- **WHEN** the user opens `/overview/boards/nosuch/cards/task-0001`
- **THEN** the page shows the heading `Overview`, text containing `Board nosuch not found`, and no dialog

### Requirement: Closing the panel over the overview
Closing the panel over the overview page, with `Close`, Escape or going back in the history, SHALL follow `web-card-panel` ("Close the panel", "Closing with unsaved changes asks first", "Back closes the panel"), with `/overview` in place of `/boards/<key>`. Focus SHALL then return to the card's first entry in the page's order if the page shows one, and otherwise to the heading `Overview`.

#### Scenario: Escape returns to the entry
- **GIVEN** the user opened the panel for `<a>` from its entry in `Waiting on me` with Enter
- **WHEN** the user presses Escape
- **THEN** the dialog is gone, the path is `/overview`, and the entry of `<a>` has keyboard focus

#### Scenario: Back closes the panel
- **GIVEN** the user is on `/overview` and opened the panel for `<a>` with a click
- **WHEN** the user goes back in the browser history
- **THEN** no dialog is shown and the path is `/overview`

#### Scenario: The entry moved to another group
- **GIVEN** the user opened the panel for `<f>` in `awaiting-decision` on `docs` from the overview page
- **WHEN** the user moves `<f>` to `Decided` from the panel's move control, confirms with `Move`, and then activates `Close`
- **THEN** the path is `/overview` and keyboard focus is on the entry of `<f>` in `Recently done`

#### Scenario: The entry is gone
- **GIVEN** the user opened the panel for `<a>` in `approve` on `build` from the overview page
- **WHEN** the user moves `<a>` to `Implement` from the panel's move control, confirms with `Approve`, and then activates `Close`
- **THEN** the path is `/overview`, no entry of `<a>` is shown, and keyboard focus is on the heading `Overview`

### Requirement: The panel works as on its board
Over the overview page, the card panel SHALL behave as `web-card-panel`, `web-card-comments` and `web-board-workflow` say, with "the board" and "the shown board" meaning the card's own board: the page SHALL read that board's cards and workflow when the panel opens, and follow that board's events while it is open.

#### Scenario: Edit and save
- **GIVEN** the panel for `<a>` of `build` at revision 2 is open over the overview page and has loaded
- **WHEN** the user replaces `Goal` with `g2` and activates `Save`
- **THEN** the API receives `PATCH /api/v1/boards/build/cards/<a>` with body `{"revision": 2, "actor": "owner", "goal": "g2"}` (key order aside)

#### Scenario: The board's moves in the panel
- **GIVEN** the panel for `<f>` in `awaiting-decision` on `docs` is open over the overview page
- **WHEN** the user opens `Move <f>` in the panel
- **THEN** it offers exactly `Open for comment`, `Revising` and `Decided`, and the API has received `GET /api/v1/boards/docs/workflow` and `GET /api/v1/boards/docs/cards` from the page

#### Scenario: Answer and send back
- **GIVEN** card `<n>` on `build` was moved to `propose` by `owner`, got the question `c1`, and was moved to `needs-input` by `dispatcher`, and the user opened its panel from the overview page
- **WHEN** the user activates `Answer c1`, types `Use files.`, and activates `Send answer and send back to Propose`
- **THEN** the API receives the answer to `c1` and then a move of `<n>` with `"lane": "propose"`, both answered with success
- **AND** within two seconds of the move's answer, `Waiting on me` behind the dialog holds no item for `<n>`

### Requirement: The overview follows the panel
After a save, a move, a comment or an answer made in the panel over the overview page succeeds, the page SHALL read the overview again at once, so the entries behind the panel show the new state within two seconds of the API's response.

#### Scenario: Title saved in the panel
- **GIVEN** the panel for `<a>` of `build` is open over the overview page
- **WHEN** the user replaces `Title` with `Renamed` and activates `Save`, and the API answers 200
- **THEN** within two seconds the entry of `<a>` behind the dialog shows `Renamed`

### Requirement: The overview by keyboard alone
Every entry, decision button and `Retry` of the overview page SHALL be reachable with Tab and operable by keyboard alone, in the order the page shows them.

#### Scenario: Decide by keyboard
- **GIVEN** card `<v>` is in `verify` on `build` and the user is on `/overview` with keyboard focus on the link `Overview`
- **WHEN** the user, using only the keyboard, moves with Tab to `Move <v> to Archive`, presses Enter, and presses Enter on the confirmation's `Accept`
- **THEN** the API receives the move of `<v>` with `"lane": "archive"`, and within two seconds `Recently done` holds `<v>`
