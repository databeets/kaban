# Evidence for accepting `add-card-store-and-move-events`

## 1. Summary

**Verdict offered for acceptance: the first Kaban slice behaves as its specs say, on every check we could write from them, repeatedly.**

- What is being accepted: a small local server that stores kanban boards and cards as Markdown files with YAML frontmatter, serves a JSON API under `/api/v1`, and streams one `card.moved` event for each lane change.
- Specs: 6 capabilities, 53 requirements, 152 scenarios. Tasks: 50 of 50 ticked.
- Independent black-box checks, one per scenario, written from the specs alone by a different agent who never saw the code, committed before being run: after the last fix round, three consecutive full runs of the final 152 checks gave `152 passed` each time (159.5 s, 152.8 s and 160.2 s), no failures and no skips, on a machine loaded with other work. Before that, five consecutive runs of the 151-check version passed each time, as did a sixth made while writing the earlier version of this report. Every full run since the fixes has passed.
- Four independent passes in all: the black-box checks, the implementer's own gate (ruff, mypy strict, 448 tests, all passing), an independent code review (14 findings, all resolved), and a guided code walkthrough, read twice (3 defects confirmed by running the code, all fixed). The checks also exposed one intermittent defect, now fixed. The history is in sections 3 and 4.
- What the evidence shows: the server does what the 152 scenarios say, seen from outside, on one machine, and that result repeats. What it does not show: anything the specs do not state (about 22 requirement clauses still have no scenario, listed in section 8, and the owner accepted them as known gaps for the next backend change), behaviour on other machines, and how the files look in Obsidian.

## 2. What was built

Python 3.14 with `uv`, FastAPI on Uvicorn, in `server/`. 1,619 lines of source in 14 modules under `server/src/kaban/`, and 3,311 lines of the implementer's own tests.

| Module | What it does |
| --- | --- |
| `__main__.py` | The `kaban` command: reads settings, builds the store and the app, runs it on `127.0.0.1` with one worker and a 2 second shutdown grace. Any bad setting, or a store that cannot be built, prints one line to stderr and exits with status 2. |
| `config.py` | Reads `KABAN_DATA_DIR` (default `./data`), `KABAN_STORAGE` (checked against the backend names in `store.py`) and `KABAN_PORT` (default 4100, 1 to 65535). |
| `api.py` | The five routes and the event stream under `/api/v1`, the API description at `/api/openapi.json` and `/api/docs`, and the error handlers that make every refusal `{"error": "..."}` with the server's own wording. Reads and validates each body itself, after the board and card lookups. The stream is a hand-written response so that a dropped subscriber's connection can be aborted. |
| `safety.py` | A plain ASGI middleware that runs before routing: Host check (421), Origin check on POST (403), content type on POST (415), 1 MB size limit (413). It reads and discards the rest of an upload before sending any early refusal (bounded at 4 MiB and 2 seconds), and offers the stream a way to abort a connection. |
| `requests.py` | Strict request models for creating a board, creating a card and moving a card; no type coercion, no unknown keys (also when their value is `null`); `null` means unset for known optional fields. |
| `text.py` | The character rules: single-line strings refuse every control character, line separator and lone surrogate; the card body allows tab and line breaks. |
| `models.py` | Boards and cards as frozen dataclasses that check every field when built (id and key patterns, lanes, `type` and `duty:<name>` rule, ranges, character rules, timestamps), and the JSON shapes returned by the API. |
| `lanes.py` | The seven lanes: `inbox`, `propose`, `approve`, `implement`, `verify`, `needs-input`, `archive`. |
| `board_service.py` | The operations (create board, create card, move card, list) under one writer lock; checks what needs the store, allocates ids, bumps revisions, publishes events. |
| `events.py` | The `card.moved` event, event ids that sort in emission order, and the hub that fans events out to subscribers, with a cap of 1000 queued events each and a `dropped` signal for a subscriber that falls behind. |
| `store.py` | The storage interface and `BACKENDS`, the one list of accepted storage names. |
| `markdown_store.py` | The files backend: reads and validates every file once at start (ignoring hidden files and folders), refuses to start on a bad one without touching it, writes a file on each change. |
| `frontmatter.py` | Parses and writes the files: frontmatter between `---` lines, then the Markdown body. Builds the same dataclasses the service does, so loading and creating apply one set of rules. |

