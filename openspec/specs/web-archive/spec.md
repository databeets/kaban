# web-archive Specification

## Purpose

Keeps finished work out of the way without losing it: Archive takes little room as a rail that opens on demand, accepts dropped cards while closed, and shows only recently archived cards unless the user asks for older ones.

## Requirements

### Requirement: Archive rail
Every lane of kind `done` SHALL show its `<recent>/<total>` count (see `web-board-view`), and one whose display hint is `rail` SHALL be shown as a rail (see `web-lane-rails`), closed when the page loads. Opening it SHALL show its cards as a lane; a close control whose accessible name contains its visible text SHALL close it again.

Illustration only, not normative: [Archive opened](../../../../../design/board-mockup/archive-open-compact-light-1440.png).

#### Scenario: Rail starts closed
- **GIVEN** board `alpha` has three cards in `archive`
- **WHEN** the user opens `/boards/alpha`
- **THEN** the Archive rail shows `Archive` and `3/3`, and none of the three cards is shown

#### Scenario: Open and close the rail
- **GIVEN** the Archive rail of `/boards/alpha` is closed and holds card `<d>`, archived today
- **WHEN** the user activates the rail
- **THEN** card `<d>` is shown in the open Archive lane
- **AND** when the user activates its close control, `<d>` is no longer shown and the rail shows `1/1`

#### Scenario: Close control named by its text
- **GIVEN** the Archive rail of `/boards/alpha` is open
- **WHEN** the accessibility tree is read
- **THEN** the control that closes the rail has an accessible name that contains the control's visible text

#### Scenario: Decided rail of a document review board
- **GIVEN** board `docs` (see `web-board-workflow`) has two cards in `decided`, updated today
- **WHEN** the user opens `/boards/docs`
- **THEN** the last lane is a closed rail showing `Decided` and `2/2`, and neither card is shown

### Requirement: Drop on the closed rail
Dropping a card on the closed rail of a lane of kind `done` SHALL move it there like a drop on any lane, when the workflow allows that move, without opening the rail.

#### Scenario: Drop on the rail
- **GIVEN** card `<a>` is in `Implement` and the Archive rail is closed with `0/0`
- **WHEN** the user drags `<a>` onto the Archive rail
- **THEN** the API receives a move of `<a>` with body `{"lane": "archive", "actor": "owner"}`
- **AND** `<a>` is no longer shown in `Implement`, the rail stays closed, and it shows `1/1`

### Requirement: Older archived cards hidden
In every open lane of kind `done`, cards whose `updated` time is more than seven days before the page's current time SHALL be hidden by default. A control named `Show <n> older than a week` SHALL show them and then be named `Hide <n> older than a week`, which hides them again (`<n>` is their number). Shown, they SHALL follow the lane's other cards, newest first. They SHALL be hidden whenever the page loads. Nothing is deleted.

#### Scenario: Old card hidden by default
- **GIVEN** card `<d1>` reached `archive` today and card `<d2>` reached `archive`, and the page's clock reads eight days after `<d2>`'s `updated`
- **WHEN** the user opens the Archive rail
- **THEN** `<d1>` is shown, `<d2>` is not, and a control named `Show 1 older than a week` is shown
- **AND** the Archive count reads `1/2`

#### Scenario: Show older cards
- **GIVEN** the open Archive lane shows `<d1>` and hides `<d2>` as older than a week
- **WHEN** the user activates `Show 1 older than a week`
- **THEN** the Archive lane lists `<d1>` and then `<d2>`
- **AND** when the user activates `Hide 1 older than a week`, `<d2>` is hidden

#### Scenario: Older cards follow the recent ones, newest first
- **GIVEN** the API answers the page's `GET /api/v1/boards/alpha/cards` with `task-0001`, `task-0002` and `task-0003` in `archive`, whose `updated` are eight days, nine days and one hour before the page's clock
- **WHEN** the user opens the Archive rail and activates `Show 2 older than a week`
- **THEN** the Archive lane lists `task-0003`, `task-0001`, `task-0002`, in that order

#### Scenario: Hiding deletes nothing
- **GIVEN** the open Archive lane hides `<d2>` as older than a week
- **WHEN** a client sends `GET /api/v1/boards/<board>/cards?lane=archive`
- **THEN** the response contains `<d2>`

