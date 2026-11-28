# Proposal

## Why

Since `add-board-workflows` and `add-runs`, every board has its own lanes with kinds, and agents work cards through runs. What waits on the owner is spread across boards: a card in a `gate` lane of one board, a failed run on another, a review waiting on someone outside on a third. Today he finds them only by opening each board. The macOS app's Dock badge still counts three lane names, which is wrong for any board with its own workflow.

The owner's brief asks for "one read-only view across all boards with five groups, derived from lane kinds and runs: waiting on me (any `gate`), agents working (open runs), waiting on the outside (`waiting`), stuck (failed runs, or past an aging limit), recently done. [...] It is a query, not a board; nothing is copied." This change is the server and command-line half of that view. The web page is the next change, `add-web-overview`. The macOS app will consume the same query, so its shape is a contract.

The change is done when, from outside the server, with two boards of different workflows, one can:

- read one answer that lists, across both boards, what waits on the owner, which cards have agents working, which wait on the outside, which are stuck and why, and what was recently done, with the count of each group;
- see each state change that should move a card between groups do so in the next answer: a move, a claim, a report, a move that ends a run, a workflow replacement, and time passing an aging limit;
- set aging limits in a board's workflow, read them back, and see a limit that names a missing lane, or has a bad duration, refused;
- produce a stuck card without waiting days, by writing a card file or a runs file with an older time while the server is stopped;
- print the same answer from a shell with `kaban overview`, as text and as JSON, for one group, or as counts only.

## What Changes

- **The overview query.** `GET /api/v1/overview` answers one JSON object for all boards:
  - `at`, the server's time of the answer;
  - `last_event`, the id of the latest event the answer reflects, or `null` when the server has emitted none since it started;
  - `groups`, the five groups in a fixed order: `waiting-on-me`, `agents-working`, `waiting-outside`, `stuck` and `recently-done`, each with its `count` and its `entries`.
  - It is a read: it writes nothing, emits nothing, stores nothing, and two reads with nothing changed in between answer the same apart from `at`.
- **The groups**, each derived from the boards' cards, workflows and runs as they are now:
  - `waiting-on-me`: every card in a lane of kind `gate`;
  - `agents-working`: every card whose `run` (the run of its current visit to its lane) is `claimed` or `running`;
  - `waiting-outside`: every card in a lane of kind `waiting`;
  - `stuck`: every card with at least one stuck reason, which are:
    - `run-failed`: its `run` ended `failed`;
    - `run-aged`: its `run` is still `claimed` or `running` and older than its lane's run limit;
    - `outcome-not-moved`: its `run` ended `done` or `needs-input` at least 60 seconds ago and the card is still in the lane, so no dispatcher made the workflow's move;
    - `lane-aged`: it has been in its lane longer than the lane's aging limit;
  - `recently-done`: every card in a lane of kind `done` that entered it within the last 7 days.
  - A card is in every group whose rule it meets. Only `stuck` can overlap with the others in practice (a card waiting on the owner for too long is in both). Each group's `count` counts that group, so a client shows each group's own number. The Dock badge uses the count of `waiting-on-me`.
  - A card in a `queue` lane is in no group unless it is stuck.
- **Entries.** Each entry holds the card as the card list returns it (every card field, never the body), the board's and the lane's names for people, the time the card entered its lane, and its stuck reasons (`[]` when it is not stuck). The card's `open_questions` and `run` keys say whether it has open questions, who is working on it since when, and which run failed or ended when.
- **Order and size.** Each group has a stated order: longest waiting first, oldest run first, newest done first, with board key and card number breaking ties. `?limit=<n>` (0 to 500, written `0` or without a leading zero, default 100) caps the entries of each group while `count` stays the true count, so `?limit=0` answers counts only. `?group=<id>` answers that one group.
- **Following changes.** No new event kind. A client that shows the overview connects to the event stream first, then reads the overview, and reads it again after any event whose id sorts after `last_event`. Aging has no event: a card becomes stuck by time alone, so a client also re-reads at least once a minute while it shows the overview.
- **Aging limits in the workflow.** A workflow may name, per lane, how long a card may sit there before it counts as stuck (`stuck_after`), and, for an `agent` lane, how long an open run may stay open (`run_stuck_after`), as in `"aging": {"approve": {"stuck_after": "2d"}}`.
  - A duration is a whole number of minutes, hours or days written `<n>m`, `<n>h` or `<n>d`, from 1 minute to 365 days.
  - The lane must exist and must not be of kind `done`, and `run_stuck_after` needs an `agent` lane. Anything else is refused with 400, naming the place.
  - Limits are returned with the workflow (`{}` when none), kept in the workflow file, and used by nothing but the overview. A board without limits has none, so nothing on it ages.
