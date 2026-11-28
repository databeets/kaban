# Code walkthrough: `add-card-store-and-move-events`

A guided reading of the first Kaban server slice (`server/src/kaban/`, 14 modules, about 1,620 lines), written for the reviewer who decides whether to accept it. It assumes you know Python and have not read this code. The results of running the checks are in [evidence.md](evidence.md) and are not repeated here. This guide explains how the code works and where to look hard.

This is the third version of the guide. Each earlier version's "Where to be sceptical" led to fixes. Section 5.1 says what became of the first version's points. Section 5.2 is the second version's fresh look, with a status line on each item after the last round of fixes. The points still open there are known limits the owner accepted for this slice.

Line references are `path:line` from the repository root and match the code at the time of writing. The code was not changed for this guide. Anything described as "probed" was run against a temporary data directory on ports other than 4100, with nothing left running.

---

## 1. The shape in one screen

An arrow means "imports at run time".

```mermaid
graph TD
  main[__main__] --> api
  main --> config
  main --> store
  main --> board_service
  api --> board_service
  api --> requests
  api --> safety
  api --> events
  config --> store
  board_service --> store
  board_service --> events
  board_service --> models
  store --> markdown_store
  markdown_store --> frontmatter
  markdown_store --> models
  frontmatter --> models
  requests --> models
  requests --> text
  requests --> lanes
  models --> text
  models --> lanes
```

`lanes`, `text` and `events` import nothing from the package. `safety` imports only Starlette. FastAPI and Pydantic appear only in `api` and `requests`, and Starlette only there and in `safety`. A test checks that the lower modules, `config` and `lanes` included, import without any of the three.

There are three layers. At the bottom, the domain (`models`, `text`, `lanes`) is a set of plain frozen dataclasses that refuse any bad field value when they are constructed, and storage (`store`, `markdown_store`, `frontmatter`) turns them into files and back through the same constructors. In the middle, `board_service` is the only module that changes anything: it takes one lock, checks what needs the store, builds the new value, saves it and publishes an event through `events`. At the top, `safety` and `api` turn HTTP into service calls. Refusals are decided before routing (`safety`), then before the service is called (`requests`), and once more by the domain constructors, so nothing reaches the disk unless all three passed.

---

## 2. Follow one request end to end

### 2.1 Creating a card

`POST /api/v1/boards/alpha/cards` with `Content-Type: application/json` and `{"title": "Fix the login page", "actor": "owner"}`.

**Step 1: the socket and the middleware stack.** Uvicorn parses the request and calls the ASGI app. The guard is installed at `server/src/kaban/api.py:139`:

```python
app.add_middleware(RequestGuard)
```

Starlette places user middleware inside its own 500 catcher and outside FastAPI's exception handling. So `RequestGuard` (`server/src/kaban/safety.py:39-61`) runs before routing, and its refusals never reach a route.

**Step 2: header checks** (`safety.py:63-80`). In order: Host, then Origin (POST only), then content type (POST only), then a declared `Content-Length` over 1,048,576.

```python
if HOST_PATTERN.fullmatch(headers.get("host", "")) is None:                  # safety.py:66
...
media_type = headers.get("content-type", "").split(";")[0].strip().lower()  # safety.py:72
```

A missing `Host` becomes `""` and gets 421. A missing content type becomes `""` and gets 415. A refusal here does not answer at once. It goes through `_answer` (`safety.py:135-141`), which first drains the rest of the body (step 2a).

**Step 2a: drain before refusing** (`safety.py:113-141`). `_drain` reads and throws away request-body messages until the body ends, the client leaves, 4 MiB have been read (`DRAIN_MAX_BYTES`, `safety.py:21`) or 2 seconds have passed (`DRAIN_SECONDS`, `safety.py:22`). If a bound is hit, the refusal carries `Connection: close`:

```python
if not await _drain(receive):                    # safety.py:139
    response.headers["connection"] = "close"
```

Reason (decision 19): if the server answers and closes while the client is still writing, the client's TCP stack can receive a reset and throw the answer away. The design reports this was reproduced in 5% of attempts before the change.

**Step 3: offer an abort, then read the body** (`safety.py:55-61`). Once the headers pass, `_offer_abort` (`safety.py:98-110`) looks behind Uvicorn's `receive` for the transport and, if it has an `abort` method, puts it in the scope:

```python
transport = getattr(getattr(receive, "__self__", None), "transport", None)   # safety.py:107
```

Only the event stream uses it (section 2.4). The guard then reads the whole body (`_read_body`, `safety.py:82-95`), refuses with 413 through `_answer` once it passes the limit, and hands the messages it read to the app through `_replay` (`safety.py:144-153`). This is why 413 comes before 404, and why a chunked body is capped too.

**Step 4: routing and the 404 before the body.** The route takes its board from a dependency, not from the body:

```python
async def create_card(board: BoardKeyInPath, request: Request) -> dict[str, Any]:   # api.py:176
```

