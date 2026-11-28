# Spec Delta

## MODIFIED Requirements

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
