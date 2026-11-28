# Design

## Context

See `proposal.md` for why and what, and the six delta specs for behaviour. This change builds on three earlier designs. References of the form "first design, decision N" point to the archived `2026-11-27-add-card-store-and-move-events`. "Edit design, decision N" points to `add-card-read-and-edit`, which is archived before this change is built. The decisions that matter here:

- first design: the contract boundary (1), the quality gate (6), the single writer (9), the file format (13), deliberately simple (15), request safety (19), every SHALL has a scenario (20), and every entry point validates through the same rules (21);
- edit design: the order of checks inside a write (4), `lane_revision` (6), hand-edited files and fingerprints (7), atomic writes (7), and `card.updated` and its compatibility with the two stream clients (8).

The server today:

- The seven lanes are a `Literal` in `lanes.py`.
- `models.Card` refuses any lane outside it, and `requests.CardMove` and the list route's `lane` query parameter are typed with it.
- `BoardService.create_card` puts every card in `inbox`, and `move_card` allows any move.
- `MarkdownStore` reads `board.md` and `cards/*.md` per board folder at start and refuses to start on anything it cannot parse.
- PyYAML is already a dependency, used through `yaml.safe_load` and `yaml.safe_dump` in `frontmatter.py`.

The command-line client (`add-command-line-client`) lowercases lane names and replaces `_` and spaces with `-` before sending them. Both stream clients (the web board and the macOS app) ignore event types and keys they do not know (edit design, decision 8).

## Goals / Non-Goals

**Goals:**

- A board's lanes, start lane, transitions and actor kinds come from data, and the server enforces them for every caller.
- A board without a workflow is provably unchanged: the default workflow is data like any other, and every existing test passes against it, apart from the two exact-key card tests.
- One set of validation rules for a workflow, whether it arrives in a request or is read from a file.
- A file format a person can read and write by hand, and that any language reads the same way.

**Non-Goals:**

- Interpreting kinds. Kinds are validated and returned, and nothing in this slice behaves differently because of them, apart from the two validation rules (a `done` lane is required, and the start lane is not `done`).
- Interpreting skills and runners, outcomes, aging, watchers, runs, and real identity (see proposal, "Not in this change").
- Picking up a hand-edited workflow file while running.
- Drawing anything: the web board is the next change.

## Decisions

### 1. The contract boundary

These become part of the contract (first design, decision 1). A rewrite must keep them:

- **The workflow definition's JSON:**
  - the keys `start`, `lanes`, `transitions`, `actors`;
  - lane keys `slug`, `name`, `kind`, `display`, `skill`, `runner`;
  - transition keys `from`, `to`, `by`;
  - actor keys `owner`, `dispatcher`;
  - the value sets: five kinds, two display hints, three actor kinds, `"*"` and `"@previous"`;
  - every limit: the slug pattern and length, `updated` reserved, 2 to 20 lanes, 200 transitions, 50 names per kind, name, skill, runner and actor name lengths, all counted in code points;
  - the path of the fault in a refusal's message (`lanes[2].kind`), though not the rest of the message;
  - the request form (optional keys, `null` allowed where stated), and the response form (every key present).
- **The default workflow,** exactly as the `board-workflows` spec writes it out.
- **The endpoints:** `GET` and `PUT /api/v1/boards/<key>/workflow`, and `workflow` in a board create.
- **The refusals and their order:**
  - 400 for an invalid definition or a lane the board does not have;
  - for a move, 409 when no transition matches, then 403 for the wrong actor kind;
  - for a replacement, 403 for a non-owner, then 409 with `lanes`;
  - 409 for a hand-edited workflow file;
  - their place in the order of checks.
