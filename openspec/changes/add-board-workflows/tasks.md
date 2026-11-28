# Tasks

The black-box checks are written by a separate verifier from the delta specs. The builder does not write or edit them. "The quality gate" is the four commands of design decision 12, run from `server/`, all exiting 0. This change is built after `add-card-read-and-edit` and `add-command-line-client` are archived; start from that code.

## 1. The workflow domain

- [x] 1.1 Add `workflow.py` with `LaneDef`, `Transition` and `Workflow` (frozen), and `parse_workflow` applying every rule of the `board-workflows` spec: shape and unknown keys, lane fields, the slug rule and `updated`, 2 to 20 lanes, start and `done` lanes, transitions with `"*"` and `"@previous"`, distinct `by`, no `from == to`, no repeated pair, at most 200, and actor lists. Verify unit tests with one valid case and one refused case per rule, each refusal naming the field path.
- [x] 1.2 Add `workflow_json` (full form) and `workflow_data` (request form, unset keys left out). Verify a round-trip test `parse_workflow(workflow_data(w)) == w`, and that `workflow_json` fills `display`, `skill`, `runner` and both actor lists.
- [x] 1.3 Add `actor_kind` and `check_move` (`ALLOWED`, `NO_TRANSITION`, `WRONG_KIND`). Verify unit tests for:
  - exact name matching, letter case included;
  - `"*"` as source and as target;
  - `"@previous"` with a matching, a different and a `null` previous lane;
  - `NO_TRANSITION` winning over `WRONG_KIND`.
- [x] 1.4 Define `DEFAULT_WORKFLOW` through `parse_workflow`, and keep the seven slugs and `LANE_SLUG_PATTERN` in `lanes.py` without the `Literal` type. Verify:
  - a test that `workflow_json(DEFAULT_WORKFLOW)` equals the JSON in the spec scenario "Default workflow in full";
  - a test that every ordered pair of distinct default lanes is `ALLOWED` for `owner`, `dispatcher`, `agent:x` and `Owner`.
- [x] 1.5 Add `examples/workflows/document-review.yaml` and `examples/workflows/factory.yaml` at the repository root, exactly as in design decision 3. Verify a test that loads both through the file loader of task 3.1 and checks the lane order of each.
- [x] 1.6 Count every length (lane names, skills, runners, slugs, actor names) in code points, and cap each actor name in `actors` at 100 code points. Verify tests for a name of 40 emoji and a skill of 100 accented letters accepted, and a 41-emoji name and a 101-code-point actor name refused.
- [x] 1.7 Make every refusal of a definition, in a request or in a file, name the exact place of the first wrong value, list positions included (`workflow.lanes[2].kind`), in one style whichever rule it breaks: the request models describe a definition but pass it on unchecked, so `parse_workflow` is the only judge. Verify tests that a create and a replacement give the same message, holding the place, for each kind of fault.

## 2. Cards carry the previous lane

- [x] 2.1 Add `previous_lane` to `Card` and its JSON, after `lane_revision`. Check `lane` and `previous_lane` by the slug pattern instead of the seven slugs. Verify unit tests for the changed "Card fields" and "Read one card", and that a card with a lane outside the seven but of valid form is accepted by the domain.
- [x] 2.2 Write `previous_lane` in the frontmatter when set, and read a file without it as `null` without rewriting it. Verify unit tests for "File format" (including "File after a move") and "Files without a previous lane", with an old file whose bytes stay unchanged after start and a read.
- [x] 2.3 Update the builder's existing tests that assert the exact key set of a card, and only those. Verify the quality gate passes. Any other existing test that has to change is reported to the orchestrator instead of changed (design decision 4).

## 3. Storage

- [x] 3.1 Add `workflow_file.py`: dump the request form with `yaml.safe_dump` (only strings, lists and mappings), and load with a `SafeLoader` subclass that refuses repeated keys, then `parse_workflow`. Refuse any non-string scalar with a message saying to quote it. Verify unit tests for:
  - a round trip of both examples and the default;
  - a file with `slug: no`, one with an unquoted `*`, and one with a repeated key, each refused;
  - every scalar in a written file reading back as a string.
