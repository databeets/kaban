# Proposal

## Why

The event stream can stay quiet for long stretches. The server writes a comment line now and then to keep the connection open, but a page that reads the stream through the browser's own event-stream reader is never told about comment lines. So the web board cannot tell a quiet stream from a dead one: when the connection dies without closing (a proxy or a network path that stops forwarding, a server that hangs), the board goes on showing `Live` and silently stops following the board.

The owner's card: "The server sends keep-alive comments, but a browser page cannot see them. A small named event fixes it."

The change is done when, from outside:

- every open stream receives a small named `stream.ping` message every 5 seconds, quiet or busy, filtered or not;
- the ping carries no event id and never changes the ids or the order of card events;
- clients that do not know it are unaffected: the command-line client prints nothing for it, and `card wait` behaves as before;
- a page whose stream silently dies shows the lost state within 20 seconds of the last message, closes that connection, reconnects and catches up as it does today after a loss.

## What Changes

- **A ping message on every stream.**
  - Each open `GET /api/v1/events/stream` connection, with or without `?board=`, receives a message of event type `stream.ping` 5 seconds after it opens and every 5 seconds after that, also while card events are being sent.
  - Its data is the JSON object `{"kind": "stream.ping", "at": "<the server's time>"}`, `at` in the timestamp form of the `cards` spec. It has no SSE `id` field.
  - It is not a card event: it takes no event id, is not counted among events, and never changes their ids or order. It is never sent before the opening comment line, so "Stream opens at once" stays true.
  - The idle keep-alive comment line, sent today after 15 seconds without a write, is no longer needed: every stream now carries bytes at least every 5 seconds. Comment lines stay allowed, as the "Live stream" requirement already says.
- **The web board notices a silent stream.** While the page is visible and the indicator shows `Live`, when 15 seconds pass without any message on the stream (a ping or any event the page listens for), the page treats the stream as lost:
  - it closes that connection;
  - it shows exactly what it shows today for a lost stream (indicator, banner, announcements, writes disabled);
  - it reconnects by itself and catches up as it does today.
  - The check runs on the page's existing 5-second timer, so the loss shows between 15 and 20 seconds after the last message.
  - A hidden page does not judge silence: becoming visible already opens a fresh stream (standing requirement "Fresh stream after sleep or return").
- **The command-line client needs no change.** Its specs already say `watch` prints nothing for a message of another event type, and `card wait` acts on `card.moved` only, with its time limit unaffected by other messages. No requirement is added for it; a unit test confirms it.
- **The macOS app needs no change.** Its reader ignores other event types without losing the connection, and its idle timer does not depend on the server's comment lines.

Not in this change: replay of missed events, a ping interval chosen by the client, using the ping's `at` for clock checks, and the macOS app or the command-line client using the ping to detect a dead stream sooner.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `card-events`: added requirements "Stream ping", "Ping message" and "Pings are not events". No standing requirement changes: the ping is not an event, so "Live stream", "Event ids and order" and "Stream opens at once" stay true as written.
- `web-live-updates`: added requirements "Silent stream counts as lost" and "Hidden page does not judge silence". The standing requirements on the lost state, reconnecting and catching up apply unchanged to a stream lost this way.

## Impact

- **Server:** the stream writer in `server/src/kaban/api.py` sends the ping on a fixed 5-second schedule per connection instead of the idle keep-alive comment. No new endpoint, no change to the OpenAPI document, no new dependency.
- **Web:** `web/src/live/stream.ts` listens for `stream.ping`, records when the last message of any listened-for type arrived, and treats 15 seconds of silence as a loss on its existing 5-second timer. Changes in flight that add listeners (`add-web-card-panel` for `card.updated`, `add-card-comments` for `card.commented`) must count their messages as activity too; the requirement says "any message the page listens for", so they fit without change.
- **Command-line client:** no change; one unit test that a `stream.ping` message is skipped.
- **macOS app:** no change (see design, decision 5).
- **Black-box checks:** a check that counted the stream's comment lines over time, rather than the one opening comment, would see fewer of them. No standing scenario does that.

## Remaining assumptions

Decided while writing, in the owner's place (per-change approval is suspended; he reviews at the end).

1. The event type is `stream.ping`, dotted like the card kinds, so it reads as "about the stream" and cannot be taken for a card event. `ping` alone was the other candidate; the prefix leaves room for other stream messages without a clash.
2. The data has exactly `kind` and `at`. `kind` repeats the event type, so a client that dispatches on `data.kind` instead of the SSE event type also sees it is not a card event. `at` is whole seconds, in the same form as every other timestamp.
3. The interval is 5 seconds on a fixed schedule from the moment the stream opens, also while events flow, as the request asked for a fixed interval. Sending pings only when idle would save a few bytes on busy streams and make the rule harder to state and test.
4. The page counts 15 seconds of silence (three missed pings) as a loss and checks on its existing 5-second timer, so a loss shows 15 to 20 seconds after the last message: inside the half minute asked for, and with margin against a ping delayed by a busy server.
5. The page judges silence only while it is visible and its indicator shows `Live`. A hidden page's timers are throttled by the browser, and returning to the page already opens a fresh stream.
6. A stream lost through silence is handled exactly like one lost through an error: same indicator timing (`Reconnecting`, then `Offline` 10 seconds after the loss is noticed), same retry delays, same catch-up read. The loss counts from when it is noticed, not from the last message.
7. The idle keep-alive comment is dropped, not kept beside the ping. The ping carries bytes more often, and no client depends on comment lines after the opening one (the macOS app's idle timer is one day long and ignores unknown event types).
8. No requirement is added for the command-line client; its standing specs already cover an unknown event type, and its standing scenario "Nothing printed while idle" (20 seconds against a real server) now exercises the ping too.