Data layout on disk, under `KABAN_DATA_DIR`:

```
boards/<board>/board.md          key, name, created
boards/<board>/cards/<id>.md     one file per card, ids like task-0001
```

A card file is flat frontmatter (scalars, and `depends_on` as a block list) and then the body. Unset fields are left out of the file. Card numbers come from one counter across all boards and are not reused after a refused create. Everything written by the server is served again after a restart.

## 3. How it was checked

Four independent passes, plus repetition.

1. **Black-box checks.** A separate repository holds 152 checks, one per scenario. They were written by a different agent from the specs alone (plus the contract and start-up sections of the design); the implementer never saw them and the checks never import or read the server code. They reach the server only through HTTP, the event stream, the files in the data directory and the exit status. They were committed before each run. Before being used on this build they were run against a stand-in server with 36 deliberate faults, and each fault made its target checks fail, so the checks can fail when something is wrong. History on this build:
   - 68 checks, before the first amendment: `68 passed in 55.59s`.
   - 136 checks: `136 passed in 118.83s`. Then a repeat full run failed once: `request-safety / Request size limit / Oversized create is refused` saw a 413 with the right headers but an empty body. It passed in 8 of 8 targeted reruns and in the next full run. It turned out to be a real, timing-dependent defect (finding 15 below), not a flaw in the check. Since then **a single green run is not treated as a pass.**
   - 151 checks, after two more fix rounds: **five consecutive full runs, 151 passed each time** (151.6 s, 158.8 s, 162.9 s, 158.8 s, 165.2 s), on a machine loaded with other work, no failures, no skips. A sixth run made while writing the earlier version of this report: `151 passed in 160.06s`.
   - 152 checks, after a last fix round (one more scenario, in `card-events`: a stream must write a comment line at once after its headers): **three consecutive full runs, 152 passed each time** (159.5 s, 152.8 s, 160.2 s), on a loaded machine, no failures, no skips. A fourth run made while writing this version: `152 passed in 167.44s`, and `pytest -rs` listed no skips, so the two checks that can skip both ran. Every full run since the fixes has passed.
2. **The implementer's own gate**, run from `server/` (re-run for this report): `ruff format --check` (31 files already formatted), `ruff check` (all checks passed), `mypy` strict (no issues in 31 source files), `pytest` (448 passed, 1 warning, a deprecation notice from a test dependency). This shows the code is tidy and that the implementer's reading of the specs holds. It is not independent of the implementer.
3. **An independent code review** by a reviewer who had not written the code. It examined the first version and tried to break it. Most findings were reproduced with real requests, not only reasoned about. 14 findings.
4. **A guided code walkthrough** ([walkthrough.md](walkthrough.md), beside this file): a reading of the code written for the person deciding, which also probed the running server and the service layer on a temporary directory. The first reading confirmed 2 defects by running the code; both are fixed and covered by new scenarios and checks. A second reading of the fixed code (section 5.2 of the walkthrough) found 1 more defect and 4 smaller items, all fixed, and listed the points that remain (section 8).

Why they are independent: the checks come from the specs only and were never visible to the implementer, so the implementer could not fit the code to them. The review and the walkthrough were by readers other than the implementer, working from the code and running it. The gate is the implementer's own and is listed as a hygiene check, not as independent evidence. Repetition matters because two of the defects (15 and 16 below) only showed up some of the time or only after a stall.

## 4. Review findings and resolutions

Counts by pass: the code review 14; the black-box checks 1 defect (the intermittent 413) plus about 20 requirement clauses found to have no scenario, which are spec gaps, not code defects; the walkthrough, first reading, 2 defects plus 7 smaller hardening items; the walkthrough, second reading, 1 defect plus 4 smaller items. Total: 17 defects, all fixed.

