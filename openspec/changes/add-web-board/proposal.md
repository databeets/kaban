# Proposal

## Why

The backend's first slice (`add-card-store-and-move-events`) gives Kaban boards, cards, moves and a live event stream, but the only way to see or move a card is `curl`. The owner wants a board he works on directly: "i want frontend to be like trello (moving sticky notes between lanes) but also we should make it informationally dense". It will later also run in a WebView inside a macOS app, so it must work with no network beyond the Kaban server.

The slice is done when, in a browser pointed at the app and a running Kaban server, one can create or choose a board; see the six lanes and the Archive rail with their cards, densely; see which Implement cards are blocked by their dependencies and by what; add a card with its key fields; drag a card to another lane (or move it with the keyboard), confirming moves out of the two approval gates; see moves and new cards made elsewhere appear without reloading; and see at all times whether the live connection is up, with writes disabled while it is not. Every refusal and outage must leave the page showing what the server actually holds.

## What Changes

- A new single-page web app in `web/`, beside `server/`, with its own toolchain (see `design.md`). It talks only to the Kaban API at `/api/v1` on its own loopback address, sends every write as JSON, loads nothing from anywhere else, and runs under the strict content security policy that `add-web-app-serving` sends (no inline scripts or styles, no `eval`, no native form submission).
- Boards: a board switcher in the top bar showing up to three boards (the current one and the most recently opened) one click away, with every other board and `New board` behind `More`; the current board in the address (`/boards/<key>`); the last board used opened at `/`; a "not found" view; and a create-board form, which is also what an empty server shows.
- The board view: lanes Inbox, Propose, Approve, Implement, Verify and Needs input side by side, then Archive as a thin rail that opens; each with its name and count. When part of the board is off screen (a narrow window or the WebView), a lane navigator with counts brings any lane into view. Cards are ordered by id, oldest first. Each card shows its id, title, impact and urgency as two three-step meters, and its other set fields, in a Compact face by default or a Comfortable face as an option.
- Blocked cards: a card is blocked while any card it depends on has not reached Archive. The app works this out from the card list. Implement is split: workable cards on top, a Blocked section docked at the bottom showing, for each blocked card, every card still blocking it and that card's lane. Cards in other lanes show each dependency as open or done; activating one jumps to that card.
- Moving a card: drag it to another lane or use a keyboard move control; moves out of Approve or Verify ask for an in-page confirmation first. The card shows in its new lane at once and snaps back with a notice if the move is refused or the server cannot be reached.
- Adding a card: a composer at the top of Inbox, opened by `New card` or the `N` key, with a title and optional type, goal, impact, urgency, repo, source and dependencies.
- Archive: cards whose `updated` time is more than a week old are hidden by default; a toggle shows them. Nothing is deleted.
- Live updates: the app follows one event stream for all boards, shows changes from elsewhere within two seconds and marks those cards `updated` for two minutes, re-reads the board after every reconnect, and shows the connection state. While the connection is down, moving and adding are disabled and a banner says the board may be out of date.
- Display settings: Compact or Comfortable density; Auto, Light or Dark theme, Auto following the system setting.
- The visual design follows the owner's clickable mock-up, approved on 2026-11-27 and kept in the repo at [`design/board-mockup/`](../../../design/board-mockup/README.md) with screenshots, and the product's logo (a dark K on a tilted yellow note), kept at [`design/logo/`](../../../design/logo/README.md), becomes the app's favicon and icons. The specs describe behaviour, not appearance.

### The mock-up's behaviours, sorted

