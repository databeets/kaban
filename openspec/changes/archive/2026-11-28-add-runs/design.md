# Design

## Context

See `proposal.md` for why and what, and the eleven delta specs for behaviour. The first amendment (proposal, items 39 to 48) is folded into the decisions below. This design is written against the code as it will stand once `add-board-workflows` (archived), `add-actor-identity` and `add-card-comments` are built (proposal, "Order with the changes in flight"). What shapes the approach:

- **The server** (`server/src/kaban/`) has one writer:
  - `BoardService` checks, builds, saves and publishes under one `asyncio.Lock`, and every write path goes through it.
  - `MarkdownStore` holds every board, card, workflow and comment thread in memory and loads all files at start. It writes a file by writing a hidden temporary file in the same folder and replacing the old one in one step (`_replace_file`, `_create_new_file`). It keeps a fingerprint (length and SHA-256) of each file as last read or written, and refuses a write when the file on disk differs.
  - Events are dataclasses in `events.py` with `to_json`, published to `EventHub`, with ids from one `EventIdGenerator`.
  - Request bodies are strict models in `requests.py`.
  - `workflow.py` holds `parse_workflow`, the full and request forms, `actor_kind` and `check_move`. `workflow_file.py` reads and writes `workflow.yaml` with the syntax rules of the workflows design, decision 3.
  - After `add-card-comments`, `card_json(card, thread)` builds every card object the API returns, and the comments file sits beside the card file with the same fingerprint and replace rules.
  - After `add-actor-identity`, one function resolves the actor of every write (the token's actor with identity on), before the service is called.
- **The client** (`cli/src/`) is split into `kaban_client` (HTTP calls in `client.py`, the stream reader in `stream.py`, shape checks in `shapes.py`, errors) and `kaban_cli` (`parser.py`, `settings.py`, `commands.py`, `output.py`, `wait.py`). It uses the standard library only.
- AGENTS.md: the HTTP API, the event shape and the file formats stay free of anything Python-specific.

## Goals / Non-Goals

**Goals:**

- Claims that can never both succeed for one card and lane visit, by construction, not by timing: at most one run per visit, ever.
- A dispatcher that can make every step conditional on the visit it acted on: the claim by `lane_revision`, the outcome move by `lane_revision`, and a lost claim answer recognised from the refusal.
- A run record any program can read from the API, the stream or the file, in the same shape everywhere.
- The card list says which cards have an agent working on them, at no extra cost per request.
- A move that takes a card out of its lane leaves no run open, in the same step.
- Each project buildable and checkable on its own: the server first, then the client.

**Non-Goals:**

- Starting, supervising or timing out agents; retries; budgets; scheduling (proposal, "Not in this change").
- Acting on `outcomes`: they are data for the dispatcher.
- Paging run lists (bounded at 200 per card).
- Picking up a hand-edited runs file while the server runs.
- Any change to the web app beyond what its next snapshot refresh shows.

## Decisions

### 1. The contract

These become part of the contract and a rewrite must keep them:

**Run object** (API, file line and the shape that list answers hold, the same thing). Keys, in this order:

```
{"id": "r2", "board": "factory", "card": "task-0007", "lane": "propose", "lane_revision": 5,
 "state": "done", "skill": "openspec-propose", "runner": "planner",
 "claimed_by": "dispatcher", "reporter": "agent:planner",
 "claimed": "2026-11-28T10:00:00Z", "started": "2026-11-28T10:00:03Z", "ended": "2026-11-28T10:21:40Z",
 "end_reason": "reported", "ended_by": "agent:planner",
 "cost_usd": 1.84, "question": null, "note": "Proposal written; see the card's comments."}
```

- `id`: `^r[1-9][0-9]*$`, per card, one above the highest the card ever had.
- `state`: `claimed`, `running`, `done`, `needs-input`, `failed`. Open means `claimed` or `running`.
- `skill`, `runner`: copied from the lane at the claim; `null` when the lane names none.
- `reporter`: `null` or an actor name of at most 100 code points.
- `end_reason`: `null` while open, `reported` or `card-moved` once ended. `ended_by`: the actor of the report or of the move.
- `cost_usd`: `null` or a JSON number from 0 to 100,000. `question`: `null` or a comment id. `note`: `null` or 1 to 4,000 code points.

**Field consistency.** These are checked on load and hold by construction for every write:

| state | `started` | `ended`, `end_reason`, `ended_by` | `note`, `cost_usd` | `question` |
| --- | --- | --- | --- | --- |
| `claimed` | null | null | null | null |
| `running` | set | null | null | null |
| `done`, `failed` | set or null | set | set or null | null |
| `needs-input` | set or null | set | set or null | set or null |

`end_reason` `card-moved` only with `failed`.

**Endpoints:**

| Method and path | Body | Success |
| --- | --- | --- |
| `POST /api/v1/boards/{board}/cards/{id}/runs` | `{"actor", "lane_revision", "reporter"?}` | 201, the run |
| `GET /api/v1/boards/{board}/cards/{id}/runs` | | 200, `{"runs": [...]}` newest first |
| `GET /api/v1/boards/{board}/cards/{id}/runs/{run}` | | 200, the run |
| `POST /api/v1/boards/{board}/cards/{id}/runs/{run}/report` | `{"actor", "state", "note"?, "cost_usd"?, "question"?}` | 200, the run |
| `GET /api/v1/boards/{board}/open-runs` | | 200, `{"runs": [...]}` by card number |
| `GET /api/v1/whoami` | | 200, `{"identity", "actor"}` |
| `POST /api/v1/boards/{board}/cards/{id}/move` | adds optional `"lane_revision"` | as before |

Bodies are strict: unknown keys are 400, and `null` for an optional key means not given. With identity on, `actor` may be left out as for every write (`actor-identity`).

**Refusals.** Every refusal has the `{"error"}` body and changes nothing:

- 404: board, card or run.
- 400: body, including `question` naming no question comment of the card, and `note`, `cost_usd` or `question` where the state does not take them.
- 403: a claim by a non-dispatcher, or a report by an actor the run does not allow.
- 409 with `reason`:
  - claim: `not-agent-lane`, `lane-revision`, `run-exists`, `blocked`, `runs-full`, `file-changed`, in that order; `run-exists` also carries `run`, the card-object summary of the visit's run, so the body is `{"error", "reason", "run"}`;
  - report: `run-ended`, `file-changed`;
  - move: `file-changed`, when the card has an open run and its runs file was changed by hand, with the body `{"error", "reason"}` (proposal, item 55).
- 409 without `reason`: a move whose `lane_revision` is stale, with `{"error", "card"}` exactly as for a stale `revision`.
- `whoami`, identity on: 401 (no valid token: the write's `WWW-Authenticate` header and one body for every refused token, whose `error` does not speak of changes) or 503 (tokens file unusable).

**Card object:** one more derived, read-only key, `run`: `null` when the card has no run with its current `lane_revision`, else `{"id", "state", "runner", "claimed_by", "claimed", "started", "ended"}` of that run, open or ended. It is never in a card file and never accepted in a request. The same seven-key object is the `run` of a `run-exists` refusal.

**Events are unchanged by the visit rules.** `card.moved` keeps its eleven keys; after a move its `revision` equals the card's new `lane_revision`, which is what a dispatcher passes to a claim and to its outcome move. `run.changed` keeps its nineteen keys.

**Event `run.changed`:** nineteen keys:

```
{"id": "...", "at": "...", "source": "board", "kind": "run.changed", "board": "factory", "card": "task-0007",
 "run": "r2", "lane": "propose", "lane_revision": 5, "state": "done", "skill": "openspec-propose",
 "runner": "planner", "claimed_by": "dispatcher", "reporter": "agent:planner", "end_reason": "reported",
 "cost_usd": 1.84, "question": null, "key": "task-0007:run:r2:done", "actor": "agent:planner"}
```

- The key has four segments, so it can never equal a `card.moved` key (three segments ending in a number), a `card.updated` key or a `card.commented` key (three segments each).
- Each state is reached at most once per run, so the key is unique per change. The no-op `running` emits nothing.
- The run's own times are not in the event; `at` is the time of the change, and a listener that wants the rest reads the run.

**Workflow `outcomes`:**

- Request form: optional `outcomes`, an object from `agent` lane slug to an object with optional `done`, `needs-input` and `failed` (slug or `null`).
- Full form: always present; each listed lane with all three keys; `{}` when none.
- File: request form, with `null` values and an empty block left out.

**The runs file:** `boards/<board>/cards/<id>.runs.jsonl`, decision 6.

A rewrite may change freely: error wording (`reason` values are exact), key order inside JSON answers, how a changed file is detected, the module layout, and how the claim's uniqueness is guaranteed, as long as decision 4's outcome holds.

**Alternatives considered:**

- *An event log per run* (one line per state change) instead of one line per run. Rejected: a reader then rebuilds the state, and the file stops looking like the API's answer. With whole-file replace (decision 6), keeping the current state per line costs nothing extra.
- *Separate event kinds* (`run.claimed`, `run.started`, `run.ended`). Rejected: one kind with `state` filters just as well, and keeps one shape and one rule in every client.
- *A board-wide run id* (`run-0042`) so commands take one argument. Rejected: it needs a second counter with its own "never reuse" rule across files, and a run is always read under its card anyway, like a comment.
- *An optional `lane` in the claim body* for a second check. Rejected: `lane_revision` already names one visit to one lane.
- *Allowing a new claim after `failed` in the same visit* (this change's first plan, with `open-run` and `outcome-reported`). Replaced by one run per visit (proposal, item 39): one rule instead of two, a refusal that always names the run, and the card's `run` that tells a sweep everything about the visit.
- *An open-run-only `run` on the card.* Replaced by the visit's run (item 40), so "never tried", "working" and "ended how" are all visible from the card list.

### 2. States and who may change them

```
claimed --running--> running
claimed --done | needs-input | failed--> (ended)
running --done | needs-input | failed--> (ended)
open    --card leaves the lane--> failed (end_reason card-moved)
```

A report is judged in this order: 404, 400, the reporter rule (403), `run-ended` (409), and the runs file (409); then the no-op for `running` on `running`, or the write.

The reporter rule:

- Accept when the actor equals `claimed_by`.
- Else, accept when `reporter` is set and the actor equals it.
- Else, accept when the state is `failed` and `actor_kind(actor)` under the board's current workflow is `owner` or `dispatcher`.
- Otherwise refuse with 403.

What this protects:

- **Identity off:** mistakes only. An agent given the wrong run id, or a second dispatcher, cannot overwrite an outcome by accident, and an agent cannot claim. Any client can still give any name.
- **Identity on:** the actor is the token's.
  - An agent's token can mark running and report outcomes only for runs whose `reporter` is its name. It can neither claim nor end other runs.
  - A dispatcher's token can claim, report its own runs, and end any open run as `failed`.
  - The owner's token can end any open run as `failed`, and nothing else on runs.

  This is the "smallest rule" the orchestrator asked for. It uses only the names already on the run and the workflow's kinds, with no new configuration.

Rejected:

- *The owner may report any outcome.* An owner marking an agent's work `done` is a gate decision, which belongs in a move.
- *Any `dispatcher` may report any outcome.* Two dispatchers could then finish each other's runs.

### 3. The claim, in order

Under the writer lock, after the route's 404 and the request model's 400:

1. `check_actor(actor)` and the body's `reporter` (400).
2. 403 if `actor_kind(actor)` under the board's workflow is not `dispatcher`.
3. Then the conflicts, each `RunConflict(reason)`, a `ConflictError`:
   1. the card's lane, looked up in the workflow, is not of kind `agent`;
   2. `lane_revision` is not the card's;
   3. the card's `RunHistory` has a run with the card's `lane_revision`, whatever its state (`run-exists`, carrying that run's summary);
   4. a card in `depends_on` is in a lane whose kind is not `done`;
   5. the history holds 200 runs;
   6. the store's fingerprint check of the runs file fails (`RunsFileChanged`, mapped to `file-changed`).
4. Build the run: the next id, `skill` and `runner` from the lane definition, `claimed` the current time.
5. Write the file, update the history, publish `run.changed`.

`api.py` maps `RunConflict` to 409 with `{"error", "reason"}`, plus `run` when the conflict carries one, and lists that body in the OpenAPI document for the four write paths that can raise it.

The order runs from what a dispatcher most likely got wrong (it acted on an old event) to what only a person can fix (a full card, a hand-edited file). `run-exists` comes before `blocked`, because a visit that already has a run is decided, whatever its dependencies do now.

Since a move to another lane always ends an open run, an open run always belongs to the current visit, so "one run per visit" implies "at most one open run per card".

### 4. Why two claims can never both succeed

Every claim runs steps 1 to 5 of decision 3 inside `async with self._lock`, as every write does, and the store's write is synchronous inside it. So two claims for the same card are serialised:

- The second one finds the first's run in the in-memory history, which is updated before the lock is released, and stops at `run-exists`.
- If the first one's write failed, nothing was added to the history, and the second may succeed. That is still exactly one.

This holds for any number of requests arriving at once; the "Ten claims at once" scenario checks it.

The guarantee is per server process, so the server makes sure it is the only one (proposal, item 52). A second process could not see the first's memory, and the fingerprint check would make its write fail only by chance; the code review showed two processes on one data directory each accepting a claim for the same visit.

**One server per data directory.** At start, after the data directory exists and before any board is read, the server opens `.kaban.lock` at its top (creating it empty when missing) and takes `fcntl.flock(fd, LOCK_EX | LOCK_NB)` on it. The descriptor stays open for the life of the process, so the lock goes with the process however it ends, a `SIGKILL` included, and the file left behind holds nothing to clean up. The server never writes to or deletes it. When the lock is held elsewhere, the start writes one line on standard error, `kaban: another Kaban server is using the data directory <path>`, and exits with a non-zero status before listening, having changed no file. Any other failure to open or lock the file stops the start with a line naming it. The file starts with a dot, so the loader already skips it; `card-files`' "Hidden entries are ignored" now names it as the one hidden entry the server creates. It is never listed or served. The README says one server per data directory and names the file.

Rejected: a file lock or an exclusive create per claim (`O_EXCL` on a marker file). The single writer already gives the guarantee within one process, a per-claim marker adds a cleanup problem after a crash, and the whole-file replace stays the one write path. A lock on the whole data directory held by the process has neither problem. Also rejected: a lock file holding the process id, removed at exit. It is stale after a crash and would need a liveness check; an advisory lock needs none.

### 5. A move ends the open run in the same step

`move_card` keeps its order of checks (workflows design, decision 6) and adds two steps. They come after the hand-edited card file check and before the write, and only when the lane changes and the card has an open run:

- **check:** the runs file's fingerprint (409, nothing written);
- **write:**
  1. the runs file, with the run ended `failed`, `card-moved`, `ended_by` the mover, and `ended` the same timestamp as the card's `updated`;
  2. the card file;
  3. publish `run.changed`, then `card.moved`.

Both fingerprints are checked before either file is written, so a refused move writes nothing. Writing the runs file first means a crash between the two writes leaves the run `failed` while the card is still in its lane. That is safe: the card shows that visit's run as `failed`, nothing runs twice (a claim in the same visit is `run-exists`), the move can be repeated, and the next start loads both files without complaint.

The other order would leave an open run for a card that has moved, which the start rule would then refuse, stopping the server until a person edits a file. If the card write fails after the runs write (proposal, item 54), the in-memory history is set from what was written, so the run stays ended (`failed`, `card-moved`), its `run.changed` is published, no `card.moved` is, and the move answers 500 as a failed write does today. The card stays where it was, and since the visit now has its run, a further claim in it is refused `run-exists`. The two files then agree with memory. No scenario covers this: a checker cannot make the card file unwritable while the runs file beside it stays writable in a portable way, so a store test with a failing card write covers it.

Rejected: ending the run lazily on the next read. Then events would not announce the end, and `open-runs` would be wrong between the move and the read.

### 6. The runs file

`boards/<board>/cards/<id>.runs.jsonl`, JSON Lines, as the comments file:

- one run object per line, oldest first, keys in the contract order;
- UTF-8, written with non-ASCII characters as they are, and U+2028 and U+2029 escaped;
- each line ends with `\n`, with no blank lines.

Cost is written as the JSON number the request gave, through the same serialiser the API uses, so a line equals the API's object when parsed, except that negative zero is stored and answered as `0` (proposal, item 57). Values are compared as parsed JSON, never as text.

**Writing.** `MarkdownStore.save_runs(board, card_id, history)`:

1. Check the file's fingerprint against the history's, with "absent" for a card never claimed. Any difference raises `RunsFileChanged`.
2. Serialise all runs.
3. Replace the file in one step, or create it with `_create_new_file` on the first claim.
4. Store the new fingerprint.

At most 200 lines of at most about 25 KB each (a note of 4,000 code points written with escapes), so a rewrite is at most a few megabytes, and in practice a few kilobytes.

Rejected: appending with `O_APPEND`. A state change rewrites an existing line, so appending alone cannot express it.

**Loading.** `_load_board` reads `cards/<card-id>.runs.jsonl` for names that match the card id pattern, after the card files and comments. For each file:

- **The file itself:** no card with that id in the same folder; not a regular file; unreadable; not UTF-8; not ending in `\n` (unless empty); or more than 200 lines.
- **Each line:** not a JSON object with exactly the eighteen keys; a value that `parse_run` refuses (the same function the request path uses for values); `board` or `card` not the file's; ids not increasing; or the consistency table of decision 1 broken.
- **The whole:** two runs with the same `lane_revision`; a run whose `lane_revision` is greater than the card's; a run whose `lane_revision` equals the card's but whose `lane` is not the card's; or an open run whose `lane_revision` is not the card's (proposal, item 53). (Two open runs are then impossible: both would need the card's `lane_revision`.)

A line is parsed after removing one carriage return before its line feed and the spaces around its JSON object, so a file a person wrote with Windows line ends or padding loads. The fingerprint is of the file as read, so the server's next write of it, and only that, replaces it with the server's own form.

Any of these fails the start through the existing load-error path: one line on standard error naming the file and the line number, a non-zero exit, nothing listening, nothing written. The `question` of a loaded run is checked for its form only, not against the comments file. A person may have edited either file, and the start must not depend on reading them in a particular order.

A leftover temporary file is hidden (dot-prefixed) and ignored at start, as for card files.

### 7. Keeping `run` on the card cheap and right

The store keeps, per card, a `RunHistory`:

- the list of runs in id order;
- the next number;
- the index of the open run, or none;
- a map from `lane_revision` to the run of that visit, for `run-exists` and the card's `run`.

It is built once at load and changed only under the writer lock, by the claim, the report and the move. Nothing about runs is recomputed per request, and no request reads a runs file.

`card_json(card, thread, history)` adds `run` from the map entry for the card's current `lane_revision`, so the card list costs one lookup per card. A move changes the card's `lane_revision`, so the entry is absent and `run` is `null` without any extra bookkeeping. `open-runs` walks the board's cards in number order and takes each open run, at most one per card.

`Card` and the card file do not change. A claim or report never touches the card's fingerprint, revision or `updated`, so it never makes an edit stale.

### 8. Blocked

A card is blocked when any id in its `depends_on` names a card whose lane, in the board's current workflow, is not of kind `done`. Dependencies are on the same board (cards spec), so this is a lookup per dependency. A dependency id that no longer names a card cannot occur, because cards are never deleted. A hand-edited card file pointing at a missing card is already refused at start.

### 9. Outcomes in the workflow

`parse_workflow` gains `outcomes`, checked after lanes and transitions, because it needs both:

1. `outcomes` absent or `null`: an empty mapping.
2. Otherwise a mapping. For each key, in the order given:
   - the key must be a slug of a lane of kind `agent` (`outcomes.<key>`);
   - the value must be a mapping with only the keys `done`, `needs-input` and `failed`, each a slug or `null` (`outcomes.<key>.<outcome>`);
   - each non-null target must be a lane of the workflow and not the key's own lane;
   - `check_move(key, target, previous_lane=None, kind="dispatcher")` must answer `ALLOWED`. A transition whose `to` is `"@previous"` cannot vouch for a fixed target, so it never counts here.

`Workflow` gains `outcomes: tuple[tuple[str, Outcomes], ...]`, kept in the order given, so `parse_workflow(workflow_data(w)) == w` still holds.

- `workflow_json` writes the full form.
- `workflow_data` writes the request form without `null`s and without an empty block, so a file for a workflow with no outcomes is byte-for-byte what the workflows build writes today.
- The no-op check of a replacement compares full forms, so it covers outcomes too.

`requests.py` gains `OutcomesIn` (a mapping of `LaneOutcomesIn` with the field `needs_input` aliased to `needs-input`) for the OpenAPI document, as the workflows design, decision 5, does for the rest of the definition. Correctness stays with `parse_workflow`. The paths of request-layer and parser errors are unified as there.

`workflow_file.py` needs no change: an outcome slug such as `needs-input` is a safe plain scalar, and the writer quotes anything else.

**The `factory` example gains outcomes** (proposal, item 49). `examples/workflows/factory.yaml` gets this block after `actors`, and nothing else in it changes:

```yaml
outcomes:
  propose:
    done: approve
    needs-input: needs-input
    failed: needs-input
  implement:
    done: verify
    needs-input: needs-input
    failed: needs-input
```

Every target is a move the example already allows a dispatcher (`propose` to `approve` and to `needs-input`, `implement` to `verify` and to `needs-input`), and `needs-input` to `"@previous"` is the owner's way back, which starts a new visit. So the example carries the whole retry path: `failed`, the dispatcher's move to `needs-input` with the old `lane_revision`, the owner's move back, and a claim in the new visit. `document-review.yaml` does not change; its `revising` lane names no outcomes, and its full form has `outcomes` `{}`. The unit test that loads both example files through the file loader now also checks the factory outcomes in full.

### 10. Where it sits on the server

| Module | Change |
| --- | --- |
| `runs.py` (new) | The domain of runs, importing no web code: `Run` dataclass; `RUN_STATES`, `OPEN_STATES` and `OUTCOMES`; `MAX_RUNS = 200`, `MAX_NOTE = 4000`, `MAX_COST_USD = 100_000` and `MAX_REPORTER = 100`; `parse_run` and `run_json`; `check_note`, using the body rules plus not blank; `RunHistory`, with `next_id`, `open_run`, `run_for(lane_revision)`, `claim`, `report` and `end_for_move`, which return new runs and never change the list in place. |
| `workflow.py` | `outcomes` in `Workflow`, `parse_workflow`, `workflow_json` and `workflow_data` (decision 9); `Workflow.lane(slug)` returns the lane definition. |
| `store.py` | The protocol gains `get_runs(board, card_id)`, `check_runs_file(board, card_id)` and `save_runs(board, card_id, history)`, documented to raise `RunsFileChanged`. |
| `markdown_store.py` | Runs loading, fingerprint and write (decision 6). |
| the start, where `KABAN_DATA_DIR` is resolved | The lock on `.kaban.lock` before the store loads (decision 4). |
| `requests.py` | Strict `RunClaimIn` and `RunReportIn`; `OutcomesIn` in the workflow models; `CardMove` gains the optional positive `lane_revision`. |
| `board_service.py` | `claim_run`, `report_run`, `list_runs`, `get_run` and `open_runs`; `move_card` gains the `lane_revision` check (decision 14) and decision 5's steps. |
| `events.py` | `RunChanged` with `to_json` and `key`. |
| `api.py` | Five run routes and `GET /api/v1/whoami` (decision 15); `RunConflict` to 409 with `reason` and, for `run-exists`, `run`; `run` in `card_json`; OpenAPI descriptions of the run object, the two bodies, the list answers and the 409 body. |
| `text.py` | The body rule reused for `note`. The request-safety character checks that exempt `body` and a comment's `text` also exempt a report's `note`. |

Dependency order is unchanged in shape: `runs.py` sits beside `models.py`, using `text.py` only. The import test that loads the domain and storage modules without Pydantic or FastAPI gains `runs.py`. **No new dependency:** JSON, hashing and atomic replace are in use already.

### 11. The client

- **`kaban_client/client.py`:** `claim_run(board, card, lane_revision, actor, reporter=None)`, `report_run(board, card, run, actor, state, note=None, cost_usd=None, question=None)`, `list_runs(board, card)`, `get_run(board, card, run)` and `open_runs(board)`. The token header on the two POSTs comes from the existing write path (`add-actor-identity`).
- **`shapes.py`:** checks a run object only as far as text output uses it (`id`, `card`, `state` strings; the other printed keys strings, numbers or `null`), and the list answers. A malformed answer is exit 6, as for other answers.
- **`whoami` and `card move --lane-revision`:** `client.whoami()` sends `GET /api/v1/whoami` through the write path's token handling (decision 15); `card move` takes `--lane-revision`, parsed like `--revision` and sent only when given. When it was given, the text line of a 409 carrying `card` ends with `(the card is now at revision <r>, lane revision <n>)` (proposal, item 58).
- **`kaban_cli/parser.py`:** a `run` command group with `claim`, `start`, `report`, `list`, `show` and `open`. Details:
  - `--lane-revision` is required and positive, read with the same integer parser as `--revision`.
  - `--reporter` is optional.
  - The outcome is normalised like a lane name and must then be one of the three.
  - `--note` and `--note-file` are mutually exclusive. The source logic is the one `card edit` uses for `--body` and `--body-file`: `-` for standard input, at most 1,048,576 bytes, and empty contents from a file are exit 2.
  - `--cost-usd` is parsed by the pattern `^-?[0-9]+(\.[0-9]+)?$` and sent as a JSON number, so `1e3`, `NaN` and `inf` are exit 2. It is sent as the decimal the user typed, never re-rounded through a float. The client writes the number token as typed into the JSON body.
  - `--question` is optional.
- **`kaban_cli/output.py`:**
  - the one-line result `task-0007  r2  done`;
  - the list line `r2  running  propose  planner  dispatcher  2026-11-28T10:00:00Z`;
  - the open line `task-0007  r2  running  propose  planner  dispatcher`;
  - `run show` as 17 `key: value` lines in the contract order, with `-` for `null`, then an empty line and the note, escaped with `safe(note, keep="\n\t")` and ended with a line feed.

  Columns are separated by tabs, as `card list` does, and every value from the answer goes through the existing escaping.
- **`kaban_client/stream.py` and `watch`:** `run.changed` is accepted. Its text line is `at  board  card  run  r2  done  propose  actor`. JSON lines are passed through. `wait.py` keeps matching `card.moved` only, and already drops other kinds before reading their data.
- **Errors:** a 409's `reason` is not copied into the JSON error object (proposal, assumption 35). The server's `error` text, which names the rule, is printed as for every refusal. For `run claim`, a 409 body holding a `run` object puts `run` into the JSON error object, and the text line ends with `(run r1 is failed, claimed by dispatcher)` (proposal, item 46). `ApiRefused` gains an optional `run`, set only for a 409 with a `run` object, as `card` was.
- **Snapshot:** `cli/tests/openapi.snapshot.json` is refreshed from a server with this change (`uv run python scripts/snapshot_openapi.py`). The contract test covers the five paths, the run object's keys, both request bodies' properties, and the card's `run` key.

No new dependency.

### 12. Quality gates

Each project's documented gate, all exiting 0:

- server, from `server/`: `uv run ruff format --check .`, `uv run ruff check .`, `uv run mypy`, `uv run pytest`;
- client, from `cli/`: the same four commands, after refreshing `tests/openapi.snapshot.json` from a running server with this change.

The web app's code does not change, so its gate is not part of this change. Its snapshot is refreshed with `npm run api:snapshot` at its next change, as after `add-board-workflows`.

### 13. Deliberately simple in this slice

The builder must not build these:

- No timeouts, heartbeats or leases on a run. A stuck run is ended by a `failed` report from the owner or a dispatcher; the visit then keeps that failed run, and another attempt needs the card to leave the lane and come back.
- No retry counts, back-off or "next attempt" fields. A dispatcher decides whether to send a failed card round again.
- No running cost while `running`; cost comes once, with the outcome.
- No change of `reporter` after the claim, no hand-over between dispatchers, and no deleting runs.
- No paging or filters on run lists, beyond the board's open runs.
- No server action on `outcomes`, and no check that the dispatcher's later move matches them.
- No change to a run when a workflow replacement turns its lane into another kind: an open run there stays open, is started and reported as before, and stays the card's `run` (proposal, item 59).
- No budget check against `ai_budget_usd`.
- No `card show` lines for `run`, `comment_count` or `open_questions`: `--json` carries them, and `run open` and `run list` show runs. The 18 lines stay as `add-cli-card-show-and-edit` fixed them.

### 14. A move conditional on the visit

`move_card` takes `lane_revision: int | None`. It is checked right after `revision` (workflows design, decision 6, step 5), before the hand-edited card file and before the "same lane" no-op, with the same `StaleRevisionError(card)`, so the 409 body is `{"error", "card"}` and nothing differs for a client except the message. Edits raise `revision` but never `lane_revision` (cards spec, "Lane revision"), which is why the dispatcher's outcome move uses this and not `revision`.

Rejected: a separate status or `reason` for a stale `lane_revision`. The stale-`revision` form is what clients already handle, and the card in it shows the new `lane_revision`.

### 15. Who am I

`GET /api/v1/whoami` is a route of the API space. With identity off it answers `{"identity": false, "actor": null}` and ignores `Authorization`, like every request. With identity on, it runs the same token check the request-safety layer runs for writes, in the same place (after Host; a GET has no Origin, content-type or size check), and so gives the same status and `WWW-Authenticate` header, with its own 401 body, the same for every refused token, whose `error` does not speak of changes (for example `a valid access token is needed: send Authorization: Bearer <token>`), and the 503 body of a write. Its log lines are the write's with `request` in place of `write`: `kaban: request refused: no valid access token (<missing | malformed | unknown>) GET /api/v1/whoami` and `kaban: request refused with 503: <reason>` (proposal, item 56). The lines for refused writes do not change. On success it answers the token's actor. It reads the tokens file as every write does and writes nothing.

This is the one GET that needs a token, an exception to "Reads stay open" stated as an ADDED requirement in `actor-identity`, so that change's texts stay as they are. In the client, `whoami` is the one read command that sends the token, through the write path's token handling, so the token's form check, the two-settings check and the plain-`http://` refusal hold for it too.

Rejected: answering 200 with `"actor": null` for a bad token. A probe that answers differently from the next write would not tell a dispatcher whether its writes will pass.

## Risks / Trade-offs

1. [Exact-key checks fail on the card's `run` and the workflow's `outcomes`] → listed in the proposal for the verifier. The web app, the macOS app and `watch` scripts ignore unknown keys and types.
2. [One run per visit means a failed attempt, or a stuck run the owner cleared, can only be retried by moving the card out of the lane and back] → decided by the orchestrator (proposal, item 39). The move is one request, it raises `lane_revision` so every claim and outcome move made for the old visit is refused, and the card's `run` turning `null` shows the new visit as untried. On a strict workflow there must be a way out of the agent lane and back. In the `factory` example it is the dispatcher's move to `needs-input`, which is the example's `failed` outcome, and the owner's `"@previous"` back; the owner alone can only send the card to `archive` from `propose`, so a stuck run the owner clears there is retried after the dispatcher's move, or by adopting a workflow that lets the owner pull the card back.
3. [A card's runs file changed by hand blocks moves of that card while it has an open run] → the same rule as every file the server writes: it never overwrites a hand edit. The error says so. Restarting reads the file, and the start refuses an open run that does not match the card, so the state is always visible. A card without an open run moves as before.
4. [Two server processes on one data directory could both claim the same card] → prevented: a second server refuses to start while the lock on `.kaban.lock` is held (decision 4, proposal item 52). A tool other than a Kaban server that writes the files is not stopped by an advisory lock; the hand-edit rules cover it.
5. [A card that reaches 200 runs can never be claimed again] → 200 attempts in one card's life means something else is wrong. The refusal (`runs-full`) says so, and a person can trim the runs file while the server is stopped.
6. [The note rules are an exception stated in an ADDED requirement, while "Characters in text" still says "only the card body and a comment's text"] → the exception names both requirements it overrides. At the archive of this change, the archived `request-safety` spec holds both texts, and a later clean-up change may fold the exception into "Characters in text".
7. [`actor` is self-declared with identity off, so any client can claim as `dispatcher` or report as the reporter] → stated in the spec ("Who may report"). Identity on makes the names proven. The rules here still catch an agent that claims, or reports on another run, by mistake.
8. [A crash between the runs file write and the card file write of a move] → leaves the run `failed` and the card in its lane, which is safe (decision 5): the visit holds a failed run, so nothing runs again until the card moves, and the move can simply be repeated.
11. [`whoami` with identity on is the one GET that needs a token] → stated as an exception in `actor-identity`, and the client sends the token only for writes and `whoami`. Reads that a page or the macOS app makes stay open.
9. [Rolling back to a server without this change] → an older server ignores `*.runs.jsonl` (its loader reads `*.md` and `*.comments.jsonl` only), but refuses to start on a `workflow.yaml` holding `outcomes`. It skips `.kaban.lock` as a hidden entry and takes no lock, so it must not be started beside a newer one. See the Migration Plan.
10. [The client sends `--cost-usd` as typed, so `0.10` and `0.1` arrive as different JSON texts of the same number] → the server compares and stores numbers, not texts. The file and the answer hold the server's own rendering of the number.

## Migration Plan

- **Deploy:** the server first, then the client, each with its own gate. No data migration:
  - no runs file exists until a card is first claimed;
  - card files are untouched;
  - every existing `workflow.yaml` loads unchanged and returns `outcomes` `{}`.

  The owner's background service is redeployed after the merge as for any server change.
- **The owner's board** keeps working unchanged. With the default workflow, `propose` and `implement` are `agent` lanes, so a dispatcher could claim cards there once one exists. Cards already in those lanes have no run for their current visit (`run` `null`), so a dispatcher's first sweep sees them as never tried. Nothing claims on its own: Kaban stays passive.
- **Adding outcomes** to a board is one `PUT` of its workflow with an `outcomes` block. A board that adopts the `factory` example from its shipped file gets the example's outcomes (decision 9), and the README shows the block. A board that adopted the `factory` example before this change keeps the workflow it has, without outcomes, until the owner replaces it again.
- **Rollback of the server across this change:**
  1. Remove `outcomes` from every `workflow.yaml`, with one `PUT` per board while the new server runs, or by hand while it is stopped.
  2. Stop the server and start the older one. It ignores the runs files.
  3. Rolling forward again shows the runs, and any run left open is still open. The older server may have moved such a card meanwhile without ending its run, so the start may then refuse that runs file, naming it. Mark the open line `failed` by hand, or move the card back, and start again.
