# Spec Delta

## Purpose

Defines where the web app runs and what it may reach: it is served from the same loopback address as the Kaban API, talks only to that API in the form the API accepts, loads nothing from any other origin, and tells the user when the server cannot be reached or refuses the address, so it works the same in a browser and in an offline WebView.

## ADDED Requirements

### Requirement: Same address as the API
The app SHALL send every API request to paths under `/api/v1/` on the origin it was loaded from, with no host or port of its own configuration.

#### Scenario: Board list is read from its own origin
- **GIVEN** a Kaban server with board `alpha`
- **WHEN** the user opens the app's address `/`
- **THEN** the API receives `GET /api/v1/boards` from the page, on the same origin as the page

### Requirement: Writes are JSON
Every POST the app sends SHALL carry the header `Content-Type: application/json` (a `charset` parameter is allowed) and a JSON object body, and SHALL leave out optional fields that are not set rather than sending them as `null`.

#### Scenario: Move request headers
- **GIVEN** card `<a>` is in `Inbox` on `/boards/alpha`
- **WHEN** the user moves `<a>` to `Propose`
- **THEN** the move request reaching the API has a `Content-Type` whose media type is `application/json`
- **AND** the API answers 200

#### Scenario: Card create without optional fields
- **GIVEN** the user is on `/boards/alpha`
- **WHEN** the user adds a card with only the title `Plain`
- **THEN** the create request has a `Content-Type` whose media type is `application/json` and its body has exactly the keys `title` and `actor`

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
- **WHEN** the user opens a board, adds a card with every composer field, drags a card from `Inbox` to `Propose`, moves a card out of `Approve` and confirms, opens and closes the Archive rail, switches to `Comfortable` and `Dark`, and opens `More`
- **THEN** each step behaves as in the other specs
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