- **Matching rules:** a transition matches a move when its `from` is the card's lane or `"*"`, and its `to` is the target, `"*"`, or `"@previous"` with the target equal to `previous_lane`. A name counts as a kind by exact match; anything else is `agent`. A move to the current lane is not a transition.
- **`previous_lane`** in card JSON and card files, and its reading as `null` when absent.
- **The `workflow.replaced` event:** its six keys, SSE event type, board filter and place in the id order.
- **The file:** `boards/<key>/workflow.yaml`, its content and its form by syntax (decision 3: at most 262,144 bytes, no anchors, aliases, tags or merge keys, string scalars quoted or safe plain), no file for a default board, read at start, never overwritten after a hand edit, and a refused start on invalid data.

A rewrite may change freely: key order and quoting in the YAML, flow or block style, the wording of error messages (including the 409 for lanes, as long as `lanes` is exact), how a changed file is detected, and the module layout.

### 2. The definition: one shape, two forms

A workflow is one JSON-compatible structure. Requests and files use the **request form**, where `actors`, either list, and a lane's `display`, `skill` and `runner` may be left out or `null`. Responses use the **full form**, where every key is present, `display` defaults to `column`, and unset `skill` and `runner` are `null`. A client can send back what it read. A person writing a file can leave out what does not apply.

Lanes are an ordered list rather than a mapping keyed by slug, because order is the board order, and a list keeps it explicit in JSON and YAML alike.

Transitions are one row per `(from, to)` pair, with `"*"` as the only wildcard. Lists in `from` were considered (for example `from: [propose, implement]`) and rejected: two rows say the same, and one form is easier to check, diff and draw. A repeated `(from, to)` pair is refused, so every allowed move has one place where its actors are listed. `"*"` rows may overlap explicit rows; a move is allowed if any matching row lists the actor's kind.

**"The lane it came from": `"@previous"` plus a card field.** This is the smallest mechanism that holds across restarts and that a client can see.

- Every move that changes a lane records the lane it left in `previous_lane`, on every board, so the value is there whenever a workflow needs it.
- One reserved target says "back to that lane". It is valid only as `to`, so it cannot be used to route moves from an unknown source.

Rejected:

- A list of lanes per gate to go back to: it lets the owner send a card to a lane it never visited.
- A history of lanes on the card: more data than any rule needs.
- Computing the lane from the event stream: events are not kept (first design, decision 15).

`"*"` and `"@previous"` cannot collide with slugs, because the slug pattern allows neither character.

**Actors.** `actors` lists names for `owner` and `dispatcher` only, because a name that is not listed already counts as `agent`; an `agent` list would change nothing and invite the belief that listing protects something. Names are compared exactly, after the request's own `actor` checks. Patterns such as `agent:*` were rejected for this slice: exact names are enough for one owner and one dispatcher, and a pattern language is a contract of its own.

**Real identity later.** A later change can bind tokens to names and refuse a request whose token does not match its `actor`. The mapping from names to kinds stays as it is, so nothing here needs undoing.

### 3. The workflow file format

`boards/<key>/workflow.yaml` holds one YAML document: the definition in the request form. The server writes only mappings, lists and strings, and leaves out `display` when it is `column`, `skill` and `runner` when unset, and empty actor lists. It writes `yaml.safe_dump(..., sort_keys=False, allow_unicode=True, default_flow_style=False)` with a string representer that double-quotes every string that is not a safe plain scalar (below). PyYAML on its own would leave `y`, `n` and `a:b` plain.

**The form, stated by syntax (first amendment).** A file is valid only if all of these hold, judged on the YAML syntax (the kinds, anchors, tags and styles of what the file holds), not on what a reader resolves:

- It is at most 262,144 bytes of UTF-8, holding one document.
- It is made only of mappings, sequences and scalars, with no anchors, aliases, explicit tags or `<<` merge keys. Comments are allowed.
- Every scalar, key or value, is quoted (single or double), or plain and safe.
- A safe plain scalar starts with a letter; holds only letters, digits, spaces, `-`, `_` and `.`; does not end with a space; and is not, ignoring case, `y`, `n`, `yes`, `no`, `on`, `off`, `true`, `false` or `null`. A letter is a character of Unicode general category L (Lu, Ll, Lt, Lm, Lo) and a digit one of category Nd (second amendment). So U+00BD (category No) and U+00B2, SUPERSCRIPT TWO (also No), are neither, although some languages' "is alphanumeric" tests accept them. A plain scalar written over several lines is judged on its folded value, the string YAML gives for it.

