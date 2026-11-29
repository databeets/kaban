# web-live-updates Specification

## Purpose

Keeps the shown board current without reloading: changes made by agents, scripts or another window appear within seconds and are marked, the user can always see whether the live connection is up, writes wait while it is down, and after any interruption the page catches up with what the server holds.

## Requirements

### Requirement: One stream for all boards
While the board list is loaded, the app SHALL hold exactly one connection to `GET /api/v1/events/stream`, without a board filter, so that it hears changes on every board; switching boards SHALL NOT open another connection.

#### Scenario: Stream without a filter
- **GIVEN** boards `alpha` and `beta` exist
- **WHEN** the user opens `/boards/alpha`
- **THEN** the API receives `GET /api/v1/events/stream` from the page, with no `board` parameter

#### Scenario: Switching boards keeps the stream
- **GIVEN** the user is on `/boards/alpha` with the live connection up
- **WHEN** the user activates board `beta` in the top bar
- **THEN** the page still holds the same single stream connection and the API receives no new `GET /api/v1/events/stream`

### Requirement: Moves made elsewhere
When the stream delivers a `card.moved` event for a card on the page, the app SHALL show that card in the event's lane within two seconds of the API's response to the move, with lane counts updated. An event older than what the page already shows for that card, by `revision`, SHALL change nothing.

#### Scenario: Move through the API appears
- **GIVEN** the user is on `/boards/alpha`, the live connection is up, and card `<a>` is shown in `Inbox`
- **WHEN** a client outside the page moves `<a>` to `propose` through the API
- **THEN** within two seconds of the API's response, the page shows `<a>` in lane `Propose` and not in `Inbox`, and both counts have changed by one

#### Scenario: Several moves in a row
- **GIVEN** the user is on `/boards/alpha` with the live connection up and card `<a>` in `Inbox`
- **WHEN** a client moves `<a>` to `propose`, then to `approve`, then to `implement`, each after the previous response
- **THEN** within two seconds of the last response, the page shows `<a>` in `Implement` only

#### Scenario: Own move is not applied twice
- **GIVEN** the user is on `/boards/alpha` with the live connection up
- **WHEN** the user drags card `<a>` from `Inbox` to `Propose` and the move succeeds
- **THEN** two seconds later `<a>` is shown exactly once, in `Propose`, and lane `Propose`'s count went up by exactly one

### Requirement: Cards created elsewhere
When the stream delivers an event for a card of the shown board that the page does not show, the app SHALL re-read the board's cards and show the new card, with its title and fields, within two seconds of the API's response to the create.

#### Scenario: Card created through the API appears
- **GIVEN** the user is on `/boards/alpha` with the live connection up
- **WHEN** a client outside the page creates a card titled `From an agent` on `alpha` through the API
- **THEN** within two seconds of the API's response, lane `Inbox` shows that card's id and the title `From an agent`, exactly once

#### Scenario: Cards on other boards do not appear
- **GIVEN** the user is on `/boards/alpha` with the live connection up
- **WHEN** a client creates a card titled `Beta only` on board `beta`
- **THEN** two seconds later the page does not show `Beta only`

### Requirement: Changed cards are marked
A card moved or created by a change from elsewhere SHALL be marked `updated` for exactly two minutes from when the mark was set, not until a later periodic check, and a system clock stepping backwards SHALL NOT end or hide the mark early. The app's own moves and creates SHALL NOT be marked.

#### Scenario: Marker on a change from elsewhere
- **GIVEN** the user is on `/boards/alpha` with the live connection up
- **WHEN** a client outside the page moves card `<a>` to `verify`
- **THEN** within two seconds `<a>` in `Verify` is marked `updated`
- **AND** after two more minutes on the page's clock, it is no longer marked

#### Scenario: Own move is not marked
- **GIVEN** the user is on `/boards/alpha` with the live connection up
- **WHEN** the user moves card `<a>` from `Inbox` to `Propose` and the move succeeds
- **THEN** two seconds later `<a>` is not marked `updated`

#### Scenario: Marker ends at two minutes
- **GIVEN** card `<a>` was just marked `updated` by a change from elsewhere
- **WHEN** time passes on the page's clock
- **THEN** `<a>` is still marked after 1 minute 55 seconds and no longer marked after 2 minutes 5 seconds