`BoardKeyInPath` (`api.py:158`) runs `known_board` (`api.py:142-148`). It is `async` so that it runs on the event loop rather than in FastAPI's thread pool; the loop is the only thread that touches the store. An unknown key raises `NotFoundError`, answered 404 by `api.py:363-365`.

**Step 5: parse and validate the body** (`api.py:102-122`).

```python
data = json.loads(raw.decode("utf-8"), object_pairs_hook=_object_without_repeats)   # api.py:110-112
...
return model.model_validate(data, strict=True)                                       # api.py:120
```

The body is deliberately not a FastAPI parameter. If it were, FastAPI would validate it before the dependencies ran, and 400 would come before 404. `object_pairs_hook` (`api.py:92-99`) refuses an object with a repeated key, at any depth. `except ValueError, RecursionError:` on `api.py:117` is valid Python 3.14 (PEP 758), not Python 2. Every failure becomes `InvalidError`, answered 400 by `api.py:371-373` with a message from `_message` (`api.py:325-349`).

`CardCreate` (`server/src/kaban/requests.py:54-90`) inherits `strict=True, extra="forbid"` from `StrictModel` (`requests.py:22-45`). Its `_null_means_unset` drops a `null` only for a field the model declares as optional:

```python
if value is not None or not _is_optional_field(cls, key)                      # requests.py:35
```

An unknown key sent as `null` stays in the data, and `extra="forbid"` refuses it. The string types (`requests.py:12-17`) wrap the plain functions of `server/src/kaban/text.py`. `to_new_card()` (`requests.py:76-90`) copies the model into the plain `NewCard` dataclass, and Pydantic stops there.

**Step 6: the single writer** (`server/src/kaban/board_service.py:83-113`).

```python
async with self._lock:
    self._build(lambda: check_actor(actor))                       # :85
    self.get_board(board)
    self._check_dependencies(board, new.depends_on)               # :87
    stamp = format_timestamp(self._now())
    card = self._build(lambda: Card(id=self._store.next_card_id(), ...))   # :89-110
    await self._save_card(card)                                   # :111
    self._publish(card, from_lane=None, actor=actor)              # :112
```

Inside the lock, in order: the actor is checked; the board is checked again; the dependencies are checked against the store (each exists on this board, none repeats; `board_service.py:150-156`); then the `Card` is built. `_build` (`board_service.py:133-139`) turns the domain's `InvalidValue` into `InvalidError`, so a bad value from any caller becomes a 400 and nothing is saved.

**Step 7: the domain's own check** (`server/src/kaban/models.py:171-207`). `Card.__post_init__` re-checks every field: the id and board patterns, a single-line non-blank title, one of the seven lanes, the revision, both timestamps (parsed with `strptime`, so `2026-02-30` is refused), the body's characters, the `type` rule (`models.py:88-94`), the free-text fields, the scores, the budget and the shape of `depends_on`. `Board.__post_init__` (`models.py:126-129`) does the same for boards. For HTTP requests, this repeats what `requests.py` already checked. It exists for any other caller (decision 21). A probe pushed every code point through both layers (section 5) and found them in agreement.

The id comes from `next_card_id()` while the `Card` is being built. If construction fails, the number is not used up, because the counter moves only on save.

**Step 8: the file is written** (`server/src/kaban/markdown_store.py:54-59`).

```python
path.write_text(card_to_text(card), encoding="utf-8", newline="")   # :57
self._cards.setdefault(card.board, {})[card.id] = card               # :58
self._last_number = max(self._last_number, card_number(card.id))    # :59
```

The file is written first and memory updated second, so a failed write leaves memory and the counter as they were and answers 500 (`api.py:375-377`). `newline=""` turns off newline translation, so a `\r\n` in a body reaches the disk unchanged. `_save_card` (`board_service.py:147-148`) is `async` but contains no `await`; see section 4.

**Step 9: the event is queued** (`board_service.py:158-169`, `server/src/kaban/events.py:53-60`, `events.py:100-114`). `_publish` takes the next event id and calls `hub.publish`, which uses `put_nowait` on every matching subscriber's queue. This happens inside the lock, before the handler returns.

**Step 10: the response.** The handler returns `card_json(card, with_body=True)` (`models.py:214-237`), with every optional key present and `null` when unset, and FastAPI sends 201.

**Step 11: the subscriber's stream** (`api.py:208-316`). Each open stream is an `EventStream` waiting in `_next_chunk` (`api.py:259-272`) on its queue, its `dropped` signal and a disconnect watcher. The `put_nowait` in step 9 wakes it on a later turn of the loop. It formats the message (`api.py:314-316`) and writes it with `_write` (`api.py:287-306`). The event is queued before the response is sent, but normally written after it (decision 10).

### 2.2 A move

`POST /api/v1/boards/alpha/cards/task-0001/move` with `{"lane": "propose", "actor": "agent:triage"}`.

Steps 1 to 3 are the same. Routing runs `known_board` and then `known_card` (`api.py:150-155`), so a missing card, or a card that exists only on another board, answers 404 before the body is read. `CardMove` (`requests.py:93-95`) types `lane` as the `Lane` literal (`server/src/kaban/lanes.py:5-13`). Then `move_card` (`board_service.py:115-131`):