| In the mock-up | In this change |
| --- | --- |
| Lane strip in the top bar with counts | Replaced at review: a requirement only while part of the board is off screen, as a lane navigator (`web-board-view`); not required when every lane is visible |
| Board dropdown in the top bar | Replaced at review by the board switcher: up to three boards shown directly, the rest behind `More` (`web-boards`) |
| The gate confirmation's button named for the decision (`Approve`, `Send back`, `Drop`, `Accept`, `Reject`, `Move`) | Requirement (`web-card-moves`); its explanatory sentence is visual copy |
| Shift with the left or right arrow moves a focused card to the neighbouring lane | Requirement (`web-card-moves`) |
| Archive count as recent/total, and the `Show <n> older than a week` toggle | Requirement (`web-archive`, `web-board-view`) |
| Blocked section, blocking chips with lanes, `↳`/`✓` dependency markers, drop slot "Lands in Blocked", `unblocked` marker | Requirement (`web-dependencies`) |
| Jumping to a dependency from its marker or chip | Requirement (`web-dependencies`) |
| `updated` marker on a card changed from elsewhere | Requirement (`web-live-updates`) |
| Live, Reconnecting and Offline states, banner, `Retry now` | Requirement (`web-live-updates`) |
| Compact and Comfortable faces, meters, themes | Requirement for what is shown (`web-board-view`, `web-display-settings`); look per mock-up |
| `New card` button and `N` key, composer with optional fields | Requirement (`web-card-create`) |
| Archive rail, drop on the closed rail, older items toggle | Requirement (`web-archive`) |
| Colours, "Your gate" and "Your answer" tags, goal colours and swatches, the `sideways` dashed edge, the id highlight for impact 3 and urgency 3, seconds since the last change in the Live pill, the lift and tilt while dragging, empty-lane texts, folding the Blocked section, the hover outline of dependencies with "needed by", lane descriptions in Comfortable, the narrow-width layout (where the lane navigator sits, icon toolbar, empty lanes as rails) | Visual design: follows the mock-up, not specified or checked as behaviour |
| A toast with `Show` for each live change | Later: the `updated` marker carries the same information without stacking messages; revisit after use |
| Waiting badge on the board tabs and in `More` (cards in Approve, Verify or Needs input) | Requirement, confirmed at review (`web-boards`); the app follows every board through one unfiltered stream |
| Card totals per board in `More` | Not in this slice: the owner kept the waiting badge only |
| Undo on a move | Later: a move starts agent work, so moving back is not an undo; revisit with the dispatcher |
| `+` in a lane header to add a card directly in that lane | Later: the API creates cards in Inbox only, and create-then-move would be two writes and two events |
| The card detail panel (body, editing, comments) | Later: it needs the single-card and update endpoints |

### Deliberately not in this slice, and what each waits for

| Excluded | Waits for |
| --- | --- |
| Opening a card to read its body; editing fields; setting `change`, `external_ref`, `ai_budget_usd` or `body` from the app | Slice 2: get-one and update endpoints (the create form could take them now, but the owner chose its fields) |
| Refusing a move based on a stale view (two clients moving one card) | Slice 2: stale-write refusal with revisions (`If-Match`) |
| Catching up by event id instead of re-reading the list; a polling fallback | Slice 3: persistent event log, polling and reconnect replay |
| Fetching only recent Archive cards; paging long lanes | A list filter by date or paging (no slice planned yet); until then the app reads every card |
| Showing field changes made elsewhere without a re-read | Events beyond `card.moved` (no slice planned yet) |
| Comments; Needs input with a return lane; the waiting count | The slices for K-13, K-4 and K-20 |
| A server-computed `blocked` flag or move refusal for blocked cards | The blocking-rule slice with an update endpoint; this app computes the same rule for display only |
| Manual ordering within a lane | A backend position field (no slice planned yet) |
| Boards created elsewhere appearing without reopening `More`; renaming or deleting boards | Board events and board endpoints (none planned yet) |
| Server health beyond the live connection | Slice 6: `/health` |
| Search and filters, touch devices, several users, sign-in | Not planned for version 1 |
| The macOS app itself | Its own repo |

Serving the built app from `/` on the server's address is the backend change `add-web-app-serving` (see `design.md`, decision 14), written separately. It is built only after the backend's first slice is verified and archived. Until then, this app is developed and checked through its own development and preview servers on `127.0.0.1`, which forward `/api/` to the running Kaban server; the preview server sends the same content security policy, so the checks exercise it before the backend change lands.

## Capabilities

### New Capabilities

- `web-app-shell`: where the app runs and what it may reach: the same loopback address as the API, JSON writes, nothing loaded from elsewhere, working under the content security policy, no browser dialogs, and what it shows when the server cannot be reached at start or refuses the address.
- `web-boards`: the board switcher and `More`, the board in the address, the default board, an unknown board, and creating a board, including when none exists.
- `web-board-view`: the lanes and the cards in them: order, counts, the lane navigator for narrow windows, what a card shows in each density, empty lanes, the width target and the structure exposed to assistive technology.
- `web-dependencies`: the blocked rule, the Blocked section of Implement, blocking chips, dependency markers in other lanes, jumping to a dependency, and cards becoming blocked or unblocked.
- `web-archive`: the Archive rail, opening it, dropping on it, and hiding cards archived more than a week ago.
- `web-card-moves`: moving a card by dragging or by keyboard, the confirmation for the two gates, the immediate display, and what happens when a move is refused or the server is unreachable.
- `web-card-create`: the add-card composer, its fields, the checks before sending, and what happens on refusal or outage.
- `web-live-updates`: changes from elsewhere, the `updated` marker, the connection states and banner, reconnecting, re-reading after a reconnect, and writes disabled while disconnected.
- `web-display-settings`: Compact and Comfortable density, and the Auto, Light and Dark themes.

