# Tasks

A separate verifier writes the external black-box checks from the scenarios in `specs/`. They are not part of these tasks, and the builders do not write, edit or delete them. Groups 1 to 5 are the server and are built and checked first; group 6 is the client, built on a server with groups 1 to 5. "The server gate" and "the client gate" are the four commands of design decision 10, run from `server/` and `cli/`, all exiting 0. No dependency is added in either project.

## 1. Base

- [ ] 1.1 Confirm that `add-runs` (with its amendment: one run per visit, the card's `run` with exactly `id`, `state`, `runner`, `claimed_by`, `claimed`, `started` and `ended`), `add-card-comments` and `add-actor-identity` are built and archived (`add-board-workflows` already is). Compare each MODIFIED requirement of this change (`board-workflows`: "Workflow definition shape", "Definitions in a request", "The default workflow") with the archived standing spec, and verify the text and scenarios are the same apart from this change's own edits (proposal, "Order with the changes in flight"). If `add-tolerant-card-files` was archived first, check that its list of keys a hand edit cannot change can take `lane_entered` and restate the scenario "Lane entry time that is not a timestamp" as the proposal says. Verify `openspec validate add-overview --strict` passes. If anything differs, stop and report to the orchestrator.

## 2. Server: aging limits in the workflow

- [ ] 2.1 Add `parse_duration` and `LaneAging` to `workflow.py`, and `aging` to `Workflow`, `parse_workflow`, `workflow_json` and `workflow_data` (design decision 5). Verify unit tests for every scenario of "Aging limits", "Aging durations" and "Which lanes may age", including each refused duration of "Durations that are refused" with its error path, `"aging": null`, a lane with both limits `null` left out, and `parse_workflow(workflow_data(w)) == w` for a workflow with limits.
- [ ] 2.2 Check that `workflow_file.py` writes a duration quoted and refuses an unquoted `2d`, with no code change. Verify unit tests: a workflow with `stuck_after: "2d"` round-trips through the file text with the scalar quoted; a file with `stuck_after: 2d` unquoted is refused with a message containing `workflow.yaml` and `aging.approve.stuck_after`; a workflow without limits writes no `aging` key.
- [ ] 2.3 Add `AgingIn` to the request models for the OpenAPI document and unify its error paths with the parser's. Verify a request-level test that a bad duration in a board create answers 400 with `error` containing `aging.approve.stuck_after`, and that the generated OpenAPI document describes `aging` on the workflow answer.
- [ ] 2.4 Update the server's own tests that assert a whole workflow answer (default workflow, left-out keys, keys of a definition) to carry `"aging": {}`, and change the unknown-key test to use `nudges`. Verify the server gate.

## 3. Server: the lane entry time

- [ ] 3.1 Add `lane_entered` to `Card` in `models.py`, validated as a timestamp, not in `card_json` (design decision 4). Verify unit tests: a card with an invalid `lane_entered` is refused; `card_json` has no `lane_entered` key.
- [ ] 3.2 In `frontmatter.py`, write `lane_entered` after `updated` only when it differs from `updated`, and read it with `updated` as the default. Verify unit tests: a created card and a moved card write exactly today's keys; an edited card after a move writes `lane_entered` right after `updated`; a file without the key reads `updated`; `lane_entered: soon` is a format error.
- [ ] 3.3 In `board_service.py`, set `lane_entered` to `created` on create and to the move's stamp on a lane-changing move; keep it on every other path. Verify service tests for create, lane-changing move, same-lane move, edit, comment, claim, report, the move that ends a run, and workflow replacement, and a store round trip after a restart.

## 4. Server: the overview

- [ ] 4.1 Add `last_id` to `EventHub`, set in `publish`. Verify unit tests: `None` before any publish; equal to the last published event's id after one and after the two events of a move that ends a run.
- [ ] 4.2 Add `overview.py` with `compute_overview` (design decisions 1, 2, 3 and 7), importing no web code, and add it to the import test. Verify unit tests, with a fixed `now`, for:
  - each group's rule and each reason's rule on `card.run`, including `run: null` after a move, a failed run, `run-aged` with `lane-aged` in that order, and `outcome-not-moved` for `done` and `needs-input` at 59 and at 60 seconds after `ended`, together with `lane-aged`;
  - a queue lane with and without a limit, a card in `waiting-on-me` and `stuck` at once, and the counts of both;
  - the 7-day boundary of `recently-done` (exactly 604,800 seconds in, one second out) and a `lane_entered` in the future;
  - the order of every group, ties by board key then card number, and `recently-done` newest first;
  - `limit` 0, 2, 100 by default, and `count` beyond the cap; `group` alone;
  - the exact keys of the answer, a group and an entry (no `failed_run`).
- [ ] 4.3 Add `BoardService.overview(group, limit)`, synchronous, gathering boards, workflows, list cards (with their `run`) and `EventHub.last_id` in one step (design decision 6). Verify service tests that `last_event` equals the id of the latest event after a create, a move, a claim and a workflow replacement, and is `None` on a fresh service; and that the answer's `card` equals the card list's entry.
- [ ] 4.4 Add the route `GET /api/v1/overview` in `api.py` with `limit` and `group` checked (each at most once, the forms of "Invalid parameters are refused") and response models for the OpenAPI document. Verify HTTP tests for 200, each refused parameter of the two "Invalid parameters" scenarios with 400 and a JSON `error`, that no file in a temporary data directory changes and no event is published by a read, and that with identity on the route answers without a token.
- [ ] 4.5 Verify the timing bound with a test that loads 10 boards of 200 cards with runs and calls the route, asserting under one second, and record the measured time in the test's output.

## 5. Server: documentation

- [ ] 5.1 Update `README.md`: the overview (address, parameters, answer, groups, reasons (with the 60 seconds of `outcome-not-moved`), order, cap, `last_event` and the re-read rule for clients, the Dock badge request), aging limits in a workflow (form, durations, which lanes, the quoting needed in a hand-written file), and `lane_entered` in card files (when it appears). Verify every `curl` example in the new text against a running server.

## 6. Client

- [ ] 6.1 Add `overview` to `kaban_client/client.py` and the overview shape to `shapes.py` (design decision 9). Verify unit tests against the stand-in: exactly one `GET /api/v1/overview` with the right query for each combination of group and `--counts`, and exit 6 for `{"boards": []}`, a group without `entries`, and an entry without `card`.
- [ ] 6.2 Add the `overview` command to `parser.py`: optional group normalised by the lane rule and checked against the five ids, `--counts`, no board or actor needed. Verify unit tests: `"Recently done"` and `Waiting_On_Me` accepted; `waiting` and two groups refused with exit 2 and no request; `KABAN_BOARD` and `--board` ignored; `kaban --help` names `overview`.
- [ ] 6.3 Add `overview_text` to `output.py`. Verify unit tests for the header lines, each group's entry line, `question`, `and <n> more`, `--counts`, and escaping of a title holding U+001B.
- [ ] 6.4 Refresh `cli/tests/openapi.snapshot.json` from a running server with groups 1 to 5 and extend the contract test to the overview path, its parameters and its keys. Verify the client gate.
- [ ] 6.5 Add an end-to-end test that starts the real server, puts cards in every group on two boards (the `outcome-not-moved` case through a runs file written while the server is stopped) with different workflows, and runs `kaban overview --json` and `kaban overview stuck`. Verify the test passes.
- [ ] 6.6 Update `README.md` under "Command-line client": the `overview` command, its group names, `--counts` and its text layout. Verify the documented commands run as written against a running server.

## Workflow follow-up

- The verifier updates the exact-key checks listed in the proposal's Impact and writes the new checks; the orchestrator archives the change after review.