```python
self._build(lambda: check_actor(actor))
card = self.get_card(board, card_id)        # re-read under the lock
if card.lane == lane:
    return card                             # no write, no event, same updated
moved = self._build(lambda: replace(card, lane=lane, revision=card.revision + 1, updated=...))
```

`dataclasses.replace` re-runs `__post_init__`, so a lane that is not one of the seven is refused here even when the caller skipped `CardMove`. The event carries `from_lane=card.lane` and the new revision, so its key is `task-0001:propose:2`.

### 2.3 Refused requests

- **`Origin: https://evil.example` on a create.** `_refusal_from_headers` returns a 403 (`safety.py:70-71`), and `_answer` drains the body and sends it. No route, service or store code runs.
- **`"impact": 5`.** This fails in `model_validate` (`requests.py:18`, `Field(ge=1, le=3)`) and becomes `InvalidError("impact is out of range")` at `api.py:122`. The service is never called, so no lock is taken, no number is used, no file is written and no event is sent.
- **A direct service call with `NewCard(title="two\nlines")`.** This is what a future MCP tool might send. It fails in `Card.__post_init__` (`models.py:175`), and `_build` raises `InvalidError`. Nothing is written.

### 2.4 A subscriber that falls behind

`EventStream.__call__` (`api.py:226-257`) starts two watcher tasks, one on `subscription.dropped` and one on the client disconnecting (`api.py:229-232`). It sends the headers and `: connected`, then loops: get the next chunk, write it. `_write` races the write against both watchers:

```python
writing = asyncio.create_task(write())
done, _ = await asyncio.wait({writing, *watchers}, return_when=asyncio.FIRST_COMPLETED)   # api.py:298-301
```

When a subscriber stops reading, its socket fills, the write blocks under Uvicorn's flow control, and new events pile up in its queue. At 1000 (`events.py:63`, `87`), `put_nowait` raises `QueueFull`, and the hub removes the subscriber and sets `dropped` (`events.py:112-114`). The blocked write is cancelled, the loop ends, and the stream calls the abort from step 3 (`api.py:247-253`), which drops the connection without waiting for the client to read. It then waits up to one second (`DISCONNECT_WAIT_SECONDS`, `api.py:37`) for Uvicorn to notice the disconnect, so that Uvicorn does not log the unfinished response as an error. Without the abort, Uvicorn's close is polite and would wait for ever on a client that never reads. The first stream served without an abort logs one warning (`_warn_once_if_no_abort`, `api.py:275-284`). `finally` unsubscribes and cancels the watchers in every case (`api.py:254-257`).

---

## 3. Module by module

In the order to open them.

**`lanes.py`** (15 lines). The seven slugs as a `Literal`, plus `LANES` derived from it, so the type and the tuple cannot drift apart.

**`text.py`** (48 lines). The character rules as plain functions, with no Pydantic. Read `check_text` (`text.py:9-30`). The surrogate check is the `encode("utf-8")` on `text.py:18`, which fails for any lone surrogate. U+2028 and U+2029 are refused only in single-line text (`text.py:24`). Format characters (Cf, such as U+200D) pass on purpose. `check_line` allows the empty string; `check_single_line` does not allow a blank one.

**`models.py`** (237 lines). The domain and its rules. Read `Card.__post_init__` (`models.py:171-207`) and the helper checks above it (`models.py:28-94`). This is now the authoritative definition of a valid card, used by the service and the loader alike. It does not know about storage or HTTP. `card_json` (`models.py:214-237`) defines the API key set.

**`requests.py`** (95 lines). The HTTP layer's strict models. Read `StrictModel` and `_is_optional_field` (`requests.py:22-45`). The type aliases (`requests.py:12-19`) are the field policy as Pydantic sees it. It exists for exact 400 messages and the OpenAPI document; correctness no longer depends on it.

**`frontmatter.py`** (177 lines). Board and card ↔ file text. Read `_join` and `_split` (`frontmatter.py:106-134`). `_split` uses `text.split("\n")`, not `splitlines()`, which would also break on `\r`, U+0085 and U+2028 inside a body. `width=10**9` (`frontmatter.py:112`) stops PyYAML folding long titles. The readers pop each known key, build the same `Board`/`Card` (so a file is held to the same rules as a request), turn `InvalidValue` into `FileFormatError` (`frontmatter.py:62-63`, `77-78`), and refuse leftover keys.

**`store.py`** (42 lines). The `Store` protocol (seven synchronous methods), `BACKENDS`, the single table of storage names (`store.py:36`), and `make_store`. `Settings` is imported only for type checking (`store.py:10-11`), which works at run time only because Python 3.14 evaluates annotations lazily.

**`markdown_store.py`** (97 lines). The only backend. Read `_load` and `_load_board` (`markdown_store.py:61-82`). It loads everything at start, skips dot-named entries at every level (`markdown_store.py:65`, `76-77`, `85-87`), and checks that each board's key matches its folder and each card's board and id match its folder and file name. Reads come from memory; saves write the file, then memory. No file watching, no atomic write, no `fsync` (decision 15).

