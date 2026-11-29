# Design

## Context

See `proposal.md` for why. The server already holds everything the overview needs in memory: every board, its workflow (`workflow.py`, with lane kinds), every card (`markdown_store.py`), and, once `add-runs` (as amended) is built, each card's `run`: the run of its current visit to its lane, open or ended, `null` after a move. Writes run under one `asyncio.Lock` in `board_service.py`; reads such as the card list are plain synchronous calls that see the state between writes. Events are published by `EventHub.publish` inside each write, after the store has changed, with ids `<13-digit ms>-<6-digit sequence>` from `EventIdGenerator`. A card records `created`, `updated`, `revision` and `lane_revision`, but not when it entered its lane.

The overview is a contract for three clients: the web page (`add-web-overview`), the command-line client (this change) and the macOS app (its own repo). It must stay free of anything Python-specific (`AGENTS.md`).

## Goals / Non-Goals

**Goals:**

- One stable answer shape that all three clients read without per-board requests.
- Rules a black-box check can produce in seconds: aging from times written into stopped-server files, or a one-minute limit.
- No new state to keep right: the answer is computed from what is held, on each request.

**Non-Goals:**

- No cache, index, materialised view or background task; no timer in the server.
- No paging beyond a cap per group; no filters beyond one group.
- No change to the card object, the card list, events or any write.

## Decisions

### 1. The contract

`GET /api/v1/overview[?group=<id>][&limit=<n>]` answers 200:

```json
{
  "at": "2026-11-28T10:00:00Z",
  "last_event": "1764324000000-000003",
  "groups": [
    {"group": "waiting-on-me", "count": 1, "entries": [
      {"card": {"id": "task-0004", "board": "build", "title": "Fix the login page", "lane": "approve", "...": "every card field of the list, no body"},
       "board_name": "Build",
       "lane_name": "Approve",
       "lane_entered": "2026-11-26T09:12:00Z",
       "reasons": ["lane-aged"]}
    ]},
    {"group": "agents-working", "count": 0, "entries": []},
    {"group": "waiting-outside", "count": 0, "entries": []},
    {"group": "stuck", "count": 1, "entries": ["the same entry as above"]},
    {"group": "recently-done", "count": 0, "entries": []}
  ]
}
```

- **Top level:** exactly `at`, `last_event`, `groups`. `groups` is a list, not an object, so that its order is part of the contract and a single-group answer has the same shape.
- **Group ids:** `waiting-on-me`, `agents-working`, `waiting-outside`, `stuck`, `recently-done`. Hyphenated, like lane slugs and run refusal reasons, so the client's forgiving lane-name rule turns `Waiting_On_Me` into an id.
- **Entry:** exactly `card`, `board_name`, `lane_name`, `lane_entered`, `reasons`. `board_name` is the board's display name, as `lane_name` is the lane's, so a client showing entries from several boards needs no board list and no rule for a board it has not seen yet.
  - `card` is `card_json(card, with_body=False)` plus whatever later changes add to list entries (`comment_count`, `open_questions`, `run`). It is the card list's entry by definition, so the entry follows the card object without a change here. Who is working and since when, and which run failed or ended when, is `card.run` (`id`, `state`, `runner`, `claimed_by`, `claimed`, `started`, `ended`); open questions are `card.open_questions`.
  - There is no `failed_run`: `card.run` carries its `id` and `ended`. Only `ended_by` would be extra, and no overview client needs it; `GET .../runs/<run>` has it.
  - `reasons` is computed for every entry in every group, so a client can mark a waiting card as also stuck without matching ids across groups.
