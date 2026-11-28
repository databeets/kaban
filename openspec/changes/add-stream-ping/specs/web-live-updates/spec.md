# Spec Delta

## ADDED Requirements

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