**`events.py`** (114 lines). The event, its ids and the fan-out. Read `EventIdGenerator.next_id` (`events.py:53-60`) and `EventHub.publish` (`events.py:100-114`). `publish` never waits. A dropped subscriber is told through an `asyncio.Event`, not through a marker in its queue.

**`board_service.py`** (169 lines). The single writer. Read `create_card`, `move_card` and `_build` (`board_service.py:83-139`). It checks what needs the store and leaves every value rule to the domain constructors.

**`safety.py`** (153 lines). The request guard. Read all of it: `__call__` (`safety.py:46-61`), the header checks (`63-80`), `_read_body` (`82-95`), `_offer_abort` (`98-110`), `_drain` and `_answer` (`113-141`). It is pure ASGI because `BaseHTTPMiddleware` buffers responses and would break the stream.

**`api.py`** (377 lines). FastAPI wiring and the stream. Read `read_body` (`api.py:102-122`), the routes (`api.py:142-205`) and `EventStream` with its helpers (`api.py:208-316`). `KabanApp.openapi` (`api.py:67-78`) only edits the generated document. The 404 and 405 handler now uses the server's own wording (`api.py:357-361`). `_warn_once_if_no_abort` (`api.py:275-284`) logs one warning when the abort is unavailable.

**`config.py`** and **`__main__.py`** (44 and 50 lines). `load_settings` checks `KABAN_STORAGE` against `BACKENDS` (`config.py:32-33`). `main` turns a `ConfigError`, a `StoreError`, or any other failure while building the store, into one line on stderr and exit 2 (`__main__.py:26-36`).

---

## 4. The decisions that matter, and where they live

**Single writer, and why nothing can interleave.** Every write method opens with `async with self._lock:` (`board_service.py:74`, `84`, `116`). Today the block still contains no real suspension point. `await self._save_card(...)` calls a coroutine with no `await` inside (`board_service.py:144-148`), and awaiting such a coroutine does not yield to the loop. So check, id, save and publish happen as one step on the one event loop even without the lock. The lock starts to matter as soon as a save really waits. The comment on `board_service.py:141-143` and the test `test_the_writer_lock_keeps_ids_consecutive_when_a_save_waits` (`server/tests/test_walkthrough_fixes.py:394`) cover that case: a service whose save yields gets consecutive ids with the lock, and repeated ids without it (`test_walkthrough_fixes.py:401`). One process and one worker (`__main__.py:40-46`) are still preconditions.

**How ids are allocated, and why they are never reused.** `_last_number` is set from every loaded card (`markdown_store.py:82`) and raised on every save (`markdown_store.py:59`). `next_card_id()` is `_last_number + 1` (`markdown_store.py:51-52`). It is called inside the lock, after the store checks, while the `Card` is built (`board_service.py:91`). Refused creates do not move the counter. The counter is derived from the files, so deleting the highest card file by hand lets its number come back (a known limit).

**How event ids stay ordered.** `EventIdGenerator` (`events.py:45-60`) formats `<13-digit ms>-<6-digit sequence>`. Fixed width makes string order match numeric order. If the clock stands still or goes back, it keeps the last millisecond and bumps the sequence. It is called only from `_publish` inside the lock, so id order, queue order and write order are the same.

**How an event reaches subscribers before the response.** `_publish` runs at `board_service.py:112` and `130`, inside the lock, before the service returns. By the time FastAPI sends the response, the event is in every matching queue. It is written to each socket on that stream's next loop turn, usually just after the response (decision 10 now says this). The stream subscribes in the route handler (`api.py:202`), before its headers are sent, so a client that has the headers is already subscribed.

**The slow-subscriber cap.** The queue holds at most 1000 events not yet taken by the stream (`events.py:87`). On overflow the hub unsubscribes and signals (`events.py:112-114`). The stream abandons its blocked write and aborts the connection (section 2.4). Publishing never waits, so the writer and other subscribers are unaffected. When probed with a 4 KB receive buffer, the stalled subscriber was dropped after about 3,000 creates, and the server's end of the connection was gone at once.

**The order of the request-safety checks.** Host 421, Origin 403 (POST), content type 415 (POST), declared length 413: `safety.py:63-80`. Counted length 413: `safety.py:82-95`. Each of these refusals drains the body first: `safety.py:113-141`. Then routing (404, 405; `redirect_slashes=False` at `api.py:137`), then the board and card dependencies (404), then body validation (400), then the domain (400).

**Where validation happens, and why nothing is written before it passes.** There are four places, and the first write comes after all of them:

1. `safety.py`: headers and size.
2. `requests.py` with `text.py`: characters, types, ranges, key sets, repeated keys (`api.py:92-99`). This runs before the service is called.
3. `board_service.py`: facts that need the store (board, card, dependencies), inside the lock.
4. `models.py` constructors: every field value, for every caller, including the loader.

