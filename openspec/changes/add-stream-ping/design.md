# Design

## Context

See `proposal.md` for why and what, and the two delta specs for behaviour.

- **Server.** `EventStream` in `server/src/kaban/api.py` writes the stream by hand. It sends `: connected` at once, then loops in `_next_chunk`: it waits for the subscriber's queue, the drop signal or the client's disconnect, with a timeout of `KEEPALIVE_SECONDS` (15). On timeout it writes `: keep-alive`. Writes go through `_write`, which gives up when the subscriber is dropped or leaves (the slow-subscriber cap, first design, decisions 10 and 12).
- **Web.** `web/src/live/stream.ts` wraps the browser's `EventSource`. It listens for `card.moved` only, sets `live` on `onopen`, and on `onerror` closes the source, sets `lost` (with `lostAt`) and schedules a retry from `RETRY_DELAYS_S` (1, 2, 4, 8, 10 seconds). A 5-second interval (`WAKE_CHECK_MS`) already looks for timer gaps of more than 20 seconds (sleep) while the page is visible, and reopens a `Live` stream when it finds one. `useLive.ts` feeds the clock and the visibility into it.
- **Clients that read the stream today:** the command-line client (`cli/src/kaban_client/stream.py` skips every message whose type is not `card.moved` or `card.updated`, and treats a socket read timeout as a lost stream) and the macOS app (`kaban-mac`, change `add-waiting-badge-and-board-window`: its parser ignores other event types; its stream session's idle timer is one day).
- **Changes in flight on the same ground:** `add-web-card-panel` adds a `card.updated` listener to the page, `add-card-comments` a `card.commented` listener, and `add-board-workflows` a `workflow.replaced` event. None of them edits the stream's keep-alive or the page's loss rules.

## Goals / Non-Goals

**Goals:**

- A dead stream that does not close is noticed by the page within half a minute and handled exactly like any other loss.
- Pings never disturb a client that does not know them, and never touch event ids, order, delivery or the slow-subscriber cap.

**Non-Goals:**

- Replaying missed events; a stream that resumes from `Last-Event-ID`.
- The command-line client or the macOS app using the ping to notice a dead stream sooner. Both have their own rules (the client's read timeout, the app's five-minute re-read) and nothing in them changes.
- A ping interval set by the client or by configuration.

## Decisions

### 1. The contract: a named message, every 5 seconds, without an id

The ping is an SSE message of event type `stream.ping` with data `{"kind":"stream.ping","at":"<timestamp>"}` and no `id:` line.

- **Named, not a comment:** the browser's `EventSource` delivers named messages to `addEventListener(type)` and never exposes comment lines. That is the whole reason for the change.
- **Not the default type:** a message without an `event:` line has type `message` and reaches every `onmessage` handler. A client written against "card events arrive as `message`" would then take it for an event. A named type reaches only listeners that ask for it.
- **No `id:` line:** under the SSE rules a message without an `id` field leaves the client's last event id as it was, so a client that keeps `Last-Event-ID` for later is never moved off the last real event. It also keeps the ping out of the event id sequence, which `Event ids and order` defines for card events only.
- **`kind` in the data:** for a client that dispatches on `data.kind` rather than the event type. `at` is the server's time in the one timestamp form the API uses, so a person reading the raw stream sees it is alive and when.
- **5 seconds, fixed schedule:** the first ping 5 seconds after the headers, then every 5 seconds measured from that schedule, not from the last write. A busy stream gets pings too; this keeps the rule one sentence long and lets the page's rule be "15 seconds without any message", whatever the traffic.

Rejected:

- `ping` as the type: shorter, but `stream.` makes plain that it is about the connection, beside `card.*` and `workflow.*`.
- Pinging only when idle (the old keep-alive rule, with a shorter timeout): saves a few bytes on a busy stream, but the page would then need "a ping or an event within 15 seconds", which is the same rule stated with more cases and tested with more scenarios.
- An `id` on the ping: either a second id sequence or gaps in the card one; both break promises other clients rely on.

These are part of the contract for a rewrite (first design, decision 1): the type, the data keys, the missing id and the 5-second schedule.

### 2. Server: the ping replaces the idle keep-alive comment

`EventStream` keeps a monotonic deadline for the next ping, set to 5 seconds after the headers. `_next_chunk` waits for the queue, the drop signal or the disconnect with a timeout of "time left until the deadline". On a queued event it returns the event; when the deadline has passed (checked first, before taking from the queue, so a steady flow of events cannot starve the ping), it returns the ping message and moves the deadline on by 5 seconds (by whole steps, so a stalled loop does not send a burst).

- `create_app(..., keepalive_seconds=...)` becomes `ping_seconds` (default `PING_SECONDS = 5.0`), so tests can shorten it as they do today. The ping text is built by a small function `_ping_message(now)` beside `_sse_message`, with the clock injected (`utc_now` and `format_timestamp` from `models.py`).
- The ping is written through `_write` like any chunk, so a subscriber that stops reading is still dropped by the hub and closed (the ping never enters the subscriber's queue, so it cannot count towards the 1000).
- `: connected` stays the first write, before any ping, so "Stream opens at once" is unchanged. `: keep-alive` is no longer sent: the ping carries bytes more often.

Rejected: a separate task per connection that writes pings. Two writers on one ASGI `send` would need their own lock, and the drop/disconnect handling in `_write` already lives in the one loop.

### 3. Web: one "last message" time, judged once a second

In `stream.ts`:

- `open()` adds a listener for `stream.ping` next to `card.moved`. Every listener the module adds (today `card.moved` and `stream.ping`; later `card.updated`, `card.commented`) first calls `noteMessage()`, which sets `lastMessageAt = deps.now()`. `onopen` sets it too, so a stream that opens and then says nothing counts from its open.
- The `watch` interval runs every second (`LOOK_EVERY_MS`; it was `WAKE_CHECK_MS`, 5 seconds, until the lost state got its bounds of 21 and 22 seconds: a 5-second look could notice a 15-second silence only at 20 seconds, which left one second of margin). It runs its sleep check first, unchanged (the gap that means a sleep is still 20 seconds). Then, if the page is visible, the connection is `live`, and `now - lastMessageAt >= SILENCE_LIMIT_MS` (15,000), it calls the same `lost()` path as `onerror`: close the source, set `lost` with `lostAt = now`, schedule the retry, check the board. `onerror`'s body moves into that function, so the two causes of a loss cannot drift apart.
- Order matters on a clock jump after sleep: the sleep check reopens the stream (which resets `lastMessageAt` on open), so the silence check does not also fire for the same gap.
- Hidden page: no silence judgement (the `isVisible()` guard). On becoming visible, the standing `onVisibility` handler reopens a `Live` stream, which also resets `lastMessageAt`.
- `parseEvent` is not used for pings: the page only needs to know a message arrived, not what it says. A malformed ping still counts as activity, because it proves bytes are flowing.

`useLive.ts`, the banner, the indicator and the announcements need no change: they already follow `ConnectionInfo`.

Rejected:

- A `setTimeout` reset on every message: exact to the millisecond, but a second timer beside the interval, and its throttling in hidden pages would need the same guard. The 5-second granularity is inside the 20-second bound.
- Closing and reopening at once, without showing the loss: the user would never learn the board was stale, and the catch-up read is the same either way.

### 4. Command-line client: nothing to change

`parse_events` yields only `card.moved` and `card.updated` messages and skips all others before parsing their data, so a ping is never parsed or printed (`cli-events`, "Watch events": nothing for a message of any other event type). `card wait` reads through the same parser, and its time limit is on the clock ("The time limit is on the clock"). Its read timeout counts bytes, so pings, like comments, keep it from declaring a quiet stream lost. One unit test is added to make the ping explicit; no code changes.

### 5. macOS app: nothing to change

Its `SSEParser` ignores other event types without losing the connection (its `server-connection` spec), and its stream session's idle timer is one day long, so neither the dropped `: keep-alive` comment nor the new ping changes its behaviour. Using the ping there to notice a dead stream sooner would be a change in that repository; it is not needed for this one.

### 6. Quality gates

- Server, from `server/`: `uv run ruff format --check .`, `uv run ruff check .`, `uv run mypy`, `uv run pytest`.
- Web, from `web/`: `npm ci`, `npm run typecheck`, `npm run lint`, `npm run format:check`, `npm test`, `npm run build` (or `npm run check`, which also runs `npm run check:contrast`).
- Command-line client, from `cli/`: `uv run ruff format --check .`, `uv run ruff check .`, `uv run mypy`, `uv run pytest`.
- No dependency changes anywhere; the OpenAPI document does not change, so neither snapshot needs refreshing.

### 7. Deliberately simple

- One interval, fixed, not configurable from outside.
- The page treats a silent stream exactly as an error: no new state, label or message.
- No server-side detection of dead clients beyond what exists (a write that fails, or the slow-subscriber cap).

## Risks / Trade-offs

- [A server so busy that a ping is delayed past 15 seconds makes the page reconnect needlessly] → the bound has three pings of margin, and a needless reconnect only costs a re-read, which the page already handles.
- [A check that counted `: keep-alive` comments, not only the opening one, fails] → no standing scenario does; "Live stream" says comment lines MAY be sent, not that they are.
- [About 60 bytes every 5 seconds per open stream] → negligible on loopback.
- [Changes in flight add listeners that forget `noteMessage()`] → only a missed counting, never a false "live": the ping alone keeps the stream judged alive. The design note in `stream.ts` says every listener counts.
- [A relay that buffers instead of forwarding] → it would look silent to the page, which is the correct reading for the user: the board is not following.

## Migration Plan

- No data or API migration. Deploy the server and the web build in either order: an old page ignores pings (it does not listen for them); a new page against an old server receives no pings, and because the page judges silence only on a connection that has already delivered a ping (requirement "A server that sends no pings is not judged by silence", added after the code review), it behaves there exactly as before this change.
- Rollback: either part can be rolled back on its own.