- **When a card entered its lane.** The server now records this for every card: `created` on create, the move's time on each move that changes the lane, untouched by edits, comments and runs. The card object keeps its keys; the overview shows the time as `lane_entered`. A card file holds `lane_entered` only when it differs from the card's `updated`, so most files do not change and a file without it reads as having entered its lane at its `updated`.
- **Reads stay open.** The overview is a GET, so with identity on it needs no token, as `add-actor-identity` leaves every read.
- **The command-line client** gains `kaban overview [<group>] [--counts]`: one header line per group with its count, then one line per entry, or with `--json` exactly the API's answer. It needs no board and no actor.

**BREAKING, for exact-key checks only:** workflow definitions returned by the API gain the key `aging` (`{}` when the workflow names none). Clients that ignore unknown keys are unaffected. The checks named under Impact must be updated with this change.

## Capabilities

### New Capabilities

- `overview`: the query across all boards: its address and parameters, the answer's shape, the five groups and their rules, stuck reasons, entries, order and limits, `last_event`, aging by time alone without events, reads staying open, and its cost.
- `cli-overview`: the client's `overview` command, its group argument, `--counts`, its text and JSON output and its refusals.

### Modified Capabilities

- `board-workflows`:
  - Changed: "Workflow definition shape", "Definitions in a request" and "The default workflow" (the key `aging`).
  - Added: aging limits per lane, their durations, which lanes may carry them, aging limits in the workflow file, and the server not acting on them outside the overview.
- `cards`: added "Lane entry time" (when a card entered its lane, recorded by create and moves only).
- `card-files`: added the lane entry time in a card file and files without it.
- `cli-basics`: added the overview command in the help and its settings (no board, no actor).

`boards`, `card-events`, `request-safety`, `server-config`, `web-app-serving`, `card-runs`, `card-comments`, `actor-identity`, `access-tokens`, the other `cli-*` capabilities and every `web-*` capability do not change. The web page is `add-web-overview`.

## Order with the changes in flight

This change is written against the specs as they will stand once these changes are built and archived, all before this one is built. No delta of those changes is edited here.

