# Proposal

## Why

Kaban has seven lanes built into the server, and they model one kind of work: spec-driven software changes. The owner also does work that is not software, such as reviewing design documents, and wants the same board, gates and later the same agent help for it. So the lanes, and the rules for moving between them, must stop being built in and become a definition each board carries. This is the server half: a board can be created with its own workflow, the server enforces it, and every board that has none keeps working exactly as today. Drawing a board's own lanes in the web board is the next change.

The change is done when, from outside the server, one can:

- create a second board with different lanes, kinds, allowed moves and actor rules;
- create cards on it, which start in the lane its workflow names, and walk them through it;
- see a move the workflow does not allow refused without effect, and a move made by the wrong kind of actor refused without effect;
- read a board's workflow and replace it, and see a replacement that would strand cards refused;
- find the workflow on disk next to the board's own file, and see it survive a restart;
- run every standing check against a board without a workflow and see it pass as before, apart from the exact-key checks named below.

## What Changes

- **A workflow per board.** Each board has exactly one workflow: a definition of its lanes in board order, the lane new cards start in, the allowed moves and who may make each, and which actor names count as which kind of actor.
  - Every lane has a slug, a name for people, a kind (`queue`, `agent`, `gate`, `waiting` or `done`) and a display hint (`column`, or `rail` for a lane shown closed with its count, as Archive is today). A lane may name a skill and a runner profile; the server stores and returns both names and does not interpret them.
  - A workflow needs a `done` lane and a start lane that is not `done`. Slugs, counts and lengths have fixed limits, in the style of the board key rule.
- **The default workflow.** A board that was never given a workflow has the built-in default: today's seven lanes, now with kinds, and every move between them allowed to every actor. All existing boards and card files keep working unchanged.
- **Create a board with a workflow.** `POST /api/v1/boards` accepts an optional `workflow`. Without it the board gets the default. The board object keeps its three keys.
- **Read and replace a workflow.**
  - `GET /api/v1/boards/<key>/workflow` answers the board's workflow, in full, so a client can draw its lanes in order with names, kinds and hints.
  - `PUT /api/v1/boards/<key>/workflow` replaces it. It is refused when a lane that still holds cards would disappear, with an error that names those lanes; when the actor is not the board's owner; and when the workflow file was changed by hand.
  - A replacement that changes something emits a new event, `workflow.replaced`, so a client that draws lanes knows to re-read them.
- **Moves follow the workflow.** Every move that changes a card's lane is checked against the board's transitions:
  - a move that no transition allows is refused with 409;
  - a move that is allowed, but not for the actor's kind, is refused with 403.
  - A move to the card's current lane is not a transition and behaves as today.
  - Kinds of actor are `owner`, `dispatcher` and `agent`. The workflow lists which names count as `owner` and as `dispatcher`; any other name counts as `agent`. This guards against mistakes, not against a program that gives a false name.
- **The way back.** A transition can name "the lane the card came from" as its target, so a card leaves a waiting-on-the-owner lane for the lane it was in before. For that, every card gains a read-only field `previous_lane`, kept by the server and stored in the card file.
- **Card creation** puts the card in the workflow's start lane, which is `inbox` on a board with the default workflow.
- **Lanes are the board's lanes.** Every rule that said "one of the seven slugs" now says "one of the board's lanes": a move's target, the list filter `?lane=`, and a card file's lane at start.
- **Plain files.** A board given a workflow has it in `boards/<key>/workflow.yaml` next to `board.md`, written by the server and read at start. An invalid workflow file, or a card in a lane its board does not have, stops the server from starting, and no file is changed. A workflow file changed by hand while the server runs is never overwritten.
- **Request safety covers `PUT`:** the JSON-only and Origin checks apply to POST, PATCH and PUT. The order of checks places the workflow's refusals after body validation.
- **Two example workflows** written while specifying, so the format is drawn from real cases: `factory` (the seven lanes with strict rules, plus a Backlog lane before Inbox) and `document-review` (drafted, open for comment, revising, awaiting decision, decided). Both are written out in `design.md` and shipped as example files.

