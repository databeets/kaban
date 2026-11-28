# Proposal

## Why

Since `add-board-workflows`, a board's lanes have kinds, and entering a lane of kind `agent` means an agent should work the card. Nothing records that work yet. A dispatcher that wants to start an agent has no safe way to say "this card is mine", so two dispatchers watching the same stream would both start one. An agent has nowhere to report that it finished, needs input or failed. The owner cannot see from the board which cards an agent is working on.

The owner's brief keeps Kaban passive: it owns state and rules and emits events, never starts an agent and holds no agent credentials. An agent never moves its own card. It reports an outcome, and the dispatcher makes the move the workflow names for that outcome. This change adds the record those rules need: a **run**, one agent attempt on one card in one `agent` lane.

The change is done when, from outside the server, one can:

- have two dispatchers try to claim the same card in an `agent` lane at the same lane revision, one after the other or at once, and see exactly one succeed and the other refused without effect;
- as the dispatcher that succeeded, or the agent it named, mark the run running and report its outcome with a note and a cost;
- see each of those changes as an event on the existing stream;
- see in the card list which cards have an agent working on them;
- after the outcome, read from the board's workflow which lane the card goes to, and make that move as an ordinary move;
- do all of the above from a shell with the `kaban` client.

## What Changes

- **Runs.** A run belongs to one card and records one attempt while the card sits in one lane of kind `agent`, tied to the card's `lane_revision` at the claim. A run has an id (`r1`, `r2`, ... per card), a state, the lane's `skill` and `runner` names as they were at the claim, who claimed it, the one actor it names as its reporter, its times, and, once it ends, who ended it and why, an optional note, an optional cost in US dollars, and, for `needs-input`, optionally the id of the question comment the agent wrote on the card.
- **States.** `claimed`, then `running`, then one of `done`, `needs-input` or `failed`, which end the run. A run is never reopened; a later attempt is a new run.
- **Claiming.** `POST /api/v1/boards/<board>/cards/<id>/runs` with `{"actor", "lane_revision", "reporter"?}` answers 201 with the new run. Only an actor of kind `dispatcher` under the board's workflow may claim (403 otherwise). A claim is refused with 409, without effect, and with a `reason` saying which rule refused it, when:
  - the card is not in an `agent` lane (`not-agent-lane`);
  - the stated `lane_revision` is not the card's (`lane-revision`);
  - the card already has an open run (`open-run`);
  - a run at this lane revision already reported `done` or `needs-input` (`outcome-reported`);
  - the card depends on a card that is not in a `done` lane (`blocked`);
  - the card holds the most runs allowed (`runs-full`);
  - the card's runs file was changed by hand (`file-changed`).
- **Reporting.** `POST /api/v1/boards/<board>/cards/<id>/runs/<run>/report` with `{"actor", "state", "note"?, "cost_usd"?, "question"?}` marks the run `running` or ends it with an outcome. The claimer or the run's reporter may report. In addition, any actor of kind `owner` or `dispatcher` may end any open run as `failed`, which is how a stuck run is cleared. A report on an ended run is refused with 409 (`run-ended`).
- **Kaban stays passive.** Reporting an outcome moves nothing. A claim and a report never change the card's own fields, revision, `updated` or file.
- **A card that leaves its lane ends its open run.** Every move that changes the lane of a card with an open run ends that run as `failed` with `end_reason` `card-moved`, in the same step as the move. A move within the lane, an edit, a comment and a workflow replacement leave runs alone.
- **The card says when an agent is working.** Every card object gains the read-only key `run`: `null`, or the open run's `id`, `state`, `runner`, `claimed` and `started`. The card list carries it.
- **Reading runs.** `GET /api/v1/boards/<board>/cards/<id>/runs` lists a card's runs, newest first. `GET .../runs/<run>` reads one. `GET /api/v1/boards/<board>/open-runs` lists the open runs of a board, so a restarting dispatcher can find what it had claimed.
- **Events.** A new event kind, `run.changed`, for each claim, each change to `running` and each end of a run, in the one id sequence, on the board filter, with the run's public fields and never the note's text. A move that ends a run emits `run.changed` and then `card.moved`.
- **Outcomes in the workflow.** A workflow may name, for each `agent` lane, the lane a card goes to for each outcome (`"outcomes": {"propose": {"done": "approve", "needs-input": "needs-input"}}`). Each target must be a lane of the board, and the move to it must be one the workflow allows a `dispatcher` from that lane. The server stores, validates and returns outcomes, and does not act on them.
- **Limits.** A note is at most 4,000 code points, not blank, with the card body's character rules. A cost is a JSON number from 0 to 100,000. A card holds at most 200 runs. Every refused request changes nothing and emits nothing.
- **Plain files.** A card's runs live in `boards/<board>/cards/<id>.runs.jsonl`, created with the first claim: one JSON object per run, oldest first, each exactly the run as the API returns it. The server replaces the whole file in one step on each change and never touches the card's own file for a run.
  - A runs file changed by hand while the server runs is never overwritten: claims and reports on that card are refused with 409, and so is a move that would end its open run.
  - At start, an invalid runs file, one for a card that does not exist, or an open run whose lane or lane revision is not the card's, stops the server and names the file.
  - A server that stops with runs open starts with them still open.