#### Scenario: Clock stepping back
- **GIVEN** card `<a>` was just marked `updated` by a change from elsewhere
- **WHEN** the page's system clock is set back by one hour
- **THEN** `<a>` is still marked `updated`, and the mark ends two minutes after it was set

### Requirement: Connection indicator
The page SHALL always show the state of the live connection: `Connecting` until the stream first connects, `Live` while it is connected, `Reconnecting` for the first 10 seconds after it is lost, and `Offline` after that until it is back.

#### Scenario: Connected
- **GIVEN** the Kaban server is running
- **WHEN** the user opens `/boards/alpha`
- **THEN** within two seconds the connection indicator shows `Live`

#### Scenario: Server stops
- **GIVEN** the user is on `/boards/alpha` and the indicator shows `Live`
- **WHEN** the Kaban server is stopped
- **THEN** within five seconds the indicator shows `Reconnecting`
- **AND** 15 seconds after the stop it shows `Offline`, and the cards last shown stay on the page

#### Scenario: Connecting at start
- **GIVEN** the page's first `GET /api/v1/events/stream` is held without an answer
- **WHEN** the user opens `/boards/alpha`
- **THEN** the indicator shows `Connecting` and activating `New card` opens no composer
- **AND** once the stream is allowed to connect, the indicator shows `Live` and `New card` opens the composer

### Requirement: Out-of-date banner
From the moment the stream is lost until it is back, the page SHALL show a banner containing `may be out of date` and a control named `Retry now`, which tries to connect at once.

Illustration only, not normative: [the offline banner](../../../../../design/board-mockup/offline-compact-dark-900.png).

#### Scenario: Banner while disconnected
- **GIVEN** the user is on `/boards/alpha` and the indicator shows `Live`
- **WHEN** the Kaban server is stopped
- **THEN** within five seconds the page shows a banner containing `may be out of date` and a control `Retry now`

#### Scenario: Retry now
- **GIVEN** the banner is shown because the server was stopped, and the server has since been started again
- **WHEN** the user activates `Retry now`
- **THEN** within two seconds the indicator shows `Live` and the banner is gone

### Requirement: Connection changes announced
When the stream is lost, the out-of-date banner SHALL be exposed to assistive technology as an alert, and the status region SHALL get an entry about it; when the stream is back, the status region SHALL get another entry. Both entries SHALL contain the word `connection`.

#### Scenario: Loss and return announced
- **GIVEN** the user is on `/boards/alpha` and the indicator shows `Live`
- **WHEN** the Kaban server is stopped and, 20 seconds later, started again
- **THEN** within five seconds of the stop an alert containing `may be out of date` is exposed and the status region gets an entry containing `connection`
- **AND** within 15 seconds of the start the status region gets a further entry containing `connection`

### Requirement: Writes disabled while disconnected
While the stream is not connected, including before it first connects, the app SHALL NOT start a card move or a card create: cards SHALL NOT be draggable, move controls and `Add card` SHALL be disabled, and `New card` and the `N` key SHALL NOT open the composer. Text already typed in an open composer SHALL be kept.

#### Scenario: Drag refused while offline
- **GIVEN** the banner is shown on `/boards/alpha` and card `<a>` is in `Inbox`
- **WHEN** the user tries to drag `<a>` onto lane `Propose`
- **THEN** `<a>` stays in `Inbox` and the API receives no move request

#### Scenario: Move control disabled while offline
- **GIVEN** the banner is shown on `/boards/alpha`
- **WHEN** the user focuses a card
- **THEN** its move control is disabled

#### Scenario: New card unavailable while offline
- **GIVEN** the banner is shown on `/boards/alpha` and the composer is closed
- **WHEN** the user activates `New card`, and then presses `N` with focus on a card
- **THEN** no composer opens

#### Scenario: Composer kept but not sent
- **GIVEN** the composer is open with title `Half typed` and the server is then stopped
- **WHEN** the banner appears and the user presses Enter in `Title`
- **THEN** the API receives no card create, the composer still shows `Half typed`, and `Add card` is disabled
- **AND** after the connection is back, `Add card` is enabled and still sends `Half typed`