| # | Finding | Pass | How found | Resolution |
| --- | --- | --- | --- | --- |
| 1 | Any web page could create and move cards, because a middleware accepted POST bodies of any content type | Review | Reproduced with real requests | Middleware removed. POSTs must be `application/json` or get 415. Specified in the new `request-safety` capability. |
| 2 | Any `Host` header was accepted, so DNS rebinding worked | Review | Reproduced | Host check, 421. |
| 3 | The move response carried a `body` key the spec forbids | Review | Reproduced | Fixed, with a scenario. |
| 4 | A lone surrogate in a string returned 500 after the card was already saved, and broke that board's list permanently | Review | Reproduced | Refused at validation with 400, before anything is written. |
| 5 | A title containing U+0085 changed after a restart | Review | Reproduced | All line breaks refused in single-line strings. |
| 6 | A dependency function ran in a worker thread | Review | Reasoned | Fixed; the lookups run on the event loop, the only thread that touches the store. |
| 7 | Trailing-slash paths answered with a redirect, not 404 | Review | Reproduced | No redirects at all. |
| 8 | A subscriber that stops reading grew its queue without limit | Review | Reproduced | Cap of 1000 queued events, then that stream is closed (see finding 16 for the first, incomplete close). |
| 9 | A bad data directory printed a traceback and exited 1 | Review | Reproduced | One line on stderr, exit status 2. |
| 10 | Files on disk were not validated on load | Review | Reasoned, with an example | Every file is validated on load; the server refuses to start on a bad one. |
| 11 | No request size limit | Review | Reproduced | 1 MB limit, 413. |
| 12 | Error text came from a library and named the wrong field | Review | Observed | The server's own messages. |
| 13, 14 | Readability and test gaps (several small items) | Review | Observed | Resolved. |
| 15 | An early refusal (421, 403, 415, 413) was sent while the upload was still arriving, then the connection closed, so a client could lose the reply to a connection reset. The 413 for a 1 MB body failed once in a repeat run of the checks. | Black-box checks, then the implementer | Observed as an intermittent check failure; reproduced by the implementer with a browser-style client: 15 of 300 oversized requests lost the reply | Every early refusal now reads and discards the rest of the body first, bounded at 4 MiB and 2 seconds, then answers (with `Connection: close` if a bound was hit). 0 of 300 lost on each of three runs after the fix. In this report's own run, 30 of 30 oversized requests got the 413 body. |
| 16 | A subscriber dropped at the 1000-event cap was never actually disconnected while it stayed stalled: the server only queued an end marker behind 999 events, and the stream task was blocked on a full socket | Walkthrough | Probed: the connection was still `ESTABLISHED` on the server 3 seconds after the drop | The stream races each write against a `dropped` signal and aborts the transport. A new scenario and check observe from outside, through the operating system's socket table, that the stalled connection leaves `ESTABLISHED`. |
| 17 | An unknown key was accepted when its value was `null` (for example `"lanes": null` on board create answered 201) | Walkthrough | Probed against the running server | Only known optional fields treat `null` as unset; unknown keys are refused. New scenarios and checks. |
| 18 | Hidden files and folders in the data directory (an empty `.obsidian`) stopped the server starting | Walkthrough | Probed | Hidden entries are ignored. Covered by the implementer's tests; no black-box scenario yet (section 8). |
| 19 | The service layer trusted its caller: calling it directly with a multi-line title or lane `done` wrote files the next start refused to load | Walkthrough | Probed | `Board` and `Card` check every field when built, so the rules are the loader's rules for every entry point (design decision 21). Every invalid value from the request tests is also refused at the service, with no file written. |
| 20 | No test pinned the single-writer lock: with the lock replaced by a no-op, the concurrency test still passed | Walkthrough | Probed | A test now fails without the lock. |
| 21 | Two lists of storage names had to agree and nothing checked it; a mismatch gave a traceback and exit 1 | Walkthrough | Reasoned | One list (`store.BACKENDS`); any failure building the store prints one line and exits 2. |
| 22 | Permissive edges: a whitespace-only `actor`, a `duty:` name of a single space, and a JSON body with a repeated key (last one silently won) were accepted | Walkthrough | Observed | All three refused; `duty:` names are constrained. |
| 23 | A huge integer budget (above about 1e308) raised `OverflowError` instead of the domain's error, in the domain (a direct service call, not reachable over HTTP, which refused it with 400) and in the file loader (a hand-edited card file made the server exit 2 with a message that did not name the file) | Walkthrough, second reading | Probed in both places | Both places now report a proper domain error. |
| 24 | If the server library changed and the connection abort could not be found, the stream silently fell back to the old behaviour (stalled connection stays open) | Walkthrough, second reading | Probed: with the abort switched off the connection stayed `ESTABLISHED` after 5 seconds, with nothing logged | The stream logs one warning the first time it is served without a working abort. |
| 25 | Every dropped subscriber produced an error-level log line (`ASGI callable returned without completing response`), though the drop is expected behaviour | Walkthrough, second reading | Probed: one line per drop | No error-level line for a dropped subscriber. |
| 26 | Request validation exists twice (HTTP models and domain checks) and nothing compared them | Walkthrough, second reading | Swept all 1,114,112 code points through both layers: no disagreement | A new test puts about 15,000 sample characters through both layers and they agree. |
| 27 | The test that keeps the domain and storage modules free of web libraries checked two of the three (Pydantic and FastAPI, not Starlette) | Walkthrough, second reading | Read | The import test now checks the third library too. |

