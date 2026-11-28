# Spec Delta

## ADDED Requirements

### Requirement: Agent working marker
A card whose `run` is not `null` SHALL show on its face, in Compact and in Comfortable, `Claimed` or `Running` for the run's `state`, the run's `runner` when it is set, and a time whose machine-readable value is the run's `started` when set, otherwise its `claimed`. Its accessible description SHALL contain `agent working`. A card whose `run` is `null` SHALL show none of these.

#### Scenario: A running agent
- **GIVEN** board `build` was created with the `factory` example, and card `<p>` on it is in `propose` with a claim on which `running` was reported, with `started` `S`; card `<q>` is in `propose` with no run
- **WHEN** the user opens `/boards/build`
- **THEN** `<p>` shows `Running`, `planner` and a time whose machine-readable value is `S`, and its accessible description contains `agent working`
- **AND** `<q>` shows neither `Running` nor `Claimed`, and its accessible description does not contain `agent working`

#### Scenario: A claim without a runner, in Comfortable
- **GIVEN** the density is Comfortable, and card `<p>` on board `alpha`, which has the default workflow, is in `propose` with a claim whose `claimed` is `C`
- **WHEN** the user opens `/boards/alpha`
- **THEN** `<p>` shows `Claimed` and a time whose machine-readable value is `C`

### Requirement: Run marker from the card list
The page SHALL take each card's `run` from the card list it reads, and a card whose list entry lacks `run` SHALL count as having no open run. A failed run SHALL NOT be shown on the board.

#### Scenario: Marker after a reload
- **GIVEN** a client claimed card `<p>` in `propose` on `alpha` through the API while no page was open
- **WHEN** the user opens `/boards/alpha`
- **THEN** `<p>` shows `Claimed`, and the page sent no `GET` to `<p>`'s runs

#### Scenario: A failed run shows nothing
- **GIVEN** card `<p>` in `propose` on `alpha` has a claim on which `failed` was reported
- **WHEN** the user opens `/boards/alpha`
- **THEN** `<p>` shows neither `Claimed` nor `Running`, and its accessible description does not contain `agent working`