The value rules live twice, in Pydantic types (`requests.py:12-19`) and in the domain checks (`models.py:28-94`, `171-207`), and both use `text.py`. The single-character sweep found no disagreement; section 5 has what is left.

**How the file format is produced and parsed.** It is written by `card_to_text` / `_join` (`frontmatter.py:25-51`, `106-114`) with `yaml.safe_dump(sort_keys=False, allow_unicode=True, default_flow_style=False, width=10**9)`. PyYAML quotes any string that would read back as another type. It is read by `_split` (`frontmatter.py:117-134`): the first line must be `---`, and the frontmatter ends at the next line that is exactly `---`. The body is the rest, minus one leading and one trailing `\n`, which exactly undoes `_join`. The typed readers then build the domain objects and refuse leftover keys. `test_every_field_at_its_limits_survives_a_reload` (`test_walkthrough_fixes.py:274`) checks the round trip.

**How storage is hidden, and what a second backend must implement.** `BoardService` depends only on `Store` (`store.py:14-33`). A second backend has to:

- implement the seven methods synchronously, or change the protocol and `_save_board`/`_save_card` to await it, at which point the lock does real work;
- return `list_cards` in ascending numeric order;
- make `save_*` durable before returning;
- keep `next_card_id()` one above the highest number ever saved, across restarts;
- build the domain dataclasses when reading, so stored data meets the same rules;
- raise `StoreError` on unusable data (anything else still exits 2, but with a less helpful message);
- add one entry to `BACKENDS` (`store.py:36`).

**What a rewrite in another language must preserve.** Everything in design decision 1. These parts are easy to miss when porting:

- 404 is decided before the body is parsed, and 413 before 404;
- `null` means absent only for declared optional keys;
- repeated JSON keys are refused;
- strict typing: `2.0` is refused for `impact`, while an integer `2` is accepted for `ai_budget_usd` and comes back as `2.0`;
- the `text.py` rules;
- the file layout of `_join` and the leniency of `_split`;
- dot-named entries are ignored;
- the counter derived from the files;
- the event queued before the response;
- the cap counted on events not yet written, with the connection closed promptly at the cap;
- refusals answered only after draining the body, within bounds;
- a comment line written immediately after the stream's response headers (`: connected`, `api.py:244`), which the `card-events` spec now requires ("Stream opens at once").

Two constructs here are specific to Python 3.14 and would not even import on 3.13: the bare `except A, B:` (`api.py:117`) and the run-time-undefined `Settings` annotation (`store.py:10-11`, `40`).

---

## 5. Where to be sceptical

### 5.1 What became of the first version's points

Each earlier point was re-run the same way as before where that was possible.

| # | Earlier point | Status | How checked |
| --- | --- | --- | --- |
| 1 | Unknown key accepted when `null` | **Fixed** | Probed again: `"lanes": null` on a board create, `"lane": null` on a card create and `"foo": null` on a move all answer 400 `"<key> is not allowed"`. |
| 2 | Dropped subscriber's connection never closed | **Fixed, with a fallback that brings the old behaviour back** | Probed again on a real server: the server's end of the stalled connection was gone at once after the drop. With the abort switched off (the fallback), it was still `ESTABLISHED` after 5 seconds, as before. See 5.2, items 1 and 2. |
| 3 | No test pinned the lock | **Fixed in the tests; production unchanged** | `test_walkthrough_fixes.py:394` and `401` fail in the right direction. The production save still never yields (see section 4). |
| 4 | Service trusted its caller | **Fixed** | Probed again: a multi-line title and the lane `done` sent directly to the service are refused with `InvalidError`, nothing is written, and the directory reloads. The one later gap (5.2, item 4) is fixed too. |
| 5 | Hidden folders stop the start | **Fixed for dot-names; the rest unchanged by design** | Probed with the real command: `boards/.obsidian/` and `boards/.trash/` no longer stop it. Still exit 2: a non-dot folder such as `boards/attachments/`, a stray note `cards/Untitled.md`, and an unquoted `created: 2026-11-27T18:02:11Z`. Hand edits are slice 4. |
| 6 | "Queued" read as "delivered" before the response | **Clarified** | Decision 10 now states it. |
| 7 | Design and code disagreed on layering, Pydantic in storage, 404 wording, stale queue text | **Fixed** | Decision 5 lists the real import order; a test checks the lower modules import without Pydantic, FastAPI or Starlette; 404 says `not found`; the queue text says 1000. |
| 8 | Two lists of storage names | **Fixed** | `BACKENDS` is the only list (`store.py:36`), and any start-up failure of a backend exits 2 with one line. |
| 9 | Permissive edges | **Mostly fixed** | Probed: `duty: ` (with a space), a whitespace-only actor and a repeated key are all 400. An integer budget still comes back as `2.0` (decision 23, intended). |
| 10 | Behaviour inherited from libraries | **Still true, and now larger** | Decision 23 lists it, and it now includes Uvicorn internals (5.2, item 1). |

