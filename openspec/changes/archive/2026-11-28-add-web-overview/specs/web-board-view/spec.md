# Spec Delta

## ADDED Requirements

### Requirement: Agent working marker
A card whose `run` has `state` `claimed` or `running` SHALL show on its face, in Compact and in Comfortable, `Claimed` or `Running` for the run's `state`, the run's `runner` when it is set, and a time whose machine-readable value is the run's `started` when set, otherwise its `claimed`. Its accessible description SHALL contain `agent working`. A card whose `run` is `null` or ended SHALL show none of these.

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
The page SHALL take each card's `run` from the card list it reads, and a card whose list entry lacks `run` SHALL count as having no run and show no run marker.

#### Scenario: Marker after a reload
- **GIVEN** a client claimed card `<p>` in `propose` on `alpha` through the API while no page was open
- **WHEN** the user opens `/boards/alpha`
- **THEN** `<p>` shows `Claimed`, and the page sent no `GET` to `<p>`'s runs

#### Scenario: A list entry without run
- **GIVEN** card `<p>` is in `propose` on `alpha` with a claim, and the API answers every `GET /api/v1/boards/alpha/cards` (the page reads the list more than once while a board opens) with the cards as they are, except that `<p>`'s entry has no key `run`
- **WHEN** the user opens `/boards/alpha`
- **THEN** `<p>` shows none of `Claimed`, `Running`, `Run failed` and `Waiting to be moved`

### Requirement: Which copy of a card's run wins
Whenever the page replaces a card it holds with another copy (from a list read, a card read, the answer to a move or a save, or an event), the copy with the higher `revision` SHALL win. At equal `revision`, of two copies with the same `lane_revision`, the one whose `run` is further along SHALL win, in the order: no run, `claimed`, `running`, an ended state.

#### Scenario: A late move answer does not hide a claim
- **GIVEN** the user is on `/boards/alpha` with the live connection up, card `<p>` is in `Inbox`, and the API holds its answer to the page's next move
- **WHEN** the user moves `<p>` to `Propose`, the move is applied on the server, a client claims `<p>` with actor `dispatcher` through the API, `<p>` shows `Claimed`, and the held answer is then released
- **THEN** two seconds after the release, `<p>` still shows `Claimed`

### Requirement: Ended run marker
A card whose `run` has `state` `failed` SHALL show on its face, in both densities, `Run failed` and a time whose machine-readable value is the run's `ended`, and its accessible description SHALL contain `run failed`. A card whose `run` has `state` `done` or `needs-input` SHALL show `Waiting to be moved` and that time, and its accessible description SHALL contain `waiting to be moved`. Neither SHALL show `agent working`.

#### Scenario: A failed run
- **GIVEN** card `<p>` in `propose` on `alpha` has a claim on which `failed` was reported, ending at `E`
- **WHEN** the user opens `/boards/alpha`
- **THEN** `<p>` shows `Run failed` and a time whose machine-readable value is `E`, and its accessible description contains `run failed` and not `agent working`

#### Scenario: An outcome waiting for its move
- **GIVEN** the density is Comfortable, and card `<p>` in `propose` on `alpha` has a claim on which `needs-input` was reported
- **WHEN** the user opens `/boards/alpha`
- **THEN** `<p>` shows `Waiting to be moved` and not `Run failed`, and its accessible description contains `waiting to be moved`

#### Scenario: A new visit clears the marker
- **GIVEN** card `<p>` in `propose` on `alpha` has a claim on which `failed` was reported, and was then moved to `inbox` and back to `propose` through the API
- **WHEN** the user opens `/boards/alpha`
- **THEN** `<p>` shows none of `Run failed`, `Waiting to be moved`, `Claimed` and `Running`