- [x] 3.2 Extend the `Store` protocol and `MarkdownStore`:
  - at start, read `workflow.yaml` per board or use the default;
  - check each card's lane against its board's workflow;
  - keep a fingerprint of the workflow file, with "absent" as a value;
  - `save_workflow` refuses a changed, new or removed file, and writes atomically;
  - `save_board` takes an optional workflow and writes `workflow.yaml` before `board.md`.

  Verify unit tests for:
  - an invalid workflow file and a card in a lane its board lacks, each refusing to load with the file named and every file unchanged;
  - a hand-written example file loaded;
  - a hand edit, a removed file and a hand-made file, each refused by `save_workflow`.
- [x] 3.3 Verify a `test_main.py` test that the server exits with status 2 without listening, with the file named on standard error, for an invalid `workflow.yaml`.
- [x] 3.4 Write every string outside the plain form of "Plain scalars in a workflow file" in quotes, and read a file by its form, from YAML's event stream in one pass, before any value is built: at most 262,144 bytes (read no further than that), one document, no anchors, aliases, tags, merge keys or block scalars, keys that are text and not repeated, at most 16 levels deep, and every plain scalar in the plain form. Remove a leftover `.workflow.yaml.tmp` at start. Verify tests for an alias bomb, a non-scalar key, nesting thousands deep, a 30 MB file, `1: one`, a plain `off`, a merge key and a tag, each refused quickly with the file named; written files of the required form with `No` and `y` quoted; the quoting hint only with `*` and `@`.
- [x] 3.5 Take a letter in the plain form as a character of Unicode category L and a digit as one of category Nd only, in the reader and in the writer's choice to quote, judging a plain scalar over several lines on its folded value; and remove leftover temporary files only once the whole start has succeeded. Verify tests for a plain `Half` followed by U+00BD (and other category No and Nl characters) refused while quoted it is accepted and the writer quotes it, letters and decimal digits of other scripts accepted plain, a folded plain scalar, the start refused with the file named and nothing changed, and temporary files left in place by a refused start.

## 4. The service enforces the workflow

- [x] 4.1 Give `create_board` an optional workflow, and make `create_card` use `workflow.start`. Verify unit tests with an in-memory store: a board created with each example, a card created on `docs` in `drafted`, and its `card.moved` event with lane `drafted`.
- [x] 4.2 Enforce the move rules in `move_card` in the order of design decision 6:
  1. 400 for a lane the board lacks;
  2. same-lane moves skip the rules;
  3. 409 `MoveNotAllowedError`, then 403 `ForbiddenError`;
  4. then the stale-revision and hand-edit checks;
  5. `previous_lane` set on a lane change.

  Verify unit tests for every scenario of "Moves follow the workflow", "Moves by the right kind of actor", "Back to the lane a card came from" and "A move to the current lane is not a transition", including that refusals leave the store and the hub untouched.
- [x] 4.3 Validate the `lane` of `list_cards` against the board's workflow. Verify unit tests for a lane of a workflow board, and for `inbox` refused on that board.
- [x] 4.4 Add `get_workflow` and `replace_workflow`, in the order of design decision 6: parse, 403 for a non-owner, 409 `LanesInUseError` with the lanes in current order, 409 for a changed file, no-op, write, swap, publish. Verify unit tests for:
  - every scenario of "Replace a board's workflow", "Lanes that hold cards stay", "Only the owner replaces a workflow" and "Replacement that changes nothing";
  - cards unchanged after a replacement;
  - new rules applying to the next move.
- [x] 4.5 Add the `WorkflowReplaced` event with exactly its six keys, published once per changing replacement, from the shared id generator. Verify unit tests for its shape, for no event on refusals, no-ops and board creates, and for its id sorting after a `card.moved` emitted before it.
- [x] 4.6 Refuse a board create, with or without a workflow, with 409 and write nothing when `boards/<key>/workflow.yaml` already exists for a board the server does not hold; and leave memory and disk as they were when a create fails after its workflow file was written. Verify tests for both creates over a leftover file, and for a create whose board file cannot be written.
- [x] 4.7 Judge a replacement in this order: the body (400), then 403 for an actor who is not an owner, before anything else, "changes nothing" included; then lanes that hold cards (409 with `lanes`); then a hand-edited file (409, also for a replacement that changes nothing); then the no-op. Verify tests for a non-owner sending the same workflow and after a hand edit, lanes in use before a hand-edited file, and the same workflow after a hand edit.

