# web-board-view Specification

## Purpose

Shows one board as lanes of cards, in a fixed order and a dense layout, so that one person can see every current card on the board, where it is and its key facts at a glance.

## Requirements

### Requirement: Lanes in the workflow's order
A shown board SHALL have the lanes of its workflow side by side in the workflow's order, each named by the lane's `name` and holding the cards whose `lane` is its slug; a lane whose display hint is `rail` is shown as a rail (see `web-lane-rails`). Every lane SHALL be shown even when it has no cards. On a board with the default workflow these are `Inbox`, `Propose`, `Approve`, `Implement`, `Verify` and `Needs input`, followed by the `Archive` rail.

#### Scenario: Lanes of an empty board
- **GIVEN** board `alpha` has no cards
- **WHEN** the user opens `/boards/alpha`
- **THEN** the page shows lanes named, in order, `Inbox`, `Propose`, `Approve`, `Implement`, `Verify`, `Needs input`, and then the `Archive` rail
- **AND** no card is shown

#### Scenario: Cards are in the lane the API reports
- **GIVEN** board `alpha` has card `<a>` in `inbox`, card `<b>` in `needs-input` and card `<c>` in `propose`
- **WHEN** the user opens `/boards/alpha`
- **THEN** `<a>` is in lane `Inbox`, `<b>` in lane `Needs input` and `<c>` in lane `Propose`, and no card appears in more than one lane

#### Scenario: Lanes of a document review board
- **GIVEN** board `docs` (see `web-board-workflow`) has card `<a>` in `drafted` and card `<b>` in `awaiting-decision`
- **WHEN** the user opens `/boards/docs`
- **THEN** the page shows lanes named, in order, `Drafted`, `Open for comment`, `Revising`, `Awaiting decision`, and then the rail `Decided`
- **AND** `<a>` is in lane `Drafted` and `<b>` in lane `Awaiting decision`

### Requirement: Lane counts
Each lane SHALL show the number of cards in it; a lane of kind `done` SHALL show `<recent>/<total>`, the number of its cards not older than a week (see `web-archive`) and the number of all its cards. The numbers SHALL change whenever a card enters or leaves the lane on the page.

#### Scenario: Counts match the cards
- **GIVEN** board `alpha` has three cards in `inbox`, one in `verify` and two in `archive`
- **WHEN** the user opens `/boards/alpha`
- **THEN** lane `Inbox` shows count 3, lane `Verify` count 1, the Archive rail `2/2`, and the other four lanes count 0

#### Scenario: Counts on a document review board
- **GIVEN** board `docs` has two cards in `drafted` and one in `decided`, updated today
- **WHEN** the user opens `/boards/docs`
- **THEN** lane `Drafted` shows count 2, the `Decided` rail `1/1`, and the other three lanes count 0

### Requirement: Lane navigator when lanes are off screen
Whenever any lane or rail lies outside the visible area, at any width and density, the page SHALL show a lane navigator with one entry per lane of the workflow, rails included, in order, each with the lane's count; activating one SHALL bring that lane into view, opening it first when it is a rail. While every lane is visible it SHALL NOT be shown.

Illustration only, not normative: [the lane navigator at 900 px](../../../../../design/board-mockup/navigator-compact-light-900.png).

#### Scenario: Navigator on a narrow window
- **GIVEN** board `alpha` has three cards in `inbox` and one in `verify`
- **WHEN** the user opens `/boards/alpha` in a window 900 pixels wide
- **THEN** a lane navigator has seven entries whose accessible names contain, in order, `Inbox` and 3, `Propose` and 0, `Approve` and 0, `Implement` and 0, `Verify` and 1, `Needs input` and 0, `Archive` and `0/0`

#### Scenario: Navigator brings a lane into view
- **GIVEN** `/boards/alpha` is shown in a window 900 pixels wide, so lane `Needs input` is outside the visible area
- **WHEN** the user activates the navigator entry for `Needs input`
- **THEN** lane `Needs input`'s name is within the visible area