Not a finding: a report that SIGTERM did not stop the server while a browser held the stream could not be reproduced. With one and two clients reading the stream, browser-style ones included, the server exited in about 2.2 seconds every time. A real-process test now guards that bound.

Also in force: writes carrying an `Origin` from another site are refused with 403, and an explicit `null` for a known optional field means unset.

## 5. Contract changes during the build

All were decided by the owner.

- The API moved under `/api/v1`, and every path outside `/api/` is reserved for a web app and answers 404.
- The request-safety rules (Host 421, Origin 403, content type 415, size 413, their order, the character rules, the 1000-event cap, no redirects), which became the sixth capability.
- Scenarios were added for every requirement clause that had none (the verifier found about twenty), which took the specs from 68 to 136 scenarios. A third amendment, after the walkthrough and the 413 fix, added 15 more scenarios (including the two walkthrough defects), for 151 scenarios and 52 requirements. A last one added a requirement and a scenario to `card-events`: the server writes a comment line immediately after a stream's response headers, so a client that only sees a stream as open once bytes arrive sees it open at once. It was already implemented; a macOS client's needs made it part of the contract. That makes 53 requirements and 152 scenarios.

## 6. Deviations from the design that remain

Each was checked against the current code. The first two were declared by the implementer; the last two are recorded in `design.md`.

1. **A request with no `Host` header is refused (421).** The design only says the host must be `127.0.0.1` or `localhost`; the code treats a missing header as not matching. Checked again: an HTTP/1.0 request without `Host` gets `421 Misdirected Request`. Reason: refusing is the safe reading of the rule.
2. **On SIGTERM the process exits with the signal status, after a grace period of up to 2 seconds.** The design says it "stops cleanly". Checked again: with one stream client connected, SIGTERM gave exit status 143 after 2.17 seconds, and the log shows the application shutdown. Re-checked for this version with two clients reading the stream: exit status 143 after 2.12 seconds, and the log also shows error-level lines (`Cancel 2 running task(s), timeout graceful shutdown exceeded`, and a cancelled-task traceback per open stream), because open streams are cancelled when the grace period ends. Noisy, but the stop is prompt and the status is the same. Reason: Uvicorn re-raises the signal after shutdown, and the 2 second grace is there so open event streams cannot hold the process up. A supervisor should treat 143 as a normal stop.
3. **Closing a dropped subscriber reaches into the server library.** The middleware looks for the transport behind the `receive` callable Uvicorn provides (`receive.__self__.transport`) and offers its `abort` method to the stream under a scope key. This is not a public interface. If it is not found, the stream falls back to ending the response, which is the polite close that waits for a client that never reads, and the server now logs one warning the first time that happens. Recorded in `design.md` (decision 19 and its risks). A real-socket test fails if a Uvicorn upgrade silently turns the abort into the polite close, and the black-box check would too.
4. **The import-order rule was restated as the rule that holds.** The first design said each module imports only modules above it in a list. The code does not do that (`store.py` imports `markdown_store.py`, for example), so `design.md` now states the real dependency order, the rule that the domain and storage modules load without FastAPI or Pydantic, and that there are no import cycles.

No longer a deviation: the opening `: connected` comment, which is now a requirement with a scenario in `card-events` (checked again: the first bytes of a stream are `: connected`). Dropped from the first version of this report, because they no longer hold: the size check reading the body inside the middleware (the design now says so), the design saying subscriber queues are unbounded (corrected), and the early 413 reaching a client as a reset (finding 15).

Remaining weaker points of the same kind: task 7.3 was ticked without Obsidian (the task allows checking the file by eye against design decision 13, which is what was done).

## 7. Try it yourself (about two minutes)