YAML 1.1 and YAML 1.2 read such a file the same way, so the format is free of any one reader. A checker tests it with any YAML library that reports scalar styles.

**The size limit.** It is far above any valid definition, so the server can always load what it wrote. The largest valid definition comes to about 119 KB, worked out by hand:

- 20 lanes with names, skills and runners at their limits, about 32 KB;
- 200 transitions, about 26 KB;
- 100 actor names of 100 code points, about 61 KB;
- every character written as a six-byte escape.

The 65,536 bytes first suggested would refuse to load some valid definitions; checking the written size on every write instead would make the limit depend on the writer's style, which a rewrite need not share. Lengths in the definition are counted in Unicode code points.

Why YAML in a plain `.yaml` file:

- The brief sketches YAML, the server already depends on a YAML library, and YAML with comments is pleasant to write by hand.
- Card and board files are Markdown with flat frontmatter, because Obsidian properties cannot nest (first design, decision 13). A workflow nests lanes and transitions, so it cannot be frontmatter, and Obsidian ignores a `.yaml` file instead of showing a broken property list.
- JSON was considered. It is valid YAML 1.2 and unambiguous, but hard to write by hand and to comment.

**Why only strings.** With no numbers, booleans, dates or nulls in the written file, YAML 1.1 readers (such as PyYAML) and YAML 1.2 readers (such as most libraries in other languages) read the same file the same way. So the format is free of anything specific to one language.

**Reading (as built, `workflow_file.py`).** The loader never builds PyYAML's node or object tree.

1. It refuses a file over 262,144 bytes, and one that is not valid UTF-8.
2. It reads YAML's event stream (`yaml.parse` with the safe loader) once, from start to end, keeping a stack of the mappings and lists it is building, and refuses by form as it goes, at the first event that breaks it. Each refusal names the line and the path reached, such as `workflow.lanes[2]`. These are refused:
   - a second document;
   - any alias or anchor (an alias can make a short file expand to billions of values, so it is refused before it is followed);
   - any explicit tag;
   - a block scalar (`|` or `>`), since it is neither quoted nor plain;
   - a plain scalar that is not safe, or the plain key `<<`, with a message saying to quote it (an unquoted `no`, `y`, `12` or `2026-01-01` alike, whatever a reader would resolve it to);
   - a key that is not a string, such as a mapping or list used as a key, or `1:`;
   - a repeated key in one mapping, matching the API's "No repeated keys";
   - nesting deeper than 16 levels (a workflow nests four), so every step stays bounded.
3. What it has built is plain mappings, lists and strings. It goes through `parse_workflow`, exactly as a request does (decision 5). That judges everything about meaning, `null` where the request form does not allow it included.

A YAML syntax error is reported with YAML's own message, plus a hint to quote `"*"` and `"@previous"` when one of them caused it. The time taken is proportional to the file's size. A checker of the written file may use any YAML library that reports anchors, tags and scalar styles; it need not read the file the same way.

**Example workflows.** Both are written below exactly as the builder ships them, as `examples/workflows/document-review.yaml` and `examples/workflows/factory.yaml` at the repository root, and as JSON they are what the specs' scenarios send. A unit test loads both files through the file loader, so the files cannot drift from the rules.

`document-review` (a non-software workflow: a document is drafted, opened for comment, revised by an agent from the comments, and decided by the owner, who may send it back for revision or for another round of comments):

```yaml
start: drafted
lanes:
  - slug: drafted
    name: Drafted
    kind: queue
  - slug: open-for-comment
    name: Open for comment
    kind: waiting
  - slug: revising
    name: Revising
    kind: agent
    skill: revise-document
    runner: writer
  - slug: awaiting-decision
    name: Awaiting decision
    kind: gate
  - slug: decided
    name: Decided
    kind: done
    display: rail
transitions:
  - {from: drafted, to: open-for-comment, by: [owner]}
  - {from: open-for-comment, to: revising, by: [owner, dispatcher]}
  - {from: revising, to: awaiting-decision, by: [dispatcher]}
  - {from: awaiting-decision, to: revising, by: [owner]}
  - {from: awaiting-decision, to: open-for-comment, by: [owner]}
  - {from: awaiting-decision, to: decided, by: [owner]}
actors:
  owner: [owner]
  dispatcher: [dispatcher]
```

