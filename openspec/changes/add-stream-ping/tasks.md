# Tasks

The black-box checks are written by a separate verifier from the delta specs. The builder does not write or edit them. Each group's quality gate is the one its project documents in `README.md` (listed in design decision 6), all commands exiting 0.

## 1. Server: the ping

- [x] 1.1 Add `_ping_message(now)` beside `_sse_message` in `server/src/kaban/api.py`, producing `event: stream.ping`, one `data:` line with `{"kind":"stream.ping","at":"<timestamp>"}` and no `id:` line; verify a unit test of the exact text for a fixed time
- [x] 1.2 Replace the idle keep-alive in `EventStream._next_chunk` with a fixed 5-second ping schedule from the headers (deadline checked before taking from the queue, advanced by whole steps), and rename `keepalive_seconds` to `ping_seconds` with `PING_SECONDS = 5.0`; verify real-socket tests in `test_stream.py`, with `ping_seconds` shortened, for: the first ping after one interval and never before `: connected`; pings at the interval on an idle stream; pings while events are sent faster than the interval; pings on a `?board=` stream; no `: keep-alive` line
- [x] 1.3 Verify with real-socket tests that pings leave events alone: events keep their ids and order between pings, exactly the card events carry an `id:` line, a subscriber that stops reading is still dropped and closed within the cap's bound, and a client that disconnects ends the loop
- [x] 1.4 Run the server quality gate from `server/`; verify all four commands exit 0
- [x] 1.5 Pin the production period: a test that the default ping period is 5 seconds, and the server test helpers default to it

## 2. Command-line client: confirm the ping is skipped

- [x] 2.1 Add a unit test feeding `parse_events` a `stream.ping` message (with its data) between two `card.moved` messages, with no code change; verify it yields exactly the two moves, then run the client quality gate from `cli/` and verify all four commands exit 0

## 3. Web: a silent stream counts as lost

- [x] 3.1 Move the body of `onerror` in `web/src/live/stream.ts` into one `lost()` function used by every cause of a loss; verify the existing `stream.test.ts` and `live.test.tsx` pass unchanged
- [x] 3.2 Add the `stream.ping` listener, `noteMessage()` called by every listener and by `onopen`, and the silence check (`SILENCE_LIMIT_MS = 15_000`) on the existing 5-second interval after the sleep check, only while visible and `live`; verify `stream.test.ts` cases with a fake source and clock: pings every 5 s keep it live for 60 s; 15 s without a message after a ping makes it lost between 15 and 20 s and closes the source; a `card.moved` message counts as activity; a malformed ping counts as activity; a silent hidden page stays live and opens nothing; becoming visible reopens; a clock jump after sleep reopens once without showing a loss
- [x] 3.3 Verify in `live.test.tsx` that a silent stream shows `Reconnecting`, the banner with `Retry now`, the status entry containing `connection`, disabled move controls and no composer on `New card`, then reconnects by itself after the first retry delay and re-reads the board's cards
- [x] 3.4 Run the web quality gate from `web/` (`npm run check`); verify every command exits 0
- [x] 3.5 Arm the silence rule per connection by its first `stream.ping` (an older server sends none, so silence never counts there); verify `stream.test.ts` cases: no ping means live through a minute of silence, one ping then silence is lost at 15 to 20 s, unarmed again after a reconnect

## 4. Documentation and integration

- [x] 4.1 Update `README.md`: the stream sends a `stream.ping` message every 5 seconds without an id, clients that do not know it ignore it, and the web board treats 15 seconds without any message as a lost connection; verify the text matches the delta specs
- [x] 4.2 Start the server, read the stream with `curl -N localhost:4100/api/v1/events/stream` for 20 seconds while creating one card; verify three or four pings without `id:` lines and one `card.moved` event with its id
- [x] 4.3 Serve the built app with `KABAN_WEB_DIR=web/dist`, open a board, and stop the server's process with `SIGSTOP` (so the connection stays open but silent), then `SIGCONT` after 25 seconds; verify the indicator shows `Reconnecting` within 20 seconds of the stop and `Live` again within 15 seconds of the resume, with no reload
- [x] 4.4 Merge `main` (actor identity, workflow lanes, workflow commands): the ping kept on the stream as identity left it (no token on the stream), the page's look at the clock made every second so a silent stream is lost within 16 seconds of its last message, the API snapshots checked unchanged; verify the three quality gates pass on the merged tree

## Workflow follow-up

- Hand the running server and the built app to the verifier's black-box checks.
- Archive the change once the owner has accepted the checks' results.
