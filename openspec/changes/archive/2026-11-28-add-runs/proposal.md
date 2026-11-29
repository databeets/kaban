# Proposal

## Why

Since `add-board-workflows`, a board's lanes have kinds, and entering a lane of kind `agent` means an agent should work the card. Nothing records that work yet. A dispatcher that wants to start an agent has no safe way to say "this card is mine", so two dispatchers watching the same stream would both start one. An agent has nowhere to report that it finished, needs input or failed. The owner cannot see from the board which cards an agent is working on.

The owner's brief keeps Kaban passive: it owns state and rules and emits events, never starts an agent and holds no agent credentials. An agent never moves its own card. It reports an outcome, and the dispatcher makes the move the workflow names for that outcome. This change adds the record those rules need: a **run**, one agent attempt on one card in one `agent` lane.

The change is done when, from outside the server, one can:

- have two dispatchers try to claim the same card in an `agent` lane at the same lane revision, one after the other or at once, and see exactly one succeed and the other refused without effect;
- as the dispatcher that succeeded, or the agent it named, mark the run running and report its outcome with a note and a cost;
- see each of those changes as an event on the existing stream;
- see in the card list which cards have an agent working on them, which have not been tried in their current visit to the lane, and how the last attempt ended;
- after the outcome, read from the board's workflow which lane the card goes to, and make that move as an ordinary move, refused if the card has left that visit meanwhile;
- ask the server which actor a token stands for;
- do all of the above from a shell with the `kaban` client.

## What Changes

- **Runs.** A run belongs to one card and records one attempt while the card sits in one lane of kind `agent`, tied to the card's `lane_revision` at the claim. A run has an id (`r1`, `r2`, ... per card), a state, the lane's `skill` and `runner` names as they were at the claim, who claimed it, the one actor it names as its reporter, its times, and, once it ends, who ended it and why, an optional note, an optional cost in US dollars, and, for `needs-input`, optionally the id of the question comment the agent wrote on the card.
- **States.** `claimed`, then `running`, then one of `done`, `needs-input` or `failed`, which end the run. A run is never reopened.
- **One run per visit to a lane.** A card has at most one run for each `lane_revision`. A later attempt, after any outcome, is a new run in a new visit: the card leaves the lane and enters it again.
- **Claiming.** `POST /api/v1/boards/<board>/cards/<id>/runs` with `{"actor", "lane_revision", "reporter"?}` answers 201 with the new run. Only an actor of kind `dispatcher` under the board's workflow may claim (403 otherwise). A claim is refused with 409, without effect, and with a `reason` saying which rule refused it, when:
  - the card is not in an `agent` lane (`not-agent-lane`);
  - the stated `lane_revision` is not the card's (`lane-revision`);
  - the card already has a run for its current `lane_revision`, open or ended (`run-exists`); the body then also carries `run`, that run's summary, so a dispatcher whose claim answer was lost sees whether the run is its own;
  - the card depends on a card that is not in a `done` lane (`blocked`);
  - the card holds the most runs allowed (`runs-full`);
  - the card's runs file was changed by hand (`file-changed`).
