# Spec Delta

## Purpose

Keeps the shown board current without reloading: changes made by agents, scripts or another window appear within seconds and are marked, the user can always see whether the live connection is up, writes wait while it is down, and after any interruption the page catches up with what the server holds.

## ADDED Requirements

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
A card moved or created by a change from elsewhere SHALL be marked `updated` for two minutes; the app's own moves and creates SHALL NOT be marked.

#### Scenario: Marker on a change from elsewhere
- **GIVEN** the user is on `/boards/alpha` with the live connection up
- **WHEN** a client outside the page moves card `<a>` to `verify`
- **THEN** within two seconds `<a>` in `Verify` is marked `updated`
- **AND** after two more minutes on the page's clock, it is no longer marked

#### Scenario: Own move is not marked
- **GIVEN** the user is on `/boards/alpha` with the live connection up
- **WHEN** the user moves card `<a>` from `Inbox` to `Propose` and the move succeeds
- **THEN** two seconds later `<a>` is not marked `updated`

### Requirement: Connection indicator
The page SHALL always show the state of the live connection: `Live` while the stream is connected, `Reconnecting` for the first 10 seconds after it is lost, and `Offline` after that until it is back.

#### Scenario: Connected
- **GIVEN** the Kaban server is running
- **WHEN** the user opens `/boards/alpha`
- **THEN** within two seconds the connection indicator shows `Live`

#### Scenario: Server stops
- **GIVEN** the user is on `/boards/alpha` and the indicator shows `Live`
- **WHEN** the Kaban server is stopped
- **THEN** within five seconds the indicator shows `Reconnecting`
- **AND** 15 seconds after the stop it shows `Offline`, and the cards last shown stay on the page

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

### Requirement: Writes disabled while disconnected
While the stream is not connected, the app SHALL NOT start a card move or a card create: cards SHALL NOT be draggable, move controls and `Add card` SHALL be disabled, and `New card` and the `N` key SHALL NOT open the composer. Text already typed in an open composer SHALL be kept.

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

### Requirement: Reconnect by itself
While a board is shown and after losing its stream, for any reason including an error answer, the app SHALL try again by itself, waiting at most 10 seconds between attempts and never giving up, without the user reloading the page.

#### Scenario: Server comes back
- **GIVEN** the indicator shows `Offline` because the Kaban server was stopped
- **WHEN** the server is started again on the same data directory
- **THEN** within 15 seconds the indicator shows `Live`, with no reload of the page

### Requirement: Catch up after reconnecting
Each time the stream connects after having been lost, the app SHALL re-read the board list and the cards of every board, and show exactly what the API lists, since events sent while disconnected are not delivered again.

#### Scenario: Move missed while disconnected
- **GIVEN** the user is on `/boards/alpha`, card `<a>` is shown in `Inbox`, and the page's stream connection is cut and held off while the API still answers other requests
- **WHEN** a client moves `<a>` to `verify` through the API, and the page's stream is then allowed to connect again
- **THEN** within 15 seconds of the stream being allowed, the indicator shows `Live`, the API has received a `GET /api/v1/boards/alpha/cards` after the reconnect, and the page shows `<a>` in lane `Verify`

#### Scenario: Card created while disconnected
- **GIVEN** the page's stream connection for `/boards/alpha` is cut and held off
- **WHEN** a client creates a card titled `Missed it` on `alpha`, and the stream is then allowed again
- **THEN** within 15 seconds of the stream being allowed, lane `Inbox` shows `Missed it`

### Requirement: Board gone from the stream's view
When reconnecting finds that the shown board is no longer listed by `GET /api/v1/boards`, the app SHALL stop reconnecting and show `Board <key> not found` as for an unknown board.

#### Scenario: Board no longer listed
- **GIVEN** the user is on `/boards/alpha`, the stream connection is cut, and the next `GET /api/v1/boards` answers without `alpha`
- **WHEN** the page tries to reconnect
- **THEN** the page shows `Board alpha not found` and no lanes