### Modified Capabilities

None. The backend's capabilities are unchanged; this change only consumes them.

## Impact

- New folder `web/` with its own `package.json`, lockfile and toolchain; nothing in `server/` changes.
- Consumes, unchanged: `GET /api/v1/boards`, `POST /api/v1/boards`, `GET /api/v1/boards/<board>/cards`, `POST /api/v1/boards/<board>/cards`, `POST /api/v1/boards/<board>/cards/<id>/move`, `GET /api/v1/events/stream` (unfiltered, for every board), and `GET /api/openapi.json` as the source the hand-written types are checked against. Relies on the backend's request-safety rules: JSON content type on every POST, loopback `Host` and `Origin`, 1 MB bodies, no control characters or line breaks in single-line fields, and refusals with 400, 403, 404, 409, 413, 415 or 421 and an `{"error": ...}` body.
- Every path outside `/api/` is the app's. The app uses `/` and `/boards/<key>`.
- Writes from the app carry `"actor": "owner"`.
- Needs Node 26 and npm 11 for development only; the built app is static files.
- Uses the approved mock-up and logo kept in the repo's top-level `design/` folder (added with this change); copies the icons the app needs into `web/public/`.
- The backend change `add-web-app-serving`, built after the first slice is archived, is needed before the server itself serves the app. Its rules shape this app: a content security policy on every served file, `index.html` for page addresses only, 404 for missing files under `/assets/` and for malformed paths.

## Confirmed at review

1. Every write from the app (board create, card create, move) sends `"actor": "owner"`.
2. At `/`, the app opens the board last used in this browser if it still exists, otherwise the first board in key order.
3. A move shows at once and snaps back with a notice if refused.
4. A move or create with no answer within 10 seconds counts as the server being unreachable.
5. Notices about failed moves and creates stay until dismissed; they are not browser dialogs.
6. Every card has a keyboard way to move it.
7. At 1440 pixels wide, in the Compact density, the six lanes and the Archive rail fit without sideways scrolling.
8. The app is checked in a Chromium-based browser and in a WebKit-based one.
9. Within a lane, cards are ordered by id, oldest first; where a card is dropped within a lane has no effect.
10. A card is blocked while any card it depends on has not reached Archive. The app computes this from the card list. Implement is split into a workable part and a Blocked section docked at its bottom; cards with unmet dependencies in other lanes stay where they are.
11. Moving a card out of Approve or out of Verify asks for an in-page confirmation first; every other move is immediate.
12. The add-card composer takes a title, plus optional type, goal, impact, urgency, repo, source and dependencies.
13. Archive is a thin rail that opens. Cards that reached Archive more than a week ago, by their `updated` time, are hidden by default; a toggle shows them; nothing is deleted.
14. While the live connection is down, moving and adding are disabled and a banner says the board may be out of date.
15. Compact density by default, Comfortable as the option; light and dark themes, following the system setting by default.
16. Impact and urgency show as two three-step meters.
17. The visual design follows the approved mock-up, kept at `design/board-mockup/`; the approved logo, kept at `design/logo/`, becomes the favicon and icons.
18. The next backend change is `add-web-app-serving` (now written); decision 14 of `design.md` states what this app needs from it and how the two line up.
19. The top bar does not have a board dropdown: up to three boards (the current one and the most recently opened) are shown directly, and every other board, plus `New board`, is behind `More`. Choosing a board from `More` makes it one of the three.
20. The mock-up's lane strip is not shown while every lane is on screen; whenever some lane is off screen, at any window width and in either density, a compact lane navigator with counts appears, and clicking a lane scrolls to it. At 1440 pixels in Compact all lanes fit without sideways scrolling.
22. Each board other than the current one shows, in the top bar and in `More`, a badge with the number of its cards waiting on the owner (in Approve, Verify or Needs input) when that number is above zero, kept current as cards move on any board.
21. The mock-up is approved and is the visual reference.

## Remaining assumptions

These were not raised at review. The specs assume them; correct any at approval.

