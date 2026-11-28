# Tasks

A separate verifier writes the external black-box checks from the scenarios in `specs/`. They are not part of these tasks, and the builders do not write, edit or delete them. Groups 1 to 5 are the server and are built and checked first; group 6 is the client, built on a server with groups 1 to 5. "The server gate" and "the client gate" are the four commands of design decision 12, run from `server/` and `cli/`, all exiting 0. No dependency is added in either project.

## 1. Base

- [x] 1.1 Confirm that `add-board-workflows`, `add-actor-identity` and `add-card-comments` are built and archived. Compare each MODIFIED requirement of this change with the archived standing spec it modifies:
  - `cards`: "Card fields", "Read one card", "Dependencies" and "Invalid move is refused without effect";
  - `board-workflows`: "Workflow definition shape", "Definitions in a request" and "The default workflow";
  - `cli-events`: "Watch events".

  Also check that the ADDED `actor-identity` requirements still name the archived "Reads stay open" and "One answer for every refused token", and the `cli-basics` ones "Token sent on writes only", "Unusable token setting" and "Refused access token". Verify that the text and scenarios are the same apart from this change's own edits (proposal, "Order with the changes in flight"), and that `openspec validate add-runs --strict` passes with no "Archive would refuse" note. If any differs, stop and report to the orchestrator.

## 2. Server: the run domain

- [x] 2.1 Add `runs.py` with `Run`, the state sets, the limits, `parse_run` and `run_json` (design decisions 1 and 10). It covers the id form `^r[1-9][0-9]*$`, the eighteen keys in contract order, timestamps in the cards form, `reporter` by the actor rules and at most 100 code points, `cost_usd` a number (not a boolean) from 0 to 100,000, `question` a comment id, `note` by the body rules, not blank and at most 4,000 code points, and the consistency table. Verify unit tests for each valid and invalid value, including:
  - a note of 4,000 U+1F600 accepted and one of 4,001 code points refused;
  - a whitespace-only note refused;
  - U+0007 in a note refused, and tabs, CR, LF and U+2028 kept;
  - `true` and `"1"` as cost refused, and 100,000 accepted;
  - every row of the consistency table, with one broken case each.