### 5.2 Looking again at the current code

These are the second version's points. Each one now starts with its status after the last round of fixes. Fixed items were checked by running them the same way as before. Where an item is marked **known limit, accepted**, the owner accepted it for this slice when he accepted the slice.

1. **The abort depends on a private detail of Uvicorn, and the fallback is silent.**

   *Status: partly fixed.* The fallback is no longer silent. The first stream served without a working abort logs one warning (`_warn_once_if_no_abort`, `server/src/kaban/api.py:275-284`), and `test_a_stream_without_a_working_abort_warns_once` (`server/tests/test_walkthrough_fixes.py:446`) checks it. Probed with the abort removed: exactly one warning for two stalled streams, and both connections stayed open, as the warning says. The dependence on Uvicorn's internals itself is a **known limit, accepted**. The original text follows.

    `_offer_abort` (`server/src/kaban/safety.py:98-110`) finds the connection through `receive.__self__.transport`. That is the bound method's owner, an internal Uvicorn object, not part of ASGI. If a Uvicorn upgrade renames it, wraps `receive`, or runs a different protocol class, the lookup quietly finds nothing, and the stream falls back to returning mid-response. That brings back exactly the first defect: probed with the abort removed, the stalled connection stayed `ESTABLISHED` after 5 seconds. Nothing logs that the abort is missing.

   The only guard is the real-socket test (`server/tests/test_stream.py:213-288`), which uses `lsof` (`test_stream.py:193-199`). It is well built: it first asserts the connection is visible (`test_stream.py:234`), so it cannot pass vacuously, and it errors if `lsof` is missing. But it is the only test that runs the abort path. Every `TestClient` test runs the fallback, because the test client's `receive` has no transport. If you upgrade Uvicorn, run that test on purpose. A one-line warning at start-up when the abort cannot be found would make the fallback visible.

2. **Every drop logs an ERROR, and no stream ever completes its response.**

   *Status: fixed for the log; the cut-off last message is unchanged.* After the abort, the stream now waits up to one second for Uvicorn to see the disconnect before returning (`api.py:251-253`). The real-socket test fails if any record at ERROR level is logged (`server/tests/test_stream.py:285`). Probed: two stalled subscribers dropped with the abort in place gave no ERROR lines. In the fallback (no abort) Uvicorn still logs one ERROR per drop, next to the new warning. Both stalled clients' last bytes still ended mid-message. The original text follows.

   `EventStream` never sends the final `more_body: False` message. On a drop, the abort is asynchronous (the transport closes on the next loop turn), so Uvicorn sees the app return before it sees the disconnect, and it logs `ERROR ASGI callable returned without completing response.` Probed: one such line per drop, and none on a normal client disconnect or at shutdown. It is harmless, but an operator reading the log after a busy day will see ERROR lines that are expected behaviour.

   Also, the abort can cut the last message short. Probed: the stalled client's final bytes did not end with the blank line that completes an SSE message. Standard SSE parsers discard an incomplete message. A hand-written line reader that parses every `data:` line it sees could choke on half a JSON object.

3. **The drain is bounded for refusals, but the accepted path is not bounded at all, and the drain changes what clients upload.**

   *Status: unchanged.* The two open points here, no time limit on an accepted request body that stalls and bodies over the 4 MiB drain bound, are **known limits, accepted**. The upload cost for `Expect: 100-continue` clients is a cost, not a defect. The code involved (`safety.py`) did not change in the last round.

   - Probed: a POST with good headers, `Content-Length: 100` and only one byte of body got no answer for 6 seconds, and the connection stays open indefinitely. `_read_body` (`safety.py:82-95`) has no timeout, and Uvicorn has none for a request body. The same request with `Content-Type: text/plain` was answered 415 after exactly 2.0 seconds. So the slow-client bound applies to refused requests and not to accepted ones. This was already true before the fix and matters little on loopback, but the drain's bounds make the guard look more bounded than it is.
   - Draining calls `receive()`, and for a client that sent `Expect: 100-continue`, Uvicorn then sends `100 Continue`. curl sends that header for bodies over 1 MiB. Probed: a 10 MiB `curl --data-binary` with the wrong content type uploaded about 5 MB before getting its 415, and the same to a JSON endpoint uploaded about 5 MB before its 413. Answering at once would have spared that upload. Decision 19 says the old early answer "only ever saved the time to read a body that is now discarded anyway", which is not true for such clients. It is a cost, not a defect: replies still arrived every time.
   - Above the 4 MiB bound, the refusal goes out with `Connection: close` while the client may still be sending, which is the original reset risk. I could not reproduce a lost reply: 20 of 20 attempts each with 3 MiB declared, 8 MiB declared and 8 MiB chunked, using a client that finishes sending before it reads. The design's 5% came from a different, browser-style client, which I did not have. Treat bodies over 4 MiB as unverified rather than safe.
   - Each refused request can occupy a task for up to 2 seconds, and nothing limits concurrent connections. That is acceptable for a loopback-only server, but worth knowing before any change that widens the bind address.