#### Scenario: Old decided card hidden
- **GIVEN** on board `docs`, card `<d>` is in `decided`, and the page's clock reads eight days after `<d>`'s `updated`
- **WHEN** the user opens the `Decided` rail
- **THEN** `<d>` is not shown, a control named `Show 1 older than a week` is shown, and the rail's count reads `0/1`

### Requirement: Age is re-checked while open
The page SHALL re-check which cards in lanes of kind `done` are older than a week at least once a minute, so a card that passes the one-week mark while the page is open is hidden without a reload.

#### Scenario: Card ages out while the page is open
- **GIVEN** the open Archive lane shows card `<d>` whose `updated` is six days, 23 hours and 59 minutes before the page's clock, and older cards are hidden
- **WHEN** two minutes pass on the page's clock
- **THEN** `<d>` is no longer shown, a control named `Show 1 older than a week` is shown, and the Archive count reads `0/1`

### Requirement: Done lanes newest first
Every lane of kind `done`, open rail or column, SHALL list its cards by their `updated` time, most recent first, and cards with the same `updated` by card number, highest first. A move into the lane and an edit of a card set `updated` (see `cards`), so the card last moved in or edited is listed first. Board `docs` is as in `web-board-workflow`.

#### Scenario: Archive lists the last archived card first
- **GIVEN** on board `alpha`, cards `task-0002`, `task-0003` and `task-0001` were moved to `archive` through the API in that order, each at least one second after the one before
- **WHEN** the user opens `/boards/alpha` and activates the Archive rail
- **THEN** the open Archive lane lists `task-0001`, `task-0003`, `task-0002`, in that order

#### Scenario: A card edited after it was archived comes first
- **GIVEN** on board `alpha`, card `task-0001` and then card `task-0002` were moved to `archive` through the API, and then `task-0001` was edited through the API with `"title": "Edited"`, each step at least one second after the one before
- **WHEN** the user opens `/boards/alpha` and activates the Archive rail
- **THEN** the open Archive lane lists `task-0001`, `task-0002`, in that order

#### Scenario: Same time, highest card number first
- **GIVEN** the API answers the page's `GET /api/v1/boards/alpha/cards` with `task-0001` and `task-0002` in `archive`, both with the same `updated`, one hour before the page's clock
- **WHEN** the user opens the Archive rail
- **THEN** the open Archive lane lists `task-0002`, `task-0001`, in that order

#### Scenario: Decided lists the last decided card first
- **GIVEN** on board `docs`, cards `<e1>`, `<e2>` and `<e3>`, in ascending card number, were moved to `decided` through the API in the order `<e2>`, `<e3>`, `<e1>`, each at least one second after the one before
- **WHEN** the user opens `/boards/docs` and activates the `Decided` rail
- **THEN** the open `Decided` lane lists `<e1>`, `<e3>`, `<e2>`, in that order

#### Scenario: A done lane shown as a column
- **GIVEN** board `cols` was created with the workflow whose `start` is `todo`, whose lanes are `todo` named `To do` of kind `queue` and `done` named `Done` of kind `done` with display `column`, whose one transition is from `"*"` to `"*"` by `owner`, and whose `actors` are those of the default workflow (`owner` is an owner)
- **AND** its cards `<f1>`, `<f2>` and `<f3>`, in ascending card number, were moved to `done` through the API with actor `owner` in the order `<f2>`, `<f3>`, `<f1>`, each at least one second after the one before
- **WHEN** the user opens `/boards/cols`
- **THEN** lane `Done` lists `<f1>`, `<f3>`, `<f2>`, in that order

### Requirement: A card being moved into a done lane
While the page's own move of a card into a lane of kind `done` waits for the API's answer, the page SHALL list that card first in that lane, and it SHALL stay first when the answer arrives.

#### Scenario: Dropped card listed first while the move waits
- **GIVEN** on `/boards/alpha` the Archive rail is open and lists card `<d1>`, archived today and at least one second ago, card `<a>` is in `Needs input`, and the API takes 3 seconds to answer the next move
- **WHEN** the user drags `<a>` onto the open Archive lane
- **THEN** while the move is waiting, the Archive lane lists `<a>`, `<d1>`, in that order
- **AND** after the 200 answer, it still lists `<a>`, `<d1>`, in that order