### Requirement: A list read never loses newer facts
When a read of a board's cards completes, a card that was created, moved or changed in the page after that read started SHALL keep its newer state and SHALL NOT be removed, even if the answer lacks it. The same SHALL hold for the waiting counts of other boards.

#### Scenario: Stale list after the app's own changes
- **GIVEN** the API answers each of the page's card-list reads 3 seconds late, with the cards as they were when the read was requested, and card `<a>` is in `Inbox`
- **WHEN** a client outside the page creates a card on `alpha` (starting a re-read), and while that read waits the user adds a card titled `Mine` and moves `<a>` to `Propose`, both succeeding
- **THEN** after the late answer has arrived, the page still shows `Mine` in `Inbox` and `<a>` in `Propose`

#### Scenario: Stale list after a change from elsewhere
- **GIVEN** the API answers each of the page's card-list reads 3 seconds late, with the cards as they were when the read was requested, and `beta` shows no waiting count
- **WHEN** the page's stream is cut and allowed again (starting a re-read of every board), and while that read waits a client moves a `beta` card to `approve`
- **THEN** after the late answers have arrived, `beta` shows a waiting count of 1

### Requirement: Events for an unknown board
Events naming a board the page does not know SHALL lead to reading the board list and that board's cards with at most one read of each running and at most one waiting, however many such events arrive.

#### Scenario: Burst of events for a new board
- **GIVEN** the user is on `/boards/alpha` with the live connection up, and a client then creates board `zeta` through the API
- **WHEN** the client creates 20 cards on `zeta`, one after another without pause
- **THEN** from the first create until two seconds after the last, the page sends at most two `GET /api/v1/boards` and at most two `GET /api/v1/boards/zeta/cards`
- **AND** `More` then lists `zeta`

### Requirement: Fresh stream after sleep or return
While the indicator shows `Live`, the app SHALL open a fresh stream and re-read the board list and every board's cards when the page becomes visible again, when the browser reports it is back online, or, while the page is visible, when its own timer notices a gap of more than about 20 seconds (the machine slept). While the page is hidden, a timer gap alone SHALL NOT reopen the stream or re-read.

#### Scenario: Page visible again
- **GIVEN** the user is on `/boards/alpha` with the indicator showing `Live`
- **WHEN** the page is hidden and then shown again
- **THEN** the API receives a new `GET /api/v1/events/stream` and a `GET /api/v1/boards/alpha/cards` from the page

#### Scenario: Back online
- **GIVEN** the user is on `/boards/alpha` with the indicator showing `Live`
- **WHEN** the browser goes offline and then online again
- **THEN** the API receives a new `GET /api/v1/events/stream` and a `GET /api/v1/boards/alpha/cards` from the page

#### Scenario: Timer gap after sleep
- **GIVEN** the user is on `/boards/alpha`, the page is visible and the indicator shows `Live`
- **WHEN** the page's clock jumps forward by 30 seconds at once, without its timers running in between
- **THEN** the API receives a new `GET /api/v1/events/stream` and a `GET /api/v1/boards/alpha/cards` from the page

#### Scenario: Hidden page does not reopen on timer gaps
- **GIVEN** the user is on `/boards/alpha` with the indicator showing `Live`, and the page is then hidden
- **WHEN** the page's clock is advanced by 10 minutes while it stays hidden
- **THEN** during those 10 minutes the page sends no new `GET /api/v1/events/stream` and no card-list or board-list read
- **AND** when the page is shown again, it sends one new `GET /api/v1/events/stream` and re-reads `alpha`'s cards

### Requirement: Reconnect by itself
While a board is shown and after losing its stream, for any reason including an error answer, the app SHALL try again by itself, waiting at most 10 seconds between attempts and never giving up, without the user reloading the page.

#### Scenario: Server comes back
- **GIVEN** the indicator shows `Offline` because the Kaban server was stopped
- **WHEN** the server is started again on the same data directory
- **THEN** within 15 seconds the indicator shows `Live`, with no reload of the page

### Requirement: Catch up after reconnecting
Each time the stream connects after having been lost, the app SHALL re-read the board list, and the workflow and the cards of every board, and show exactly what the API lists, since events sent while disconnected are not delivered again.

