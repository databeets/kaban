# web-app-shell Specification

## Purpose

Defines where the web app runs and what it may reach: it is served from the same loopback address as the Kaban API, talks only to that API in the form the API accepts, loads nothing from any other origin, and tells the user when the server cannot be reached or refuses the address, so it works the same in a browser and in an offline WebView.

## Requirements

### Requirement: Same address as the API
The app SHALL send every API request to paths under `/api/v1/` on the origin it was loaded from, with no host or port of its own configuration.

#### Scenario: Board list is read from its own origin
- **GIVEN** a Kaban server with board `alpha`
- **WHEN** the user opens the app's address `/`
- **THEN** the API receives `GET /api/v1/boards` from the page, on the same origin as the page

### Requirement: Writes are JSON
Every POST and PATCH the app sends SHALL carry the header `Content-Type: application/json` (a `charset` parameter is allowed) and a JSON object body. A POST SHALL leave out optional fields that are not set rather than sending them as `null`; a PATCH SHALL name only the fields it changes, with `null` for a field it clears.

#### Scenario: Move request headers
- **GIVEN** card `<a>` is in `Inbox` on `/boards/alpha`
- **WHEN** the user moves `<a>` to `Propose`
- **THEN** the move request reaching the API has a `Content-Type` whose media type is `application/json`
- **AND** the API answers 200

#### Scenario: Card create without optional fields
- **GIVEN** the user is on `/boards/alpha`
- **WHEN** the user adds a card with only the title `Plain`
- **THEN** the create request has a `Content-Type` whose media type is `application/json` and its body has exactly the keys `title` and `actor`

#### Scenario: Edit request headers
- **GIVEN** the card panel for card `<a>` on `/boards/alpha` has loaded
- **WHEN** the user changes `Goal` and activates `Save`
- **THEN** the `PATCH` request reaching the API has a `Content-Type` whose media type is `application/json`, and its body is a JSON object with the keys `revision`, `actor` and `goal` only
- **AND** the API answers 200

### Requirement: Nothing loaded from elsewhere
The app SHALL load every script, style sheet, font, image and icon from its own origin, and SHALL make no request to any other origin at any time, including for analytics, error reporting, fonts or update checks.

#### Scenario: Works with other origins blocked
- **GIVEN** the browser refuses every request to an origin other than the app's own
- **WHEN** the user opens a board with cards, moves a card and adds a card
- **THEN** the board, the move and the new card all show as in the other specs
- **AND** the browser records no request to another origin, attempted or completed

### Requirement: Works under the content security policy
The app SHALL work fully when its page and files are served with `Content-Security-Policy: default-src 'self'; img-src 'self' data:; font-src 'self' data:; object-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'` and `X-Content-Type-Options: nosniff`, and SHALL cause no violation of that policy.

#### Scenario: Whole flow with the policy applied
- **GIVEN** the app is served with that policy and `nosniff` header
- **WHEN** the user opens a board, adds a card with every composer field (opening `More fields`), drags a card from `Inbox` to `Propose`, moves a card out of `Approve` and confirms, opens and closes the Archive rail, switches to `Comfortable` and `Dark`, and opens `More`
- **THEN** each step behaves as in the other specs
- **AND** the browser reports no content security policy violation for the page

#### Scenario: Card panel with the policy applied
- **GIVEN** the app is served with that policy and `nosniff` header, and card `<a>` on `alpha` has a `body` of 5,000 lines
- **WHEN** the user opens the card panel for `<a>`, scrolls `Text` to its end, changes `Title` and `Text`, presses Enter in `Title`, moves `<a>` from the panel, and closes the panel with Escape
- **THEN** each step behaves as in `web-card-panel`, the page is not reloaded or navigated by the save
- **AND** the browser reports no content security policy violation for the page

#### Scenario: No inline code in the page
- **WHEN** a client sends `GET /` to the app's address
- **THEN** the HTML contains no `script` element without a `src` attribute, no `style` element, no `style` attribute, no attribute whose name starts with `on`, and no `base` element