- **Reporting.** `POST /api/v1/boards/<board>/cards/<id>/runs/<run>/report` with `{"actor", "state", "note"?, "cost_usd"?, "question"?}` marks the run `running` or ends it with an outcome. The claimer or the run's reporter may report. In addition, any actor of kind `owner` or `dispatcher` may end any open run as `failed`, which is how a stuck run is cleared; this does not allow a new claim in the same visit. A report on an ended run is refused with 409 (`run-ended`).
- **Kaban stays passive.** Reporting an outcome moves nothing. A claim and a report never change the card's own fields, revision, `updated` or file.
- **A card that leaves its lane ends its open run.** Every move that changes the lane of a card with an open run ends that run as `failed` with `end_reason` `card-moved`, in the same step as the move. The runs file is written before the card's file; if the card's file then cannot be written, the run stays ended, `run.changed` is emitted, the move answers the error, the card stays where it was, and the visit keeps that run. A move within the lane, an edit, a comment and a workflow replacement leave runs alone; a run left open in a lane that a replacement turned into another kind stays open and is started and reported as before.
- **The card shows the run of its current visit.** Every card object gains the read-only key `run`: `null` when the card has no run for its current `lane_revision`, otherwise that run, open or ended, as `id`, `state`, `runner`, `claimed_by`, `claimed`, `started` and `ended`. A move to another lane makes it `null`. An agent is working on the card when `run.state` is `claimed` or `running`. The card list carries it.
- **A move may be conditional on the visit.** A move may carry `lane_revision`; when it is not the card's, the move is refused with 409 in the form of the stale-`revision` refusal (`error` and `card`) and nothing changes. An edit of the card's text does not make it stale, as it does `revision`.
- **Who am I.** `GET /api/v1/whoami` answers `{"identity": false, "actor": null}` with identity off, and `{"identity": true, "actor": <the token's actor>}` with identity on and a valid token. With identity on and no valid token it is refused as a write is (401 with the same header, or 503 when the tokens file cannot be used), with an `error` text that does not speak of changes, and the server logs the write's refusal line with `request` in place of `write`.
- **Reading runs.** `GET /api/v1/boards/<board>/cards/<id>/runs` lists a card's runs, newest first. `GET .../runs/<run>` reads one. `GET /api/v1/boards/<board>/open-runs` lists the open runs of a board, so a restarting dispatcher can find what it had claimed.
- **Events.** A new event kind, `run.changed`, for each claim, each change to `running` and each end of a run, in the one id sequence, on the board filter, with the run's public fields and never the note's text. A move that ends a run emits `run.changed` and then `card.moved`.
- **Outcomes in the workflow.** A workflow may name, for each `agent` lane, the lane a card goes to for each outcome (`"outcomes": {"propose": {"done": "approve", "needs-input": "needs-input"}}`). Each target must be a lane of the board, and the move to it must be one the workflow allows a `dispatcher` from that lane. The server stores, validates and returns outcomes, and does not act on them.
- **Limits.** A note is at most 4,000 code points, not blank, with the card body's character rules. A cost is a JSON number from 0 to 100,000; negative zero is stored and answered as `0`. A card holds at most 200 runs. Every refused request changes nothing and emits nothing.
- **Plain files.** A card's runs live in `boards/<board>/cards/<id>.runs.jsonl`, created with the first claim: one JSON object per run, oldest first, each exactly the run as the API returns it. The server replaces the whole file in one step on each change and never touches the card's own file for a run.
  - A runs file changed by hand while the server runs is never overwritten: claims and reports on that card are refused with 409 and `reason` `file-changed`, and so is a move that would end its open run.
  - At start, an invalid runs file, one for a card that does not exist, one with two runs for the same `lane_revision`, a run whose `lane_revision` is greater than the card's, a run of the card's current `lane_revision` in another lane, or an open run whose lane revision is not the card's, stops the server and names the file. A carriage return before a line's line feed, or spaces around its JSON object, are accepted; the server writes its own form at its next write of the file.
- **One server per data directory.** At start, before reading any board, the server takes an exclusive advisory lock, without waiting, on `.kaban.lock` in the data directory (created when missing, never deleted, belonging to no board) and holds it until it exits. A second server on the same data directory exits with a non-zero status without listening, after a line naming the data directory.
  - A server that stops with runs open starts with them still open.
- **No timeouts.** The server never ends a run because of its age.
- **The command-line client** gains `kaban run claim`, `run start`, `run report`, `run list`, `run show` and `run open`, and `kaban whoami`, in text and as JSON, under the client's existing settings, error forms and exit codes. A claim refused because the visit already has a run is a conflict (exit 5), and its error carries that run. `card move` gains `--lane-revision`. `kaban watch` also prints `run.changed` events, and `card wait` ignores them.
- **Events are unchanged by the visit rules.** `card.moved` keeps its eleven keys; its `revision` is the card's new `lane_revision`. `run.changed` keeps its nineteen keys.

**BREAKING, for exact-key checks only:**

- Card objects gain the key `run`.
- Workflow definitions returned by the API gain the key `outcomes` (`{}` when the workflow names none).
- Clients that ignore unknown keys are unaffected. The black-box checks named under Impact must be updated with this change.

## Capabilities

### New Capabilities

- `card-runs`: runs through the API. It covers claiming and its refusals, one run per visit, reporting progress and outcomes, who may report, the note, cost and question, reading a card's runs and a board's open runs, a move ending an open run, and the card's `run` key.
- `cli-runs`: the client's `run` commands, their options, their text and JSON output and their refusals.

### Modified Capabilities

- `cards`:
  - Changed: "Card fields" and "Read one card" (the key `run`), "Dependencies" (a blocked card cannot be claimed; moves are still never refused for dependencies), and "Invalid move is refused without effect" (the key `lane_revision`).
  - Added: "Optional lane revision on a move".
