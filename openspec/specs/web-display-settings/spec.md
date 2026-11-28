# web-display-settings Specification

## Purpose

Lets the user choose how much each card shows and whether the board is light or dark, defaulting to the densest view and to the system's colour setting, so the same board suits a quick scan and a closer read in any lighting.

## Requirements

### Requirement: Density choice
The page SHALL offer the densities `Compact` and `Comfortable` as controls with those names, use `Compact` when no choice has been made, mark the one in use, and switch the card faces (as in the `web-board-view` spec) without reloading or changing which cards are shown.

#### Scenario: Compact by default
- **GIVEN** this browser has never opened the app
- **WHEN** the user opens `/boards/alpha`
- **THEN** `Compact` is marked as in use and cards show the Compact face

#### Scenario: Switch to Comfortable
- **GIVEN** the user is on `/boards/alpha` in `Compact`, with card `<c>` whose `change` is `add-web-board`
- **WHEN** the user activates `Comfortable`
- **THEN** `Comfortable` is marked as in use, card `<c>` shows `add-web-board`, and the same cards are in the same lanes

### Requirement: Theme choice
The page SHALL offer the themes `Auto`, `Light` and `Dark` as controls with those names, use `Auto` when no choice has been made, and mark the one in use. `Auto` SHALL follow the system's light or dark setting, including when it changes while the page is open; `Light` and `Dark` SHALL hold regardless of it.

#### Scenario: Auto follows the system
- **GIVEN** this browser has never opened the app and the system is set to dark
- **WHEN** the user opens `/boards/alpha`
- **THEN** `Auto` is marked as in use and the page background is dark (relative luminance below 0.2)
- **AND** when the system setting changes to light, the page background becomes light (relative luminance above 0.6) without a reload

#### Scenario: Light overrides a dark system
- **GIVEN** the system is set to dark
- **WHEN** the user activates `Light`
- **THEN** the page background is light (relative luminance above 0.6)

### Requirement: Settings remembered
The density and theme chosen SHALL be remembered in this browser and applied when the app is next opened. If the browser cannot store them, the app SHALL still work with the defaults.

#### Scenario: Remembered after reload
- **GIVEN** the user chose `Comfortable` and `Dark`
- **WHEN** the user reloads the page
- **THEN** `Comfortable` and `Dark` are marked as in use

#### Scenario: Storage unavailable
- **GIVEN** the browser refuses all site storage
- **WHEN** the user opens `/boards/alpha`
- **THEN** the board is shown in `Compact` with `Auto`, and choosing `Dark` still changes the theme for this page