4. **Suspected defect (minor, confirmed): a huge integer budget escapes the domain's error type.**

   *Status: fixed in both places.* `_check_budget` (`server/src/kaban/models.py:54-65`, called on `models.py:194`) converts to float first and turns `OverflowError` into `InvalidValue("ai_budget_usd is too large")`. `_optional_number` (`server/src/kaban/frontmatter.py:163-172`) turns it into a `FileFormatError`, which `_read` prefixes with the path. Tests: `test_walkthrough_fixes.py:410`, `426` and `437`. Probed again the same way: the direct service call now raises `InvalidError: ai_budget_usd is too large`, and the 401-digit file gives `FileFormatError` with the file's path and `ai_budget_usd is too large`. The original text follows, with its line references as they were before the fix.

   `Card.__post_init__` checked the budget with `math.isfinite(budget)` (then `models.py:184`). For an `int` larger than about 1e308 that call raises `OverflowError`, not `InvalidValue`, so `_build` (`board_service.py:133-139`) does not turn it into `InvalidError`. Probed: `service.create_card("alpha", NewCard(title="A", ai_budget_usd=10**400), "me")` raised `OverflowError: int too large to convert to float`. Nothing was written, because the error comes before the save. Over HTTP this cannot happen: `requests.py` refuses the same value with 400 (probed). A future MCP caller would get a 500-style "internal error" instead of a 400.

   The loader has the same gap. A hand-edited card file with `ai_budget_usd:` followed by a 401-digit integer made `frontmatter._optional_number` (then `frontmatter.py:169`) raise `OverflowError`. It escapes `_read` (`markdown_store.py:90-97`) and reaches the generic catch in `__main__.py:35-36`. Probed: the server exits 2 with `cannot start the markdown storage: OverflowError('int too large to convert to float')`, without naming the file, unlike every other bad file. Fix: catch `OverflowError` in both places, or compare without converting to float.

5. **Validation lives in two places. They agree today, and only a sweep shows it.**

   *Status: fixed.* `server/tests/test_layers_agree.py` now compares the layers. It sends about 15,000 sample characters through both, chosen around the risky ranges (controls, separators, the surrogates, the noncharacters, emoji) plus a stride through the rest (`test_layers_agree.py:21-29`), and also compares the type, score, budget, board-key and repeated-dependency rules (`test_layers_agree.py:96-154`). It passes. My earlier full sweep of all code points also found no disagreement. The original text follows.

   The value rules exist as Pydantic types (`requests.py:12-19`) and as domain checks (`models.py:28-94`, `171-207`). Both call `text.py`, but the `type` rule is written twice in different languages: a Rust-regex `[^\s]` in `requests.py:17` and Python's `str.isspace()` in `models.py:92`. I put every one of the 1,114,112 code points through both layers for `type` (`"duty:a" + c`), `title`, `goal` and `body`, and found no disagreement. That holds because the characters on which `\s` and `isspace()` differ (U+001C to U+001F) are control characters that both layers refuse for another reason. No test in the suite compares the two layers, so a later edit to one rule can split them. If they do split, the failure is safe: the domain refuses, the client gets a 400 with the domain's wording, and nothing is written. The risk is confusing messages, not bad data. The duplicate-dependency rule is checked three times (request, service, domain), which is harmless.

6. **The lock is tested, but production still never uses it.**

   *Status: unchanged; **known limit, accepted**.* The production save never yields.

   The new test (`test_walkthrough_fixes.py:368-404`) overrides `_save_card` with `await asyncio.sleep(0)`. The real `_save_card` (`board_service.py:147-148`) and the `Store` protocol (`store.py:14-33`) stay synchronous, so "a store which waits can be used inside the writer lock" (the comment on `board_service.py:141-143`) needs a protocol change first. The guarantee is now proven for the case it is meant for, and the test will catch a regression. Just do not read the `async def` saves as an async store interface; they are not one.

7. **The hand-written stream is careful, but it is the most intricate code in the slice.**

   *Status: unchanged, apart from the shutdown test.* The last round added a post-abort wait (item 2) and a new real-process test: SIGTERM with two stream readers and a writer running must exit within 6 seconds (`server/tests/test_main.py:122`; the implementer measured about 2.2 s). No dedicated test yet disconnects a client while a write is blocked.

   `EventStream` (`api.py:208-316`) creates a `queue.get()` task and a write task for every message and races each against two watchers. Its correctness rests on three facts I checked by reading rather than by a dedicated test:
   - `asyncio.Queue.get` is safe to cancel without losing an item (`api.py:269`);
   - cancelling a Uvicorn `send` that is waiting for drain leaves the transport usable, or it is about to be aborted anyway (`api.py:305`);
   - `_wait_for_disconnect` (`api.py:309-311`) first sees the request message replayed by the guard and then blocks, rather than spinning.

   The existing tests cover the observable outcomes: framing, timing, two subscribers, disconnect cleanup and the drop. If you want one more, a test that disconnects a client exactly while a write is blocked would exercise the least-covered branch.