- `card-events`: added `run.changed`, its emission and shape, the board filter, its place in the one id order, its message format, and the order of the two events of a move that ends a run.
- `card-files`:
  - Added: the runs file, its format, its place, runs surviving a restart, runs agreeing with their card, lines in a person's form, an invalid runs file stopping the start, and a hand-edited runs file not being overwritten.
  - Changed: "Hidden entries are ignored" (the lock file `.kaban.lock` is the one hidden entry the server creates).
- `server-config`: added one server per data directory (the lock on `.kaban.lock`) and the lock file belonging to no board.
- `request-safety`: added where the run refusals and a stale `lane_revision` on a move sit in the order of checks, and line breaks allowed in a run's note.
- `actor-identity` (from `add-actor-identity`): added `GET /api/v1/whoami`, its refusal with identity on, an exception to "Reads stay open", and its line in the log.
- `board-workflows` (standing since `add-board-workflows` was archived):
  - Changed: "Workflow definition shape", "Definitions in a request" and "The default workflow" (the key `outcomes`).
  - Added: outcomes per `agent` lane, their validation, outcomes kept in the workflow file, and the server not acting on them.
- `cli-basics`: added the run commands in the help, their board and actor settings, a run's note in text output, and `whoami` (the command, the token it sends, its refusal).
- `cli-boards-and-cards`: added `card move --lane-revision`.
- `cli-workflows`: changed "A workflow file is sent whole", copied in full; its scenario "Keys the client does not know are sent" appends `nudges: {}` instead of `outcomes: {}`, since the `factory` file now holds an `outcomes` block and the key would be given twice.
- `cli-events`:
  - Changed: "Watch events" (prints `run.changed` too).
  - Added: run events as text and as JSON, and `card wait` ignoring them.

`boards`, `access-tokens`, `card-comments` and the `web-*` capabilities do not change.

## Order with the changes in flight

This change is written against the specs as they will stand once these approved changes are built and archived, all before this one is built. No delta of those changes is edited here.

- `add-board-workflows` (archived since this change was first planned): lane kinds, `skill` and `runner`, actor kinds, `previous_lane`, `workflow.replaced`, and the texts of "Workflow definition shape", "Definitions in a request" and "The default workflow", which this change modifies further.
- `add-actor-identity`: with identity on, a claim and a report are writes like any other. They need a token and are made as the token's actor. Nothing here restates that. This change adds `whoami` to its `actor-identity` capability as ADDED requirements only, stated as exceptions to its "Reads stay open", and to the client's "Token sent on writes only" and "Unusable token setting".
- `add-card-comments`: questions on a card, which a `needs-input` report may name, and the texts of "Card fields", "Read one card" and "Watch events", which this change modifies further.