### Requirement: Order follows changes
When a card arrives in a lane of kind `done`, or a card in such a lane is edited, whether from elsewhere or in the page, the page SHALL show the lane in its new order, without a reload, within two seconds of the API's response.

#### Scenario: A card archived elsewhere comes first
- **GIVEN** the user is on `/boards/alpha` with the live connection up, the Archive rail is open and lists card `<d1>`, archived today, and card `<a>` is in `Inbox`
- **WHEN** at least one second after `<d1>` was archived, a client outside the page moves `<a>` to `archive` through the API
- **THEN** within two seconds of the API's response, the Archive lane lists `<a>`, `<d1>`, in that order

#### Scenario: A card edited elsewhere comes first
- **GIVEN** the user is on `/boards/alpha` with the live connection up, and the open Archive lane lists `<d2>`, `<d1>`
- **WHEN** at least one second after `<d2>` was archived, a client outside the page edits `<d1>` through the API with `"title": "Edited"`
- **THEN** within two seconds of the API's response, the Archive lane lists `<d1>`, `<d2>`, in that order

#### Scenario: A card edited in the page comes first
- **GIVEN** the user is on `/boards/alpha` with the live connection up, and the open Archive lane lists `<d2>`, `<d1>`
- **WHEN** at least one second after `<d2>` was archived, the user opens the card panel for `<d1>`, changes `Title`, saves, the API answers 200, and the user closes the panel
- **THEN** the Archive lane lists `<d1>`, `<d2>`, in that order

### Requirement: Keyboard order in a done lane
Moving keyboard focus forward with Tab SHALL reach the cards of a lane of kind `done` in the order the lane lists them, without first leaving the lane, the older cards included while they are shown. After a move with the keyboard into an open lane of kind `done`, the moved card SHALL be listed first and hold keyboard focus (see `web-card-moves`, "Move with the keyboard").

#### Scenario: Tab follows the shown order
- **GIVEN** the open Archive lane on `/boards/alpha` lists `task-0001`, `task-0003`, `task-0002`, in that order
- **WHEN** the user focuses `task-0001` and presses Tab until a card has keyboard focus again, and then once more until a card has keyboard focus again
- **THEN** the first card to receive keyboard focus is `task-0003`, and the second is `task-0002`

#### Scenario: Tab reaches the shown older cards after the recent ones
- **GIVEN** the open Archive lane on `/boards/alpha` lists `<d1>`, archived today, and the user has activated `Show 1 older than a week`, so it lists `<d1>` and then `<d2>`
- **WHEN** the user focuses `<d1>` and presses Tab until a card has keyboard focus again
- **THEN** that card is `<d2>`

#### Scenario: Keyboard move into the open Archive
- **GIVEN** on `/boards/alpha` the Archive rail is open and lists card `<d1>`, archived today and at least one second ago, and card `<a>` in `Needs input` has keyboard focus
- **WHEN** the user presses Shift and the right arrow key
- **THEN** after the 200 answer the Archive lane lists `<a>`, `<d1>`, in that order, and `<a>` has keyboard focus
- **AND** when the user presses Tab until a card has keyboard focus again, that card is `<d1>`

### Requirement: Focus kept when a done lane is re-ordered
A card in a lane of kind `done` that holds keyboard focus SHALL keep it when the lane's order changes because of a change to another card.

#### Scenario: Focused card keeps focus when another card moves above it
- **GIVEN** the user is on `/boards/alpha` with the live connection up, the open Archive lane lists `<d2>`, `<d1>`, and `<d2>` has keyboard focus
- **WHEN** at least one second after `<d2>` was archived, a client outside the page edits `<d1>` through the API with `"title": "Edited"`
- **THEN** within two seconds of the API's response, the Archive lane lists `<d1>`, `<d2>`, in that order, and `<d2>` still has keyboard focus

### Requirement: The API's order is unchanged
The newest-first order SHALL exist on the page only. The API SHALL keep listing the cards of a lane of kind `done` by ascending card number, as "List cards" in `cards` says.

#### Scenario: The API still lists by card number
- **GIVEN** the open Archive lane on `/boards/alpha` lists `task-0002`, `task-0001`, in that order
- **WHEN** a client sends `GET /api/v1/boards/alpha/cards?lane=archive`
- **THEN** the response's `cards` lists `task-0001` and then `task-0002`