- **No timeouts.** The server never ends a run because of its age.
- **The command-line client** gains `kaban run claim`, `run start`, `run report`, `run list`, `run show` and `run open`, in text and as JSON, under the client's existing settings, error forms and exit codes. A claim refused because another holds the card is a conflict (exit 5). `kaban watch` also prints `run.changed` events, and `card wait` ignores them.

**BREAKING, for exact-key checks only:**

- Card objects gain the key `run`.
- Workflow definitions returned by the API gain the key `outcomes` (`{}` when the workflow names none).
- Clients that ignore unknown keys are unaffected. The black-box checks named under Impact must be updated with this change.

## Capabilities

### New Capabilities

- `card-runs`: runs through the API. It covers claiming and its refusals, reporting progress and outcomes, who may report, the note, cost and question, reading a card's runs and a board's open runs, a move ending an open run, and the card's `run` key.
- `cli-runs`: the client's `run` commands, their options, their text and JSON output and their refusals.

### Modified Capabilities

- `cards`: changed "Card fields" and "Read one card" (the key `run`), and "Dependencies" (a blocked card cannot be claimed; moves are still never refused for dependencies).
- `card-events`: added `run.changed`, its emission and shape, the board filter, its place in the one id order, its message format, and the order of the two events of a move that ends a run.
- `card-files`: added the runs file, its format, its place, runs surviving a restart, an invalid runs file stopping the start, and a hand-edited runs file not being overwritten.
- `request-safety`: added where the run refusals sit in the order of checks, and line breaks allowed in a run's note.
- `board-workflows`:
  - Changed: "Workflow definition shape", "Definitions in a request" and "The default workflow" (the key `outcomes`).
  - Added: outcomes per `agent` lane, their validation, outcomes kept in the workflow file, and the server not acting on them.
- `cli-basics`: added the run commands in the help, their board and actor settings, and a run's note in text output.
- `cli-events`:
  - Changed: "Watch events" (prints `run.changed` too).
  - Added: run events as text and as JSON, and `card wait` ignoring them.

`boards`, `server-config`, `actor-identity`, `access-tokens`, `card-comments`, `cli-boards-and-cards` and the `web-*` capabilities do not change.

## Order with the changes in flight

This change is written against the specs as they will stand once these approved changes are built and archived, all before this one is built. No delta of those changes is edited here.

- `add-board-workflows`: lane kinds, `skill` and `runner`, actor kinds, `previous_lane`, `workflow.replaced`, and the texts of "Workflow definition shape", "Definitions in a request" and "The default workflow", which this change modifies further.
- `add-actor-identity`: with identity on, a claim and a report are writes like any other. They need a token and are made as the token's actor. Nothing here restates that.
- `add-card-comments`: questions on a card, which a `needs-input` report may name, and the texts of "Card fields", "Read one card" and "Watch events", which this change modifies further.