Needs `uv`, `curl` and two terminals, both at the repository root. These commands were run exactly as written on the build under review; ids and timestamps will differ on your machine. Port 4155 is used so that nothing clashes with the default 4100.

**Terminal 1: start the server on a temporary data directory.**

```
export KABAN_DATA_DIR=$(mktemp -d) KABAN_PORT=4155
echo "$KABAN_DATA_DIR"
uv run --project server kaban
```

It stays in the foreground and logs requests. The server is ready when `curl localhost:4155/api/v1/boards` answers `{"boards":[]}`.

**Terminal 2: create a board.**

```
export KABAN_DATA_DIR=<the path terminal 1 printed>
J='Content-Type: application/json'; U=localhost:4155/api/v1
curl -s -X POST $U/boards -H "$J" -d '{"key":"factory","name":"Factory","actor":"owner"}'
```

```
{"key":"factory","name":"Factory","created":"2026-11-28T03:23:52Z"}
```

**Terminal 3 (or a background job): watch the stream.** Start it after the board exists; a stream for an unknown board answers 404.

```
curl -sN "localhost:4155/api/v1/events/stream?board=factory"
```

**Terminal 2: create two cards, the second depending on the first, then move the first.**

```
curl -s -X POST $U/boards/factory/cards -H "$J" -d '{"title":"Write the spec","actor":"owner","type":"change"}'
curl -s -X POST $U/boards/factory/cards -H "$J" -d '{"title":"Build it","actor":"owner","depends_on":["task-0001"],"impact":3}'
curl -s -X POST $U/boards/factory/cards/task-0001/move -H "$J" -d '{"lane":"propose","actor":"owner"}'
```

```
{"id":"task-0001","board":"factory","title":"Write the spec","lane":"inbox","type":"change","goal":null,"impact":null,...,"depends_on":[],...,"revision":1,...,"body":""}
{"id":"task-0002","board":"factory","title":"Build it","lane":"inbox","type":null,...,"impact":3,...,"depends_on":["task-0001"],...,"revision":1,...,"body":""}
{"id":"task-0001","board":"factory","title":"Write the spec","lane":"propose","type":"change",...,"revision":2,...}
```

(The move response has no `body` key; creation does.) The stream shows one event per lane change, three in all, and nothing for the refusals below:

```
: connected

event: card.moved
id: 1795836233000-000000
data: {"id":"1795836233000-000000","at":"2026-11-28T03:23:52Z","source":"board","kind":"card.moved","board":"factory","card":"task-0001","lane":"inbox","from":null,"revision":1,"key":"task-0001:inbox:1","actor":"owner"}

event: card.moved
id: 1795836233011-000000
data: {... "card":"task-0002","lane":"inbox","from":null,"revision":1,"key":"task-0002:inbox:1" ...}

event: card.moved
id: 1795836233021-000000
data: {... "card":"task-0001","lane":"propose","from":"inbox","revision":2,"key":"task-0001:propose:2" ...}
```

**Look at the card file.**

```
cat "$KABAN_DATA_DIR/boards/factory/cards/task-0001.md"
```

```
---
id: task-0001
board: factory
title: Write the spec
lane: propose
type: change
revision: 2
created: '2026-11-28T03:23:52Z'
updated: '2026-11-28T03:23:53Z'
---

```

The file shows `lane: propose` and `revision: 2`, matching the second event. Fields never set are not written. `task-0002.md` has `impact: 3` and `depends_on` as a list with `- task-0001`.

**Three refusals.**

```
curl -s -i -X POST $U/boards/factory/cards -d '{"title":"x","actor":"owner"}' | sed -n '1p;$p'
curl -s -i -X POST $U/boards/factory/cards -H "$J" -H 'Origin: https://evil.example' -d '{"title":"x","actor":"owner"}' | sed -n '1p;$p'
curl -s -i -X POST $U/boards/factory/cards/task-0001/move -H "$J" -d '{"lane":"nowhere","actor":"owner"}' | sed -n '1p;$p'
```

```
HTTP/1.1 415 Unsupported Media Type
{"error":"Content-Type must be application/json"}
HTTP/1.1 403 Forbidden
{"error":"Origin is not allowed"}
HTTP/1.1 400 Bad Request
{"error":"lane is not an accepted value"}
```

The first uses `curl -d` without a content type, which sends a form type; that is the cross-site attack shape finding 1 was about.

**The docs page.**