`open-for-comment` is `waiting`: it waits on reviewers outside the board. Until watchers exist, the owner or a dispatcher closes the comment period by moving the card.

`factory` (the software workflow with strict rules and the Backlog lane):

```yaml
start: inbox
lanes:
  - slug: backlog
    name: Backlog
    kind: queue
    display: rail
  - slug: inbox
    name: Inbox
    kind: queue
  - slug: propose
    name: Propose
    kind: agent
    skill: openspec-propose
    runner: planner
  - slug: approve
    name: Approve
    kind: gate
  - slug: implement
    name: Implement
    kind: agent
    skill: openspec-apply
    runner: sandboxed-builder
  - slug: verify
    name: Verify
    kind: gate
  - slug: needs-input
    name: Needs input
    kind: gate
  - slug: archive
    name: Archive
    kind: done
    display: rail
transitions:
  - {from: inbox, to: backlog, by: [owner]}
  - {from: backlog, to: inbox, by: [owner]}
  - {from: backlog, to: archive, by: [owner]}
  - {from: inbox, to: propose, by: [owner]}
  - {from: propose, to: approve, by: [dispatcher]}
  - {from: propose, to: needs-input, by: [dispatcher]}
  - {from: approve, to: implement, by: [owner]}
  - {from: approve, to: propose, by: [owner]}
  - {from: implement, to: verify, by: [dispatcher]}
  - {from: implement, to: needs-input, by: [dispatcher]}
  - {from: verify, to: implement, by: [owner]}
  - {from: verify, to: archive, by: [owner]}
  - {from: needs-input, to: "@previous", by: [owner]}
  - {from: "*", to: archive, by: [owner]}
actors:
  owner: [owner]
  dispatcher: [dispatcher]
```

How the factory example meets the owner's rules:

- **Backlog moves.** The only moves into Backlog are from Inbox. The only moves out are to Inbox and to Archive. The `"*"` row to Archive repeats `backlog` to `archive` and `verify` to `archive`; both are listed explicitly so they stay if the wildcard row is ever removed.
- **Needs input comes only from the two agent lanes.** The brief's sketch had `"*"` to `needs-input`. That would have allowed Backlog to Needs input, against the Backlog rule, and a dispatcher reports `needs-input` only for agent work anyway. So `previous_lane` of a card in Needs input is always `propose` or `implement`.
- **Waiting on the owner.** A card in Backlog never counts as waiting on the owner, because Backlog is a `queue` and only `gate` lanes will count (overview and macOS badge changes).
- **Not in the example:** the brief's `outcomes` and `aging` blocks, left out until runs and the overview use them (proposal, assumption 26).

### 4. The default workflow is data, and provably today's behaviour

`workflow.py` defines `DEFAULT_WORKFLOW` as a literal structure in the request form, built through the same parser as every other definition, so it cannot be invalid. Its single transition `{"from": "*", "to": "*", "by": ["owner", "dispatcher", "agent"]}` allows every move between two different lanes to every actor. This is how today's behaviour is shown to be unchanged:

- **Lanes.** The default lanes are the seven slugs in today's order, so "is a lane of the board" is exactly today's `lane in LANES` for such a board. Unknown lanes get the same 400 in moves and in the list filter.
- **Start.** `start` is `inbox`, so creates and their events are unchanged.
- **Moves.** A unit test runs every ordered pair of distinct default lanes with the actor names `owner`, `dispatcher`, `agent:x` and `Owner`, and expects "allowed" each time.
- **No new files.** No workflow file is written for a default board, so a default board's folder is unchanged.
- **The builder's existing tests pass unmodified,** except the tests that assert the exact key set of a card. Those gain `previous_lane`. A test that needs any other change is a sign that behaviour changed, and goes back to the planner.