8. **Start-up still refuses anything in `boards/` that is not a dot-name and not ours.**

   *Status: unchanged; **known limit, accepted**.* Hand edits and foreign files are slice 4.

   Probed (5.1, row 5): a folder `boards/attachments/` or a note `boards/alpha/cards/Untitled.md` makes the server exit 2. This is consistent with decision 15, but these are the two most likely things an Obsidian user creates by accident. The rule is now "ignore dot-names, refuse everything else". Keep that in mind when deciding where a vault may point.

9. **Small edges that remain.**

   *Status: unchanged.*

   These are consistent with the spec, but worth knowing:
   - an integer budget is returned as a float (`2` → `2.0`), and a direct service call with an integer budget above 2**53 would be stored as an integer and reloaded as a rounded float;
   - the Origin and Host patterns accept any five-digit port, including `99999`;
   - the 6-digit event sequence would overflow its width only after a million events within one stuck millisecond.

---

## 6. A 20-minute reading path

| # | Read | Lines | Minutes | Why |
| --- | --- | --- | --- | --- |
| 1 | `server/src/kaban/board_service.py` | 73-169 | 3 | Every write: lock, store checks, domain build, save, publish. |
| 2 | `server/src/kaban/models.py` | 28-94, 120-207 | 3 | The domain rules every caller and the loader go through. |
| 3 | `server/src/kaban/api.py` | 92-122, 142-202 | 3 | Repeated keys, body read after the 404 dependencies, the routes. |
| 4 | `server/src/kaban/requests.py` | 12-45 | 1 | The HTTP-side field policy and the `null` rule. |
| 5 | `server/src/kaban/safety.py` | 46-153 | 4 | Check order, body read and replay, the abort lookup, the drain. |
| 6 | `server/src/kaban/api.py` | 208-311 | 3 | The hand-written stream: watchers, cancellable writes, the abort and its warning. |
| 7 | `server/src/kaban/events.py` | 53-60, 85-114 | 1 | Event ids and the capped fan-out. |
| 8 | `server/src/kaban/markdown_store.py` | 54-87 | 1 | Write then remember, the counter, the loader and dot-names. |
| 9 | `server/tests/test_stream.py` | 193-288 | 1 | The real-socket test that guards the abort. |

Total: 20 minutes. Skip `text.py`, `frontmatter.py`, `store.py`, `config.py`, `__main__.py` and `lanes.py` unless something above sends you there. `text.py:9-30` (one minute) is the first to add if you have time.

---

## 7. How the tests are organised

`server/tests/` holds 448 tests, all passing at the time of writing, with ruff (lint and format) and `mypy --strict` clean. Most files test one module: `test_models.py`, `test_requests.py`, `test_frontmatter.py`, `test_markdown_store.py`, `test_events.py`, `test_board_service.py`, `test_safety.py`, `test_config.py`. Six are organised differently:

- `test_api.py` drives the whole app in process through FastAPI's `TestClient` (fixture in `conftest.py`, helpers such as `snapshot()` of every file's bytes in `helpers.py`). Most "changes nothing" claims compare snapshots before and after. Under `TestClient` the stream runs the no-abort fallback.
- `test_stream.py` starts the real app under Uvicorn in a thread on a random port (`test_stream.py:29-53`), for streaming timing, socket backpressure and the abort.
- `test_main.py` runs the `kaban` command as a subprocess: exit status 2 on bad configuration or files, SIGTERM (including with two stream readers connected, `test_main.py:122`), the default `./data`.
- `test_spec_gaps.py` holds a test for each scenario added to the specs after the first build.
- `test_walkthrough_fixes.py` holds the tests for the fixes that followed the earlier versions of this guide:
  - unknown `null` keys (`:40-64`);
  - dot-named entries (`:67-110`);
  - actor, duty name and repeated-key rules (`:116-172`);
  - the service driven directly with bad values, plus a reload (`:178-305`);
  - imports without Pydantic, FastAPI or Starlette (`:311`);
  - the storage-name table (`:329-349`);
  - the writer lock with a yielding save (`:355-404`);
  - the huge-budget refusals (`:410-444`);
  - the warning when no abort is available (`:446`).
- `test_layers_agree.py` compares the request models with the domain rules on about 15,000 sample characters and on the type, score, budget, key and dependency rules.

The tests are the builder's own. The black-box checks written from the scenarios live outside `server/`, and their results are in [evidence.md](evidence.md).

The three files that best show the behaviour:

1. **`server/tests/test_api.py`**: the API contract as a client sees it, including restart (`test_api.py:348`) and error messages that name the field, not the library (`test_api.py:544`).
2. **`server/tests/test_stream.py`**: everything about events that needs a real connection, especially `test_subscriber_that_stops_reading_is_dropped_and_others_are_not` (`test_stream.py:213`).
3. **`server/tests/test_safety.py`**: the guard, including the full order of refusals (`test_safety.py:84`), chunked and endless bodies (`test_safety.py:131`, `140`), and the drain before every refusal (`test_safety.py:287`).