- [x] 2.2 Add `RunHistory`, which returns new values and never changes a list in place, with:
  - `next_id`, `open_run` and `run_for(lane_revision)`;
  - `claim`, which refuses `run-exists` (carrying the visit's run) and `runs-full`;
  - `report`, for `running` from `claimed` only, the no-op for `running` on `running`, outcomes from either open state, `question` only with `needs-input`, and `run-ended`;
  - `end_for_move`.

  Verify unit tests for every transition, the no-op, a run of every state (open, `done`, `needs-input`, `failed`, `card-moved`) blocking a new claim at the same lane revision and none blocking one at another, the 201st claim refused, and ids continuing from the highest in a later visit.
- [x] 2.3 Add the reporter rule (design decision 2) as a pure function of the run, the actor, the state and the workflow's `actor_kind`. Verify unit tests:
  - the claimer and the reporter are accepted for every state;
  - another agent is refused;
  - an `owner` and a `dispatcher` name are accepted for `failed` only;
  - letter case counts.
- [x] 2.4 Add `runs.py` to the import test that loads the domain and storage modules without the web libraries; verify the test passes.

## 3. Server: outcomes in the workflow

- [x] 3.1 Extend `parse_workflow`, `Workflow`, `workflow_json` and `workflow_data` with `outcomes` (design decision 9). Verify unit tests for:
  - the "Outcomes" and "Outcome targets" scenarios, with the error paths `outcomes.approve` and `outcomes.propose.done`;
  - an unknown outcome name, a target equal to its own lane, and a target allowed only through `"@previous"`;
  - `null` values filled in the full form;
  - `{}` for the default workflow and the `document-review` example file;
  - `parse_workflow(workflow_data(w)) == w` for a workflow with outcomes;
  - `workflow_data` of a workflow without outcomes being exactly what it was before this change.
- [x] 3.2 Add `OutcomesIn` to the workflow request models, with `needs-input` as the key, so the OpenAPI document describes outcomes in both request bodies and the full form in the answers. Verify:
  - a `TestClient` test that the same faulty outcome gives the same path through the request layer and through `parse_workflow`;
  - the three MODIFIED `board-workflows` scenarios: "Keys of a returned definition", "Left-out keys are filled in" and "Default workflow in full";
  - the outcomes in the workflow file surviving a restart, and an invalid outcome in a hand-edited `workflow.yaml` stopping the start with a message naming the file.
- [x] 3.3 Add the `outcomes` block of design decision 9 to `examples/workflows/factory.yaml`, leaving its lanes, transitions and actors and `document-review.yaml` unchanged, and show it in the README where the example workflows are described, with the retry path it gives (`failed` to `needs-input`, the owner's move back, a claim in the new visit). Verify the example-loading unit test checks the factory `outcomes` in full and `{}` for `document-review`, a `TestClient` test for "Outcomes of the example workflows" and for "A failed attempt tried again on the factory example", and that the README's example creates a board when copied as written.

## 4. Server: the runs file

- [x] 4.1 Serialise a `RunHistory` to JSON Lines (design decision 6): keys in contract order, non-ASCII as is, U+2028 and U+2029 escaped, a line feed after each line. Verify unit tests that each line parses back to the same run, and that the bytes hold no raw control character other than the line ends and no raw U+2028 or U+2029.
- [x] 4.2 Load `cards/<card-id>.runs.jsonl` at start through `parse_run`, with every rule of design decision 6; an empty file is valid. Verify unit tests for each refused case, with a message naming the file and the line:
  - a missing card;
  - a file that is not regular;
  - invalid UTF-8;
  - a missing final line feed;
  - a line that is not JSON;
  - a wrong key set;
  - a wrong `board` or `card`;
  - ids that do not increase;
  - two runs with the same `lane_revision` (for example one `failed` and one `claimed`);
  - an open run whose lane or lane revision is not the card's;
  - 201 lines.

  Also verify that the next id after a hand-written file is the highest plus one, and that no file is written during a load.
- [x] 4.3 Add `get_runs`, `check_runs_file` and `save_runs` to the store protocol and `MarkdownStore`, with the fingerprint check and whole-file replace or create, raising `RunsFileChanged` for a changed, deleted, replaced or newly appeared file. Verify unit tests for each of those cases, that nothing is written then, that the card's `.md` and `.comments.jsonl` files are byte-for-byte unchanged by every runs write, and that a restart after a hand edit loads it.
- [x] 4.4 Make the start fail cleanly on a runs load error, as for an invalid card file: one line on standard error naming the file, a non-zero exit, nothing listening. Verify a test that starts the server on a data directory with a bad runs file, one with a runs file for a missing card, and one with an open run for a card whose file was moved to another lane.
- [x] 4.5 Review fix: one server per data directory. At start, before any board is read, the server takes an exclusive lock, without waiting, on `.kaban.lock` in the data directory (created empty if missing, never written or deleted); a second server exits non-zero with one line naming the data directory, listens on nothing and changes no file. Verified with two real processes, also after the first was killed.
- [x] 4.6 Review fix: a runs file with a run whose `lane_revision` is above the card's, or one at the card's `lane_revision` in another lane, stops the start naming the file; a line with a carriage return before its line feed, or spaces around the object, is accepted and rewritten in the server's form at the next write. Verified by load tests.

## 5. Server: API, events and moves

- [x] 5.1 Add the strict `RunClaimIn` and `RunReportIn` models in `requests.py`, with `null` meaning not given and unknown keys refused, and the optional positive `lane_revision` in the move body. Exempt a report's `note` from the single-line and control-character checks exactly as the card `body` is. Verify unit tests for every refusal in "Invalid claim is refused without effect", "Invalid report is refused without effect", "Line breaks in a run's note" and the modified "Invalid move is refused without effect".
- [x] 5.2 Add `BoardService.claim_run` under the writer lock, in the order of design decision 3, with `RunConflict(reason)`, and `blocked` computed as in design decision 8. Verify unit tests with an in-memory store for:
  - each refusal and its `reason`, and the `run` of a `run-exists` refusal in the seven-key card form;
  - the order of the claim's conflicts, with the two scenarios of that requirement;
  - `skill` and `runner` taken from the lane at the claim;
  - refusals leaving the store and the hub untouched;
  - the card's revision, `updated` and file not changing.
- [x] 5.3 Add `BoardService.report_run`, `list_runs`, `get_run` and `open_runs`, in the order of design decision 2. Check the question against the card's comment thread. Verify unit tests for each state change, the 403s, `run-ended`, the `running` no-op emitting nothing, a `question` naming a plain comment or used with `done`, the list newest first, and open runs in card-number order.
- [x] 5.4 Add `RunChanged` to `events.py` (nineteen keys, key `<card>:run:<run>:<state>`, no note) and publish it once per change through the one id generator; send it on the stream with its event type and the board filter. Verify:
  - unit tests for "run.changed shape";
  - a real-socket test in `test_stream.py` receiving a move, a claim and a comment in that order with increasing ids;
  - a filtered connection that gets only its board's run events.
- [x] 5.5 Extend `move_card` with design decisions 14 and 5:
  - refuse a stale `lane_revision` with the stale-`revision` 409, also on a move to the current lane, after the workflow's rules and before the hand-edited card file;
  - check the runs file's fingerprint when the lane changes and the card has an open run;
  - write the runs file, then the card file;
  - publish `run.changed`, then `card.moved`.

  Verify unit and `TestClient` tests for:
  - the owner pulling a card back;
  - a same-lane move keeping the run;
  - a new visit giving `r2`;
  - the two events in order with nothing between them;
  - a deleted runs file refusing the move with nothing written;
  - a simulated failure of the card write leaving the run `failed` on disk and in memory with the card in its lane;
  - the scenarios of "Optional lane revision on a move" and "A stale lane revision in the order of checks".
- [x] 5.6 Add `run` to `card_json` for every card the API returns: list, read, create, move, edit and the card in a 409, as the seven-key summary of the run with the card's current `lane_revision`, open or ended (design decision 7). Verify `TestClient` tests for the modified "Card fields" and "Read one card" scenarios, "The card shows the run of its current visit" (working, ended, never tried in this visit), `run` `null` in a move's answer, and the card in a stale-edit 409 carrying `run`.
- [x] 5.7 Add the five routes with OpenAPI descriptions of the run object, both bodies, both list answers and the 409 body with `reason` and the optional `run`, and map `RunConflict` to 409 with `{"error", "reason"}` plus `run` for `run-exists`. Verify `TestClient` tests for every scenario of `card-runs`, including:
  - the ten simultaneous claims, sent from threads against a real server socket, of which exactly one succeeds;
  - the identity-on scenario with an agent's token;
  - `/api/openapi.json` describing each route and its 201, 200, 400, 403, 404 and 409 answers.
- [x] 5.8 Add `GET /api/v1/whoami` (design decision 15), with the token check of writes and its OpenAPI description. Verify `TestClient` and real-server tests for every scenario of the `actor-identity` delta: identity off with and without a header, the dispatcher's token, a 401 byte-for-byte equal to a write's, 503 with the tokens file moved away, 421 before the token check, and no event or file change.
- [x] 5.9 Document runs in `README.md`:
  - a `curl` claim, a start, a `done` report with a note and cost, the card list's `run` for the current visit, a refused second claim with its `run`, and `open-runs`;
  - one run per visit, and that a failed or cleared run is retried by moving the card out of the lane and back;
  - the outcome move with `lane_revision`, and `whoami`;
  - who may report, with identity off and on;
  - the claim's `reason` values;
  - outcomes in a workflow, with the `factory` block of the Migration Plan;
  - the runs file and its hand-edit rule (refused while running, read at the next start, an invalid file stops the start);
  - the note that one data directory is served by one server process.

  Verify that the documented commands work when copied as written against a freshly started server.
- [x] 5.10 Run the server gate; verify all four commands exit 0.
- [x] 5.11 Review fix: every refusal of a claim or report names its field once, in plain words (`note must not be blank`, `cost_usd must be a number`). Verified by tests of each message.
- [x] 5.12 Review fix: with identity on, a refused `whoami` logs the write's line with `request` in place of `write` (401 and 503), and its 401 has the write's `WWW-Authenticate` header and one text, without the word change, for every refused token; refused writes log as before. Verified by log and answer tests.
- [x] 5.13 Review fix: a cost of `-0.0` is stored and answered as `0`. Verified by a test of the answer and the runs file.
- [x] 5.14 Review fix: a move refused because the runs file of a card whose open run it would end was changed by hand answers 409 with exactly `error` and `reason` `file-changed`. Verified by API and service tests.
- [x] 5.15 Review: a claim racing a move of the same card (both orders) and a claim racing a workflow replacement that makes the lane a gate, against a real server; an agent lane turned into another kind keeps its open run, which can still be started and reported. README: what a failed card write after an ended run leaves. Verified by the tests.

## 6. Client

- [x] 6.1 Refresh `cli/tests/openapi.snapshot.json` from a server with groups 2 to 5 built (`uv run python scripts/snapshot_openapi.py`), and extend the contract test to the five run paths, `whoami`, the run object's keys, the properties of the claim and report bodies, `lane_revision` in the move body, and the card's `run` key. Verify the contract test passes, and fails on a copy without the report path or with an extra claim property (checked once by hand, then reverted).
- [x] 6.2 Add `claim_run`, `report_run`, `list_runs`, `get_run` and `open_runs` to `kaban_client/client.py`, and the run shapes to `shapes.py` (design decision 11). Verify unit tests against a stand-in for each method's path and exact JSON body:
  - no `reporter`, `note`, `cost_usd` or `question` unless given;
  - the cost sent as a JSON number with the digits as typed;
  - exit 6 for a malformed run answer.
- [x] 6.3 Add the `run` group to `parser.py` and the help:
  - `claim` with a required positive `--lane-revision` and `--reporter`;
  - `start`;
  - `report` with the outcome normalised like a lane name, `--note`, `--note-file`, `--cost-usd` and `--question`;
  - `list`, `show` and `open`.

  Apply the board and actor settings, and the token standing in for the actor. Verify unit tests for each usage error exiting 2 without a request:
  - a missing, `0`, `1.5` or `two` lane revision;
  - an unknown outcome, and `running` as an outcome;
  - both note options, a missing or `FF FE` note file, an empty standard input, and a note file over 1,048,576 bytes;
  - a cost of `1e3`, `NaN` or `$2`;
  - no board, and no actor without a token.
- [x] 6.4 Add the text output of the six commands to `output.py` (design decision 11): the one-line result; the list and open lines with tabs between columns and `-` for a missing runner; the 17 `run show` lines and the note keeping line feeds and tabs and escaping everything else. Verify unit tests for the scenarios of "Run command output", "List a card's runs", "A shown run as text", "Open runs of a board" and "A run's note in text output".
- [x] 6.5 Map the run refusals to the existing exit codes: 409 to 5, 404 to 4, 400 and 403 to 1, with the server's message on standard error and no `reason` key in the JSON error. Give `ApiRefused` an optional `run`, set only for a 409 with a `run` object, and print it for `run claim` (design decision 11). Verify unit tests for "A refused claim", "A refused claim names the visit's run" and "Report refusals", as text and as JSON, including exactly `error` and `status` for a `not-agent-lane` refusal.
- [x] 6.6 Add `card move --lane-revision` and `kaban whoami` (design decisions 11 and 15): `whoami` with the token handling of writes, its text and JSON output, and its 401 message. Verify unit tests for the scenarios of "Move based on a lane revision", "Who am I command", "Who am I sends the token" and "Who am I refused", and that `kaban --help` names `whoami`.
- [x] 6.7 Make `watch` print `run.changed` as text (design decision 11) and as JSON, and keep `card wait` on moves only. Verify unit tests with a stand-in stream for:
  - a claim line;
  - an outcome passed through unchanged as JSON;
  - a run ended by a move followed by its `card.moved` line;
  - an unknown kind still skipped;
  - a wait that a `run.changed` event for the awaited card does not end.
- [x] 6.8 Extend the end-to-end test that starts the real server:
  1. claim a card in `propose` with `run claim --json`;
  2. see a second `run claim` exit 5 with the first run in its JSON error;
  3. mark the run running and report `needs-input` with a note from standard input and a cost;
  4. see `watch --json` print the three `run.changed` lines;
  5. see `run list --json` and `run open --json` equal the API;
  6. see `card move --lane-revision` with the claim's lane revision move the card, and the same command again exit 5;
  7. see `whoami --json` answer `{"identity": false, "actor": null}`.

  Verify the test passes, and is skipped with a stated reason only when `uv` is not on the `PATH`.
- [x] 6.9 Document the six `run` commands, `whoami`, `card move --lane-revision` and the `watch` run line in the README's client section, with the note that a dispatcher passes the `lane_revision` from the `card.moved` event it acts on, to the claim and to the outcome move. Verify each example runs as written against a running server.
- [x] 6.10 Run the client gate; verify all four commands exit 0 and that nothing under `server/` or `web/` changed in this group.
- [x] 6.11 Review fix: a move given `--lane-revision` and refused with 409 names, in its one text line, the server's error, the card's `revision` and its `lane revision`. Verified by a stand-in test.

## 7. Integration

- [x] 7.1 Re-run `openspec validate add-runs --strict`, and the comparison of task 1.1 if any change in flight was amended since; verify both are clean.
- [x] 7.2 With the client installed (`uv tool install --editable ./cli`) and a server with this change on a port other than 4100, work through one card with `kaban` alone, a second terminal running `kaban watch`:
  1. create board `build` with the `factory` example from `examples/workflows/factory.yaml`, via `curl`;
  2. as `owner`, add a card and move it to `propose`;
  3. as `dispatcher`, claim it with the lane revision from the move;
  4. try a second claim and see exit 5, naming the first run;
  5. as the named reporter, start the run and report `done` with a note;
  6. read `outcomes.propose.done` from the workflow;
  7. as `dispatcher`, move the card there with `--lane-revision`;
  8. pull another claimed card back to `inbox` as `owner`, see its run end `failed` with `card-moved` and its `run` become `null`, and see a claim of its old visit refused;
  9. with identity on, see `kaban whoami` name the token's actor.

  Verify each step's output, exit code and `watch` line match the specs.

## Workflow follow-up

- The external checks for the new and changed requirements, including the exact-key checks named in the proposal, are written by the verifier from the specs.
- Archive the change after the owner's review, after `add-board-workflows`, `add-actor-identity` and `add-card-comments`.
