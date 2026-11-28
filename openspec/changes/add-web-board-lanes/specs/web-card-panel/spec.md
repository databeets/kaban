# Spec Delta

## MODIFIED Requirements

### Requirement: Move from the panel
The panel SHALL have the board's move control for its card, named `Move <id>`, offering the lanes the board's workflow allows as targets for the card (see `web-board-workflow`), and disabled when it allows none. Choosing a lane SHALL move the card as a drop on that lane does, with the same gate confirmation, but the move SHALL send `{"lane": <slug>, "actor": "owner", "revision": <revision the panel last read>}`.

#### Scenario: Move from the panel
- **GIVEN** card `<a>` is in `inbox` at revision 1 and its panel has loaded
- **WHEN** the user opens `Move <a>` in the panel and chooses `Propose`
- **THEN** the API receives one `POST /api/v1/boards/alpha/cards/<a>/move` with body `{"lane": "propose", "actor": "owner", "revision": 1}` (key order aside)
- **AND** after the 200 answer the dialog is still shown and `Lane` shows `Propose`

#### Scenario: Leaving a gate from the panel asks first
- **GIVEN** card `<a>` is in `approve` and its panel has loaded
- **WHEN** the user opens `Move <a>` in the panel and chooses `Implement`
- **THEN** the page shows the confirmation containing `<a>`, `Approve` and `Implement` with controls `Approve` and `Cancel`, and the API has received no move request

#### Scenario: Panel moves on a board's own workflow
- **GIVEN** card `<a>` on `docs` (see `web-board-workflow`) is in `drafted` and its panel has loaded
- **WHEN** the user opens `Move <a>` in the panel
- **THEN** it offers exactly `Open for comment`
- **AND** after the user chooses it and the API answers 200, `Lane` shows `Open for comment`

#### Scenario: No allowed move from the panel
- **GIVEN** card `<a>` on `docs` was moved to `open-for-comment` and then to `revising` by `owner` through the API, and its panel has loaded
- **WHEN** the dialog is read
- **THEN** its control `Move <a>` is disabled