- **Parameters:** `limit` matches `^(0|[1-9][0-9]*)$` and is at most 500, default 100. `group` is one of the five ids. Each at most once (FastAPI's `Query` with a list type, checked to length 1, so a repeat is a 400 and not "last one wins"). Other parameters are ignored, as on the card list.
- **Errors:** 400 with the JSON error body, from the existing error handlers. No 404 or 409 can arise.
- **OpenAPI:** the route declares a response model (`OverviewOut`, `GroupOut`, `EntryOut`, with `card` described as an object, since the API description has no card schema), so the generated document describes the contract and both clients' contract tests can check it.

**For the macOS app,** which shows the badge and lists the cards waiting on the owner, the read is `GET /api/v1/overview?group=waiting-on-me`: `groups[0].count` for the badge and `groups[0].entries` for the list. `limit=0` serves a client that needs counts only. Both are in `README.md`.

Alternatives considered: the five groups as top-level keys (`{"waiting_on_me": {...}}`), rejected because the order would be lost in some JSON readers and a single-group answer would change shape; an entry holding only a few card fields, rejected because every client then needs a second read per card to act on it (`revision`, `previous_lane`, `run`), and the card list's entry already is "the public fields a list needs".

### 2. The groups, in one table

For each card the board's card list holds, with its board's current workflow and its `run` (`card.run`, the run of its current visit, or `null`):

| Group | Rule |
| --- | --- |
| `waiting-on-me` | lane kind `gate` |
| `agents-working` | `run.state` is `claimed` or `running` (any lane kind) |
| `waiting-outside` | lane kind `waiting` |
| `stuck` | `reasons` not empty |
| `recently-done` | lane kind `done` and `lane_entered >= at - 604800 s` |

Reasons, in this order:

| Reason | Rule |
| --- | --- |
| `run-failed` | `run.state == failed` |
| `run-aged` | `run.state` is `claimed` or `running`, lane has `run_stuck_after`, `at >= run.claimed + limit` |
| `outcome-not-moved` | `run.state` is `done` or `needs-input`, `at >= run.ended + 60 s` |
| `lane-aged` | lane has `stuck_after`, `at >= lane_entered + limit` |

A card is in every group whose rule holds. The groups are independent, so the code is five filters over one list of computed entries, and no precedence rule exists to get wrong. The three run reasons depend on `run.state` and so exclude one another; each can combine with `lane-aged`. The run of the current visit is what `card_json` already puts into `run`, so the overview reads no runs of its own.

`outcome-not-moved` is fixed at 60 seconds (`OUTCOME_GRACE_S` in `overview.py`), not a workflow setting: it detects a missing dispatcher, not a slow step. Cards a later change makes unavailable (`add-tolerant-card-files`) are not in the card list and so not in the overview.

### 3. Time

- `at` is taken once per request, as `format_timestamp(utc_now())`, whole seconds. Every rule compares parsed timestamps with that one value, so two rules in one answer never disagree about "now".
- A duration is parsed to seconds once, when the workflow is parsed: `m` 60, `h` 3,600, `d` 86,400. The returned and stored form is the string as given (`"120m"` stays `"120m"`), held beside its seconds.
- Comparisons are on integer seconds since the epoch. A time after `at` gives a negative age, which no limit reaches, and counts for "recently done", whose rule is a lower bound only.
- The checks produce old times by writing a stopped server's files: `lane_entered` in a card file (decision 4), `claimed` in a runs file (`add-runs` validates the runs file at start but does not require `claimed` to be recent). A one-minute limit covers the live case.

### 4. The lane entry time

- **Model:** `Card` gains `lane_entered: str`, a timestamp in the cards form. It is not in `card_json`, so the card object, the card list, events and the 409 card are unchanged.
- **Set:** on create, to `created`; on a move that changes the lane, to the move's stamp, which is also the new `updated`. A same-lane move, an edit, a comment, a claim, a report and a workflow replacement do not touch it. In `board_service.py` this is one more field in the two places that build a created card and a moved card; every other path copies the card with `dataclasses.replace` and keeps it.
- **File:** `frontmatter.py` writes `lane_entered` after `updated` only when it differs from `updated`. On read, an absent key means `updated`. So:
  - a created or moved card's file has exactly the keys it has today;
  - an edit after a move writes the key (the edit moves `updated` on), and the next move removes it again;
  - an old file reads as `updated`, which for a file edited after its last move is later than the true entry. The card looks younger, never falsely stuck.
- **Validation:** when present, it must be a string in the timestamp form (`check_timestamp`), else the file is invalid and the start stops naming it, like any other bad value today. There is no ordering check against `created` or `updated`: a person may set any time, and a time in the future only means age zero.
- **Hand edits while running** are not picked up today (the hand-edit rule). If `add-tolerant-card-files` is built, `lane_entered` must be on its list of keys a hand edit cannot change, next to `lane_revision` ("What keeps the lane entry time" requires it).

Alternative considered: a card field `lane_entered` in the API. Rejected for now: four changes in flight already modify "Card fields" and "Read one card", and every exact-key check of a card would break again. Adding it to the card object later is one additive MODIFIED requirement.

### 5. Aging limits in the workflow

- `parse_workflow` gains `aging`, parsed after `lanes` (it needs kinds) and independent of `transitions` and `outcomes`:
  1. absent or `null`: empty;
  2. otherwise a mapping; for each key in the order given: a lane slug of the workflow (`aging.<key>`); the value a mapping with only `stuck_after` and `run_stuck_after` (`aging.<key>.<name>` for an unknown name), each a duration or `null`;
  3. `stuck_after` set on a `done` lane is refused at `aging.<key>.stuck_after`; `run_stuck_after` set on a lane that is not `agent` at `aging.<key>.run_stuck_after`;
  4. a duration must match `^[1-9][0-9]*[mhd]$` and come to at most 31,536,000 seconds; a number, a boolean or any other string is refused at its path.
- `Workflow` gains `aging: tuple[tuple[str, LaneAging], ...]` in the order given, dropping lanes with neither limit, so `parse_workflow(workflow_data(w)) == w` holds and the no-op check of a replacement (which compares full forms) covers aging.
- `workflow_json` writes the full form: every listed lane with both keys, `null` where unset; `{}` when none. `workflow_data` writes the request form without `null`s and without an empty block, so a file for a workflow without limits is byte-for-byte what is written today.
- `workflow_file.py` needs no change: `may_be_plain("2d")` is false (it starts with a digit), so the writer quotes it, and the reader refuses an unquoted `2d` with the existing message that names the path and `workflow.yaml`.
- The request models validate nothing for `aging`: as for the rest of the definition, the workflow in a request is taken as an object and judged by `parse_workflow` alone.
- A workflow replacement already rewrites only `workflow.yaml` and emits `workflow.replaced`; limits ride on it with no new path.

Alternative considered: ISO 8601 durations (`P2D`), which would be safe plain scalars. Rejected: the brief writes `2d`, it is easier to read and type, and quoting is done by the server; only a hand-written file needs the quotes (risk 2).

### 6. Following changes without new events

`last_event` lets a client avoid both missed and double work:

1. connect to `GET /api/v1/events/stream` (without a filter);
2. read `GET /api/v1/overview`;
3. for each event received, if `last_event` is `null` or the event's `id` sorts after it, schedule a re-read (at most one running and one waiting, as the web board does for unknown boards);
4. re-read at least every 60 seconds while the overview is shown, because aging has no event, and after every reconnect, because the stream has no replay.

Which events can change what:

| Event | Can change |
| --- | --- |
| `card.moved` | every group (lane, lane kind, `lane_entered`), and `run-failed` (new `lane_revision`) |
| `run.changed` | `agents-working`, `stuck` (`run-failed`, `run-aged`, `outcome-not-moved`) |
| `workflow.replaced` | every group (kinds, names, limits) |
| `card.updated` | no membership; the entries' card fields |
| `card.commented` | no membership; `card.open_questions` and `card.comment_count` |
| time alone | `stuck` (`lane-aged`, `run-aged`, `outcome-not-moved` 60 seconds after the outcome), `recently-done` (leaving after 7 days) |

Clients re-read on every event after `last_event` rather than reasoning per kind; the table is for people and for client-side shortcuts, not part of the contract.

**Consistency:** `EventHub` keeps `last_id`, set in `publish`. `BoardService.overview()` is synchronous and awaits nothing, so in the event loop it runs between writes: it sees the store and `last_id` as one state. A write changes the store and publishes in the same synchronous step after its save completes, so no answer can show a change without its event id, or the reverse. The builder confirms this for every write path, including the move that ends a run (two events: `last_id` is the second). `stream.ping` (`add-stream-ping`) carries no id and does not touch `last_id`.

Alternatives considered: a new `overview.changed` event, rejected by the orchestrator (no new event kind); an `ETag` or revision number for the overview, rejected because the client still needs to know which stream events it has already seen, which `last_event` answers directly.

### 7. Order, cap and cost

- Each group is sorted with a key tuple: `(time, board key, card number)`, `time` being `lane_entered` or `run.claimed`, descending for `recently-done` (sort ascending on `-seconds`, with board and number still ascending).
- The cap is applied after sorting; `count` is `len` before the cap.
- **Only what is returned is built.** Every card is classified (cheap: lane kind, `run`, limits), but entries are built, sorted and capped only for the groups the request returns, and none when `limit=0`. So the badge read `?group=waiting-on-me&limit=0` costs a classification pass and a count; the spec's one-second bound holds for it too.
- Cost: one pass over all held cards (a dictionary lookup each for the workflow lane, the card's run and the limits), five filters and five sorts. With 2,000 cards this is a few milliseconds in the event loop, blocking writes for that long, which the writer lock already does for any write. No file is read. The answer at the default cap is at most 500 entries of about one kilobyte. The spec's one-second bound for 2,000 cards leaves a wide margin.

### 8. Where it sits on the server

| Module | Change |
| --- | --- |
| `overview.py` (new) | Pure: `GROUPS`, `REASONS`, `compute_overview(boards, workflows, cards, runs, now, last_event, group, limit) -> dict`. Imports no web code; added to the import test. |
| `workflow.py` | `LaneAging`, `aging` in `Workflow`, `parse_workflow`, `workflow_json`, `workflow_data`; `parse_duration`; `Workflow.aging_for(slug)`. |
| `models.py` | `Card.lane_entered`, validated as a timestamp. |
| `frontmatter.py` | Write `lane_entered` after `updated` when it differs; read it, default `updated`. |
| `board_service.py` | Set `lane_entered` on create and lane-changing move; `overview(group, limit)`, synchronous. |
| `events.py` | `EventHub.last_id`. |
| `requests.py` | `AgingIn`; the query parameter checks. |
| `api.py` | `GET /api/v1/overview` with its response models. |

**No new dependency.**

### 9. The client

- **`kaban_client/client.py`:** `overview(group=None, limit=None)` sending `GET /api/v1/overview` with `group` and `limit` only when given.
- **`kaban_client/shapes.py`:** an overview is an object with `at` and `last_event`, and `groups` a list of objects each with a string `group`, an integer `count` and an `entries` list whose elements are objects with a `card` object. Text output reads more keys (decision below) with the existing `_field`, so a missing one is exit 6 too.
- **`kaban_cli/parser.py`:** `overview` as a leaf command with an optional positional group (`nargs="?"`; a second positional is a usage error) and `--counts`. The group is normalised with the lane rule and checked against the five ids before any request. The command is not in the board or actor groups, so `--board`, `KABAN_BOARD` and `KABAN_ACTOR` are read but not used.
- **`kaban_cli/output.py`:** `overview_text(answer, counts_only)`:
  - a header `waiting-on-me<TAB>2` per group;
  - entry lines `  build<TAB>task-0004<TAB>approve<TAB><detail><TAB>[question<TAB>]<title>`, where `<detail>` is `lane_entered` for `waiting-on-me`, `waiting-outside` and `recently-done`; `<state> <runner or -> <claimed>` as three tab-separated columns for `agents-working`; the reasons joined by `,` for `stuck`;
  - `  and <n> more` when `count` exceeds the entries;
  - every value through `safe()`.
- **Snapshot:** `cli/tests/openapi.snapshot.json` is refreshed from a server with this change; the contract test covers the path, its two parameters, the answer's keys and the entry's keys.

### 10. Quality gates

Each project's documented gate, all exiting 0:

- server, from `server/`: `uv run ruff format --check .`, `uv run ruff check .`, `uv run mypy`, `uv run pytest`;
- client, from `cli/`: the same four commands, after refreshing `tests/openapi.snapshot.json` with `uv run python scripts/snapshot_openapi.py` against a running server with this change.

The web app's code does not change here; `add-web-overview` refreshes its snapshot with `npm run api:snapshot`.

### 11. Deliberately simple in this slice

The builder must not build these:

- No server timer, no scheduled recompute, no event when a card ages, no "next change at" time.
- No ranking, scoring or triage inside a group beyond the stated order.
- No per-board filter, no `since` filter, no paging cursor.
- No action on aging limits anywhere but the overview: no nudges, no automatic moves, no run timeouts.
- No `lane_entered` in the card object, `card show` or the card list.
- No aging limits added to the example workflow files.
- No client "watch the overview" mode; the web page does that.

## Risks / Trade-offs

1. [Exact-key checks of a workflow fail on the new key `aging`, and the standing "Unknown key in a definition" check used `aging` as its unknown key] → listed in the proposal for the verifier. The web board ignores unknown workflow keys; the client never reads workflows.
2. [A hand-written `stuck_after: 2d` stops the server from starting, because the plain scalar rule requires quotes for a value starting with a digit] → the error names `workflow.yaml` and the path; `README.md` shows the quoted form; the server always writes quotes. The alternative, an exception to the plain scalar rule, would reopen a rule `add-board-workflows` settled to keep every YAML reader in agreement.
3. [`lane_entered` exists in files but not in the card object; a reader of the card file may wonder why it comes and goes] → `README.md` says it appears only when it differs from `updated`. A later change can expose it on the card object additively.
4. [An old card file edited after its last move reads `lane_entered` as its `updated`, so its age is understated until it next moves] → only for files written before this change; it can only delay a stuck mark, never invent one.
5. [A card whose run reported `done` or `needs-input` is in no group for its first 60 seconds, and a dispatcher slower than that makes it flicker into `stuck`] → 60 seconds is far above a dispatcher's reaction to the event; a card in an `agent` lane with `run` `null` (no dispatcher claimed it) is still caught only by a `stuck_after` on the lane. Both stated in `README.md`.
6. [Clock steps on the server (a sleep, a manual change) shift every age at once] → ages are always recomputed from stored times and the current clock, so a corrected clock corrects the answer; nothing is stored from a wrong clock but `lane_entered` of moves made at that moment, the same as `updated` today.
7. [The overview blocks the event loop for its computation] → a few milliseconds at the assumed size; the spec bounds it at one second for 2,000 cards, and decision 7 keeps it a single pass.
8. [Event ids are time-based and restart from the clock, so after a restart `last_event` is `null` and a client compares later ids with nothing] → a `null` `last_event` makes every event a reason to re-read, which is safe; ids still sort after a restart unless the clock went back, which the stream has never promised against.
9. [A card in two groups is counted twice if a client sums the counts] → the spec and `README.md` say each count counts its group; the Dock badge uses one group.

## Migration Plan

- **Deploy:** server first, then client, each with its own gate. No data migration: card files are rewritten only when a card next changes, and only an edit after a move adds `lane_entered`; every `workflow.yaml` loads unchanged and returns `aging` `{}`.
- **Rollback:** an older server refuses to start on a card file holding `lane_entered` (an unknown frontmatter key) and on a `workflow.yaml` holding `aging`. To roll back, stop the server, remove `lane_entered` lines from card files and `aging` blocks from workflow files (both are safe to drop: they only feed the overview), then start the older server.