1. The current board is in the address as `/boards/<key>`, so a reload or a bookmark keeps it; `add-web-app-serving` answers such paths with the app.
2. The three boards in the top bar are shown in key order (so their positions stay put), chosen by recency: the current board and the two others opened most recently in this browser, topped up in key order. `More` lists every board in key order with name and key. The recency list is kept in this browser only.
3. Cards inside the Blocked section are ordered by id, like every lane, not by how close they are to unblocking.
4. A dependency counts as met only while it is in Archive: if it is moved out of Archive again, the cards depending on it become blocked again.
5. The `updated` and `unblocked` markers last two minutes on the page that saw the change; a reload clears them.
6. The connection indicator reads `Live`, then `Reconnecting` for the first 10 seconds after the stream is lost, then `Offline`; the banner and the write lock apply from the moment it is lost. The app retries with growing delays up to 10 seconds apart, forever, and `Retry now` tries at once.
7. Board creation stays available while the connection is down (it either works or shows the usual refusal notice); only card moves and card adds are disabled.
8. A move that was already sent when the connection drops is completed or snapped back as usual.
9. Archive's count reads `<recent>/<total>`, as in the mock-up: cards not older than a week, then all cards in Archive.
10. The rail starts closed and older archived cards are hidden on every page load; density and theme are remembered in this browser.
11. The week is exactly seven days (168 hours) before the page's current time, re-checked every minute while the page is open.
12. In Compact, a card shows the id's number without its prefix (the full id stays in its accessible name), the goal, the two meters, the title, the type unless it is `change`, the repo name after its last `/`, its dependencies, the AI budget and an icon for the source; `change`, `external_ref`, `revision` and the timestamps appear only in Comfortable.
13. The AI budget shows as whole dollars when it is a whole number (`$8`) and with two decimals otherwise (`$2.50`).
14. An unset impact or urgency shows as an empty meter, named "not set", rather than being left out.
15. In the composer, type is one of none, `change`, `note` or `duty` with a name; impact and urgency are none, 1, 2 or 3; goal, repo and source are free text with the board's existing values offered as suggestions; dependencies are picked from the board's cards.
16. The composer refuses, before sending, any field that contains a control character, a line or paragraph separator or a broken character, with a message at that field, rather than silently cleaning the text.
17. When the API refuses the page's address (421 or 403), the app tells the user to open it at `http://127.0.0.1:<port>` or `http://localhost:<port>`.
18. Until `add-web-app-serving` lands, the black-box checks run against the built app on its preview server, with `/api/` forwarded to a real Kaban server; scenarios that need a refusal, a delay or a later date are produced by the checker intercepting requests or setting the page's clock. The preview server sends the same content security policy and `nosniff` header as `add-web-app-serving`; it differs from that server only in answering a missing file under `/assets/` and a malformed path with `index.html` instead of a JSON 404, which no scenario relies on.
19. The development server (used only by the builder) does not send the content security policy, because its live-reload code is injected inline; the preview server and the real server do.
20. The address `/index.html` is treated like `/`.

## Amended after the build (2026-11-28)

The app was built, checked from outside and reviewed. Behaviours fixed or added after an independent code review, and the verifier's open questions on the board (`More` timing, Comfortable labels, an emptied board list, simultaneous announcements, the dependency picker), are now requirements with scenarios. The design records the builder's declared deviations (decision 23) and a need for a later backend change: a periodic stream event the browser can observe, so a silent stream can be detected.

## Decided by the owner after the build (2026-11-28)

1. **The add-card form: "Toggle for optional fields".** Title, type, goal, impact and urgency show when the composer opens; repo, source and dependencies sit behind a disclosure labelled `More fields`, as in the approved mock-up (spec `web-card-create`, design decision 19).
2. **Colours: "Accept the built colours".** The colours as built, darkened where needed to meet the contrast standard, are the reference from now on; the mock-up's palette is out of date on those values and is updated as documentation (design decision 12, task 8.7).

## Decided at Verify (2026-11-28)

The board was taken to the Verify gate with the evidence report and a second independent review. Decision: fix the small items, then archive. Two choices were made:

1. **A refused create names its card.** When a create is refused after the next card has been started, the notice names the refused card by its title, and what was typed since stays untouched; there is no restore control.
2. **A malformed dependency counts as blocking.** A `depends_on` entry that cannot be read keeps its card on the board, blocked (in Implement, in the Blocked section) and marked as having an unreadable dependency, until a list read no longer contains the entry.

The second review's other points are settled as scenarios (a hidden tab does not reopen the stream; a voided confirmation does not take focus from elsewhere; each notice returns focus to its own card; the Archive close control is named by its text; a refused card read is shown as a refusal), or as known limits in `design.md` under Risks.

## Known gaps

- Task 4.12, a walk through every scenario by hand in a Chromium-based browser and in Safari, was not done by a person before archive; it is carried as a known gap and its box stays unticked. Safari itself was never used: the WebKit checks ran in a WebKit-based test browser. The automated checks (all scenarios, three consecutive full runs in Chromium and WebKit) stand in for it.

## Open for the owner

Nothing is open.