Each MODIFIED requirement here was copied from the latest delta that changes it (`add-card-comments` for "Card fields", "Read one card" and "Watch events"; `add-board-workflows` for the three workflow requirements; the standing spec for "Dependencies"). The only edits are this change's own. Two texts are also worded a little more tightly than their source, so that they stay within the length strict validation allows, with the same meaning: "Card fields" (`depends_on`, "a list" for "which SHALL be a list"), and "Watch events" (its last sentence). Its deltas must be archived after those. If any of them is amended before it is archived, this change's MODIFIED requirements are re-checked against the archived specs before the build starts (tasks 1.1 and 7.1).

Two exceptions are stated as ADDED requirements rather than by modifying requirements that two changes in flight already modify:

- a run's `note` may hold line breaks and tabs (`request-safety`), as the card body and a comment's text may;
- the note's line feeds and tabs are kept in `run show` text output (`cli-basics`).

## Impact

- **New API surface:**
  - `POST` and `GET` on `/api/v1/boards/<board>/cards/<id>/runs`;
  - `GET` on `.../runs/<run>`;
  - `POST` on `.../runs/<run>/report`;
  - `GET` on `/api/v1/boards/<board>/open-runs`;
  - the card key `run`, the workflow key `outcomes`, and the `run.changed` event.

  The OpenAPI document lists them. The client's and the web app's saved snapshots are refreshed.