The board object keeps its three keys (proposal, assumption 12), so board creates and lists are unchanged too.

### 5. One parser, used by requests and files

`workflow.py` is a domain module like `models.py`. It imports `text.py` and nothing from the web layer.

- **`parse_workflow(data: object) -> Workflow`** takes plain JSON-like data (mappings, lists and strings, as both `json` and `yaml.safe_load` produce) and returns a frozen `Workflow` holding `start`, a tuple of `LaneDef`, a tuple of `Transition` and the two name tuples. It raises `InvalidValue` with the field path in the message, for example `lanes[2].kind must be one of queue, agent, gate, waiting, done`. Every rule of the `board-workflows` spec is checked here and only here.
- **`workflow_json(workflow)`** returns the full form; `workflow_data(workflow)` returns the request form the file writer dumps. `parse_workflow(workflow_data(w)) == w` holds for every valid `w`, and a test checks it for both examples and the default.
- **`Workflow.actor_kind(name)`** returns `owner`, `dispatcher` or `agent`.
- **`Workflow.check_move(lane, target, previous_lane, kind)`** returns one of `ALLOWED`, `NO_TRANSITION`, `WRONG_KIND`. It is a pure function. The 409-before-403 rule follows from it: `NO_TRANSITION` when no row matches the pair, `WRONG_KIND` when rows match but none lists the kind.

**The HTTP layer (as built, second amendment).** `requests.py` has models that mirror the request form, `WorkflowIn`, `LaneIn`, `TransitionIn` (`from` through an alias) and `ActorsIn`, and `WorkflowOut` for the full form. They only describe the form in the API description (decision 6). They validate nothing: the `workflow` field of `BoardCreate` and `WorkflowReplace` is passed through unvalidated, as the plain JSON the client sent. The route hands it to `parse_workflow`, the one parser that judges every definition, from a request or a file. So every refusal of a definition, whatever rule it breaks, comes from one place and names its path the same way. The strict request models still judge the rest of the body: `key`, `name`, `actor`, unknown keys.

Two details:

- A missing `workflow` in a board create means the default workflow. `{"workflow": null}` is not "missing": `BoardCreate` keeps the `null` (it takes no part in "null means unset"), and `parse_workflow` refuses it like any value that is not a definition (proposal, assumption 27).
- Inside a definition, `parse_workflow` itself treats a `null` `display`, `skill`, `runner`, `actors` or actor list as left out, which is what the request form says.

Rejected: validating with Pydantic as well. The file loader must not import Pydantic (first design, decision 5, and its import test), and two rule sets would drift apart.

### 6. Where enforcement sits

`BoardService` is the only path for writes (first design, decision 21), so every entry point gets the rules: HTTP today, and a later MCP tool. Under the writer lock:

- **`create_board(key, name, workflow | None)`:** 409 for an existing key, as today, and 409 when `boards/<key>/workflow.yaml` already exists for a board the server does not hold, with or without a workflow in the request (first amendment). Nothing is written in either case. Then it writes the workflow file (when given) and `board.md`, in that order. A crash between the two leaves a folder with `workflow.yaml` and no `board.md`. The loader already refuses to start on a board folder without a readable `board.md`, so that state is visible, never a board silently running with the default workflow. See risk 6.
- **`create_card`:** the lane is `workflow.start`.
- **`move_card(board, card_id, lane, actor, revision)`**, in this order:
  1. 404 by the route.
  2. 400: the target is not a lane of the board's workflow.
  3. If the target is the current lane, skip to step 5: no transition check (`board-workflows`, "A move to the current lane is not a transition").
  4. The workflow's rules: `check_move` gives 409 (`MoveNotAllowedError`, a `ConflictError`) or 403 (`ForbiddenError`).
  5. 409 for a stale `revision` (edit design, decision 3).
  6. 409 for a hand-edited card file (edit design, decision 7).
  7. The no-op return, or the write, which sets `previous_lane` with `lane_revision`, then the event.