#### Scenario: Adding a card does not submit a form
- **GIVEN** the app is served with that policy and the composer is open on `/boards/alpha`
- **WHEN** the user types `Inline check` into `Title` and presses Enter
- **THEN** the card is added, the page is not reloaded or navigated, and the browser reports no `form-action` violation

### Requirement: Icon
The page SHALL declare a favicon served from its own origin.

#### Scenario: Favicon from the app's origin
- **WHEN** the user opens `/`
- **THEN** the page's icon link points to a file on the app's own origin, and that file answers 200 with an image content type

### Requirement: Server unreachable at start
When the app cannot read the board list because the server does not answer or answers with something other than a board list, it SHALL show a message that the Kaban server cannot be reached and a retry control, and SHALL show no lanes.

#### Scenario: Server down when the app opens
- **GIVEN** the app is served but requests to `/api/v1/` fail because the Kaban server is not running
- **WHEN** the user opens `/`
- **THEN** the page shows text containing `Cannot reach the Kaban server` and a control named `Retry`
- **AND** no lane is shown

#### Scenario: Retry after the server comes back
- **GIVEN** the page shows `Cannot reach the Kaban server` and the Kaban server has since been started with board `alpha`
- **WHEN** the user activates `Retry`
- **THEN** the page shows board `alpha` with its lanes

### Requirement: Refused card read
When a read of a board's cards is answered with a refusal (any non-success other than 502 or 504), the app SHALL show the server's `error` text, or the status when there is none, as a refusal, and SHALL NOT say that the Kaban server cannot be reached. The refusal SHALL stay shown only until a later read of that board's cards succeeds (such as the read when the stream connects, or a retry), which then shows the board.

#### Scenario: Card read refused with 500
- **GIVEN** board `alpha` exists, the API answers the page's first `GET /api/v1/boards/alpha/cards` with 500 and `{"error": "store failed"}`, and answers later reads normally
- **WHEN** the user opens `/boards/alpha`
- **THEN** the page shows text containing `store failed`, possibly only briefly
- **AND** at no point does the page show `Cannot reach the Kaban server` or `Could not reach the Kaban server`
- **AND** once a later read of `alpha`'s cards has succeeded, the page shows `alpha`'s lanes and no longer shows `store failed`

#### Scenario: Every card read refused
- **GIVEN** board `alpha` exists and the API answers every `GET /api/v1/boards/alpha/cards` from the page with 500 and `{"error": "store failed"}`
- **WHEN** the user opens `/boards/alpha`
- **THEN** the page shows text containing `store failed`, and still shows it 5 seconds later
- **AND** the page shows neither `Cannot reach the Kaban server` nor `Could not reach the Kaban server`

### Requirement: Address refused by the server
When the API answers 421 or 403 to any request, the app SHALL show text telling the user to open Kaban at `http://127.0.0.1:<port>` or `http://localhost:<port>`, with the port of the address the page was loaded from.

#### Scenario: Host refused
- **GIVEN** the page was loaded from port 4173 and the API answers `GET /api/v1/boards` with 421 and `{"error": "host not allowed"}`
- **WHEN** the user opens `/`
- **THEN** the page shows text containing `http://127.0.0.1:4173` and `http://localhost:4173`
- **AND** no lane is shown

#### Scenario: Write refused for its origin
- **GIVEN** card `<a>` is in `Inbox` on `/boards/alpha` and the API answers the next move with 403 and `{"error": "origin not allowed"}`
- **WHEN** the user moves `<a>` to `Propose`
- **THEN** `<a>` is shown in `Inbox` again and the page shows text containing `http://127.0.0.1:` and `http://localhost:`

### Requirement: No blocking dialogs
The app SHALL NOT use the browser's built-in alert, confirm or prompt dialogs, or open new windows; all messages and confirmations SHALL appear within the page.