- **Data directory:** a new optional file per card, `boards/<board>/cards/<id>.runs.jsonl`, and an optional `outcomes` block in `workflow.yaml`. Existing data directories load unchanged. No runs file is written until a card is first claimed, and card files never change for a run.
- **Server (`server/`):** a run model, the runs file in the Markdown store, five routes, service methods under the existing writer lock, the move ending an open run, one event type, and outcomes in the workflow parser. No new dependency.
- **Client (`cli/`):** the six `run` commands and one more event kind in `watch`. No new dependency.
- **Web (`web/`):** no change in behaviour. It ignores the new keys and the new event type, and refreshes its OpenAPI snapshot at its next change. Showing runs on the board comes with the overview.
- **macOS app:** ignores the new keys and event type.
- **`README.md`:** runs through the API, the runs file and its hand-edit rule, outcomes in a workflow, and the client commands.
- **Exact-key checks to update with this change (the verifier's, not edited here):**
  - `cards`: "Created card has every field" and "Read a card with its body";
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

The owner reviews this change once, at the end. Everything below was settled without asking him. Items 1 to 11 were decided by the orchestrator in his place; items 12 onward by the planner. Each says why.

1. **Orchestrator: a run** is one attempt on one card while it sits in one lane of kind `agent`, tied to the card's `lane_revision` at the claim. A card has at most one open run. A claim is refused, without effect, when the card is not in an `agent` lane, when the stated `lane_revision` is not the card's, when the card already has an open run, or when the card is blocked (it depends on a card that is not in a `done` lane). The refusal says which.
2. **Orchestrator: who.** A claim is made by an actor of kind `dispatcher` under the board's workflow. Progress and outcome are reported by the claimer, or by the one actor the claim names as the runner, so that an agent can report for itself without being able to touch other runs (rule settled in item 18).
3. **Orchestrator: states** `claimed`, `running`, then one of `done`, `needs-input`, `failed`, which end the run. A run records the lane's `runner` and `skill` names at the claim, who claimed it, the runner actor, its times, an optional plain-text note limited in size, an optional cost in US dollars, and for `needs-input` optionally the id of the question comment.
4. **Orchestrator: Kaban stays passive.** Reporting an outcome does not move the card; the dispatcher moves it. A workflow may name, for each `agent` lane, the lane a card goes to for each outcome. It is stored, validated (a lane of the board, and a move the workflow allows a dispatcher from that lane) and returned, and the server does not act on it.
5. **Orchestrator: when the card leaves the lane** while a run is open, the server ends that run as `failed`, with a reason that says the card moved. A run is never reopened.
6. **Orchestrator: every card object** says whether it has an open run, and if so its id, state, runner name and when it started.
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
20. **One reported outcome per lane revision.** A claim is also refused (`outcome-reported`) when a run at the card's current lane revision ended `done` or `needs-input`. A run that ended `failed` does not block a new claim. This refusal is added to those of item 1. Reason: between an agent's `done` and the dispatcher's move, a second dispatcher, or the same one restarted, would otherwise start the same step again, which is what the brief's rule "a second claim for the same card and `lane_revision` is refused" exists to stop. A failed attempt can be tried again without moving the card.
21. **Status codes:** 403 when the actor's kind may not claim, or the actor may not report on this run; 409 with `error` and `reason` for every refusal caused by the state of the card, the run or the runs file; 400 for a malformed body; 404 for an unknown board, card or run. Reason: the same split as the workflow's rules: 403 "not by you", 409 "not now", and `reason` lets a dispatcher tell "someone else holds it" from "blocked" without parsing text.
22. **Order of the claim's 409s:** `not-agent-lane`, `lane-revision`, `open-run`, `outcome-reported`, `blocked`, `runs-full`, `file-changed`. Reason: from what the dispatcher most likely got wrong to what only a person can fix.
23. **A note is at most 4,000 code points,** not empty and not only whitespace, with the card body's character rules (tabs and line breaks allowed). Reason: it is a short summary; the agent's full results go into the card's comments or body. It bounds a card's runs file to a few megabytes.
24. **`cost_usd` is a JSON number from 0 to 100,000,** given only with an outcome. Reason: the card's `ai_budget_usd` is in US dollars too. The upper limit catches a cost given in cents or tokens by mistake. Running totals and other units can be added later as new keys.
25. **`question` is given only with `needs-input`,** and must name a comment of the card whose kind is `question`, answered or not. Reason: the agent asks first, then reports, and an answer may arrive in between. Naming anything else is a wrong request, like an answer naming no question (400).
26. **At most 200 runs per card,** the 201st claim refused (`runs-full`). No paging. Reason: far above any real retry count, and it bounds the list answer and the file. A card that reaches it needs a person.
27. **The open runs of a board** are listed in ascending card number. Reason: there is at most one per card, and the card list uses the same order.
28. **The card's `run` key** is `null`, or `{"id", "state", "runner", "claimed", "started"}` for its open run, on every card object: list, read, create, move, edit and the card in a 409. A claim and a report change no card field, revision or file. Reason: a board needs it in the list, and a run must never make someone's edit stale.
29. **A move that ends a run** ends it with `state` `failed`, `end_reason` `card-moved` and `ended_by` the mover. It emits `run.changed` before `card.moved`. Such a move is refused with 409, and nothing changes, when the card's runs file was changed by hand. Reason: listeners see the run end before the card arrives elsewhere. The hand-edit rule must hold for every write of the file.
30. **The event `run.changed` has 19 keys:** `id`, `at`, `source`, `kind`, `board`, `card`, `run`, `lane` (the run's lane), `lane_revision`, `state`, `skill`, `runner`, `claimed_by`, `reporter`, `end_reason`, `cost_usd`, `question`, `key` and `actor`. Reason: one kind with `state` says everything a listener needs. `lane` is the run's lane, so the event of a run ended by a move still names the lane it ran in.
31. **The runs file is JSON Lines with one line per run,** holding the run's current state, rewritten whole on each change. At start, a file whose open run does not match the card's lane and lane revision is invalid. Reason: the same format and write path as the comments file. One line per run reads like the API's list. The start rule keeps "no run stays open for a card that is somewhere else" true after a hand edit.
32. **`outcomes` in a workflow** is an object keyed by `agent` lane slug, each value with the optional keys `done`, `needs-input` and `failed`. The full form gives every listed lane all three keys, `null` where unset. A workflow without outcomes returns `{}`, and the file leaves an empty block out. Reason: the brief's sketch, with `failed` added so a dispatcher can be told where failed work goes. The two example workflow files stay as they are, and scenarios add the block inline.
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
