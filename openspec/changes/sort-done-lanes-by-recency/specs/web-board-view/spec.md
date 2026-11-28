## MODIFIED Requirements

### Requirement: Order within a lane
Within each lane of a kind other than `done` and within the Blocked section, cards SHALL be ordered by ascending card number (oldest first), the order in which the API lists them, regardless of when they entered the lane, when they were last updated or where they were dropped. A lane of kind `done` is ordered as `web-archive` describes ("Done lanes newest first").

#### Scenario: Oldest first in a lane
- **GIVEN** cards `task-0003`, `task-0001` and `task-0002` are all in `propose` on `alpha` (moved there in that order)
- **WHEN** the user opens `/boards/alpha`
- **THEN** lane `Propose` lists `task-0001`, `task-0002`, `task-0003`, in that order

#### Scenario: A moved card takes its place by number
- **GIVEN** lane `Propose` on `alpha` shows `task-0001` and `task-0003`, and `task-0002` is in `Inbox`
- **WHEN** `task-0002` is moved to `propose` (in the page or through the API)
- **THEN** lane `Propose` lists `task-0001`, `task-0002`, `task-0003`, in that order

#### Scenario: An edited card keeps its place by number
- **GIVEN** the user is on `/boards/alpha` with the live connection up, and lane `Propose` lists `task-0001`, `task-0002`, `task-0003`
- **WHEN** at least one second later, a client outside the page edits `task-0001` through the API with `"title": "Edited"`
- **THEN** two seconds after the API's response, lane `Propose` shows the title `Edited` and still lists `task-0001`, `task-0002`, `task-0003`, in that order

#### Scenario: A lane of a board's own workflow keeps number order
- **GIVEN** on board `docs`, cards `<c1>`, `<c2>` and `<c3>`, in ascending card number, were moved to `revising` through the API in the order `<c3>`, `<c1>`, `<c2>`, each at least one second after the one before
- **WHEN** the user opens `/boards/docs`
- **THEN** lane `Revising` lists `<c1>`, `<c2>`, `<c3>`, in that order

#### Scenario: A rail of another kind keeps number order
- **GIVEN** on board `build`, cards `<b1>` and `<b2>`, with `<b1>` the lower number, were moved to `backlog` through the API in the order `<b2>`, `<b1>`, at least one second apart
- **WHEN** the user opens `/boards/build` and activates the closed `Backlog` rail
- **THEN** the open `Backlog` lane lists `<b1>`, `<b2>`, in that order