#### Scenario: Navigator opens the Archive rail
- **GIVEN** `/boards/alpha` is shown in a window 900 pixels wide and its closed Archive rail holds a card archived today
- **WHEN** the user activates the navigator entry for `Archive`
- **THEN** the rail is open and within the visible area, and that card is shown

#### Scenario: Navigator in Comfortable at full width
- **GIVEN** the density is Comfortable and the board is wider than a window 1440 pixels wide
- **WHEN** the user opens `/boards/alpha` in that window
- **THEN** the lane navigator is shown

#### Scenario: No navigator when everything fits
- **GIVEN** the density is Compact
- **WHEN** the user opens `/boards/alpha` in a window 1440 by 900 pixels
- **THEN** every lane and the Archive rail are within the visible area, and no lane navigator is shown

#### Scenario: Navigator on the factory board
- **GIVEN** board `build` has one card in `backlog`
- **WHEN** the user opens `/boards/build` in a window 900 pixels wide and activates the navigator entry for `Backlog`
- **THEN** the navigator has eight entries, the first with `Backlog` and 1 in its accessible name and the last with `Archive`
- **AND** the `Backlog` rail is open, within the visible area, and shows its card

### Requirement: Cards shown are the board's cards
The page SHALL show exactly the cards that `GET /api/v1/boards/<board>/cards` returns for the board shown, except Archive cards hidden as described in the `web-archive` spec, and no card of another board.

#### Scenario: Only this board's cards
- **GIVEN** board `alpha` has a card titled `Alpha card` and board `beta` has a card titled `Beta card`
- **WHEN** the user opens `/boards/alpha`
- **THEN** the page shows `Alpha card` and does not show `Beta card`

### Requirement: Card face in Compact
In the Compact density, each card SHALL show its id's number, its title, its goal, an impact meter and an urgency meter, and when set: its type unless it is `change`, the part of `repo` after its last `/`, its dependencies (see `web-dependencies`), its AI budget, and an indicator for `source`. Unset fields other than the meters SHALL show nothing.

#### Scenario: Compact card with only a title
- **GIVEN** the density is Compact and card `task-0001` on `alpha` was created with only the title `Fix the login page`
- **WHEN** the user opens `/boards/alpha`
- **THEN** the card shows `0001` and `Fix the login page`, and two meters named `impact not set` and `urgency not set`
- **AND** the card shows no goal, type, repo, dependency, budget or source

#### Scenario: Compact card with fields
- **GIVEN** the density is Compact and card `<c>` on `alpha` has `type` `note`, `goal` `g1`, `impact` 2, `urgency` 3, `repo` `someone/kaban`, `source` `chat`, `change` `add-web-board`, `external_ref` `ABC-123` and `ai_budget_usd` 8
- **WHEN** the user opens `/boards/alpha`
- **THEN** card `<c>` shows `note`, `g1`, `kaban` and `$8`, meters named `impact 2 of 3` and `urgency 3 of 3`, and an indicator whose accessible name contains `source` and `chat`
- **AND** it does not show `someone/`, `add-web-board`, `ABC-123` or the card's revision

#### Scenario: Type change is not shown
- **GIVEN** the density is Compact and a card on `alpha` has `type` `change`
- **WHEN** the user opens `/boards/alpha`
- **THEN** that card shows no type

#### Scenario: Budget with cents
- **GIVEN** a card on `alpha` has `ai_budget_usd` 2.5
- **WHEN** the user opens `/boards/alpha`
- **THEN** the card shows `$2.50`