#### Scenario: Refusal shows in the page
- **GIVEN** a board is shown and the API answers the next move with 400 and `{"error": "lane: invalid"}`
- **WHEN** the user moves a card out of `Inbox`
- **THEN** the message appears in the page and no browser dialog opens

#### Scenario: Gate confirmation is in the page
- **GIVEN** a card is in `Approve`
- **WHEN** the user drags it to `Implement`
- **THEN** the confirmation appears in the page and no browser dialog opens

### Requirement: Status announcements
Each status announcement (completed moves, new cards, saved edits, unblocked cards, connection changes) SHALL be added to the page's polite status region as an entry of its own and stay there for about 15 seconds, so that a later announcement never replaces an earlier one before it has been read.

#### Scenario: Two announcements at the same moment
- **GIVEN** card `<c>` in `implement` is blocked only by `<a>`, which is in `verify`
- **WHEN** the user moves `<a>` to `Archive`, confirms with `Accept`, and the move succeeds
- **THEN** the status region holds, at the same time, an entry containing `<c>` and `unblocked` and an entry containing `<a>` and `Archive`
- **AND** both entries are still there 10 seconds later

#### Scenario: Entries leave after a while
- **GIVEN** the user moved a card to `Propose` and the status region holds an entry about it
- **WHEN** 20 seconds pass
- **THEN** that entry is no longer in the status region

#### Scenario: Saved edit announced while the panel is open
- **GIVEN** the card panel for `<a>` is open and the user changed `Goal`
- **WHEN** the user activates `Save` and the API answers 200
- **THEN** the page's status region, read while the panel is still open, holds an entry containing `<a>` and `saved`

### Requirement: Notices region
The notices SHALL be inside a region exposed to assistive technology with an accessible name containing `Notices`.

#### Scenario: Named notices region
- **GIVEN** the page shows a notice about a refused move
- **WHEN** the accessibility tree is read
- **THEN** the notice is inside a region whose name contains `Notices`

### Requirement: Page not found
An address outside `/api/` that is neither `/`, `/index.html`, `/boards/<key>`, `/boards/<key>/cards/<id>`, `/overview` nor `/overview/boards/<key>/cards/<id>` SHALL show text containing `Page not found` and no lanes.

#### Scenario: Unknown page address
- **GIVEN** board `alpha` exists
- **WHEN** the user opens `/settings`
- **THEN** the page shows `Page not found` and no lane is shown

#### Scenario: Unknown address under a board
- **GIVEN** board `alpha` exists
- **WHEN** the user opens `/boards/alpha/settings`
- **THEN** the page shows `Page not found` and no lane is shown

#### Scenario: The overview is a page of the app
- **GIVEN** board `alpha` exists
- **WHEN** the user opens `/overview`, and then `/overview/boards/alpha/cards/task-0001`
- **THEN** neither shows `Page not found`

#### Scenario: Unknown address under the overview
- **GIVEN** board `alpha` exists
- **WHEN** the user opens `/overview/settings`, and then `/overview/boards/alpha`
- **THEN** each shows `Page not found`, no lane and no region `Waiting on me`

### Requirement: The top bar at every width
At every viewport width from 360 px up, no control of the top bar SHALL be drawn over another, and the brand `Kaban` SHALL stay in its first row. Board tabs that do not fit MAY scroll inside their own strip: the part of a tab outside the strip is not drawn, and moving keyboard focus to a tab SHALL bring it into view.

#### Scenario: Three widths with four boards
- **GIVEN** boards `alpha`, `beta`, `gamma` and `delta` exist
- **WHEN** the user opens `/boards/alpha` in a viewport 360, then 800, then 1280 px wide
- **THEN** at each width the visible parts of the top bar's controls (each control's box cut to the scrolling strip that holds it, if any) do not overlap one another, and `Kaban` is in the top bar's first row
- **AND** at 360 px, after keyboard focus is moved to the tab of `delta`, that tab's visible part is its whole box
