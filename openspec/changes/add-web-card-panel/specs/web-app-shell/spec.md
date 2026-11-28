# Spec Delta

## MODIFIED Requirements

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

### Requirement: Page not found
An address outside `/api/` that is neither `/`, `/index.html`, `/boards/<key>` nor `/boards/<key>/cards/<id>` SHALL show text containing `Page not found` and no lanes.

#### Scenario: Unknown page address
- **GIVEN** board `alpha` exists
- **WHEN** the user opens `/settings`
- **THEN** the page shows `Page not found` and no lane is shown

#### Scenario: Unknown address under a board
- **GIVEN** board `alpha` exists
- **WHEN** the user opens `/boards/alpha/settings`
- **THEN** the page shows `Page not found` and no lane is shown
