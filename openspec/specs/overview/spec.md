# overview Specification

## Purpose

Gives the owner, and any client such as the web page or the macOS app, one read-only answer across all boards that groups cards by what they wait on: the owner, an agent, the outside, nobody (stuck), or nothing (recently done), derived from lane kinds, runs, aging limits and the time each card entered its lane, without copying or storing anything. In the scenarios, board `build` was created with the `factory` example and board `docs` with the `document-review` example of the `board-workflows` spec, both by `owner`; board `alpha`, where a scenario names it, has the default workflow. "Card `<x>` in `<lane>` on `<board>`" means a card created on that board by `owner` and moved there through the API, each move made by an actor the workflow allows (`owner` or `dispatcher`). "A claim" and "a report" are those of the `card-runs` spec, made by `dispatcher`. "The overview" is the body of `GET /api/v1/overview`, and "group `<g>`" is its element of `groups` whose `group` is `<g>`. "N days before now" means that long before the checker's clock when it writes the file, and every time-bound scenario allows a margin of at least one minute.

## Requirements

### Requirement: Read the overview
`GET /api/v1/overview` SHALL answer 200 with a JSON object describing the cards of every board, as the server holds them at that moment. It SHALL change nothing: it SHALL write no file, emit no event and keep nothing between requests.

#### Scenario: Overview of a server with boards
- **GIVEN** boards `build` and `docs` exist with cards
- **WHEN** a client sends `GET /api/v1/overview`
- **THEN** the response status is 200 with a JSON object
- **AND** every file in the data directory is byte-for-byte as before the request

#### Scenario: Reading emits nothing
- **GIVEN** card `<a>` is in `approve` on `build` and a subscriber is connected to `GET /api/v1/events/stream`
- **WHEN** a client sends `GET /api/v1/overview` three times
- **THEN** the subscriber receives no event within 2 seconds of the last response

#### Scenario: Overview of an empty server
- **GIVEN** the server has no boards
- **WHEN** a client sends `GET /api/v1/overview`
- **THEN** the response status is 200, `last_event` is `null`, and each of the five groups has `count` 0 and `entries` `[]`