#### Scenario: Move missed while disconnected
- **GIVEN** the user is on `/boards/alpha`, card `<a>` is shown in `Inbox`, and the page's stream connection is cut and held off while the API still answers other requests
- **WHEN** a client moves `<a>` to `verify` through the API, and the page's stream is then allowed to connect again
- **THEN** within 15 seconds of the stream being allowed, the indicator shows `Live`, the API has received a `GET /api/v1/boards/alpha/cards` after the reconnect, and the page shows `<a>` in lane `Verify`

#### Scenario: Card created while disconnected
- **GIVEN** the page's stream connection for `/boards/alpha` is cut and held off
- **WHEN** a client creates a card titled `Missed it` on `alpha`, and the stream is then allowed again
- **THEN** within 15 seconds of the stream being allowed, lane `Inbox` shows `Missed it`

#### Scenario: Workflow replaced while disconnected
- **GIVEN** the user is on `/boards/alpha` and the page's stream connection is cut and held off while the API still answers other requests
- **WHEN** a client replaces the workflow of `alpha` with the `factory` example of the `board-workflows` spec, and the page's stream is then allowed to connect again
- **THEN** within 15 seconds of the stream being allowed, the API has received a `GET /api/v1/boards/alpha/workflow` after the reconnect, and the page shows a rail named `Backlog` before lane `Inbox`

### Requirement: Board gone from the stream's view
When reconnecting finds that the shown board is no longer listed by `GET /api/v1/boards`, the app SHALL stop reconnecting and show `Board <key> not found` as for an unknown board; when the list has no boards at all, it SHALL show `No boards yet` instead.

#### Scenario: Board no longer listed
- **GIVEN** the user is on `/boards/alpha`, the stream connection is cut, and the next `GET /api/v1/boards` answers without `alpha`
- **WHEN** the page tries to reconnect
- **THEN** the page shows `Board alpha not found` and no lanes

#### Scenario: Last board gone
- **GIVEN** the user is on `/boards/alpha`, the only board, the stream connection is cut, and the next `GET /api/v1/boards` answers `{"boards": []}`
- **WHEN** the page tries to reconnect
- **THEN** the page shows `No boards yet` and the create-board form, does not show `Board alpha not found`, and shows no lanes

### Requirement: Edits made elsewhere
When the stream delivers a `card.updated` event for a card on the shown board with a higher revision than the page shows, the app SHALL read that card and show its new title and fields on its tile within two seconds of the API's response to the edit, marked `updated` as in "Changed cards are marked". The app's own saves SHALL NOT be marked.

#### Scenario: Title edited through the API
- **GIVEN** the user is on `/boards/alpha` with the live connection up, and card `<a>` titled `Old` is shown in `Inbox`
- **WHEN** a client outside the page edits `<a>` through the API with `"title": "New"`
- **THEN** within two seconds of the API's response, `<a>` in `Inbox` shows the title `New`, does not show `Old`, and is marked `updated`

#### Scenario: Only the edited card is read
- **GIVEN** the user is on `/boards/alpha` with the live connection up
- **WHEN** a client outside the page edits card `<a>`'s goal through the API
- **THEN** the API receives `GET /api/v1/boards/alpha/cards/<a>` from the page, and no `GET /api/v1/boards/alpha/cards` caused by that event

#### Scenario: Own save is not marked
- **GIVEN** the user is on `/boards/alpha` with the live connection up and the card panel for `<a>` open
- **WHEN** the user changes `Title` and saves, the API answers 200, and the user closes the panel
- **THEN** two seconds later `<a>` shows the new title and is not marked `updated`

#### Scenario: Edits on another board do not show
- **GIVEN** the user is on `/boards/alpha` with the live connection up, and card `<b>` on board `beta` is titled `Beta card`
- **WHEN** a client edits `<b>` through the API with `"title": "Beta edited"`
- **THEN** two seconds later the page shows neither `Beta card` nor `Beta edited`, and `beta`'s waiting count is unchanged

### Requirement: Silent stream counts as lost
While the page is visible and the indicator shows `Live`, once a `stream.ping` has arrived on the current connection, when 15 seconds pass without any message on it (a `stream.ping` or any event the page listens for), the app SHALL treat the stream as lost within 5 more seconds: close that connection, show the lost state as this spec states for a lost stream, reconnect by itself and catch up after reconnecting.

