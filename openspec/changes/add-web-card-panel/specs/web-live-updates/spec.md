# Spec Delta

## ADDED Requirements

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