## 5. HTTP

- [x] 5.1 Add the request models `WorkflowIn`, `LaneIn`, `TransitionIn` and `ActorsIn`, `BoardCreate.workflow` (refusing `null`, exempt from "null means unset") and `WorkflowReplace`, and make `CardMove.lane` a string. Verify `test_requests.py` cases for `workflow: null`, an unknown key at each level, `display: null` accepted, and a lane given as a number.
- [x] 5.2 Add `GET` and `PUT /api/v1/boards/{board}/workflow`, the 403 handler and the 409 handler with `{"error", "lanes"}`, and accept `workflow` in `POST /api/v1/boards`. Verify:
  - `TestClient` tests for every scenario of "Every board has one workflow", "Workflow definition shape", "Definitions in a request" and the changed "Create a board" and "Invalid board create is refused without effect";
  - that `/api/openapi.json` describes both routes, the definition schema, and the 403 and 409 responses.
- [x] 5.3 Treat PUT as a write method in `safety.py`. Verify unit tests for "Plain text workflow replacement is refused", "Foreign origin on a workflow replacement" and "Workflow replacement from the web app's development server", and for every scenario of the changed "Order of checks" and "Order of the workflow's rules".
- [x] 5.4 Send `workflow.replaced` on the stream with event type `workflow.replaced`, honouring the board filter. Verify a real-socket test in `test_stream.py` receiving a replacement and then a move in order, and a filtered connection that gets only its board's replacement.
- [x] 5.5 Describe the workflow answers in the API description: the full form, every key required, as the answer of `GET` and of a successful `PUT .../workflow`; the request form of a definition; and the 409 body with `error` and `lanes`. Verify a test of `/api/openapi.json` for each, and that a real answer has exactly the described keys.
- [x] 5.6 Put `PUT` outside the API space through the Origin and content-type checks before its method is refused. Verify a test that `PUT /index.html` with the app served answers 415 without a content type and 403 with a foreign Origin, and leaves the file unchanged.

## 6. Documentation and integration

- [x] 6.1 Document workflows in `README.md`:
  - creating a board with a workflow (a `curl` that sends an example converted to JSON);
  - reading and replacing a workflow;
  - the status codes 403 and 409 with `lanes`;
  - that actor kinds guard against mistakes, not false names;
  - the file `boards/<key>/workflow.yaml`, quoting `"*"`, `"@previous"` and words like `no` when writing it by hand, and that an invalid file stops the start;
  - that `PUT` is preferred over editing the file.

  Also update the "Version 1 scope" lane line to say lanes now come from each board's workflow. Verify the documented commands work when copied as written.
- [x] 6.2 Run the quality gate. Verify all four commands exit 0.
- [x] 6.3 Start the server on a copy of a data directory written before this change. Then:
  - check with `curl` that its board answers the default workflow and that every card file is byte-for-byte unchanged;
  - create a `docs` board with the `document-review` example and walk a card from `drafted` to `decided`;
  - try `drafted` to `decided` (409) and a move by `agent:writer` (403);
  - watch the stream during all of this.

  Verify that the default board's files are untouched, `boards/docs/workflow.yaml` is written, and the events arrive in order.

## Workflow follow-up

- Hand the running server to the verifier's black-box checks, which must also update the exact-key checks for `previous_lane` ("Created card has every field" and "Read a card with its body").
- Do not adopt the `factory` workflow on the owner's board until the next web change draws a board's own lanes. Then follow the design's Migration Plan.
- Write the next change (the web board draws a board's lanes and rails, using `GET .../workflow` and `workflow.replaced`).
- Archive the change once the owner has accepted the checks' results.