#### Scenario: Pings keep the page live
- **GIVEN** the Kaban server is running and the user is on `/boards/alpha` with the indicator showing `Live`
- **WHEN** 60 seconds pass with no change on the server and the page visible
- **THEN** the indicator shows `Live` throughout, no banner containing `may be out of date` is shown, and the API has received no further `GET /api/v1/events/stream` from the page

#### Scenario: Stream goes silent without closing
- **GIVEN** the user is on `/boards/alpha` with the indicator showing `Live`, and the page's stream connection runs through a relay that, after forwarding a `stream.ping` message at moment T, forwards nothing more on that connection and keeps it open
- **WHEN** time passes with the page visible
- **THEN** the indicator shows `Live` throughout the 14 seconds after T
- **AND** by 21 seconds after T (the 20 seconds of the rule and one second for the page to draw) it shows `Reconnecting` and the page shows a banner containing `may be out of date` and a control `Retry now`

#### Scenario: Silent connection is closed
- **GIVEN** the page's stream connection went silent at moment T as in "Stream goes silent without closing"
- **WHEN** the page shows `Reconnecting`
- **THEN** by 22 seconds after T the page has closed that connection, as seen by the relay, and holds at most one open stream connection at any time

#### Scenario: Recovery after a silent stream
- **GIVEN** the page shows `Reconnecting` because its stream went silent, and the relay now forwards new stream connections normally
- **WHEN** the page reconnects by itself, without the user acting
- **THEN** within 15 seconds of `Reconnecting` being shown, the API has received a new `GET /api/v1/events/stream` and after it a `GET /api/v1/boards/alpha/cards` from the page, the indicator shows `Live`, and the banner is gone

#### Scenario: Move made while the stream was silent
- **GIVEN** the user is on `/boards/alpha`, card `<a>` is shown in `Inbox`, and the page's stream has gone silent as in "Stream goes silent without closing"
- **WHEN** a client moves `<a>` to `verify` through the API 5 seconds after T, and the relay forwards new stream connections normally from then on
- **THEN** within 40 seconds of T the indicator shows `Live` and the page shows `<a>` in lane `Verify`

#### Scenario: Writes stop when the silence is noticed
- **GIVEN** the page shows `Reconnecting` because its stream went silent, and card `<a>` is in `Inbox`
- **WHEN** the user focuses `<a>` and then activates `New card`
- **THEN** `<a>`'s move control is disabled and no composer opens

### Requirement: A server that sends no pings is not judged by silence
On a stream connection on which no `stream.ping` has arrived, silence SHALL NOT make the app treat the stream as lost: against a server that sends no pings the page behaves as it did before pings existed, and never reconnects merely because the stream is quiet.

#### Scenario: Server without pings
- **GIVEN** the page's stream connection runs through a relay that forwards the opening comment and every event but drops every `stream.ping` message, and the user is on `/boards/alpha` with the indicator showing `Live`
- **WHEN** 60 seconds pass with no change on the server and the page visible
- **THEN** the indicator shows `Live` throughout, no banner containing `may be out of date` is shown, and the API has received no further `GET /api/v1/events/stream` from the page

### Requirement: Hidden page does not judge silence
While the page is hidden, a silent stream SHALL NOT make the app treat the stream as lost, close it or open another. When the page becomes visible again, the app SHALL open a fresh stream and re-read as "Fresh stream after sleep or return" states.

#### Scenario: Silence while hidden
- **GIVEN** the user is on `/boards/alpha` with the indicator showing `Live`, the page is then hidden, and its stream connection goes silent at moment T as in "Stream goes silent without closing"
- **WHEN** 40 seconds pass after T while the page stays hidden
- **THEN** during those 40 seconds the page closes no stream connection and sends no new `GET /api/v1/events/stream`
- **AND** when the page is shown again, the API receives a new `GET /api/v1/events/stream` and a `GET /api/v1/boards/alpha/cards` from the page within 5 seconds

### Requirement: Comments made elsewhere
When the stream delivers a `card.commented` event for a card of the shown board, the page SHALL set that card's open questions from the event's `open_questions` and show or remove its `Question` marker within two seconds of the API's response, without reading the card or the card list. It SHALL NOT mark the card `updated`.