**BREAKING, for exact-key checks only:** card objects gain the key `previous_lane`. Card files gain the frontmatter key `previous_lane` once a card changes lane. Clients that ignore unknown keys are unaffected. The black-box checks that assert the exact key set of a card must be updated with this change. They are listed below.

## Capabilities

### New Capabilities

- `board-workflows`: what a workflow is and how it is validated, the default workflow, reading and replacing a board's workflow, enforcement of transitions and actor kinds on moves, the way back to the previous lane, and the workflow file on disk.

### Modified Capabilities

- `boards`: "Create a board" (an optional `workflow`) and "Invalid board create is refused without effect" (an invalid workflow).
- `cards`:
  - Changed requirements: "Card fields" and "Read one card" (add `previous_lane`), "Lanes" (the board's lanes), "Create a card" (the start lane), "List cards" (the lane filter), "Move a card" (sets `previous_lane`), "Invalid move is refused without effect" (a lane of the board).
  - Added requirement: "Previous lane".
- `card-events`:
  - Changed requirements: "Create emits an event" (the start lane) and "Live stream" (a third event type).
  - Added requirements: the `workflow.replaced` event, its shape, and its place in the board filter and the id order.
- `card-files`:
  - Changed requirement: "File format" (`previous_lane`).
  - Added requirement: files without a previous lane.
- `request-safety`: changed requirements "Accepted requests", "JSON content type only" and "Origin check on writes" (PUT), and "Order of checks" (the workflow's refusals).
- `web-app-serving`: changed requirement "Request safety still applies" (PUT outside the API space).

`server-config` and the other `web-*` capabilities do not change. The web board drawing a board's own lanes is the next change.

## Order with the changes in flight

This change is written against the specs as they stand after `add-card-read-and-edit` and `add-command-line-client` were archived (both on 2026-11-28). Every MODIFIED block was checked against the standing text at the first amendment and matches it apart from this change's own edits.

- From `add-card-read-and-edit` it takes `lane_revision`, the optional `revision` on a move, `card.updated`, the order "400, then 409", the refusal to overwrite a card file changed by hand, and the requirement texts of "Card fields", "Read one card", "Move a card", "Invalid move is refused without effect", "File format", "Live stream" and the three request-safety requirements, which this change modifies further. A delta for "Read one card" therefore applies only once that change is archived.
- From `add-command-line-client` it takes the client that lowercases lane names and turns `_` and spaces into `-` before passing them on. The lane slug rule here keeps every slug reachable that way: slugs are lowercase and use hyphens only. The client needs no change. Its `watch` prints `card.moved` events only, so `workflow.replaced` does not reach its output, and a 403 refusal is its exit 1 ("refused").

## Impact

- **New API surface:** `GET` and `PUT` on `/api/v1/boards/<key>/workflow`, an optional `workflow` in a board create, the `workflow.replaced` event, and the card field `previous_lane`.
- **Data directory:** a new optional file per board, `boards/<key>/workflow.yaml`. Existing data directories load unchanged; no file is written for a board that keeps the default workflow, and a card file gains `previous_lane` only when the card next changes lane.
- **Clients:**
  - The web board draws seven fixed lanes until the next change. On a board with its own lanes it would show wrong lanes; the owner's own board has no workflow and is unaffected. The web board ignores `previous_lane` and `workflow.replaced`. Its saved OpenAPI snapshot shows the new card key at its next refresh.
  - The macOS app ignores unknown keys and event types. Its badge counts three lane names, which is right for every board with the default workflow; counting `gate` lanes is a later change.
  - The command-line client needs no change (see above).
- **Exact-key checks to update with this change:** `cards` "Created card has every field" and "Read a card with its body" list every card key and gain `previous_lane`.
- **Not in this change, each a later change:**
  - the web board drawing a board's own lanes, collapsed rails included (the next change);
  - runs, outcomes and anything that starts agents (`add-runs`), including "a blocked card does not start a run";
  - real actor identity, such as tokens bound to names;
  - an overview across boards, and "waiting on the owner" counts;
  - aging limits and nudges;
  - watchers that move cards out of `waiting` lanes;
  - comments;
  - picking up a hand-edited workflow file without a restart.

## Decided by the owner (from his brief)

1. A workflow is a definition, and each board has exactly one. Every lane has a kind: `queue`, `agent`, `gate`, `waiting` or `done`, and the kind, not the name, drives behaviour.
2. Transitions are explicit: the workflow lists the allowed moves and which kind of actor may make each, and the server refuses any other move, without effect.
3. Kaban stays passive. It owns state and rules and emits events, never starts an agent and holds no agent credentials. A lane may name a skill and a runner profile, which Kaban stores and does not interpret.
4. Existing boards and card files keep working.
5. Two workflows are written as fixtures while specifying: `factory` and a non-software one (document review).
6. A Backlog lane in `factory`: a `queue` lane `backlog` before `inbox`; the only moves into and out of it are `inbox` to `backlog`, `backlog` to `inbox` and `backlog` to `archive`, all by the owner; a lane can be marked to show as a collapsed rail, which Backlog and Archive both carry; a card in Backlog never counts as waiting on the owner.

## Remaining assumptions

The owner reviews this change once, at the end. Everything below was settled without asking him. Items 1 to 9 were decided by the orchestrator in his place; items 10 onward by the planner. Each says why.

1. **Orchestrator: a board without a workflow behaves exactly as today.** It has the default workflow: the seven lanes with kinds (`inbox` queue, `propose` agent, `approve` gate, `implement` agent, `verify` gate, `needs-input` gate, `archive` done), and every move allowed to every actor. Reason: every standing scenario must stay valid for such a board; strict rules are something a board opts into. The strict `factory` workflow is an example a board can be created with, not the default.
2. **Orchestrator: a workflow lives in the data directory,** one file per board next to the board's own file, written by the server when the board is created or its workflow replaced through the API, and read at start. Reason: plain files like everything else, with no second place to configure.
3. **Orchestrator: creating and changing.** A board gets its workflow in the create request, or the default without one. A workflow can be read and replaced through the API. A replacement is refused, without effect, when a lane that still holds cards would disappear, with an error naming those lanes; changing kinds, transitions, names and hints is allowed. Reason: the simplest safe rule for changing a workflow under live cards.
4. **Orchestrator: who may make a move.** Actor kinds are `owner`, `dispatcher` and `agent`. The workflow maps names to kinds; a name it does not list counts as `agent`. Reason: the actor is a self-declared string today, so this guards against mistakes only, and the specs say so. Real identity is a separate later change, and nothing here would need undoing for it: tokens would decide which name a request may give, and the mapping from names to kinds stays.
5. **Orchestrator: the way back out of a waiting lane.** The `factory` example needs `approve` back to `propose`, `verify` back to `implement`, any lane to `archive` by the owner, and `needs-input` back to the lane the card came from. The server remembers that lane on the card, and a transition can name it as its target. Reason: without these moves a card in a gate lane could get stuck.
6. **Orchestrator: `inbox` is a `queue`** in `factory`. Reason: a triage step is out of scope.
7. **Orchestrator: dependencies stay as they are.** The server does not refuse a move because of unfinished dependencies. "A blocked card does not start a run" belongs to the change that adds runs.
8. **Orchestrator: events.** A move keeps emitting `card.moved` as today; whether replacing a workflow needs its own event was left to the planner (item 21).
9. **Orchestrator: lane slugs have a fixed form and limits,** in the style of the board key rule (settled in item 10).
10. **Lane slug form:** `^[a-z][a-z0-9]*(-[a-z0-9]+)*$`, 2 to 30 code points, and never `updated`. Reason: all seven of today's slugs fit; lowercase with hyphens is what the command-line client produces from forgiving input; `updated` would make a `card.moved` key look like a `card.updated` key.
11. **Limits:** 2 to 20 lanes, at most 200 transitions, at most 50 names per actor kind, lane names of at most 40 code points, skill and runner names of at most 100 (actor names of at most 100, first amendment). Reason: generous for any real board, and they keep a definition small enough to check and draw.
12. **The board object keeps exactly `key`, `name` and `created`.** The workflow is read at its own address. Reason: the standing exact-key scenarios for boards stay valid, and the list of boards stays small.
13. **Replacement uses `PUT`,** so the JSON-only and Origin checks extend to `PUT`. Reason: a replacement is a whole, repeatable write, which is what `PUT` means; extending the checks is the same small step `add-card-read-and-edit` took for `PATCH`.
14. **Only an `owner` may replace a workflow,** judged by the board's current workflow; any other kind gets 403. Reason: an agent rewriting the rules it is held to is exactly the kind of mistake the rules exist to catch. On a board with the default workflow, the actor name `owner` is the owner.
15. **A disallowed move is 409, a wrong actor kind is 403.** A move that names a lane the board does not have stays 400, as today. In the order of checks, the workflow's refusals come after body validation (400) and before the other conflicts (a stale `revision`, a hand-edited file). Reason: 409 says "not from where the card is now", 403 says "not by you"; a client can tell them apart by status alone.
16. **A move to the card's current lane is not a transition.** It answers 200 unchanged on every workflow, whoever makes it. Reason: it changes nothing, as today.
17. **Creating a card** puts it in the start lane, and any actor may create one. Reason: nothing in the brief restricts creation; restricting it can come with watchers or triage.
18. **"Every lane" and "the lane it came from" are written `"*"` and `"@previous"`.** `"*"` is allowed as `from` and as `to`; `"@previous"` only as `to`. Neither can be mistaken for a slug. Reason: the smallest notation that expresses the default workflow in one transition and the way back in another.
19. **`previous_lane` is a read-only card field,** returned on every board, set by every move that changes the lane and kept by edits. A file without it reads as `null`. Reason: the server must remember the lane on the card across restarts, and a client needs to see it to offer "send back". It breaks two exact-key scenarios (Impact).
20. **Actors:** the workflow lists names for `owner` and for `dispatcher` only; every other name is `agent`. Names are compared exactly, letter case included, and a name may appear once. Reason: listing `agent` names would change nothing.
21. **A new event, `workflow.replaced`,** with the keys `id`, `at`, `source`, `kind`, `board` and `actor`, for each replacement that changes something. Creating a board, with or without a workflow, still emits nothing. Reason: a client drawing a board's lanes must learn that they changed; it learns of new boards by listing boards, as today.
22. **A replacement equal to the current workflow** answers 200, writes nothing and emits no event. Reason: like an edit that changes nothing.
23. **Workflow file format:** `boards/<key>/workflow.yaml`, YAML using only mappings, lists and strings, in the same form a request accepts. Reason: the brief sketches YAML, the server already reads YAML, and with only strings there is no type that differs between YAML versions or languages. Card and board files stay Markdown with flat frontmatter; a workflow is nested, which Obsidian properties cannot hold.
24. **An invalid workflow file at start,** or a card file in a lane its board's workflow does not have, makes the server exit with a non-zero status without listening, naming the file, and changing no file. Reason: the same strict rule as for card files today; guessing would hide a mistake.
25. **A workflow file changed by hand** (including one that appeared, or was removed, while the server ran) is never overwritten: a replacement is refused with 409. The server does not pick up the change until a restart. Reason: the rule for card files, applied to this file.
26. **The brief's `outcomes` and `aging` blocks are left out,** and any key the format does not define is refused. Reason: nothing uses them yet; `add-runs` and the overview can add them as new keys without an old meaning to keep.
27. **`workflow` must be an object when given** in a board create; `null` is refused with 400. Reason: a board create has no "null means unset" rule today, and a missing key already means the default.
28. **No revision check on a replacement;** the last replacement wins, under the server's one writer. Reason: one owner changes workflows rarely; a check can be added as an optional field later without breaking clients.
29. **In the default workflow, Archive has the display hint `rail`,** every other lane `column`, and no lane names a skill or runner. Reason: the web board already shows Archive as a closed rail.
30. **A lane's kind has no server behaviour in this slice** beyond the validation rules (a `done` lane is required, and the start lane is not `done`). Reason: what kinds drive (runs, waiting counts, watchers) arrives with later changes; Backlog, being a `queue`, will never count as waiting on the owner, because only `gate` lanes will.

### First amendment (2026-11-28)

These come from a code review of the build and from the verifier who wrote the checks. The orchestrator settled them as precision, without asking the owner. The build was confirmed to keep a board without a workflow behaving as before, and no wrong result was found in the workflow rules.

31. **A hand-written file's left-out `display` reads as `column`,** like any left-out `display`. Reason: the scenario said `null`, against "Definitions in a request" and the full form.
32. **The "Duplicate slugs" scenario adds a sixth lane with an existing slug,** so the duplicate is the only fault. Reason: renaming a lane also left transitions naming a lane that no longer existed.
33. **A non-owner's replacement is refused with 403 before anything else about it is judged,** once the body is valid: before lanes in use, a hand-edited file, and "changes nothing". Reason: a replacement the actor may not make should not reveal anything else about the board. Body validation (400) stays first, as the order of checks says for every request.
34. **A hand-edited workflow file is refused with 409 even when the replacement would change nothing.** Reason: the same rule as card files (a no-op edit after a hand edit is 409).
35. **Lanes in use come before a hand-edited file:** a replacement that does both answers 409 with `lanes`. Reason: lanes in use is a workflow rule, and those come before the other conflicts in the order of checks.
36. **The workflow file's form is stated by syntax, not by what a reader resolves.**
    - It holds only mappings, lists and string scalars, with no anchors, aliases, tags or merge keys, and comments are allowed.
    - A string scalar is quoted, or plain and "safe": it starts with a letter; holds only letters, digits, spaces, hyphens, underscores and full stops; does not end with a space; and is not, ignoring case, `y`, `n`, `yes`, `no`, `on`, `off`, `true`, `false` or `null`.
    - A file that breaks any of this is invalid, and an invalid file stops the start.
    - Reason: a checker can test this with any YAML reader that reports scalar styles, and YAML 1.1 and 1.2 read such a file the same way.
37. **The file size limit is 262,144 bytes, not the 65,536 suggested.** Reason: the largest valid definition comes to about 119 KB, worked out by hand for this amendment:
    - 20 lanes with names, skills and runners at their limits;
    - 200 transitions;
    - 100 actor names of 100 code points;
    - each character written as a six-byte escape.

    The file the server writes for a valid definition must always load again. 256 KiB keeps that true with room to spare.
38. **Actor names in a workflow are at most 100 code points.** Reason: without a cap, actor names alone could exceed any file size limit, and no other text in a definition is unbounded.
39. **A board create, with or without a workflow, is refused with 409 when `boards/<key>/workflow.yaml` already exists** for a board the server does not hold, and writes nothing. Reason: creating the board would silently adopt, or overwrite, a file a person left there.
40. **Lengths of lane names, skills, runners, slugs and actor names are counted in Unicode code points.** Reason: one count that every language can reproduce.
41. **A refused definition names the place of the fault** in its `error` (or in the start message), as a path with zero-based list positions such as `lanes[2].kind`, whichever part of the server finds it. The rest of the message is not part of the contract. Reason: a person fixing a twenty-lane definition needs the place, and both the request layer and the shared parser must produce the same path.
42. **PUT outside the API space goes through the Origin and content-type checks,** as PATCH does (`web-app-serving`). Reason: one rule for every write method.
43. **The API description** (the OpenAPI document the server serves) describes the full form that reading and replacing a workflow return, and the 409 body with `lanes`. No scenario: the standing specs do not test that document.
