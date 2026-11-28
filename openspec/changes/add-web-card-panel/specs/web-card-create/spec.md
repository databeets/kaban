# Spec Delta

## MODIFIED Requirements

### Requirement: Open the composer
Activating the control named `New card`, or pressing the `N` key while keyboard focus is not in a text field and no gate confirmation, move menu or card panel is open, SHALL open the add-card composer at the top of lane `Inbox` with keyboard focus in its `Title` field. Pressing Escape in the composer SHALL close it without sending anything.

#### Scenario: Open with the button
- **GIVEN** the user is on `/boards/alpha`
- **WHEN** the user activates `New card`
- **THEN** a composer is shown in lane `Inbox` and its `Title` field has keyboard focus

#### Scenario: Open with the N key
- **GIVEN** the user is on `/boards/alpha` and focus is on a card
- **WHEN** the user presses `N`
- **THEN** the composer is shown in lane `Inbox` and its `Title` field has keyboard focus

#### Scenario: N typed in a text field
- **GIVEN** the create-board form from `More` is open with focus in its `Name` field
- **WHEN** the user types `N`
- **THEN** the `Name` field contains `N` and no composer opens

#### Scenario: Escape closes
- **GIVEN** the composer is open with the title `Draft`
- **WHEN** the user presses Escape
- **THEN** the composer is closed and the API receives no card create

#### Scenario: N while a confirmation is open
- **GIVEN** the confirmation for moving a card out of `Approve` is open and the composer is closed
- **WHEN** the user presses `N`
- **THEN** no composer opens and the confirmation is still open

#### Scenario: N while a move menu is open
- **GIVEN** a card's move control is open and the composer is closed
- **WHEN** the user presses `N`
- **THEN** no composer opens

#### Scenario: N while a card panel is open
- **GIVEN** the card panel for card `<a>` is open with keyboard focus on its heading, and the composer is closed
- **WHEN** the user presses `N`
- **THEN** no composer opens and the card panel is still open