- **`list_cards(board, lane)`:** 400 when `lane` is given and is not a lane of the board. The route's `lane` parameter becomes a plain string.
- **`get_workflow(board)`:** reads from memory.
- **`replace_workflow(board, workflow, actor)`**, in this order:
  1. 404 by the route; 400 from parsing.
  2. 403 if `actor_kind(actor)` under the current workflow is not `owner`. This comes before every later step, including the no-op, so a non-owner learns nothing more about the board.
  - Steps 3 to 5 follow the specs' precedence: lanes in use wins over a hand-edited file, and a hand-edited file wins over "changes nothing".
  3. 409 `LanesInUseError` with the lanes that hold cards and are missing from the new definition, in the current order. The error carries them as `lanes`.
  4. 409 if the workflow file changed on disk (decision 7).
  5. No-op if the new definition equals the current one.
  6. Write the file atomically, swap the workflow in memory, publish `workflow.replaced`.

`api.py` maps `ForbiddenError` to 403 and `LanesInUseError` to 409 with `{"error", "lanes"}`. It adds both to the OpenAPI error responses. 403 is already listed there for the Origin check.

**The API description (first amendment).** The OpenAPI document describes:

- the full form as the 200 response schema of `GET` and `PUT /api/v1/boards/{board}/workflow`, with every key required and `skill` and `runner` nullable;
- the request form as the `workflow` property of both request bodies;
- the 409 of `PUT` with a body schema holding `error` and `lanes`, a list of strings.

A test in `test_api.py` checks these. No black-box scenario does, because the standing specs do not test that document.

**Paths in refusal messages (first amendment).** Every refusal of a definition carries the path of the first fault, with zero-based list positions: `lanes[2].kind`, `transitions[0].by`, `actors.owner[1]`. The path is the same whichever layer finds the fault:

- `parse_workflow` builds it as it walks;
- the request layer does not judge definitions at all (decision 5), so no second path format exists; a message reads, for example, `workflow.lanes[2].kind ...`, which contains the path;
- the file loader's start message includes the same path after the file name.

A unit test sends the same faulty definition through the API and through the file loader and checks that both messages contain the same path.

`Card.__post_init__` no longer checks membership in the seven lanes. It checks the slug pattern of `lane` and of `previous_lane` (when set), because the domain object does not know its board's workflow. Membership is checked by the service for writes and by the store for loads. So "the store can always load what it wrote" (first design, decision 21) still holds.

### 7. Storage

The `Store` protocol gains `get_workflow(board) -> Workflow`, `save_workflow(board, workflow)`, and an optional `workflow` argument to `save_board`. `MarkdownStore`:

- **At start,** for each board folder, after `board.md`: reads `workflow.yaml` if it exists (anything at that path that is not a readable regular file is an error), otherwise uses `DEFAULT_WORKFLOW`. Then, for each card file, it checks that `lane` is a lane of that workflow. Any failure raises `FileFormatError` naming the file. `__main__` already turns that into one line on standard error and exit status 2 without listening (first design, decision 22). Nothing is written during a load.
- **Fingerprint.** It remembers a fingerprint of `workflow.yaml` as last read or written, with "absent" as a value of its own, using the same method as card files (edit design, decision 7). `save_workflow` compares it with the disk first and raises the 409-class store error when they differ, including a file that appeared or disappeared.
- **Writes are atomic** (a new file in the same folder, then a rename), as for card files.
- **Cards.** `frontmatter.py` writes `previous_lane` after `lane_revision` when set, and reads it as optional.

### 8. Events

`events.py` gains a `WorkflowReplaced` event alongside the card events. It has the same `id`, `at`, `board` and `kind` attributes the hub filters and serializes on, and a `to_json` with exactly the six keys. The hub and the stream are unchanged apart from sending the event type from `kind` (already so after the edit design, decision 8). Ids come from the one `EventIdGenerator`, so the order across kinds holds.