### Requirement: Card face in Comfortable
In Comfortable, each card SHALL show its full id, title, each meter with its number beside it (the meter's accessible name labels the number), every set optional field labelled with its field name (`goal`, `type`, the full `repo`, `change`, `external_ref` and others), its revision as `rev <n>`, and its `created` and `updated`, each time carrying the API's timestamp as its machine-readable value.

#### Scenario: Comfortable card with fields
- **GIVEN** the density is Comfortable and card `<c>` on `alpha` has `type` `note`, `goal` `g1`, `impact` 2, `urgency` 3, `repo` `someone/kaban`, `change` `add-web-board`, `external_ref` `ABC-123` and revision 1
- **WHEN** the user opens `/boards/alpha`
- **THEN** card `<c>` shows its full id, `2` beside the meter named `impact 2 of 3` and `3` beside the meter named `urgency 3 of 3`
- **AND** it shows `note`, `g1`, `someone/kaban`, `add-web-board` and `ABC-123`, each labelled with its field name, and `rev 1`
- **AND** its created and updated times carry machine-readable values equal to the API's `created` and `updated`

### Requirement: Impact and urgency meters
Impact and urgency SHALL each be shown as a meter of three steps, with as many steps filled as the value (none when unset), and an accessible name of the form `impact <n> of 3` or `impact not set` (likewise for urgency).

#### Scenario: Meter values
- **GIVEN** a card on `alpha` has `impact` 1 and no `urgency`
- **WHEN** the user opens `/boards/alpha`
- **THEN** the card has a meter named `impact 1 of 3` with one of three steps filled and a meter named `urgency not set` with none filled

### Requirement: Full values stay available
When a title or field value is too long to show in full on the card face, the full text SHALL remain available to assistive technology, and a shortened title SHALL show its full text as a tooltip, so nothing is lost by shortening.

#### Scenario: Long title
- **GIVEN** a card on `alpha` has a title of 300 characters
- **WHEN** the user opens `/boards/alpha`
- **THEN** the card's accessible name contains the full 300-character title

#### Scenario: Long title as a tooltip
- **GIVEN** a card on `alpha` has a title of 300 characters, shown shortened
- **WHEN** the user points at the shortened title
- **THEN** the full 300-character title is offered as its tooltip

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

### Requirement: Empty lanes
A lane with no cards SHALL show count 0 and no card, and SHALL still accept a dropped card that the workflow allows to move there. When the board has no cards, its start lane SHALL show text containing `This board is empty`. Any other empty lane SHALL show text containing `<name> is empty`, except the lanes of the default workflow, which keep their own texts.

#### Scenario: Drop on an empty lane
- **GIVEN** lane `Needs input` on `/boards/alpha` has no cards and card `<a>` is in `Inbox`
- **WHEN** the user drags `<a>` onto lane `Needs input`
- **THEN** `<a>` is shown in lane `Needs input`, whose count is 1

#### Scenario: Empty lanes of a document review board
- **GIVEN** board `docs` has no cards
- **WHEN** the user opens `/boards/docs`
- **THEN** lane `Drafted` shows text containing `This board is empty`, and lane `Revising` shows text containing `Revising is empty`

### Requirement: Dense layout
In the Compact density, on a window 1440 by 900 pixels, the six lanes and the Archive rail of a board with the default workflow SHALL be visible side by side without scrolling sideways. A lane with more cards than fit SHALL scroll on its own, keeping lane names and counts visible.

#### Scenario: All lanes fit
- **GIVEN** the density is Compact and board `alpha` has cards in every lane
- **WHEN** the user opens `/boards/alpha` in a window 1440 by 900 pixels
- **THEN** the six lane names and the Archive rail are within the visible area and the page does not scroll sideways

#### Scenario: Long lane scrolls by itself
- **GIVEN** the density is Compact and board `alpha` has 60 cards in `inbox`, in a window 1440 by 900 pixels
- **WHEN** the user scrolls lane `Inbox` to its last card
- **THEN** the last card is visible, and the names and counts of all six lanes and the Archive rail are still visible

### Requirement: Structure for assistive technology
Each lane, each rail and each Blocked section SHALL be exposed to assistive technology as a labelled group named by the lane (`Blocked` for a Blocked section), containing a list of its cards. Each card SHALL be a list item whose accessible name starts with its full id followed by its title.

#### Scenario: Lane and card names
- **GIVEN** card `task-0001` titled `Fix the login page` is in `inbox` on `alpha`
- **WHEN** the user opens `/boards/alpha`
- **THEN** the accessibility tree has a group named `Inbox` containing a list item whose name starts with `task-0001` and contains `Fix the login page`

#### Scenario: Lane of a board's own workflow
- **GIVEN** card `<a>` titled `Storage design review` is in `open-for-comment` on `docs`
- **WHEN** the user opens `/boards/docs`
- **THEN** the accessibility tree has a group named `Open for comment` containing a list item whose name starts with `<a>` and contains `Storage design review`

### Requirement: Card description for assistive technology
A card's accessible name SHALL stay its full id followed by its title. Its accessible description SHALL state its current marks (`moving`, `updated`, `unblocked`, and for each open dependency of a blocked card `blocked by <id> in <lane name>`), that Enter opens the card, and the keyboard ways to move it (Shift with an arrow key, and its move control).

#### Scenario: Blocked card description
- **GIVEN** card `<c>` in `implement` is blocked by `<a>`, which is in `approve`
- **WHEN** the user opens the board
- **THEN** `<c>`'s accessible name starts with `<c>` followed by its title, and its accessible description contains `blocked by <a> in Approve`

#### Scenario: Moving card description
- **GIVEN** the API takes 3 seconds to answer the next move
- **WHEN** the user moves card `<a>` from `Inbox` to `Propose`
- **THEN** while the move is waiting, `<a>`'s accessible description contains `moving`

#### Scenario: Updated card description
- **GIVEN** the live connection is up
- **WHEN** a client outside the page moves card `<a>` to `verify`
- **THEN** within two seconds `<a>`'s accessible description contains `updated`

#### Scenario: Keyboard hint in the description
- **GIVEN** any card on the board
- **WHEN** the user opens the board
- **THEN** the card's accessible description contains `Shift`

#### Scenario: Open hint in the description
- **GIVEN** any card on the board
- **WHEN** the user opens the board
- **THEN** the card's accessible description contains `Enter` and `opens`

### Requirement: Malformed cards are ignored
A card in a list answer that lacks a card field or has one of the wrong JSON type, or whose id does not match `^[a-z]{4}-[0-9]{4,}$`, SHALL be left out while the other cards are shown; an event whose card id does not match that pattern SHALL be ignored. A `depends_on` entry that does not match is handled by `web-dependencies`.

#### Scenario: One bad card in the list
- **GIVEN** the API answers the page's `GET /api/v1/boards/alpha/cards` with two valid `inbox` cards, a card without `title`, and a card with id `bogus`
- **WHEN** the user opens `/boards/alpha`
- **THEN** lane `Inbox` shows the two valid cards and count 2, and the page shows no card for the other two

### Requirement: Boards with many lanes
When a board's lanes are wider than the window, the board area SHALL scroll sideways while the page itself does not, closed rails SHALL stay narrow in their place, and the lane navigator SHALL be shown.

#### Scenario: Twelve lanes in a wide window
- **GIVEN** board `wide` was created with the workflow whose `start` is `l01`, whose lanes are `l01` to `l12` named `Lane 1` to `Lane 12`, all of kind `queue` except `l12`, of kind `done` with display `rail`, and with `l06` also of display `rail`, and whose one transition is from `"*"` to `"*"` by `owner`
- **WHEN** the user opens `/boards/wide` in a window 1440 by 900 pixels in Compact
- **THEN** the page does not scroll sideways, the lane navigator is shown with twelve entries, and lane `Lane 12` is outside the visible area of the board
- **AND** the closed rails `Lane 6` and `Lane 12` are each no wider than 64 pixels
- **AND** after the user scrolls the board sideways to its end, the rail `Lane 12` is within the visible area

### Requirement: Names isolated for text direction
Wherever the app shows a name that comes from the server (a lane's or a board's name, or a card's title) inside a sentence or beside other text, such as in confirmations, notices, status announcements, lane navigator entries and the visible text of a rail's controls, it SHALL isolate the name for text direction, so that direction-control characters in it cannot reorder the text around it. Accessible names SHALL stay plain text.

#### Scenario: Lane name isolated in the confirmation
- **GIVEN** board `rtl` was created with the `document-review` example in which the lane `awaiting-decision` has as its name the code point U+202E (RIGHT-TO-LEFT OVERRIDE) followed by `Gate`, and card `<a>` on it was moved through the API to `open-for-comment` by `owner`, to `revising` by `owner` and to `awaiting-decision` by `dispatcher`
- **WHEN** the user opens `/boards/rtl` and chooses `Decided` in `<a>`'s move control
- **THEN** inside the confirmation's sentence, the element whose text is exactly that name is a `bdi` element or has a computed `unicode-bidi` of `isolate` or `isolate-override`
- **AND** the text content of that sentence has that name before `Decided`

#### Scenario: Lane name isolated on a rail
- **GIVEN** board `rtl` was created with the `document-review` example in which the lane `decided` has as its name the code point U+202E (RIGHT-TO-LEFT OVERRIDE) followed by `Done`
- **WHEN** the user opens `/boards/rtl`
- **THEN** in the visible text of the closed rail's open control, the element whose text is exactly that name is a `bdi` element or has a computed `unicode-bidi` of `isolate` or `isolate-override`

#### Scenario: Accessible names stay plain
- **GIVEN** board `rtl` was created with the `document-review` example in which the lane `decided` has as its name the code point U+202E (RIGHT-TO-LEFT OVERRIDE) followed by `Done`, and holds no card
- **WHEN** the user opens `/boards/rtl`
- **THEN** the accessibility tree has a control whose accessible name is exactly `Open `, then U+202E, then `Done, 0/0` (the count of a rail of kind `done`, as "Count on a rail" writes it), with no other code point added, such as U+2066 to U+2069

### Requirement: Open question marker
A card whose `open_questions` is not empty SHALL show the text `Question` on its face, in Compact and in Comfortable, and its accessible description SHALL contain `open question`. A card with no open question SHALL show neither.

#### Scenario: Card with an open question
- **GIVEN** card `<a>` on `alpha` has the open question `c1`, and card `<b>` has only answered questions
- **WHEN** the user opens `/boards/alpha`
- **THEN** `<a>` shows `Question` and its accessible description contains `open question`
- **AND** `<b>` shows no `Question` and its accessible description does not contain `open question`

#### Scenario: Marker in Comfortable
- **GIVEN** the density is Comfortable and card `<a>` on `alpha` has the open question `c1`
- **WHEN** the user opens `/boards/alpha`
- **THEN** `<a>` shows `Question`

### Requirement: Marker from the card list
The page SHALL take each card's `open_questions` from the card list it reads, and a card whose list entry lacks it SHALL count as having no open question.

#### Scenario: Marker after a reload
- **GIVEN** a client added a question to card `<a>` on `alpha` through the API while no page was open
- **WHEN** the user opens `/boards/alpha`
- **THEN** `<a>` shows `Question`, and the page sent no `GET` to `<a>`'s comments

#### Scenario: List entry without the comment keys
- **GIVEN** card `<a>` on `alpha` has the open question `c1`, and the API answers every `GET /api/v1/boards/alpha/cards` (the page reads the list more than once while a board opens) with the cards as they are, except that `<a>`'s entry has no `comment_count` and no `open_questions`
- **WHEN** the user opens `/boards/alpha`
- **THEN** `<a>` is shown, shows no `Question`, and its accessible description does not contain `open question`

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