### Requirement: Shape of the answer
The answer SHALL have exactly the keys `at` (the server's time of the answer, in the timestamp form of the `cards` spec), `last_event` and `groups`. `groups` SHALL be a list of objects, each with exactly `group`, `count` (an integer) and `entries` (a list), holding, unless the request names one group, the five groups `waiting-on-me`, `agents-working`, `waiting-outside`, `stuck` and `recently-done`, in that order.

#### Scenario: Keys and groups in order
- **GIVEN** board `build` exists
- **WHEN** a client sends `GET /api/v1/overview`
- **THEN** the body has exactly the keys `at`, `last_event` and `groups`, `at` matches `^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$`, and the `group` values of `groups` are, in order, `waiting-on-me`, `agents-working`, `waiting-outside`, `stuck` and `recently-done`, each element having exactly the keys `group`, `count` and `entries`

### Requirement: Shape of an entry
Each entry SHALL be a JSON object with exactly the keys `card`, `board_name`, `lane_name`, `lane_entered` and `reasons`. `card` SHALL equal the card's entry in `GET /api/v1/boards/<board>/cards` at that moment: every card field and no `body`. `board_name` SHALL be the `name` of the card's board, and `lane_name` the `name` of the card's lane in its board's workflow.

#### Scenario: Keys of an entry
- **GIVEN** card `<a>` is in `approve` on `build`
- **WHEN** a client sends `GET /api/v1/overview` and then `GET /api/v1/boards/build/cards`
- **THEN** group `waiting-on-me` holds one entry with exactly the keys `card`, `board_name`, `lane_name`, `lane_entered` and `reasons`
- **AND** its `card` equals the entry for `<a>` in the card list, has no key `body`, and `lane_name` is `"Approve"`

#### Scenario: Board name
- **GIVEN** board `gamma` was created with the name `Document reviews` and the `document-review` example, and card `<g>` on it is in `awaiting-decision`
- **WHEN** a client sends `GET /api/v1/overview` and `GET /api/v1/boards`
- **THEN** the entry for `<g>` has `board_name` `"Document reviews"`, equal to the `name` of board `gamma` in the board list, and its `card` has `board` `"gamma"`

#### Scenario: Lane name of a board's own workflow
- **GIVEN** card `<f>` is in `awaiting-decision` on `docs`
- **WHEN** a client sends `GET /api/v1/overview`
- **THEN** the entry for `<f>` in group `waiting-on-me` has `lane_name` `"Awaiting decision"` and its `card` has `board` `"docs"` and `lane` `"awaiting-decision"`

#### Scenario: The body is never in an entry
- **GIVEN** card `<a>` was created on `build` with `"body": "Secret plan"` and moved to `approve`
- **WHEN** a client sends `GET /api/v1/overview`
- **THEN** no value anywhere in the answer contains `Secret plan`

### Requirement: Waiting on me
Group `waiting-on-me` SHALL hold every card, of every board, whose lane is of kind `gate` in its board's workflow, and no other card.

#### Scenario: Gate lanes of two workflows
- **GIVEN** cards `<a>` in `approve`, `<v>` in `verify`, `<n>` in `needs-input` and `<i>` in `inbox` on `build`, and cards `<f>` in `awaiting-decision` and `<e>` in `open-for-comment` on `docs`
- **WHEN** a client sends `GET /api/v1/overview`
- **THEN** group `waiting-on-me` has `count` 4 and its entries' cards are exactly `<a>`, `<v>`, `<n>` and `<f>`

#### Scenario: Backlog is never waiting on the owner
- **GIVEN** card `<k>` was created on `build` and moved to `backlog` by `owner`
- **WHEN** a client sends `GET /api/v1/overview`
- **THEN** no group holds `<k>`

### Requirement: Agents working
Group `agents-working` SHALL hold every card, of every board, whose `run` (the run of its current visit to its lane, `card-runs`) has `state` `claimed` or `running`, whatever its lane's kind, and no other card. The entry's `card.run` names the run's state, runner and times.

#### Scenario: Open runs on two boards
- **GIVEN** card `<p>` is in `propose` on `build` with a claim on which `running` was reported, card `<r>` is in `revising` on `docs` with a claim and no report, and card `<q>` is in `propose` on `build` with no run
- **WHEN** a client sends `GET /api/v1/overview`
- **THEN** group `agents-working` has `count` 2 and its entries' cards are exactly `<p>` and `<r>`
- **AND** the entry for `<p>` has `card.run.state` `"running"` and `card.run.runner` `"planner"`, and the entry for `<r>` has `card.run.state` `"claimed"` and `card.run.runner` `"writer"`

#### Scenario: An ended run is not working
- **GIVEN** card `<p>` is in `propose` on `build` with a claim on which `done` was reported, and the card was not moved since
- **WHEN** a client sends `GET /api/v1/overview`
- **THEN** no entry of group `agents-working` holds `<p>`

### Requirement: Waiting on the outside
Group `waiting-outside` SHALL hold every card, of every board, whose lane is of kind `waiting` in its board's workflow, and no other card.

#### Scenario: Open for comment
- **GIVEN** cards `<e>` in `open-for-comment` and `<d>` in `drafted` on `docs`, and card `<a>` in `approve` on `build`
- **WHEN** a client sends `GET /api/v1/overview`
- **THEN** group `waiting-outside` has `count` 1 and holds exactly `<e>`

### Requirement: Recently done
Group `recently-done` SHALL hold every card, of every board, whose lane is of kind `done` and whose `lane_entered` is at or after `at` minus 7 days (604,800 seconds), and no other card.

#### Scenario: Done today
- **GIVEN** card `<x>` was moved to `archive` on `build` and card `<h>` to `decided` on `docs`, both just now
- **WHEN** a client sends `GET /api/v1/overview`
- **THEN** group `recently-done` has `count` 2 and holds exactly `<x>` and `<h>`

#### Scenario: Done more than a week ago
- **GIVEN** the server is stopped, card `<x>` on `build` is in `archive` and card `<y>` on `build` is in `archive`, and their card files were edited to hold `lane_entered` 8 days before now and 6 days before now
- **WHEN** the server is started and a client sends `GET /api/v1/overview`
- **THEN** group `recently-done` holds `<y>` and not `<x>`, and no other group holds `<x>`

### Requirement: Cards in no group and in several
A card SHALL appear in every group whose rule it meets, at most once in each, and in no other. A card in a lane of kind `queue` or `agent` whose `run` is `null` or ended and that has no stuck reason, and a card in a `done` lane that entered it more than 7 days before `at`, SHALL be in no group. Each group's `count` SHALL count that group only.

#### Scenario: Queue lanes are in no group
- **GIVEN** card `<i>` is in `inbox` on `build`, card `<d>` in `drafted` on `docs`, and neither board's workflow has aging limits
- **WHEN** a client sends `GET /api/v1/overview`
- **THEN** no group holds `<i>` or `<d>`

#### Scenario: Waiting on me and stuck at once
- **GIVEN** the server is stopped, board `build2` was created with the `factory` example plus `"aging": {"approve": {"stuck_after": "2d"}}`, card `<a>` on it is in `approve`, and its card file was edited to hold `lane_entered` 3 days before now
- **WHEN** the server is started and a client sends `GET /api/v1/overview`
- **THEN** both group `waiting-on-me` and group `stuck` hold one entry for `<a>`, each with `reasons` `["lane-aged"]`, and each of the two groups has `count` 1

### Requirement: Stuck
Group `stuck` SHALL hold every card, of every board, that has at least one stuck reason, and no other card. An entry's `reasons` SHALL list the card's stuck reasons, in every group, in the order `run-failed`, `run-aged`, `outcome-not-moved`, `lane-aged`, and be `[]` for a card that has none.

#### Scenario: Not stuck
- **GIVEN** card `<a>` is in `approve` on `build`, whose workflow has no aging limits
- **WHEN** a client sends `GET /api/v1/overview`
- **THEN** the entry for `<a>` in group `waiting-on-me` has `reasons` `[]` and group `stuck` has `count` 0

### Requirement: Stuck after a failed run
A card SHALL have the stuck reason `run-failed` when its `run` has `state` `failed`. That run belongs to the card's current visit to its lane, so the card stays stuck until it leaves the lane; the entry's `card.run` says which run failed and when it ended.

#### Scenario: A failed run in its lane
- **GIVEN** card `<r>` is in `revising` on `docs` with a claim `r1`, on which `failed` was reported with actor `dispatcher`
- **WHEN** a client sends `GET /api/v1/overview` and then `GET /api/v1/boards/docs/cards/<r>/runs/r1`
- **THEN** group `stuck` holds `<r>` with `reasons` `["run-failed"]`, `card.run.id` `"r1"`, `card.run.state` `"failed"` and `card.run.ended` equal to the run's `ended`
- **AND** no entry of group `agents-working` holds `<r>`

#### Scenario: A second claim is refused and changes nothing
- **GIVEN** card `<r>` of the scenario above
- **WHEN** a client claims `<r>` again with its `lane_revision`, gets 409, and then sends `GET /api/v1/overview`
- **THEN** group `stuck` still holds `<r>` with `reasons` `["run-failed"]` and no entry of group `agents-working` holds it

#### Scenario: Leaving the lane clears it
- **GIVEN** card `<r>` of "A failed run in its lane"
- **WHEN** a client moves `<r>` to `awaiting-decision` with actor `dispatcher`, and then sends `GET /api/v1/overview`
- **THEN** group `stuck` does not hold `<r>`, and its entry in group `waiting-on-me` has `reasons` `[]` and `card.run` `null`

#### Scenario: A run ended by a move is not stuck
- **GIVEN** card `<p>` is in `propose` on `build` with an open claim `r1`
- **WHEN** a client moves `<p>` to `archive` with actor `owner` and then sends `GET /api/v1/overview`
- **THEN** group `stuck` does not hold `<p>`, and the entry for `<p>` in group `recently-done` has `reasons` `[]` and `card.run` `null`

#### Scenario: A failed run at an earlier visit
- **GIVEN** card `<p>` on board `alpha`, which has the default workflow, had a claim `r1` in `propose` on which `failed` was reported, and was then moved to `inbox` and back to `propose` by `owner`
- **WHEN** a client sends `GET /api/v1/overview`
- **THEN** no group holds `<p>`

### Requirement: Stuck in a lane too long
A card SHALL have the stuck reason `lane-aged` when its board's workflow names `stuck_after` for its current lane (`board-workflows`, "Aging limits") and `at` is at or after the card's `lane_entered` plus that duration.

#### Scenario: Past the limit
- **GIVEN** the server is stopped, board `build2` was created with the `factory` example plus `"aging": {"approve": {"stuck_after": "2d"}}`, cards `<a>` and `<b>` on it are in `approve`, and their card files were edited to hold `lane_entered` 3 days and 1 day before now
- **WHEN** the server is started and a client sends `GET /api/v1/overview`
- **THEN** group `stuck` holds `<a>` with `reasons` `["lane-aged"]` and does not hold `<b>`

#### Scenario: A limit on another lane does not apply
- **GIVEN** the server is stopped, board `build2` was created with the `factory` example plus `"aging": {"verify": {"stuck_after": "1d"}}`, card `<a>` on it is in `approve`, and its card file was edited to hold `lane_entered` 3 days before now
- **WHEN** the server is started and a client sends `GET /api/v1/overview`
- **THEN** group `stuck` does not hold `<a>`

#### Scenario: A queue lane that ages
- **GIVEN** the server is stopped, board `build2` was created with the `factory` example plus `"aging": {"inbox": {"stuck_after": "7d"}}`, card `<i>` on it is in `inbox`, and its card file was edited to hold `lane_entered` 8 days before now
- **WHEN** the server is started and a client sends `GET /api/v1/overview`
- **THEN** group `stuck` holds `<i>` with `reasons` `["lane-aged"]`, and no other group holds it

#### Scenario: Moving resets the time in the lane
- **GIVEN** card `<a>` of "Past the limit", stuck with `lane-aged`
- **WHEN** a client moves `<a>` to `propose` with actor `owner` and back to `approve` with actor `dispatcher`, the second move answering with `updated` `U`, and then sends `GET /api/v1/overview`
- **THEN** group `stuck` does not hold `<a>`, and the entry for `<a>` in group `waiting-on-me` has `lane_entered` `U` and `reasons` `[]`

### Requirement: Stuck with a run open too long
A card SHALL have the stuck reason `run-aged` when its `run` has `state` `claimed` or `running`, its board's workflow names `run_stuck_after` for its current lane, and `at` is at or after the run's `claimed` plus that duration. The card SHALL stay in group `agents-working`.

#### Scenario: A dispatcher that went away
- **GIVEN** the server is stopped, board `build2` was created with the `factory` example plus `"aging": {"propose": {"run_stuck_after": "4h"}}`, card `<p>` on it is in `propose` with the open run `r1`, and its runs file was edited so that `r1` has `claimed` 5 hours before now
- **WHEN** the server is started and a client sends `GET /api/v1/overview`
- **THEN** group `stuck` holds `<p>` with `reasons` `["run-aged"]`, and group `agents-working` holds `<p>` with the same `reasons`

#### Scenario: A young run
- **GIVEN** board `build2` was created with the `factory` example plus `"aging": {"propose": {"run_stuck_after": "4h"}}` and card `<p>` on it is in `propose` with a claim made just now
- **WHEN** a client sends `GET /api/v1/overview`
- **THEN** group `stuck` does not hold `<p>` and group `agents-working` does

#### Scenario: Both limits at once
- **GIVEN** the server is stopped, board `build2` was created with the `factory` example plus `"aging": {"propose": {"stuck_after": "1d", "run_stuck_after": "4h"}}`, card `<p>` on it is in `propose` with the open run `r1`, its card file holds `lane_entered` 2 days before now and its runs file gives `r1` a `claimed` 5 hours before now
- **WHEN** the server is started and a client sends `GET /api/v1/overview`
- **THEN** the entry for `<p>` in group `stuck` has `reasons` `["run-aged", "lane-aged"]`

### Requirement: Stuck with an outcome nobody acted on
A card SHALL have the stuck reason `outcome-not-moved` when its `run` has `state` `done` or `needs-input` and `at` is at least 60 seconds after the run's `ended`: the agent reported its outcome, and no dispatcher made the workflow's move. A move out of the lane clears it.

#### Scenario: Done, and not moved
- **GIVEN** the server is stopped, card `<p>` is in `propose` on `build` with the run `r1`, on which `done` was reported, and its runs file was edited so that `r1` has `ended` 2 minutes before now
- **WHEN** the server is started and a client sends `GET /api/v1/overview`
- **THEN** group `stuck` holds `<p>` with `reasons` `["outcome-not-moved"]` and `card.run.state` `"done"`, and no entry of group `agents-working` holds it

#### Scenario: Needs input, and not moved
- **GIVEN** the server is stopped, card `<r>` is in `revising` on `docs` with the run `r1`, on which `needs-input` was reported, and its runs file was edited so that `r1` has `ended` 5 minutes before now
- **WHEN** the server is started and a client sends `GET /api/v1/overview`
- **THEN** group `stuck` holds `<r>` with `reasons` `["outcome-not-moved"]`

#### Scenario: Just reported
- **GIVEN** card `<p>` is in `propose` on `build` with a claim `r1`
- **WHEN** a client reports `done` on `r1` and at once sends `GET /api/v1/overview`
- **THEN** no group holds `<p>`

#### Scenario: Moved in time
- **GIVEN** card `<p>` is in `propose` on `build` with a claim `r1`
- **WHEN** a client reports `done` on `r1`, moves `<p>` to `approve` with actor `dispatcher`, and 65 seconds later sends `GET /api/v1/overview`
- **THEN** group `stuck` does not hold `<p>`, and its entry in group `waiting-on-me` has `reasons` `[]`

#### Scenario: Stuck after a minute
- **GIVEN** card `<p>` is in `propose` on `build` with a claim `r1`, and a subscriber is connected to the stream
- **WHEN** a client reports `done` on `r1`, and 65 seconds later, with no other request in between, sends `GET /api/v1/overview`
- **THEN** group `stuck` holds `<p>` with `reasons` `["outcome-not-moved"]`, and the subscriber received no event after the report's `run.changed`

#### Scenario: An outcome together with a lane limit
- **GIVEN** the server is stopped, board `build2` was created with the `factory` example plus `"aging": {"propose": {"stuck_after": "1d"}}`, card `<p>` on it is in `propose` with the run `r1`, on which `needs-input` was reported, its card file holds `lane_entered` 2 days before now, and its runs file gives `r1` an `ended` 1 hour before now
- **WHEN** the server is started and a client sends `GET /api/v1/overview`
- **THEN** the entry for `<p>` in group `stuck` has `reasons` `["outcome-not-moved", "lane-aged"]`

### Requirement: Time in the lane
An entry's `lane_entered` SHALL be the card's lane entry time (the `cards` spec, "Lane entry time"), in the timestamp form of the `cards` spec. Every rule of this spec that depends on time SHALL compare with `at`, in whole seconds, and a time after `at` SHALL count as no time passed.

#### Scenario: Entered now
- **GIVEN** card `<a>` was created on `build`, moved to `propose` by `owner` and to `approve` by `dispatcher`, and the second move answered with `updated` `U`
- **WHEN** a client sends `GET /api/v1/overview`
- **THEN** the entry for `<a>` has `lane_entered` `U`, and `at` is not earlier than `U`

#### Scenario: A time in the future
- **GIVEN** the server is stopped, board `build2` was created with the `factory` example plus `"aging": {"approve": {"stuck_after": "1m"}}`, card `<a>` on it is in `approve`, and its card file was edited to hold `lane_entered` one day after now
- **WHEN** the server is started and a client sends `GET /api/v1/overview`
- **THEN** group `waiting-on-me` holds `<a>` with that `lane_entered`, and group `stuck` does not hold it

### Requirement: Order within a group
Entries SHALL be ordered within each group: `waiting-on-me`, `waiting-outside` and `stuck` by `lane_entered`, oldest first; `agents-working` by `card.run.claimed`, oldest first; `recently-done` by `lane_entered`, newest first. Entries with the same time SHALL be ordered by board key, then by card number, both ascending.

#### Scenario: Longest waiting first
- **GIVEN** the server is stopped, cards `<a>` in `approve` and `<v>` in `verify` on `build` and `<f>` in `awaiting-decision` on `docs` exist, and their card files were edited to hold `lane_entered` 1 day, 3 days and 2 days before now
- **WHEN** the server is started and a client sends `GET /api/v1/overview`
- **THEN** the entries of group `waiting-on-me` hold, in order, `<v>`, `<f>` and `<a>`

#### Scenario: Newest done first
- **GIVEN** the server is stopped, cards `<x>` in `archive` on `build` and `<h>` in `decided` on `docs` exist, and their card files were edited to hold `lane_entered` 2 days and 1 day before now
- **WHEN** the server is started and a client sends `GET /api/v1/overview`
- **THEN** the entries of group `recently-done` hold, in order, `<h>` and `<x>`

#### Scenario: Same time, by board and number
- **GIVEN** the server is stopped, cards `<a>` and then `<b>` were created on `docs` and `<c>` on `build`, all three are in a `gate` lane, and their card files were edited to hold the same `lane_entered`
- **WHEN** the server is started and a client sends `GET /api/v1/overview`
- **THEN** the entries of group `waiting-on-me` hold, in order, `<c>`, `<a>` and `<b>`

#### Scenario: Oldest run first
- **GIVEN** the server is stopped, cards `<p>` in `propose` and `<m>` in `implement` on `build` have the open runs `r1`, and their runs files were edited to give `<p>`'s run a `claimed` 1 hour and `<m>`'s run a `claimed` 2 hours before now
- **WHEN** the server is started and a client sends `GET /api/v1/overview`
- **THEN** the entries of group `agents-working` hold, in order, `<m>` and `<p>`

### Requirement: Entries per group
`?limit=<n>`, a whole number from 0 to 500 written as `0` or as decimal digits without a leading zero (`^(0|[1-9][0-9]*)$`), SHALL cap the entries of each group at the first `n` in its order; without it the cap SHALL be 100. `count` SHALL always be the number of cards in the group.

#### Scenario: More cards than the cap
- **GIVEN** board `alpha` has the default workflow and 101 cards in `approve`
- **WHEN** a client sends `GET /api/v1/overview`
- **THEN** group `waiting-on-me` has `count` 101 and holds exactly 100 entries

#### Scenario: A smaller cap
- **GIVEN** board `alpha` has the default workflow and three cards in `approve`
- **WHEN** a client sends `GET /api/v1/overview?limit=2`
- **THEN** group `waiting-on-me` has `count` 3 and its 2 entries are the first two of the order

#### Scenario: Counts only
- **GIVEN** card `<a>` is in `approve` and card `<x>` in `archive` on `build`
- **WHEN** a client sends `GET /api/v1/overview?limit=0`
- **THEN** every group has `entries` `[]`, group `waiting-on-me` has `count` 1 and group `recently-done` has `count` 1

### Requirement: One group
`?group=<id>`, one of the five group ids, SHALL make `groups` hold only that group, with its count and entries as in the full answer.

#### Scenario: The Dock badge's question
- **GIVEN** card `<a>` is in `approve` on `build` and card `<f>` in `awaiting-decision` on `docs`
- **WHEN** a client sends `GET /api/v1/overview?group=waiting-on-me`
- **THEN** the response status is 200, `groups` holds exactly one element, with `group` `"waiting-on-me"` and `count` 2, and its entries are, in the group's order, those for `<a>` and `<f>`, each with its `board_name`

#### Scenario: One group's count only
- **GIVEN** card `<a>` is in `approve` on `build` and card `<f>` in `awaiting-decision` on `docs`
- **WHEN** a client sends `GET /api/v1/overview?group=waiting-on-me&limit=0`
- **THEN** the response status is 200 and `groups` is `[{"group": "waiting-on-me", "count": 2, "entries": []}]`

### Requirement: Invalid parameters are refused
A request whose `limit` is not a whole number from 0 to 500 written as `0` or as decimal digits without a leading zero, whose `group` is not one of the five ids, or that gives `limit` or `group` more than once, SHALL be refused with 400 and the JSON error body.

#### Scenario: Bad limits
- **WHEN** a client sends `GET /api/v1/overview?limit=501`, then `?limit=-1`, then `?limit=ten`, then `?limit=1.5`, then `?limit=1&limit=2`, then `?limit=007`, then `?limit=+1`, then `?limit=`
- **THEN** each response status is 400 with a JSON `error` body

#### Scenario: Unknown group
- **WHEN** a client sends `GET /api/v1/overview?group=waiting`, then `?group=Stuck`, then `?group=stuck&group=recently-done`
- **THEN** each response status is 400 with a JSON `error` body

### Requirement: The same answer when nothing changed
Two answers between which no request changed anything and no time limit was passed SHALL be equal apart from `at`.

#### Scenario: Asked twice
- **GIVEN** boards `build` and `docs` have cards in every group but `stuck`, and neither has aging limits
- **WHEN** a client sends `GET /api/v1/overview` twice, one second apart, with no other request in between
- **THEN** the two bodies are equal once `at` is removed from both

### Requirement: The last event the answer reflects
`last_event` SHALL be the `id` of the latest event the server emitted before it computed the answer, or `null` when it has emitted none since it started. The answer SHALL reflect every event whose id sorts at or before `last_event`, and none after it.

#### Scenario: After a move
- **GIVEN** a subscriber is connected to `GET /api/v1/events/stream` and card `<a>` is in `propose` on `build`
- **WHEN** a client moves `<a>` to `approve` with actor `dispatcher`, the subscriber receives its `card.moved` event, and a client then sends `GET /api/v1/overview`
- **THEN** `last_event` equals that event's `id`, and group `waiting-on-me` holds `<a>`

#### Scenario: No event since the start
- **GIVEN** the server was just started on a data directory holding board `build` with a card in `approve`, and no write has been made since
- **WHEN** a client sends `GET /api/v1/overview`
- **THEN** `last_event` is `null` and group `waiting-on-me` holds the card

#### Scenario: A board create is not an event
- **GIVEN** the server was just started with an empty data directory
- **WHEN** a client creates board `build` and then sends `GET /api/v1/overview`
- **THEN** `last_event` is `null`

### Requirement: Changes move cards between groups
Every answer SHALL reflect the state of the cards, runs and workflows as they are when it is computed. In particular, a move, a claim, a report, a move that ends a run, a workflow replacement and an edit SHALL each be reflected in the next answer.

#### Scenario: Through a document review
- **GIVEN** card `<e>` is in `open-for-comment` on `docs`
- **WHEN** a client moves `<e>` to `revising` with actor `dispatcher`, claims it, reports `done` on `r1`, moves it to `awaiting-decision` with actor `dispatcher`, and moves it to `decided` with actor `owner`, sending `GET /api/v1/overview` after each step
- **THEN** `<e>` is held, in turn, by group `waiting-outside`; by no group; by group `agents-working`; by no group; by group `waiting-on-me`; and by group `recently-done`

#### Scenario: The owner clears a run
- **GIVEN** card `<p>` is in `propose` on `build` with an open claim `r1`
- **WHEN** a client reports `failed` on `r1` with actor `owner`, and then sends `GET /api/v1/overview`
- **THEN** group `agents-working` does not hold `<p>` and group `stuck` holds it with `reasons` `["run-failed"]`

#### Scenario: A replaced workflow changes the groups
- **GIVEN** board `alpha` has the default workflow and card `<i>` in `inbox`
- **WHEN** a client replaces the workflow of `alpha` with the default workflow in which the lane `inbox` has the kind `gate`, and then sends `GET /api/v1/overview`
- **THEN** group `waiting-on-me` holds `<i>` with `lane_name` `"Inbox"`

#### Scenario: A replaced workflow adds a limit
- **GIVEN** the server is stopped, card `<a>` is in `approve` on `build`, and its card file was edited to hold `lane_entered` 3 days before now
- **WHEN** the server is started, a client replaces the workflow of `build` with the `factory` example plus `"aging": {"approve": {"stuck_after": "2d"}}`, and then sends `GET /api/v1/overview`
- **THEN** group `stuck` holds `<a>` with `reasons` `["lane-aged"]`

#### Scenario: An edit shows in the entry
- **GIVEN** card `<a>` is in `approve` on `build`
- **WHEN** a client edits `<a>`'s title to `Renamed` with its revision, and then sends `GET /api/v1/overview`
- **THEN** the entry for `<a>` has `card.title` `"Renamed"`, still in group `waiting-on-me`

#### Scenario: A question shows in the entry
- **GIVEN** card `<a>` is in `approve` on `build`
- **WHEN** a client adds a question to `<a>` (the `card-comments` spec) and then sends `GET /api/v1/overview`
- **THEN** the entry for `<a>` has `card.open_questions` `["c1"]`, still in group `waiting-on-me`, and in no other group

#### Scenario: A new board's cards appear
- **GIVEN** the overview holds no card of board `gamma`
- **WHEN** a client creates board `gamma` without a workflow, creates a card on it, moves it to `verify`, and then sends `GET /api/v1/overview`
- **THEN** group `waiting-on-me` holds that card with `card.board` `"gamma"`

### Requirement: Aging emits no event
A card SHALL gain or lose the stuck reasons `lane-aged`, `run-aged` and `outcome-not-moved`, and leave group `recently-done`, by time alone, as the next answer computed after the limit shows. The server SHALL emit no event when that happens.

#### Scenario: Stuck after a minute
- **GIVEN** board `build2` was created with the `factory` example plus `"aging": {"approve": {"stuck_after": "1m"}}`, card `<a>` on it was moved to `approve` by `dispatcher` just now, and a subscriber is connected to the stream
- **WHEN** a client sends `GET /api/v1/overview` at once, and again 65 seconds later with no other request in between
- **THEN** the first answer's group `stuck` does not hold `<a>`, the second's holds it with `reasons` `["lane-aged"]`, and the subscriber received no event in between

### Requirement: Reads stay open for the overview
With identity on (the `actor-identity` spec), `GET /api/v1/overview` SHALL be answered as with identity off, without a token and whatever `Authorization` header it carries.

#### Scenario: Overview without a token
- **GIVEN** identity is on and card `<a>` is in `approve` on `build`
- **WHEN** a client sends `GET /api/v1/overview` without an `Authorization` header, and again with the header `Authorization: Bearer kaban_` followed by 64 zeros
- **THEN** each response status is 200 and group `waiting-on-me` holds `<a>`

### Requirement: Answer time
With 10 boards of 200 cards each, spread over every lane kind, and a run on every card in an `agent` lane, `GET /api/v1/overview` SHALL answer within one second, and so SHALL `GET /api/v1/overview?group=waiting-on-me&limit=0`, the read a badge makes.

#### Scenario: Two thousand cards
- **GIVEN** 10 boards with the `factory` example, each holding 200 cards spread over its lanes (made through the API or as card files written while the server was stopped), and a claim on every card in `propose` or `implement`
- **WHEN** a client sends `GET /api/v1/overview`
- **THEN** the response arrives within one second of the request, and the sum of the `count` values of `waiting-on-me` and `agents-working` equals the number of cards in `approve`, `verify` and `needs-input` plus the number of claims
- **AND** `GET /api/v1/overview?group=waiting-on-me&limit=0`, sent next, also arrives within one second of the request