Why an event at all: a client that draws a board's lanes has no other way to learn that they changed, short of polling. Why no definition in it: the same reason `card.updated` carries no values (edit design, decision 8); the definition can be tens of kilobytes. Why no event on board create: clients learn of new boards by listing them, as today, and the standing scenario "Board create emits nothing" stays true.

Compatibility:

- The web board listens only for `card.moved`.
- The macOS app ignores unknown types.
- The command-line client's `watch` prints only `card.moved`.

So no client sees anything new until it asks for it.

### 9. Request safety

`safety.py`'s set of write methods becomes POST, PATCH and PUT, for the Origin (403) and content-type (415) checks, inside and outside the API space (`web-app-serving`, "Request safety still applies"). Nothing else changes. A cross-origin `PUT` already needs a CORS preflight, which the server never grants, so the Origin check is defence in depth, as for `PATCH` (edit design, decision 9).

### 10. Status codes

- **400:** the request is malformed, or names a lane the board does not have. That is the same answer as today for `done` on a seven-lane board.
- **409:** the request is well formed but conflicts with where the card is now (no transition), or with the board's cards (lanes in use). A client that refreshes may find a valid move.
- **403:** the move exists but not for this actor's kind, or the actor may not replace the workflow. Refreshing does not help; another actor must act.

The Origin check also answers 403, but only for browser requests from a foreign page, which never reach the workflow's rules. Rejected: 422, which the API does not use anywhere and which FastAPI's defaults use with a different body (first design, decision 3).

### 11. Module layout

Following first design, decision 5:

```
server/src/kaban/
  lanes.py           the default workflow's seven slugs and LANE_SLUG_PATTERN (no Literal type any more)
  workflow.py        NEW: LaneDef, Transition, Workflow, parse_workflow, workflow_json,
                     workflow_data, DEFAULT_WORKFLOW, check_move, actor_kind
  workflow_file.py   NEW: workflow <-> YAML text, with the duplicate-key-refusing loader
  models.py          Card gains previous_lane; lane checked by pattern, not by the seven slugs
  frontmatter.py     previous_lane in card files
  markdown_store.py  workflow.yaml load, fingerprint, save; card lanes checked against the workflow
  store.py           Store protocol gains the workflow methods
  events.py          WorkflowReplaced
  board_service.py   create_board with workflow, start lane, move rules, replace_workflow, list filter
  requests.py        WorkflowIn and friends, BoardCreate.workflow, WorkflowReplace; CardMove.lane a str
  safety.py          PUT is a write method
  api.py             GET/PUT /boards/{board}/workflow, 403 and 409-with-lanes handlers
examples/workflows/  NEW at the repository root: factory.yaml, document-review.yaml
```

Dependency order, lowest first:

- `lanes.py`, `text.py`, `events.py`;
- `workflow.py` (uses `lanes`, `text`);
- `models.py`;
- `workflow_file.py` (uses `workflow`, `models` for `StoreError`);
- `frontmatter.py`;
- `markdown_store.py`;
- and on as before.

The import test that loads the domain and storage modules without Pydantic or FastAPI gains `workflow.py` and `workflow_file.py`. No new dependency: PyYAML is already there.

### 12. Quality gate

From `server/`, as the README documents (first design, decision 6), each must exit 0:

```
uv run ruff format --check .
uv run ruff check .
uv run mypy
uv run pytest
```

The web app and the command-line client are not changed, so their gates are not part of this change. After the build, `npm run api:snapshot` in `web/` shows the new schema; refreshing the snapshot belongs to the next web change.

### 13. Deliberately simple in this slice

The builder must not build these:

- **No revision check on a replacement.** The last write wins under the lock. An optional `revision` field can be added later without breaking clients.
- **No partial updates of a workflow** (`PATCH`), no shared workflow library across boards (each board holds its own copy), no board rename or delete.
- **Kinds have no behaviour.** No transition conditions (dependencies, budgets, ages), and no restriction on who may create a card.
- **No actor name patterns,** and no identity.
- **No pick-up of a hand-edited workflow file while running.** A restart reads it, and an invalid one stops the start.
- **No migration tool.** Adopting a workflow on an existing board is one `PUT`.