#### Scenario: Question asked elsewhere
- **GIVEN** the user is on `/boards/alpha` and card `<a>` has no comments
- **WHEN** a client adds a question to `<a>` through the API
- **THEN** within two seconds of the API's response `<a>` shows `Question`, and `<a>` is not marked `updated`
- **AND** from the API's response until one second after `Question` is shown, the page sent no `GET` of `<a>` and no `GET /api/v1/boards/alpha/cards`

#### Scenario: Question answered elsewhere
- **GIVEN** the user is on `/boards/alpha` and card `<a>` shows `Question` for its open question `c1`
- **WHEN** a client answers `c1` through the API
- **THEN** within two seconds of the API's response `<a>` no longer shows `Question`

### Requirement: Comment keys follow the highest count
A card's `comment_count` only grows. Whenever the page replaces a card it holds (from a list read, a card read, the answer to a move or a save, or an event), it SHALL take `comment_count` and `open_questions` together from whichever of the two has the higher `comment_count`, and on a tie from the one that arrived last, so that an older read can never remove a `Question` marker.

#### Scenario: Card read older than the question
- **GIVEN** the user is on `/boards/alpha`, card `<a>` has no comments, and the checker passes the page's next `GET /api/v1/boards/alpha/cards/<a>` to the server and holds the server's answer
- **WHEN** the user opens the panel for `<a>`, a client then adds a question to `<a>` through the API, and once the page has received that question's `card.commented` event the checker releases the held answer
- **THEN** two seconds after the release, `<a>` on the board shows `Question` and the panel shows `Open question` for `c1`

#### Scenario: Reconnect with a question and a move
- **GIVEN** the user is on `/boards/alpha`, card `<a>` is in `Inbox` with no comments, and the page's stream connection is cut and held off while the API still answers other requests
- **WHEN** the stream is allowed to connect again, the checker passes the page's next `GET /api/v1/boards/alpha/cards` to the server and holds the server's answer, a client then adds a question to `<a>` and moves `<a>` to `propose` through the API, and once the page has received both events the checker releases the held answer
- **THEN** two seconds after the release, `<a>` is shown in `Propose` and shows `Question`

### Requirement: Comment events for other boards
A `card.commented` event for a board other than the shown one, or for a card the page does not hold, SHALL change nothing on the shown board.

#### Scenario: Question on another board
- **GIVEN** the user is on `/boards/alpha` and board `beta` has card `<b>`
- **WHEN** a client adds a question to `<b>` through the API
- **THEN** two seconds later no card on `/boards/alpha` shows `Question`

#### Scenario: Question on a card the page does not hold
- **GIVEN** cards `<a>` and `<b>` exist on `alpha`, the API answers every read of `GET /api/v1/boards/alpha/cards` by the page with `<a>` only, and the user is on `/boards/alpha`
- **WHEN** a client adds a question to `<b>` through the API
- **THEN** two seconds later the board shows no card `<b>` and no card shows `Question`

### Requirement: Run changes made elsewhere
When the stream delivers a `run.changed` event for a card the page shows on a board, the app SHALL read that card and show its run marker as the card now is within two seconds of the API's response to the change. The card SHALL NOT be marked `updated` for it.

#### Scenario: A claim appears
- **GIVEN** the user is on `/boards/alpha` with the live connection up, and card `<p>` is shown in `Propose` with no run marker
- **WHEN** a client outside the page claims `<p>` with actor `dispatcher`
- **THEN** within two seconds of the API's response, `<p>` shows `Claimed`, is not marked `updated`, and the API has received `GET /api/v1/boards/alpha/cards/<p>` from the page and no `GET /api/v1/boards/alpha/cards` caused by that event

#### Scenario: The run starts and ends
- **GIVEN** the user is on `/boards/alpha` with the live connection up, and card `<p>` in `Propose` shows `Claimed`
- **WHEN** a client reports `running` on its run, and then reports `done`
- **THEN** within two seconds of the first report's response `<p>` shows `Running`, and within two seconds of the second it shows `Waiting to be moved` and neither `Running` nor `Claimed`

#### Scenario: A failure appears
- **GIVEN** the user is on `/boards/alpha` with the live connection up, and card `<p>` in `Propose` shows `Running`
- **WHEN** a client outside the page reports `failed` on its run with actor `owner`
- **THEN** within two seconds of the API's response, `<p>` shows `Run failed` and not `Running`