- `add-board-workflows` (built and archived): lane kinds, `previous_lane`, `lane_revision`, the workflow file and its plain scalar rule, `workflow.replaced`.
- `add-web-card-panel` and `add-web-board-lanes`: no requirement of theirs changes here. The web board ignores unknown workflow keys (`add-web-board-lanes`, design), so `aging` does not disturb it.
- `add-actor-identity`: "Reads stay open" covers the overview.
- `add-card-comments`: `open_questions` and `comment_count` on every card object, which entries carry.
- `add-runs`, as amended (one run per visit to a lane; the card's `run` is the run of its current visit, open or ended, with exactly `id`, `state`, `runner`, `claimed_by`, `claimed`, `started` and `ended`, and `null` after a move): the card's `run` key, run states, the runs file, `run.changed`, and the texts of "Workflow definition shape", "Definitions in a request" and "The default workflow", which this change modifies further. Each MODIFIED requirement here is copied in full, with all its scenarios, from the `add-runs` delta. The only edits are this change's own:
  - the key `aging` in the shape, the request form and the default workflow;
  - the scenario "Unknown key in a definition" now uses the top-level key `nudges`, because `aging` is no longer unknown;
  - a scenario "Null aging is no aging" in "Definitions in a request".

  "Workflow definition shape" is also worded a little more tightly than its source ("each transition SHALL have exactly", "`actors` SHALL have exactly"), with the same meaning, so that it stays within the length strict validation allows.

  This change's deltas must be archived after `add-runs`'. If any of those changes is amended before it is archived, the MODIFIED requirements here are re-checked against the archived specs before the build starts (task 1.1).

Two further changes are planned and may be archived before or after this one:

- `add-stream-ping` adds a `stream.ping` message with no event id. It does not affect `last_event`, which names events only.
- `add-tolerant-card-files` takes up valid hand edits while the server runs and makes an invalid card file an unavailable card instead of stopping the start. If it is archived first:
  - `lane_entered` joins the keys a hand edit cannot change, which this change's "Lane entry time" already requires;
  - the scenario "Lane entry time that is not a timestamp" ends as that change says for an invalid card file (the card is unavailable and in no group), not with a refused start;
  - task 1.1 re-checks both.

## Impact

- **New API surface:** `GET /api/v1/overview` with `limit` and `group`; the workflow key `aging` in requests, answers and `workflow.yaml`. The OpenAPI document describes them. The client's and the web app's saved snapshots are refreshed.
- **Data directory:** card files gain the frontmatter key `lane_entered` only when a card is edited after it entered its lane. Existing files load unchanged and are not rewritten. `workflow.yaml` gains an optional `aging` block.
- **Server (`server/`):** aging limits in the workflow parser and file, `lane_entered` in the card model and the Markdown store, a pure overview function over the held boards, workflows, cards and runs, the id of the last published event, and one route. No new dependency.
- **Client (`cli/`):** one command. No new dependency.
- **Web (`web/`):** no change in behaviour here; its API types learn `aging` with `add-web-overview`.
- **macOS app:** can read `waiting-on-me` with `GET /api/v1/overview?group=waiting-on-me`, its count for the Dock badge in place of three lane names and its entries for the list of cards. That is its own change in its own repo.
- **`README.md`:** the overview, aging limits and the client command.
- **Exact-key checks to update with this change (the verifier's, not edited here):**
  - `board-workflows`: "Keys of a returned definition", "Default workflow in full" and "Left-out keys are filled in" (the key `aging`), and "Unknown key in a definition" (it used `aging` as its unknown key; now `nudges`);
  - any standing check that compares a whole workflow answer with a fixed object.
  - none for the overview itself, which is new; its entry has exactly `card`, `board_name`, `lane_name`, `lane_entered` and `reasons`.

  No card-key check changes: card objects keep their keys, and a created or moved card's file keeps its keys.
- **Not in this change, each a later change:**
  - the web overview page, runs shown on the web board (`add-web-overview`, next);
  - the macOS app using the query (its own repo);
  - notifications and nudges;
  - a dispatcher (`kaban-dispatcher`, a separate program);
  - triage or ranking;
  - editing aging limits in the page (they are edited by replacing the workflow, as everything else in it);
  - watchers that move cards out of `waiting` lanes;
  - a "next change at" time in the answer, so a client could re-read exactly when aging next changes it.

## Remaining assumptions

The owner reviews this change once, at the end. Everything below was settled without asking him. Items 1 to 8 were decided by the orchestrator in his place; items 9 onward by the planner. Each says why.

1. **Orchestrator: one query across all boards,** read-only, answering the five groups, each a list of entries that name the board and carry the card's public fields a list needs (never the body), with the count of each group. It copies and stores nothing; asked twice with nothing changed, it answers the same. Reason: the brief's "a query, not a board".
2. **Orchestrator: the groups.** Waiting on me: every card in a `gate` lane. Agents working: every card with an open run (since the `add-runs` amendment: whose `run` is `claimed` or `running`). Waiting on the outside: every card in a `waiting` lane. Stuck: see 4. Recently done: cards that entered a `done` lane within a stated number of days. Cards in `queue` lanes are in no group. Whether a card can be in two groups, and what an open question adds, were left to the planner (items 13 and 15).
3. **Orchestrator: aging limits come into the workflow now,** per lane, stored, validated, returned with the workflow and used by nothing but this query. A board without limits has none. The duration's form, and whether a limit may also bound an open run, were left to the planner (items 10 and 11).
4. **Orchestrator: stuck** is a card whose latest run ended `failed` while it is still in that lane at that `lane_revision`; a card in its lane longer than the lane's aging limit; and, if adopted, a card whose open run is older than its lane's run limit. Each stuck entry says why. Added after the `add-runs` amendment: a card whose run ended `done` or `needs-input` and that nobody moved counts as stuck, with its own reason, after a short fixed time (item 28). How long a card has been in its lane is measured from what the card records, with a field added only if nothing serves (item 16).
5. **Orchestrator: order and limits.** A stated order inside each group, a limit on entries per group with the true count still reported, and a stated cost (items 18 to 20).
6. **Orchestrator: following changes.** No new event kind. A client re-reads the overview when events arrive; the query gives it what it needs to do so safely. Aging has no event; a card becomes stuck by time alone, and clients re-read on an interval (items 21 and 22).
7. **Orchestrator: the command-line client** gains one command that prints the overview as text and as JSON under the client's existing rules, with a way to ask for one group and for counts only (items 24 to 26).
8. **Orchestrator: reads stay open** as the identity change leaves them.
9. **The address is `GET /api/v1/overview`,** outside any board. Reason: it crosses boards, as the event stream does at `/api/v1/events/stream`.
10. **A duration is `<n>m`, `<n>h` or `<n>d`,** a whole number from 1 without leading zeros and one lowercase unit, from 1 minute to 365 days, returned exactly as given. Reason: the brief writes `2d`; minutes let a check produce aging in a minute; a year is far above any real limit and keeps arithmetic small. In `workflow.yaml` such a value starts with a digit, so the plain scalar rule of `add-board-workflows` requires it quoted (`"2d"`). The server writes it quoted; an unquoted value in a hand-written file stops the start. **Risky; see the report.**
11. **A run limit is adopted:** `run_stuck_after`, only on `agent` lanes, measured from the run's `claimed`. Reason: a dispatcher that died leaves a run open for ever, and `add-runs` left timing out a run to this change. Measuring from `claimed` is the one time every open run has; a run has no heartbeat to measure progress by.
12. **The aging block** is `aging`, an object keyed by lane slug, each value with the optional keys `stuck_after` and `run_stuck_after`. The full form gives every listed lane both keys, `null` where unset, and leaves out a lane with neither, as `outcomes` does. A `done` lane may carry neither. Reason: the brief's sketch, with names that say what the limit does. `nudge_after` would promise a notification this change does not make.
13. **A card is in every group whose rule it meets,** and each group's count counts that group. Reason: the simplest honest rule. A card waiting on the owner for too long must stay in "waiting on me", which the Dock badge counts, and must also show as stuck. A client that wants one number shows one group's count, not a sum.
14. **A card in a `queue` lane can be stuck** when its lane has an aging limit; it is in no other group. Reason: an inbox that nobody triages is exactly what an aging limit is for. No example or default workflow sets such a limit.
15. **An open question adds no group membership.** Each entry carries the card's `open_questions`. Reason: in the brief's model a question goes with a move to a `gate` lane, which already puts the card in "waiting on me"; a second rule would count the same wait twice.
16. **A field is added: the lane entry time.** `updated` changes with every edit and `lane_revision` is a number, so nothing the card records says when it entered its lane. The time is not added to the card object, whose exact key set four changes are already settling; the overview shows it as `lane_entered`. A card file holds it only when it differs from `updated`, which keeps every existing file and every created or moved card's file as it is, and lets a check write an old time into a stopped server's card file. A file without it reads as `updated`, which for an old file edited after its last move is later than the true entry, so an old card can only look younger, never falsely stuck. **Risky; see the report.**
17. **Time is measured by the server's clock at the answer,** in whole seconds: `at` is that moment and every rule compares with it. Lane-aged when `at` is at or after `lane_entered` plus the limit; run-aged when `at` is at or after the run's `claimed` plus the limit; recently done when `lane_entered` is at or after `at` minus 7 days. A time in the future counts as age zero. Reason: one stated clock that a check can reason about with a margin.
18. **Order:** `waiting-on-me`, `waiting-outside` and `stuck` by `lane_entered`, oldest first; `agents-working` by the run's `claimed`, oldest first; `recently-done` by `lane_entered`, newest first. Ties: board key, then card number, both ascending. Reason: the card that has waited longest is the one to look at first; for done work, the latest is the news.
19. **`limit` is 0 to 500, default 100** (its form: item 33), applied to each group's entries after ordering; `count` is always the true count. `group` names one group. A bad value of either, or either given twice, is 400. Reason: 100 cards per group is more than one screen; `limit=0` is the cheapest answer for a client that needs counts only.
20. **Cost:** the query works on what the server already holds in memory: one pass over every card of every board, reading each card's `run`, then a sort per group. For the data directory the standing specs assume (a handful of boards of tens to hundreds of cards each), that is well under ten milliseconds and an answer of at most a few hundred kilobytes. It reads no file. Reason: no index or cache to keep right.
21. **`last_event`** is the id of the latest event the server emitted before it computed the answer, under the same lock as every write, or `null` when it has emitted none since it started. Events whose id sorts at or before it are reflected in the answer. Reason: a client that connects to the stream first and then reads the overview can tell which events it still has to act on, without a replay.
22. **Which events can change which groups** (design decision 6): `card.moved` any group; `run.changed` agents working and stuck; `workflow.replaced` any group; `card.updated` and `card.commented` no membership, but the entries' fields. Clients re-read on every event after `last_event` rather than reasoning per kind. A client showing the overview re-reads at least once a minute. Reason: the rule is short, and per-kind shortcuts are a client's own optimisation.
23. **Recently done means 7 days.** Reason: the orchestrator's default; nothing argues for another number. It is fixed, not a parameter.
24. **The client command is `kaban overview [<group>] [--counts]`,** the group read as lane names are and checked against the five ids (exit 2 otherwise), `--counts` sending `limit=0`. Reason: one command, as asked; the server narrows the answer, so `--json` stays exactly the API's answer.
25. **Its text output** is one header line per group (id and count) and, under it, one indented line per entry: board, card id, lane, what the group needs (the time in the lane, the run's state, runner and claim time, the stuck reasons, or the time done), `question` when the card has an open question, and the title; then `and <n> more` when entries were cut. Reason: readable in a terminal, every value a check needs on one line.
26. **The command ignores the board setting and needs no actor.** Reason: it crosses boards and only reads; a `KABAN_BOARD` set in the environment must not make it fail.
27. **The examples stay as they are.** `examples/workflows/factory.yaml` gains no aging block; scenarios add limits inline. Reason: the example files are part of `add-board-workflows`' scenarios, and the brief's `2d` is a sketch, not the owner's decision on his real board.

### After the `add-runs` amendment (2026-11-28)

The orchestrator amended `add-runs` (one run per visit to a lane; the card's `run` is that visit's run, open or ended) and decided item 28 in the owner's place. Items 29 and 30 are the planner's.

28. **Orchestrator: an outcome nobody acted on is stuck.** A card whose `run` ended `done` or `needs-input` and that is still in the lane counts as stuck, with the reason `outcome-not-moved`, once the run has been ended for 60 seconds or more. Reason: it means no dispatcher is making the workflow's move. 60 seconds is the orchestrator's lean; a dispatcher acting on the event moves the card within a second or two, and a minute keeps the scenario short. A card in an `agent` lane whose `run` is `null` is still caught only by the lane's aging limit.
29. **The groups are stated on the card's `run`.** Agents working: `run.state` is `claimed` or `running`. `run-failed`: `run.state` is `failed`, which by the amendment is always the current visit. `run-aged`: measured from `run.claimed` while the state is `claimed` or `running`. Reason: one field every client already holds; the overview needs no second view of runs.
30. **`failed_run` is removed from the entry.** It held the run's `id` and `ended`, which `card.run` now carries, and `ended_by`, which `card.run` does not. Who ended a failed run is in `GET .../runs/<run>`; no client of the overview needs it to show why a card is stuck. Reason: one place for one fact. The entry has exactly `card`, `board_name`, `lane_name`, `lane_entered` and `reasons` (with `board_name`, item 31).
31. **Orchestrator (from the macOS app's plan): the entry gains `board_name`,** the display name of the card's board, as `lane_name` is the lane's. Reason: a client that shows entries from several boards would otherwise read the board list too and need a rule for a board it has not seen. The client's text output keeps printing the board key, which is what `--board` takes.

### After the code reviews (2026-11-28)

The independent code review of the build raised the points below; the orchestrator decided them in the owner's place.

32. **Orchestrator (code review): open questions outside gate lanes are not counted; left to the owner.** Counting a card with an agent's open question in `waiting-on-me` whatever its lane was considered and withdrawn. Reason: `waiting-on-me` stays the cards in gate lanes, as the web badge, the macOS app and the owner's own rule for his board define it; whether open questions elsewhere should count is an open point for the owner.
33. **Orchestrator (code review): `limit` is written as `0` or as digits without a leading zero** (`^(0|[1-9][0-9]*)$`), from 0 to 500; `007`, `+1` and an empty value are 400 like any other bad value. Reason: one spelling per number, as the duration's rule has.
34. **Orchestrator (code review): a badge read costs no full read.** A request for counts only (`limit=0`) or for one group builds entries only for what it returns; the one-second bound holds for `?group=waiting-on-me&limit=0` too. Reason: the macOS app reads the badge often.
35. **Orchestrator (code review): the client refuses an entry it cannot print.** Without `--json`, an answer missing a key the text output prints (for example the `runner` of a run in `agents-working`) is not an overview: exit 6, as for any other missing printed key.