```
curl -s -o /dev/null -w '%{http_code} %{content_type}\n' localhost:4155/api/docs
```

```
200 text/html; charset=utf-8
```

Open `http://localhost:4155/api/docs` in a browser to see the same API described; `/api/openapi.json` is the machine-readable form.

**Stop and clean up.** Press Ctrl-C in terminal 1 (and in the stream terminal). The log ends with `Application shutdown complete.` and the port closes. Then:

```
rm -rf "$KABAN_DATA_DIR"
```

The run left no process running and no files outside the temporary directory.


## 8. What was not verified, and known limits

**Requirement clauses that still have no scenario** (the verifier's current list). A clause without a scenario can be broken without any black-box check noticing.

- `request-safety`: a body that is not valid UTF-8; `multipart/form-data`; case-insensitive media type and Host; a Host with no port and the plain `http://127.0.0.1` origin; a 421 on a read changing nothing; control characters other than U+0000 and U+0085; a tab in a single-line string; redirects on other paths; a repeated key inside a nested object.
- `cards`: a move with a non-object body; a move with no `lane` or an empty `actor`; `actor: null` on create; a non-string `body`; duty names with whitespace other than the plain space.
- `card-events`: the one-second bound for closing a stalled connection (the scenario checks that the connection leaves `ESTABLISHED` while the client has not read, but not the time).
- `boards`: a missing `key` or `name`; a key of 1 or 21 characters; 404 on a list or move under an unknown board.
- `card-files`: `impact` as an integer in the file; hidden entries directly in the data directory.

By a text search of the implementer's own tests (not a clause-by-clause check), they mention many of these, among them `multipart/form-data`, a body that is not UTF-8, upper-case `Host` and media type, `http://127.0.0.1`, tabs and U+0085, `actor: null`, repeated keys and hidden entries in the data directory. Those are the implementer's tests and were not independently checked.

**Checks that can skip.** Two can skip: the check that the server is not reachable on another address (skips when the machine has no other address) and the default-port check (skips when port 4100 is busy). In the fourth full run of the 152 checks, made for this report, `pytest -rs` listed no skips and the summary read `152 passed`, so both ran on this machine. The other runs were reported with no skips.

**Sceptical points from the walkthrough, and what became of them.** Read [walkthrough.md](walkthrough.md), sections 5.1 (the first points and their status) and 5.2 (the second reading), for the full text.

- Fixed: unknown keys with `null` (item 1), the dropped subscriber's connection (item 2), the unpinned lock (item 3), the trusting service layer (item 4), hidden entries stopping the start (item 5, first part), the two storage-name lists (item 8), whitespace-only `actor`, `duty: `, and repeated keys (item 9, first three bullets), and most of the design and code disagreements (item 7: import order restated, the "not found" wording now matches).
- Still apply:
  - A hand edit that writes a timestamp without quotes (`created: 2026-11-27T18:02:11Z`) is read by YAML as a date and refused at start. This follows from design decision 15 (no handling of hand edits until a later slice). It is the likeliest way to meet the start-up strictness once files are edited in Obsidian.
  - "Queued before the response" is not "delivered before the response". The event is queued before the write answers, and the stream task writes it on a later turn of the event loop. The spec only requires one second. A client that does "POST, then immediately expect the event to be readable" can lose that race.
  - An integer budget `2` is returned as `2.0` (item 9). The 6-digit event sequence would break string ordering after a million events in one stuck millisecond, which needs the clock to jump back a long way.
  - Library behaviour could change on a minor upgrade (item 10): strict-mode rules, Pydantic error type strings, Starlette's middleware order. Design decision 23 now records these, `exclude-newer` and `uv.lock` pin the versions, and the order-of-checks tests would catch a change in middleware order, but upgrades must stay deliberate. The same applies to the transport reached for aborting a dropped subscriber (deviation 3).
  - I did not re-probe the budget, timestamp and event-sequence points for this version; they are carried over from the walkthrough.
- The second reading (5.2) fixed the huge-integer budget, the silent fallback and the error-level log line, and added the two-layer validation test and the third library to the import test (findings 23 to 27). What it left, and still applies:
  - **No time limit on an accepted request body that stalls.** A POST with good headers that declares a body and sends one byte of it gets no answer and the connection stays open. The 2 second bound applies to refused requests only. Matters little on loopback.
  - **Bodies over the 4 MiB drain bound are unverified.** Above the bound the refusal goes out with `Connection: close` while a client may still be sending, which is the original reset risk. In the walkthrough's probes (20 of 20 attempts at each of three large sizes, with a client that finishes sending before it reads) no reply was lost, but the 5% rate was found with a different, browser-style client, so treat bodies over 4 MiB as unverified rather than safe. For a client that sends `Expect: 100-continue` (curl does for bodies over 1 MiB), draining means an oversize or wrongly typed upload is mostly sent before the refusal arrives.
  - **Start-up refuses non-dot folders and stray notes under `boards/`**, for example `boards/attachments/` or a note `cards/Untitled.md`, with exit status 2. Only dot-names are ignored. These are the two things an Obsidian user is most likely to create by accident.
  - **The abort depends on the server library's internals** (deviation 3). Only the real-socket test, which uses `lsof`, runs the abort path; every in-process test runs the fallback. After a Uvicorn upgrade, run that test on purpose. The new warning makes a silent fallback visible in the log.
  - A dropped client's last message can be cut short (no closing blank line), so a hand-written line reader could meet half a JSON object; standard SSE parsers discard it.
  - The lock test overrides the save with a version that waits; the production save and the storage interface stay synchronous, so the `async` saves are not an async store interface.
  - The hand-written stream is the most intricate code in the slice; its correctness rests on three library facts checked by reading, not by a dedicated test.

**Other limits.**

- The slow-subscriber check (a client that stops reading while up to 20,000 cards are created) depends on operating-system socket buffers, and the abort of a dropped connection depends on a Uvicorn internal (deviation 3), so both are machine- and version-dependent. It uses the operating system's socket table to see the connection state.
- The card files were not opened in Obsidian. They were read by eye against the design only.
- Deliberately simple, by the design (decision 15): no event history or replay, so an event reaches only subscribers connected at that moment; no atomic writes (a kill mid-write can leave a truncated file, and the server then refuses to start rather than overwrite it); no stale-write protection (no `If-Match`); no pickup of hand edits (files are read once at start); no health endpoint or JSON logs; no update or delete of boards or cards; no authentication, other bind address or CORS.
- A dropped subscriber sees the stream cut off without the closing chunk of the chunked encoding, a truncated response; clients should reconnect on any end of the stream.
- A hand-deleted highest-numbered card file would let its id be reused.
- Only run on one machine (macOS), with Python 3.14 and the locked dependencies. Not tried on Linux or in a container.
- Only one server process per data directory is supported.
- While this report was re-run, other kaban server processes belonging to other work were running on the same machine. Mine were stopped, and the checks start their own servers on free ports, but the load is part of the conditions the results were obtained under.

## 9. Open points for the owner

The proposal's "Remaining assumptions" were not raised at review and the specs assume them. Correct any at acceptance:

1. Card fields are the draft's ten plus `board`, `depends_on`, `ai_budget_usd`, `external_ref`, `revision`, `created` and `updated`; `return_lane` waits for its own slice.
2. A board key is 2 to 20 characters, a lowercase letter then lowercase letters or digits, no hyphen; a board has only a key and a name.
3. `external_ref` is the one field reserved for an outside tracker such as Jira.
4. `type` is `change`, `note` or `duty:<name>`; other text fields are any single-line string.
5. The order of `GET /api/v1/boards` is not specified (cards are listed by ascending number).
6. Configuration is by the three environment variables above.
7. Each stream message is the event type `card.moved`, the event id as SSE id, and the event as JSON data; comment lines may appear.
8. A refused card create does not use up a card number.
9. The order of checks is Host, Origin, content type, size, then unknown path or method, unknown board or card, then body validation.
10. A trailing slash gets no special treatment: 404, never a redirect.
11. A move response, like each listed card, has the card keys without `body`.

Also worth a decision: whether a timestamp written without quotes by an editor should be accepted at start now, or left to the hand-edit slice (section 8).

## 10. Next steps after acceptance

1. Commit `server/` and the change files. The owner accepted the slice on condition of the last fix round, which is in this build.
2. Archive the change with OpenSpec, which moves the six specs into the main specs. The requirement clauses without a scenario (section 8) are archived as known gaps; the owner decided they are to be given scenarios and checks in the next backend change.
3. Start the next change. `add-macos-background-service` (design decision 17) is the follow-up already named.