#### Scenario: A move ends the run
- **GIVEN** the user is on `/boards/alpha` with the live connection up, and card `<p>` in `Propose` shows `Running`
- **WHEN** a client outside the page moves `<p>` to `inbox` with actor `owner`
- **THEN** within two seconds of the API's response, `<p>` is in `Inbox` and shows none of `Running`, `Claimed`, `Run failed` and `Waiting to be moved`

#### Scenario: Runs on another board
- **GIVEN** the user is on `/boards/alpha` with the live connection up, and card `<b>` on board `beta` is in `propose`
- **WHEN** a client claims `<b>`
- **THEN** the page sends no `GET /api/v1/boards/beta/cards/<b>` and no `GET /api/v1/boards/alpha/cards` caused by that event

### Requirement: Shown board deleted elsewhere
When the stream delivers a `board.deleted` event for the shown board, other than through the page's own delete, the app SHALL within two seconds close the card panel and any open dialog or confirmation without sending, show `Board <key> not found` and no lanes (`No boards yet` instead when no board is left), drop the board from the top bar, and announce `Board <key> was deleted.`

#### Scenario: Deleted through the API
- **GIVEN** boards `alpha` and `beta` exist and the user is on `/boards/alpha` with the live connection up
- **WHEN** a client deletes `alpha` through the API
- **THEN** within two seconds of the API's response the page shows `Board alpha not found` and no lanes, the top bar shows `beta` and not `alpha`, and the status region holds an entry containing `Board alpha was deleted.`

#### Scenario: An open card panel closes
- **GIVEN** boards `alpha` and `beta` exist and the user is on `/boards/alpha/cards/<a>` with the card panel open and `Goal` changed
- **WHEN** a client deletes `alpha` through the API
- **THEN** within two seconds of the API's response no card panel is shown, the page shows `Board alpha not found`, and the API has received no `PATCH` from the page

#### Scenario: Last board deleted elsewhere
- **GIVEN** `alpha` is the only board and the user is on `/boards/alpha` with the live connection up
- **WHEN** a client deletes `alpha` through the API
- **THEN** within two seconds of the API's response the page shows `No boards yet` and the create-board form, does not show `Board alpha not found`, and shows no lanes

### Requirement: Another board deleted elsewhere
When the stream delivers a `board.deleted` event for a board that is not shown, the app SHALL within two seconds drop it from the top bar and `More`, filling the top bar by "Boards in the top bar", and SHALL show no waiting count for it.

#### Scenario: Deleted board leaves the top bar
- **GIVEN** boards `alpha`, `beta`, `gamma` and `delta` exist, the top bar shows `alpha`, `beta` and `gamma`, `beta` shows a waiting count of 1, and the user is on `/boards/alpha` with the live connection up
- **WHEN** a client deletes `beta` through the API
- **THEN** within two seconds of the API's response the top bar shows exactly `alpha`, `delta` and `gamma`, and `More`, when opened, does not list `beta`

### Requirement: A late answer never brings a deleted board back
Once the page has learned that a board was deleted, by its `board.deleted` event or by its own delete, an answer to a read of the board list or of that board's cards that was started before then SHALL NOT add the board or its cards again.

#### Scenario: A held board list lists the deleted board
- **GIVEN** boards `alpha`, `beta`, `gamma` and `delta` exist, the user is on `/boards/alpha` with the live connection up, and `More` lists `delta`
- **WHEN** the page's stream is cut and allowed again, the API holds the page's next `GET /api/v1/boards`, a client deletes `delta` through the API, the page shows `More` without `delta`, and the held answer, which lists `delta`, is then released
- **THEN** two seconds after the release, `More`, when opened, does not list `delta`

### Requirement: A deleted board's key used again
After a `board.deleted` event, the app SHALL keep nothing of that board: a board later created with the same key SHALL be shown with its own name, cards and workflow only.

#### Scenario: Same key, new board
- **GIVEN** the user is on `/boards/alpha` with the live connection up, and board `beta` holds a card titled `Old card`
- **WHEN** a client deletes `beta` through the API, creates board `beta` again with name `Beta again`, and creates a card titled `New card` on it, and the user then opens `More` and chooses `Beta again`
- **THEN** the path is `/boards/beta`, the page shows `New card` and does not show `Old card`