## Risks / Trade-offs

1. [Exact-key checks fail on `previous_lane`: `cards` "Created card has every field" and "Read a card with its body"] → they are updated with this change, as `lane_revision` was. Both stream clients and the command-line client ignore unknown keys.
2. [The web board draws seven fixed lanes until the next change; on a board with its own workflow it shows wrong lanes and may hide cards] → no board the owner uses gets a workflow until the next change ships (Migration Plan).
3. [`actor` is self-declared, so any client can claim `owner` or `dispatcher`] → stated in the specs and the README; the rules catch mistakes such as an agent moving its own card through a gate. Tokens are a later change.
4. [A hand-written workflow file that breaks a rule stops the whole server, not just its board] → the same trade-off as card files today (edit design, decision 7, "honest advice"). The message names the file and the rule, and the README recommends `PUT` over editing the file. A tolerant loader is a later change for all files.
5. [YAML pitfalls in hand-written files: an unquoted `*`, `no`, `y` or a number] → the loader refuses every plain scalar that is not safe, by syntax, with a message that says to quote. The examples show the quoting. A hand-written file that some reader would accept can still be refused; that is the price of reading the same in every language.
6. [A crash between writing `workflow.yaml` and `board.md` on create leaves a board folder without `board.md`, and the next start is refused] → `board.md` is written last so the failure is visible instead of a board with the wrong workflow; the message names the folder, and removing it recovers (the create never answered 201, so no client relies on it). Atomic renames keep each file whole.
7. [Cards that entered `needs-input` before this change have no `previous_lane`; after the owner's board adopts `factory`, `"@previous"` matches nothing for them, so they can only go to Archive] → in the Migration Plan, such cards are moved out before adopting. Every move made after this change is deployed records `previous_lane`, on default boards too.
8. [403 is also the Origin refusal] → the two cannot meet: the Origin check runs first and only for foreign browser pages. The message tells them apart.
9. [Rolling back across this change] → an older server reads no `workflow.yaml` and refuses to start on a card file with `previous_lane`, or with a lane outside the seven. See Migration Plan.

## Migration Plan

- **Deploy.** No data migration. Existing boards have no `workflow.yaml` and get the default workflow. Card files gain `previous_lane` when their card next changes lane. The owner's background service is redeployed as for any server change.
- **The owner's own board keeps working unchanged:** it has no workflow file, so every move stays allowed to every actor.
- **Adopting the strict `factory` workflow with Backlog** is a separate, deliberate step, done after the next web change can draw a board's lanes. This change does not perform it. The steps:
  1. Choose which actor names the dispatcher and the owner's tools use. List any name other than `owner` that should count as the owner (for example the web board's actor) in `actors.owner`, and the dispatcher's in `actors.dispatcher`. Every other name counts as `agent` and can then make no move in `factory`, since every move there is by `owner` or `dispatcher`.
  2. Move cards out of `needs-input` while the default rules still allow any move (risk 7).
  3. Send `PUT /api/v1/boards/<key>/workflow` with actor `owner` and the `factory` example as JSON. No lane disappears, so no card is stranded, and the card files are not touched.
  4. Check `GET /api/v1/boards/<key>/workflow`, and watch for `workflow.replaced` on the stream.
- **Undoing the adoption.** `PUT` the default workflow back (the definition `GET` returns for a default board), once no card is in `backlog`. The board then has a `workflow.yaml` that holds the default, which behaves the same as having none.
- **Rolling back the server across this change.**
  1. Make sure no card is in a lane outside the seven.
  2. Stop the server.
  3. Remove the `previous_lane:` lines from card files with one `sed` over `boards/*/cards/*.md`, as for `lane_revision` (edit design, Migration Plan).
  4. Optionally delete each `workflow.yaml`; an older server ignores it.
  5. An automatic rollback cannot cross this change once any card file carries `previous_lane`.