Each MODIFIED requirement here was copied from the latest delta that changes it (`add-card-comments` for "Card fields", "Read one card" and "Watch events"; the standing `board-workflows` spec, archived from `add-board-workflows`, for the three workflow requirements, re-checked against it at the first amendment; the standing spec for "Dependencies", "Invalid move is refused without effect" and, since the third amendment, `card-files`' "Hidden entries are ignored"). The only edits are this change's own. Three texts are also worded a little more tightly than their source, so that they stay within the length strict validation allows, with the same meaning: "Card fields" (`depends_on`, "a list" for "which SHALL be a list"), "Watch events" (its last sentence), and "Invalid move is refused without effect" ("a card on another board" for "a card that exists on another board"). Its deltas must be archived after those. If any of them is amended before it is archived, this change's MODIFIED requirements are re-checked against the archived specs before the build starts (tasks 1.1 and 7.1).

Two exceptions are stated as ADDED requirements rather than by modifying requirements that two changes in flight already modify:

- a run's `note` may hold line breaks and tabs (`request-safety`), as the card body and a comment's text may;
- the note's line feeds and tabs are kept in `run show` text output (`cli-basics`).

## Impact

- **New API surface:**
  - `POST` and `GET` on `/api/v1/boards/<board>/cards/<id>/runs`;
  - `GET` on `.../runs/<run>`;
  - `POST` on `.../runs/<run>/report`;
  - `GET` on `/api/v1/boards/<board>/open-runs`;
  - `GET` on `/api/v1/whoami`;
  - the optional `lane_revision` in a move;
  - the card key `run`, the workflow key `outcomes`, and the `run.changed` event.

  The OpenAPI document lists them. The client's and the web app's saved snapshots are refreshed.
- **Data directory:** the lock file `.kaban.lock` at its top, created at the first start of a server with this change and left in place; a new optional file per card, `boards/<board>/cards/<id>.runs.jsonl`, and an optional `outcomes` block in `workflow.yaml`. Existing data directories load unchanged. No runs file is written until a card is first claimed, and card files never change for a run.
- **Server (`server/`):** a run model, the runs file in the Markdown store, six routes (five for runs and `whoami`), the lock on the data directory at start, the move's `lane_revision`, service methods under the existing writer lock, the move ending an open run, one event type, and outcomes in the workflow parser. No new dependency.
- **Client (`cli/`):** the six `run` commands, `whoami`, `card move --lane-revision`, and one more event kind in `watch`. No new dependency.
- **Web (`web/`):** no change in behaviour. It ignores the new keys and the new event type, and refreshes its OpenAPI snapshot at its next change. Showing runs on the board comes with the overview.
- **macOS app:** ignores the new keys and event type.
- **`README.md`:** runs through the API, the runs file and its hand-edit rule, outcomes in a workflow, and the client commands.
- **Exact-key checks to update with this change (the verifier's, not edited here):**
  - `cards`: "Created card has every field" and "Read a card with its body" (the key `run`), and any check that a move body with an unknown key is refused using `lane_revision` as that key;
  - `board-workflows`: "Keys of a returned definition", "Default workflow in full" and "Left-out keys are filled in".
- **Not in this change, each a later change:**
  - the dispatcher itself (`kaban-dispatcher`, a separate program);
  - the overview across boards, aging limits and "stuck" detection (`add-overview`), including timing out a run;
  - the web board showing runs (with the overview);
  - retries and scheduling policy;
  - budgets enforced against `ai_budget_usd`;
  - sandboxes and anything about how an agent is started;
  - deleting runs, or picking up a hand-edited runs file without a restart.

## Remaining assumptions

The owner reviews this change once, at the end. Everything below was settled without asking him. Items 1 to 11 were decided by the orchestrator in his place; items 12 to 38 by the planner; the first amendment (items 39 to 48) by the orchestrator after the dispatcher was planned, with its details by the planner; the second (items 49 to 51) likewise; and the third (items 52 to 59) by the orchestrator after the code review, with its details by the planner. Items marked *superseded* are kept for the record and point to the item that replaces them. Each says why.

1. *Refined by item 39.* **Orchestrator: a run** is one attempt on one card while it sits in one lane of kind `agent`, tied to the card's `lane_revision` at the claim. A card has at most one open run. A claim is refused, without effect, when the card is not in an `agent` lane, when the stated `lane_revision` is not the card's, when the card already has an open run, or when the card is blocked (it depends on a card that is not in a `done` lane). The refusal says which.
2. **Orchestrator: who.** A claim is made by an actor of kind `dispatcher` under the board's workflow. Progress and outcome are reported by the claimer, or by the one actor the claim names as the runner, so that an agent can report for itself without being able to touch other runs (rule settled in item 18).
3. **Orchestrator: states** `claimed`, `running`, then one of `done`, `needs-input`, `failed`, which end the run. A run records the lane's `runner` and `skill` names at the claim, who claimed it, the runner actor, its times, an optional plain-text note limited in size, an optional cost in US dollars, and for `needs-input` optionally the id of the question comment.
4. **Orchestrator: Kaban stays passive.** Reporting an outcome does not move the card; the dispatcher moves it. A workflow may name, for each `agent` lane, the lane a card goes to for each outcome. It is stored, validated (a lane of the board, and a move the workflow allows a dispatcher from that lane) and returned, and the server does not act on it.
5. **Orchestrator: when the card leaves the lane** while a run is open, the server ends that run as `failed`, with a reason that says the card moved. A run is never reopened.
6. *Refined by item 40.* **Orchestrator: every card object** says whether it has an open run, and if so its id, state, runner name and when it started.
7. **Orchestrator: events.** Each run change is an event on the existing stream, in the one id sequence, with the board filter, carrying the run's public fields and never the note's text.
8. **Orchestrator: reading.** A card's runs are listed newest first, and a board's open runs can be listed.
9. **Orchestrator: storage.** Runs live in plain files in the data directory, per card, beside the card's file and separate from it, readable by a person and parseable in any language, with hand-edit and start rules in the spirit of the card and comment files. A server that stops with runs open starts with them still open.
10. **Orchestrator: the client** can claim a run, mark it running, report an outcome with a note (from an option, a file or standard input) and a cost, and list and show runs, in text and as JSON, under its existing rules. A claim refused because someone else holds the card is a conflict.
11. **Orchestrator: no timeouts here.** An owner or a dispatcher can end any open run as `failed`. Aging limits belong to the overview change.
12. **Two new capabilities, `card-runs` and `cli-runs`.** File, event, request-safety, workflow and client-basics rules go into the standing capabilities as ADDED requirements, as `add-card-comments` did. Reason: runs are a behaviour of their own, with many rules; the client's run commands are a group of their own, unlike comments, which fit beside the card commands.
13. **Run ids are `r<n>` per card,** `r1` for a card's first run and one more for each after it, never reused. Reason: the same pattern as comment ids. They are short to type in a shell, and the key `<card>:run:<run>:<state>` cannot equal any other event's key.
14. **The run object has exactly 18 keys:** `id`, `board`, `card`, `lane`, `lane_revision`, `state`, `skill`, `runner`, `claimed_by`, `reporter`, `claimed`, `started`, `ended`, `end_reason`, `ended_by`, `cost_usd`, `question` and `note`. Reason: everything decided above, with `board` and `card` so a run read from the board's open list stands on its own. The actor the claim names is called `reporter`, because `runner` is already the lane's runner profile name.
15. **Addresses:** runs live under their card (`.../cards/<id>/runs`, `.../runs/<run>`, `.../runs/<run>/report`), and a board's open runs at `/api/v1/boards/<board>/open-runs`. Reason: a run belongs to one card, as a comment does. The open list needs its own address because it crosses cards.
16. **One report address with a `state` field,** not one address per state. Reason: one request shape for every change. The checks per state are stated in the specs.
17. **A claim body is `actor`, `lane_revision` (required, a positive integer) and `reporter` (optional).** Reason: the lane revision is what makes two claims for the same entry into the lane collide. Without it, a dispatcher acting on an old event could claim a later visit of the card to the lane.
18. **Who may report:** `running`, `done` and `needs-input` only by the claimer or the reporter (exact names); `failed` also by any actor of kind `owner` or `dispatcher` under the board's workflow; anyone else gets 403. With identity off, this guards against mistakes, such as an agent reporting under another run's id. With identity on, an agent's token can report only runs that name its actor, a dispatcher's token cannot report another dispatcher's outcome, and neither can claim as the other. Reason: the smallest rule that lets an agent report for itself, lets a stuck run be cleared, and keeps an agent off other runs.
19. **`running` comes only from `claimed`;** asking for it again on a running run answers 200 unchanged with no event; an outcome may come from `claimed` or `running`. Reason: an agent that fails before it starts must still be able to say so, and a repeated "started" after a lost answer must be harmless.
20. *Superseded by item 39.* **One reported outcome per lane revision.** A claim is also refused (`outcome-reported`) when a run at the card's current lane revision ended `done` or `needs-input`. A run that ended `failed` does not block a new claim. This refusal is added to those of item 1. Reason: between an agent's `done` and the dispatcher's move, a second dispatcher, or the same one restarted, would otherwise start the same step again, which is what the brief's rule "a second claim for the same card and `lane_revision` is refused" exists to stop. A failed attempt can be tried again without moving the card.
21. **Status codes:** 403 when the actor's kind may not claim, or the actor may not report on this run; 409 with `error` and `reason` for every refusal caused by the state of the card, the run or the runs file; 400 for a malformed body; 404 for an unknown board, card or run. Reason: the same split as the workflow's rules: 403 "not by you", 409 "not now", and `reason` lets a dispatcher tell "someone else holds it" from "blocked" without parsing text.
22. **Order of the claim's 409s:** `not-agent-lane`, `lane-revision`, `run-exists`, `blocked`, `runs-full`, `file-changed` (`run-exists` since item 39). Reason: from what the dispatcher most likely got wrong to what only a person can fix.
23. **A note is at most 4,000 code points,** not empty and not only whitespace, with the card body's character rules (tabs and line breaks allowed). Reason: it is a short summary; the agent's full results go into the card's comments or body. It bounds a card's runs file to a few megabytes.
24. *Refined by item 57.* **`cost_usd` is a JSON number from 0 to 100,000,** given only with an outcome. Reason: the card's `ai_budget_usd` is in US dollars too. The upper limit catches a cost given in cents or tokens by mistake. Running totals and other units can be added later as new keys.
25. **`question` is given only with `needs-input`,** and must name a comment of the card whose kind is `question`, answered or not. Reason: the agent asks first, then reports, and an answer may arrive in between. Naming anything else is a wrong request, like an answer naming no question (400).
26. **At most 200 runs per card,** the 201st claim refused (`runs-full`). No paging. Reason: far above any real retry count, and it bounds the list answer and the file. A card that reaches it needs a person.
27. **The open runs of a board** are listed in ascending card number. Reason: there is at most one per card, and the card list uses the same order.
28. *Shape superseded by item 40.* **The card's `run` key** is `null`, or `{"id", "state", "runner", "claimed", "started"}` for its open run, on every card object: list, read, create, move, edit and the card in a 409. A claim and a report change no card field, revision or file. Reason: a board needs it in the list, and a run must never make someone's edit stale.
29. *Refined by items 54 and 55.* **A move that ends a run** ends it with `state` `failed`, `end_reason` `card-moved` and `ended_by` the mover. It emits `run.changed` before `card.moved`. Such a move is refused with 409, and nothing changes, when the card's runs file was changed by hand. Reason: listeners see the run end before the card arrives elsewhere. The hand-edit rule must hold for every write of the file.
30. **The event `run.changed` has 19 keys:** `id`, `at`, `source`, `kind`, `board`, `card`, `run`, `lane` (the run's lane), `lane_revision`, `state`, `skill`, `runner`, `claimed_by`, `reporter`, `end_reason`, `cost_usd`, `question`, `key` and `actor`. Reason: one kind with `state` says everything a listener needs. `lane` is the run's lane, so the event of a run ended by a move still names the lane it ran in.
31. *Refined by item 53.* **The runs file is JSON Lines with one line per run,** holding the run's current state, rewritten whole on each change. At start, a file whose open run does not match the card's lane and lane revision is invalid, and since item 39 so is a file with two runs for the same `lane_revision` (it replaces "two open runs"). Reason: the same format and write path as the comments file. One line per run reads like the API's list. The start rule keeps "no run stays open for a card that is somewhere else" true after a hand edit.
32. **`outcomes` in a workflow** is an object keyed by `agent` lane slug, each value with the optional keys `done`, `needs-input` and `failed`. The full form gives every listed lane all three keys, `null` where unset. A workflow without outcomes returns `{}`, and the file leaves an empty block out. Reason: the brief's sketch, with `failed` added so a dispatcher can be told where failed work goes. *Second amendment (item 49):* the `factory` example now carries outcomes; the `document-review` example still has none.
33. **A note's line breaks are allowed by an ADDED exception** to "Characters in text" and "Single-line strings", not by modifying them a third time. Reason: the orchestrator's instruction to prefer ADDED where it says the same thing.
34. **Client commands:**
    - `run claim <card> --lane-revision <n> [--reporter <actor>]`, with `--lane-revision` required;
    - `run start <card> <run>`;
    - `run report <card> <run> <outcome>`, with `--note`, `--note-file`, `--cost-usd` and `--question`;
    - `run list <card>`, `run show <card> <run>` and `run open`.

    Outcome names are forgiving like lane names. Reason: one verb per step an agent or a dispatcher takes, and the `--body`/`--body-file` rules for the note.
35. **The client does not copy the server's `reason` into its JSON error object,** which keeps the exact keys `error` and `status` that `cli-basics` requires. The text names the rule. Reason: changing the error object is a change to every command's contract. A dispatcher is a client of the HTTP API and reads `reason` there.
36. **`watch` prints `run.changed`** as one line with the time, board, card, `run`, the run id, the state, the run's lane and the actor. Reason: the same layout as the other event lines.
37. **The server never ends a run for its age, and a stopped server's open runs stay open.** Reason: orchestrator item 11. A stuck run is ended by a `failed` report from the owner or a dispatcher.
38. **"Dependencies" is modified, not left contradicted:** it said the server never computes whether a card is blocked. It now says moves are never refused for dependencies, and points to the claim rule. Reason: orchestrator item 1 needs that computation for claims.

### First amendment (after the dispatcher was planned)

The dispatcher's planner found four places where this contract made a dispatcher's work fragile. The orchestrator decided each, with fixed names and shapes; the wording is the planner's.

39. **Orchestrator: one run per visit to a lane (R1).** A card has at most one run for each `lane_revision`. A claim for a card that already has a run with its current `lane_revision`, whatever that run's state, is refused with 409, `reason` `run-exists`, and the body also carries `run`, that run's summary in the shape of item 40. This replaces `open-run` and `outcome-reported`. A failed attempt is tried again by the card leaving the lane and entering it again. Reason: the brief's own sentence taken literally, and a dispatcher whose claim answer was lost sees from the refusal whether the run is its own. Ending a stuck run as `failed` therefore does not allow a new claim in the same visit.
40. **Orchestrator: the card's `run` is the run of its current visit (R2):** `null`, or that run, open or ended, as exactly `id`, `state`, `runner`, `claimed_by`, `claimed`, `started`, `ended`. A move to another lane makes it `null`; "an agent is working" is `run.state` in `claimed` or `running`. Reason: a dispatcher's sweep, the overview and the board see from the card list alone which cards were never tried in this visit, which are being worked on, and how an attempt ended.
41. **Orchestrator: a move may be conditional on the visit (R3).** A move may carry `lane_revision`; a stale one is refused with 409 in the form of the stale-`revision` refusal, and nothing changes. The client's `card move` gains `--lane-revision`. Reason: "only if the card is still in this visit" is what a dispatcher's outcome move needs, and `revision` cannot say it because any edit raises it.
42. *Refined by item 56.* **Orchestrator: who am I (R4).** `GET /api/v1/whoami` answers `{"identity": false, "actor": null}` with identity off and `{"identity": true, "actor": <the token's actor>}` with identity on and a valid token; with identity on and no valid token, the same 401 a write gets. It changes nothing. The client gains `kaban whoami`.
43. **Planner: the stale `lane_revision` refusal also applies to a move to the card's current lane,** and sits with the stale `revision` in the order of checks (after the workflow's rules, before a hand-edited file). Reason: the same rule as `revision`; a dispatcher's "if still in this visit" must never be answered 200 for a card in a later visit.
44. *Refined by item 56.* **Planner: with identity on, `whoami` answers 503 while the tokens file cannot be used,** as a write does, and its token check comes after the Host check. Reason: "the same answer a write gets" in every case, so a client can probe its token exactly as its next write will be judged.
45. **Planner: `whoami` sends the token** as a write command does, with the same usage errors and the same refusal of plain `http://` to another host, as an exception to "Token sent on writes only". Its text output is `identity off`, or `identity on` and the actor. Reason: it is the one read whose answer depends on the token.
46. **Planner: the client copies the refusal's `run` into its JSON error object for `run claim`,** and names the run's id, state and claimer in the text line, as an exception to "Errors carry the server's message". `reason` is still not copied (item 35). Reason: R1's purpose is that a dispatcher whose answer was lost sees whether the run is its own; a client user must see it too. A `run` key is present only for `run-exists`, so a script can branch on it.
47. **Planner: events are unchanged.** `card.moved` keeps its eleven keys; after a move its `revision` is the card's new `lane_revision`, which is what a dispatcher passes to a claim. `run.changed` keeps its nineteen keys. Reason: the visit rules need no new event data.
48. **Planner: nothing about outcomes changes.** Reason: the amendment does not touch them.

### Second amendment (the example shows the way round)

49. **Orchestrator: the `factory` example gains `outcomes`,** the brief's sketch plus `failed`: `propose` goes to `approve` on `done` and to `needs-input` on `needs-input` and `failed`; `implement` to `verify` on `done` and to `needs-input` on the other two. Its lanes, transitions and actors do not change; its transitions already allow a dispatcher each of those moves and the owner `"@previous"` out of `needs-input`, which starts a new visit and so allows a new attempt. The `document-review` example keeps none (`outcomes` `{}` in the full form). Reason: one run per visit makes "leave the lane and come back" the only way to try again, and the shipped example must show that way. Transitions that let the owner pull a card back out of an `agent` lane are left to the owner's review of his own workflow.
50. **Planner: the example's new content is stated as an ADDED `board-workflows` requirement, "Outcomes of the example workflows",** which gives the `factory` example's `outcomes` in full and says they apply wherever a spec says "the `factory` example", rather than modifying the standing "Example workflows". Reason: the standing text already defines the example as the shipped file's content; adding a requirement that fixes that content leaves the archived text and its scenario untouched, and a checker and a builder read the same object. The build updates `examples/workflows/factory.yaml` and the README (task 3.3).
51. **Planner: scenarios that used to add outcomes to the `factory` example with "plus" now say "in which `outcomes` is ...",** the standing spec's form for a changed example, or use the example as it is. Reason: "plus" a key the example already has would be ambiguous.

### Third amendment (after the code review)

The independent code review of the build found eight places where the contract was silent or let two readings stand. The orchestrator decided each; the wording is the planner's.

52. **Orchestrator (code review): one server per data directory, enforced.** At start, before reading any board, the server takes an exclusive advisory lock, without waiting, on `.kaban.lock` in the data directory, creating it when missing, and holds it until the process exits; it never deletes the file. If another process holds the lock, the server exits with a non-zero status without listening, after a line on standard error that names the data directory and says another Kaban server is using it, and changes no file. The lock file belongs to no board and nothing lists it (`server-config`, "One server per data directory" and "The lock file belongs to no board"). Reason: the one-claim-per-visit rule is kept by one process, under its writer lock (design, decision 4), and the review showed two processes on one data directory each accepting a claim for the same visit. A lock held by the process goes with it however it ends, so a crash leaves nothing to clean up. *Planner's details:* the file is created empty and never written; its creation is not a change in the sense of the rules that a stopped start changes no file; a lock file that cannot be created or locked for another reason stops the start naming the file; and `card-files`' "Hidden entries are ignored" is modified (copied from the standing spec) to name `.kaban.lock` as the one hidden entry the server creates.
53. **Orchestrator (code review): two more rules for a runs file at start**, each stopping the start and naming the file: a run whose `lane_revision` is greater than its card's, and a run whose `lane_revision` equals the card's but whose `lane` is not the card's. A line a person wrote with a carriage return before its line feed, or with spaces around its JSON object, is accepted, and the server writes the file in its own form at its next write of it. *Planner's detail:* the two rules, with the existing rule for an open run, are stated as a requirement of their own, "Runs agree with their card", which "Valid runs file" names, because adding them to "Valid runs file" would take its text past the length strict validation allows. The open-run rule then needs only the lane revision, since the lane follows from the new second rule.
54. **Orchestrator (code review): a card file that cannot be written after its run was ended by a move.** The runs file is written first. If the card's file then cannot be written, the run stays ended (`failed`, `card-moved`), its `run.changed` is emitted, the request is answered with the error, the card stays where it was, and that visit has had its run (a further claim is refused `run-exists`). Reason: the order of the two writes is deliberate; the reverse could leave an open run for a card that is elsewhere, which the start would then refuse. The rule is part of "A move out of the lane ends the open run" and has no scenario of its own: a card file that cannot be written while the runs file beside it can is not something a checker can bring about portably from outside the server. The build covers it with a test of the store. To keep that requirement within the length limit, its sentence on a move within the lane became the requirement "A move within the lane keeps the run", with its scenario.
55. **Orchestrator (code review): a move refused because the card's runs file was changed by hand** answers 409 with `reason` `"file-changed"`, as a refused claim or report does (`card-files`, "Hand-edited runs file is not overwritten"). This corrects the design's "409 without `reason`" for that case. A stale `lane_revision` on a move still answers `{"error", "card"}` without `reason`.
56. **Orchestrator (code review): `whoami` refusals.** The line the server logs for a refused `GET /api/v1/whoami` is the line it logs for a refused write, with `request` in place of `write` (`kaban: request refused: no valid access token (<missing | malformed | unknown>) GET /api/v1/whoami`, and `kaban: request refused with 503: ...`). The 401's `error` text does not speak of changes. The lines for refused writes are unchanged. *Planner's detail:* the standing `actor-identity` spec does not spell out the write's line; its form is the one the `add-actor-identity` design (decision 6) fixed and the server writes, so the new requirement states both lines in full. The 401 for `whoami` keeps the write's `WWW-Authenticate` header and one body for every refused token, so "No token" no longer compares the body with a write's.
57. **Orchestrator (code review): a cost of negative zero** is stored and answered as `0` (`card-runs`, "Cost of a report").
58. **Orchestrator (code review): the client's message for a move refused for its `--lane-revision`** names the lane revision the card now has, as `lane revision <n>`, besides the revision "A conflict carries the current card" already names (`cli-boards-and-cards`, "Move based on a lane revision").
59. **Orchestrator (code review): a workflow replacement that turns an agent lane holding an open run into another kind.** "Other writes leave runs alone" already said the runs do not change; it now also says that such a run stays open, is marked running and reported as before, and stays the card's `run`, with one scenario. What a dispatcher does when such a lane names no outcomes belongs to the dispatcher's own specs.
60. **Orchestrator (acceptance): a standing client scenario that cannot hold with outcomes.** `cli-workflows` "Keys the client does not know are sent" appended `outcomes: {}` to the `factory` file, which with this change already holds `outcomes`; the file would give the key twice and the client rightly refuses it. The scenario now appends `nudges: {}`, a key no change defines (as `add-overview` uses for the server's unknown-key scenario), and asserts the same.
