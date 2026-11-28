# Design

## Context

See `proposal.md` for why and what, and the nine specs for behaviour. The backend's first slice, `add-card-store-and-move-events`, is being built in `server/` and is the only thing this app talks to. Its API lives under `/api/v1`, its OpenAPI document is at `/api/openapi.json`, and every path outside `/api/` is reserved for this app, which will be served from `/` on the same address (`127.0.0.1:4100` by default). The server has no authentication, no CORS, no replay on its event stream, no single-card or update endpoint, and no `blocked` flag. Its `request-safety` capability refuses: a `Host` other than `127.0.0.1` or `localhost` (421); a POST whose `Origin` is not `http://127.0.0.1` or `http://localhost` on some port (403); a POST without `Content-Type: application/json` (415); bodies over 1,048,576 bytes (413); and control characters, unpaired surrogates and, outside the card `body`, U+2028 and U+2029 in any string (400). It closes a stream that falls 1000 events behind.

The backend change that will serve this app, `add-web-app-serving`, is now written (`openspec/changes/add-web-app-serving/`). It is built only after the first slice is verified and archived, so until then this app is developed and checked through Vite's preview server (decision 15). Its rules shape the app: every served file carries a strict content security policy and `nosniff` (decision 20); page addresses answer `index.html`, but a missing file under `/assets/` and a malformed path (dot segments, encoded or doubled slashes, control characters) answer a JSON 404.

The owner chose React, TypeScript and Vite for a single-page app that will also be shown in a WebView inside a macOS app (a separate repo). He is the only user, on his own machine. He approved a clickable mock-up on 2026-11-27, kept in the repo at [`design/board-mockup/`](../../../design/board-mockup/README.md), and answered the open questions; his decisions are under "Confirmed at review" in the proposal.

Facts below about npm, Node and package versions were checked on 2026-11-27 against the installed tools (Node 26.13.1, npm 11.20.0, with npm's own documentation in its install folder) and the npm registry.

## Goals / Non-Goals

**Goals:**

- Meet every scenario in the specs with a small, plain, typed app that the owner can read.
- Few dependencies, each with a reason; installs that are reproducible and resistant to a freshly compromised package.
- A built app that is only static files, makes no request outside its own origin, and runs unchanged in a browser and in a WebView.
- Keep the backend contract the only coupling: the app must keep working against a rewritten server that passes the same checks.
- Keep everything the app derives (blocked state, archive age, markers) in pure functions with an injected clock, so it is tested without a browser.

**Non-Goals:**

- Server-side rendering, a service worker or offline use without the Kaban server.
- Touch and mobile layouts; anything for more than one user.
- Any change to `server/`. Serving the built app is the follow-up in decision 14.
- Deciding the look: it follows the mock-up (decision 12).

## Decisions

### 1. What the app relies on from the backend

The app uses only the backend's black-box contract with the `/api/v1` prefix:

- `GET /api/v1/boards`, `POST /api/v1/boards`, `GET /api/v1/boards/<board>/cards`, `POST /api/v1/boards/<board>/cards`, `POST /api/v1/boards/<board>/cards/<id>/move`, and `GET /api/v1/events/stream` without its board filter (decision 22).
- Every POST sends `Content-Type: application/json` and a JSON object, with unset optional fields left out (the backend also accepts `null`, but leaving them out keeps requests minimal and the checks simple).
- The `{"error": "..."}` body on every refusal (400, 403, 404, 409, 413, 415, 421), shown to the user as is. The wording is not part of the contract, so the app never branches on it, only on the status code: 403 and 421 mean "wrong address" (decision 7), everything else is an ordinary refusal.
- Card ids are opaque strings matching `^[a-z]{4}-[0-9]{4,}$`. The app sorts cards by the number after the hyphen, compared as an integer, which is the API's list order; it shows that number alone in the Compact face, and never assumes the prefix is `task`.
- Every write sends `"actor": "owner"`.
- The `card.moved` event's `board`, `card`, `lane`, `revision` and `at` keys. The app ignores keys it does not use.
- The card fields of the list endpoint, including `depends_on` (for the blocked rule) and `updated` (for the archive age).

The app never calls `/api/openapi.json` at run time; that document is only used at development time (decision 6).

### 2. Where the project lives and its layout

A separate npm project in `web/`, beside `server/`, with nothing shared at the repo root except `.gitignore` (which already ignores `node_modules/` and `dist/`) and `.editorconfig`.

```
web/
  package.json          private, "type": "module", engines, scripts, allowScripts
  package-lock.json     committed; installs use `npm ci`
  .npmrc                install safety settings (decision 3)
  .nvmrc                26
  index.html            the only HTML page; favicon links; no external references
  vite.config.ts        React plugin, dev and preview servers, /api proxy (decision 15)
  tsconfig.json         references the two below
  tsconfig.app.json     src/
  tsconfig.node.json    vite.config.ts, eslint.config.js, scripts/
  eslint.config.js
  .prettierrc.json, .prettierignore
  public/               favicon.svg, favicon-32.png, apple-touch-icon.png (copied from design/logo, decision 12)
  scripts/
    snapshot-openapi.mjs  saves the running server's /api/openapi.json (decision 6)
    check-dist.mjs        fails if the build references another origin (decision 13)
  src/
    main.tsx            mounts <App/>
    app/                App, the path router, TopBar (board switcher, More menu, settings, indicator), LaneNavigator, stored settings
    api/                types.ts, client.ts, text.ts (character checks), openapi.snapshot.json, contract tests
    board/              state.ts (reducer), derive.ts (lanes, blocked, archive age, markers), Board, Lane,
                        ImplementLane, BlockedSection, ArchiveRail, CardTile, Meter, DependencyRef, MoveMenu,
                        GateConfirm, dnd.ts
    compose/            Composer, DependencyPicker
    boards/             BoardSwitcher, MoreMenu, recent.ts (the recency list), waiting.ts (per-board waiting index), CreateBoardForm, empty and not-found views
    live/               stream.ts (connection with reconnect), ConnectionStatus, OfflineBanner
    ui/                 Notices, status announcer, clock (injectable `now()` and minute ticker)
    lanes.ts            the seven lanes: slug, display name, short navigator name, gate flag, in board order
    styles/             tokens.css (both themes, from the mock-up), app.css, density rules
```

`state.ts`, `derive.ts`, `recent.ts`, `waiting.ts`, `text.ts` and `stream.ts` have no React imports, so most logic is tested without a DOM. External black-box checks are not part of `web/` and are not written by the builder.

### 3. Package manager and install safety

npm 11.20.0, which comes with the installed Node 26.13.1. pnpm is also installed, but npm needs no extra tool on a fresh machine or in the macOS app's build, and npm 11.20 now has the controls that used to be pnpm's advantage. Checked in npm's bundled documentation (`docs/content/using-npm/config.md`, `commands/npm-approve-scripts.md`):

- `min-release-age` (a number of days): npm resolves only versions published more than that many days ago, with `min-release-age-exclude` for exceptions. Set to `14` in `web/.npmrc`. When it blocks a fix, `npm audit fix` keeps the vulnerable version, warns and exits non-zero, which is the behaviour wanted: the fix is then taken on purpose.
- `allowScripts` in `package.json`, maintained with `npm approve-scripts`: the list of dependencies allowed to run install scripts. In npm 11.20 it is advisory by default; `strict-allow-scripts=true` makes any unreviewed install script fail the install. Set in `web/.npmrc`. As built, `package.json` denies the one install script found, that of the optional macOS-only file-watcher package (`fsevents`), with `false` in `allowScripts` instead of an empty map; it ships prebuilt and needs no script. None of the chosen packages is expected to need an install script (Vite 8's native parts, Rolldown and Lightning CSS, arrive as prebuilt platform packages); `npm approve-scripts --allow-scripts-pending` must list nothing. If one ever does, it is approved pinned to its version (`pkg@x.y.z`, npm's default) after reading the script, or denied with `false`.
- `save-exact=true`: `package.json` records exact versions, so upgrades are deliberate.
- `engine-strict=true` with `"engines": {"node": ">=26 <27"}`: installing on another Node major fails instead of half-working.
- `fund=false`, to keep install output readable.

`package-lock.json` is committed. Every install after the first uses `npm ci`, which installs exactly the lockfile and fails if it disagrees with `package.json`. `npm audit signatures` checks registry signatures after an install; it is part of the dependency procedure, not of the quality gate, because it needs the network.

Rejected: pnpm (its `minimumReleaseAge` and script allow-list are equivalent, but it is one more tool to install and keep current for the owner and the macOS build); Yarn and Bun (not installed, no gain).

### 4. Versions

Every version below is the newest stable release published before 2026-11-13, that is, at least 14 days old on 2026-11-27, so a fresh `npm install` under `min-release-age=14` resolves the same versions. Peer ranges were read from the registry for each.

| Package | Version (published) | Kind | Why | Rejected |
| --- | --- | --- | --- | --- |
| `react`, `react-dom` | 19.3.1 (2026-10-14) | runtime | The owner's choice. | none |
| `vite` | 8.3.8 (2026-11-11) | dev | Build and dev server with a proxy; Node `^20.19 \|\| >=22.12`. 8.4.0 (2026-11-26) is too new. | none (owner's choice) |
| `@vitejs/plugin-react` | 6.3.0 (2026-11-09) | dev | JSX and fast refresh; peer `vite ^8`. | the SWC plugin: not needed with Vite 8's built-in transform |
| `typescript` | 6.0.3 (2026-04-16) | dev | See decision 5. | 7.0.2 |
| `@types/react`, `@types/react-dom` | 19.3.0 (2026-09-09) | dev | Types for React 19.3. `@types/react` 19.3.3 is too new. | none |
| `@types/node` | 26.6.6 (2026-10-28) | dev | Types for `vite.config.ts` and `scripts/` on Node 26. | none |
| `vitest` | 5.1.0 (2026-11-02) | dev | Unit tests on the same transform as the build; peer `vite ^8`, Node `>=26`; fake timers for the clock-driven rules. | Jest: separate transform and config for TypeScript and JSX |
| `jsdom` | 31.0.0 (2026-11-05) | dev | DOM for component tests; Node `>=26`. | `happy-dom`: faster, but less complete for focus and the accessibility queries the tests use |
| `@testing-library/react` | 16.3.3 (2026-08-27) | dev | Renders components and queries by role and name, as the black-box checks do; peers React 19. | none |
| `@testing-library/dom` | 10.4.2 | dev | Required peer of the above. | none |
| `@testing-library/user-event` | 14.6.10 (2026-11-12) | dev | Realistic keyboard input for the move control, the confirmation, the composer and the `N` key. | `fireEvent` alone: skips focus and key sequences |
| `eslint` | 10.14.0 (2026-10-30) | dev | Lint. | Biome: one tool for lint and format, but no rules for React hooks and no type-aware TypeScript rules |
| `@eslint/js` | 10.0.1 | dev | ESLint's recommended rules; peer `eslint ^10`. | none |
| `typescript-eslint` | 8.72.2 (2026-11-09) | dev | Type-aware TypeScript rules; peer `typescript >=4.8.4 <6.1.0`, `eslint ^10`. | none |
| `eslint-plugin-react-hooks` | 7.1.1 | dev | Rules of hooks and dependency lists; peer `eslint ^10`. | none |
| `prettier` | 3.10.1 (2026-11-12) | dev | Formatting with no configuration to argue about. | none |

The only runtime dependencies are React and React DOM. No router, state, data-fetching, drag-and-drop, styling, date, combobox or icon library (decisions 8 to 12 and 18).

### 5. TypeScript 6.0, not 7.0

TypeScript 7.0.2 (2026-07-08) is `latest`: the compiler rewritten as a native program. But `typescript-eslint` 8.72.2, and also its newest 8.74.0, declare `typescript >=4.8.4 <6.1.0`, because type-aware lint rules need the JavaScript compiler API that 7.0 does not provide. Type-aware linting is worth more here than a faster compiler on a small app, so the project uses 6.0.3, the newest 6.0 release, which satisfies every peer range above. Moving to 7 waits until `typescript-eslint` supports it; it is a dev-only change.

Settings: `strict`, `noUncheckedIndexedAccess`, `exactOptionalPropertyTypes`, `verbatimModuleSyntax`, `moduleResolution: "bundler"`, `jsx: "react-jsx"`, `noEmit` (Vite builds).

### 6. API types written by hand, checked against the server's OpenAPI document

`src/api/types.ts` declares `Board`, `Card` (the list fields), `CardCreated` (adds `body`), `CardMovedEvent`, the three request bodies and `ApiError`, about 70 lines, each key copied from the backend specs. A contract unit test reads `src/api/openapi.snapshot.json`, a copy of the running server's `/api/openapi.json` saved by `npm run api:snapshot` (`scripts/snapshot-openapi.mjs`, which fetches `http://127.0.0.1:${KABAN_PORT:-4100}/api/openapi.json`), and checks the request bodies (property names, required keys, JSON types), the lane values and that every path the client calls exists. As built, it does not check response schemas, because the server's OpenAPI document leaves them untyped; the black-box checks cover responses. The event is not in the OpenAPI document, so its type is checked only by the black-box checks.

Rejected: generating types with `openapi-typescript` 7.13.0. Its peer range is `typescript ^5.x`, which conflicts with decision 5, it adds a generator and its dependency tree to keep current for five endpoints, and generated names follow the server's framework-generated schema names, which the backend says are not part of its contract. Revisit when the API grows.

### 7. API client and input checks

`src/api/client.ts`: one `request` function over the platform `fetch`, with relative URLs (`/api/v1/...`), `AbortSignal.timeout(10_000)`, and a result of `{ok: true, value}`, `{ok: false, kind: "refused", status, error}`, `{ok: false, kind: "address", status, error}` (403 or 421) or `{ok: false, kind: "unreachable"}`. Unreachable means no usable answer: a connection failure, a timeout, a 502 or 504 (from a proxy in between), or a success whose body is not the expected JSON. Any other non-success answer is `refused`, including a 500 without a JSON body (its `error` is then empty and the notice shows the card and status). In a list answer, each card is checked on its own: one with a missing or mistyped field, or an id not matching `^[a-z]{4}-[0-9]{4,}$`, is dropped and the rest kept; event card ids that do not match the pattern are ignored where they enter; a `depends_on` entry that does not match is kept as an unreadable, open dependency (decision 18).

Every POST sets `Content-Type: application/json` explicitly. This matters: `fetch` with a string body and no header sends `text/plain;charset=UTF-8`, which the server refuses with 415. A unit test checks the header on all three writes. Browsers add `Origin` to these POSTs themselves; the app cannot and does not set it.

`src/api/text.ts` has one function, `textProblem(value)`, returning a reason or nothing: it flags control characters (U+0000 to U+001F, U+007F to U+009F), U+2028, U+2029 and unpaired surrogates (`String.prototype.isWellFormed`). The composer and the create-board form run it on every field before sending (all of them are single-line), mirroring the server's rules so the user sees a message at the field instead of a 400. Bodies stay far below 1 MB, since the app has no long fields; a 413 would still be shown as an ordinary refusal.

### 8. State without heavy machinery

Each shown board has one `useReducer` in `Board`, with a pure reducer in `board/state.ts`:

- State: `cards` (a map from id to the last known card), `pending` (id to the target lane of a move in flight), `confirm` (a gate move waiting for `Move` or `Cancel`), `markers` (id to `updated` or `unblocked`, each removed by its own two-minute timer measured on the monotonic clock, `performance.now()`, so a wall-clock step back cannot end or hide it), and `loaded`. As built, the connection state lives outside the reducer, in the stream module and an `App`-level state, and is passed down.
- Never go backwards: a card is replaced only by data with a higher or equal `revision`. This makes a list read that started before an event, a duplicate event for the app's own move, and events arriving in any order harmless.
- `listLoaded` replaces the set of cards (absent cards disappear), keeping the higher revision per card, except that a card touched in the page after the read started (created by the app, moved, or changed by an event) keeps its newer state and is not removed even if the answer lacks it; each read records a sequence number at its start and each card the sequence of its last change. The waiting index (decision 22) merges board lists the same way. `eventReceived` updates a known card's `lane`, `revision` and `updated = at`, adds an `updated` marker unless the change is the app's own (its id is in `pending`, was just confirmed, or is the id the app's own create returned; another client's create at the same moment is marked), and signals a re-read for an unknown card. `moveStarted`, `moveSucceeded` and `moveFailed` set, resolve or clear `pending`; clearing on failure is what snaps a card back. `cardCreated` adds the card unless present.
- Unblocking markers come from comparing the blocked set before and after each action (decision 18).

Everything shown is derived in `board/derive.ts` from the state and `now()`: each lane's cards in id order, Implement split into workable and blocked, blockers per card, the archive cut-off, the counts for headers and the lane navigator. Re-reads are coalesced: at most one list request in flight and one queued. The board list, the current board key, the recency list, and the density and theme live in `App` with `useState`; notices and announcements are a small context in `ui/`.

Rejected: Redux Toolkit or Zustand (a store library for one reducer), TanStack Query (merging stream events into its cache by revision is more code than this reducer and adds a dependency).

### 9. Routing without a library

Two routes: `/` and `/boards/<key>`. `app/router.ts` parses `location.pathname`, `history.pushState` on choosing a board, `history.replaceState` when `/` resolves to a default board, and a `popstate` listener. `/index.html` is treated as `/`. Any other path the app receives shows `Page not found` (decision 23) (with the real server, malformed paths never reach the app; see decision 14). The recently opened boards, the density and the theme are stored in `localStorage` (`kaban.recentBoards`, a list of keys, most recent first, at most 20; `kaban.density`; `kaban.theme`); the default board at `/` is the first entry of the recency list that still exists. Each read and write is inside `try`, since storage can be unavailable in a WebView or a private window. Rejected: React Router (a dependency for two routes).

### 10. Drag and drop: the platform's own, plus a keyboard move control

Cards are `draggable` (only while the connection is live and no move is pending for them); the card id travels in `DataTransfer` under a private type (`application/x-kaban-card`), so drops from outside the page are ignored. Drop targets are the six lanes (the Blocked section is part of Implement) and the Archive rail, open or closed. Position within a lane is ignored. On `dragover` of Implement, the page derives whether the dragged card would be blocked and shows the "Lands in Blocked" hint with its blockers; this needs the dragged card's id during `dragover`, when browsers hide `DataTransfer` data, so the id is also kept in component state from `dragstart` to `dragend`. A drop that leaves Approve or Verify opens the gate confirmation (decision 17) instead of moving. `board/dnd.ts` holds this wiring.

The board scrolls sideways at narrow widths; Chromium and WebKit auto-scroll a scroll container while dragging near its edge, and task 4.6 checks this; if one does not, `dnd.ts` adds a small edge scroll on `dragover`.

Why the platform API: the app needs only "card to lane" with a mouse or trackpad, in desktop browsers and the macOS WebView (WebKit), all of which support HTML drag and drop. Checked on the registry: `@dnd-kit/core` 6.3.1 (last release 2024-12-05) is in maintenance while its successor `@dnd-kit/react` is still 0.5.3; `@atlaskit/pragmatic-drag-and-drop` 4.0.0 wraps the same platform API. Rejected for now: both. Trade-off: the drag preview's lift and tilt from the mock-up is limited to what `setDragImage` and CSS on the source allow; the mock-up's dashed ghost at the source spot is plain CSS.

The keyboard path does not depend on drag and drop at all (decision 17).

### 11. Live updates: the platform `EventSource`, with its own reconnect and a catch-up read

`live/stream.ts` wraps one `EventSource` for `/api/v1/events/stream`, unfiltered so that it carries every board's events (decision 22), and exposes `onEvent`, `onOpen`, `retryNow()` and a state `connecting | live | lost` with the time it was lost, independent of React. The indicator shows `Connecting` until the first open (writes are locked then too) and derives `Reconnecting` (under 10 seconds lost) or `Offline` (10 seconds or more) from that time and the clock. Losing and regaining the stream is announced through the status region, and the banner is an alert.

- On `open`: state `live`, reset the delay, and re-read the board list and every board's cards (decision 22). This happens on every open, including the first, so nothing between the first list read and the subscription is lost.
- On `error`: state `lost`, close the `EventSource` (the platform's own retry stops for good on an HTTP error answer such as a proxy's 502, and cannot report a 404), then re-read the board list: if the board is gone, show not-found and stop; otherwise open a new `EventSource` after 1, 2, 4, 8, then 10 seconds, repeating 10 forever. The server closing a stream that fell 1000 events behind arrives as an ordinary error and takes the same path.
- `retryNow()` (the banner's `Retry now`), the `online` event, and the page becoming visible all try at once instead of waiting out the delay.
- Stale stream, client side only: while `live`, the page becoming visible, the `online` event, or, only while the page is visible, a gap of more than about 20 seconds between ticks of the app's own timer (the machine slept) closes the stream, opens a fresh one and re-reads. Browsers slow the timers of a tab hidden for more than five minutes to about one tick a minute, so a gap seen while `document.visibilityState` is `hidden` is ignored; becoming visible is what triggers the fresh stream. An open but silent stream cannot be detected otherwise: the server's 15-second keep-alive lines are SSE comments, which `EventSource` never exposes to the page. **Need for a later backend change, not this one:** a periodic named event (for example `event: ping`) the client can observe, so it can treat a stream silent for longer than two periods as dead.
- Events naming a board the page does not know are coalesced: one board-list read and one card read for that board running, at most one of each waiting.
- While `lost`, the board disables writes (spec `web-live-updates`), and the banner is shown.
- Events are parsed defensively; anything without `kind: "card.moved"` and the keys in decision 1 is ignored.
- Switching boards does not touch the stream: events for the shown board go to its reducer, events for every board go to the waiting index (decision 22).

The browser sends `Last-Event-ID` on its own reconnects; the backend ignores it in this slice, and the catch-up read is what makes the page correct. When slice 3 adds replay, the catch-up read can become a replay without changing the visible behaviour.

Rejected: reading the stream with `fetch` and a hand-written SSE parser. It would expose status codes and keep-alive comments, but it is more code to get right; revisit if silent dead connections (see Risks) prove real.

### 12. Visual design follows the approved mock-up; the logo

The look follows the owner's approved clickable mock-up, kept in the repo's top-level `design/` folder, outside `web/` so that it stays put when this change is archived: see [design/board-mockup/README.md](../../../design/board-mockup/README.md), which also says how to open it. That covers layout, colours, type, spacing, both card faces, the meters, goal colours, gate and Needs input headers, the Blocked section's hatch, the Archive rail, drag states, notices, the confirmation, the banner and the indicator, and the narrow-width layout. The screenshots this design relies on:

- the board in Compact, [light](../../../design/board-mockup/compact-light-1440.png) and [dark](../../../design/board-mockup/compact-dark-1440.png), and in [Comfortable](../../../design/board-mockup/comfortable-light-1440.png);
- the [900 px layout with the lane navigator](../../../design/board-mockup/navigator-compact-light-900.png);
- [Implement with its Blocked section](../../../design/board-mockup/implement-blocked-light.png) ([dark](../../../design/board-mockup/implement-blocked-dark.png));
- the [gate confirmation](../../../design/board-mockup/gate-confirmation-compact-light-1440.png);
- [Archive opened with its toggle](../../../design/board-mockup/archive-open-compact-light-1440.png);
- the [board tabs and More menu](../../../design/board-mockup/more-menu-compact-light-1440.png);
- the [offline state](../../../design/board-mockup/offline-compact-dark-900.png) and an [empty board](../../../design/board-mockup/empty-board-compact-dark-1440.png).

The mock-up is a reference only: nothing from `design/` is built, linted or formatted, and its "Mock-up controls" box and sample data are not part of the app. Where the mock-up and a spec disagree, the spec wins and the difference goes back to the owner. It contains nothing from any earlier implementation of Kaban.

Behaviours the mock-up shows that this slice does not build (the live toast with `Show`, Undo, the per-lane `+`, the card panel) are listed in the proposal; the components leave no placeholders for them.

**Colours (owner's decision of 2026-11-28, "Accept the built colours"):** the colours as built, darkened from the mock-up where needed to meet WCAG AA contrast, are the reference from now on. The token values in `web/src/styles/tokens.css` win over the mock-up's palette, which is out of date on those values until task 8.7 updates it.

Styling is plain CSS, shipped as files (no inline styles; decision 20): design tokens from the mock-up as custom properties in `styles/tokens.css`, with a light and a dark set selected by a `data-theme` attribute on the root (`auto` uses `prefers-color-scheme`), and the density as a `data-density` attribute that the card and lane rules key on. The system font stack and monospace for ids and values, as in the mock-up; icons are SVG elements rendered by components. Per-value colours, such as a goal's colour, come from a fixed palette of classes (`goal-c0` to `goal-c7`, chosen by a stable hash of the goal text), never from `style` attributes.

The logo is the approved one in [design/logo/](../../../design/logo/README.md) (a dark K on a tilted yellow note; palette and versions in its README). The app copies from it into `web/public/`: `favicon.svg` and `png/favicon-32.png` (the transparent mark, for the browser tab) and `png/apple-touch-icon-180-dark.png` as `apple-touch-icon.png` (the dark version, for the web app icon), all linked from `index.html`; the top bar renders `mark.svg` as an SVG element. No web manifest is added in this slice. The `.icns` files and the Icon Composer layers are for the macOS app's repo.

Rejected: Tailwind and CSS-in-JS libraries (a dependency and a build step for a few hundred lines of CSS).

### 13. Running in a WebView with no outside network

- The build is static files under `web/dist/` with root-relative URLs (`base: "/"`), loaded from the same origin as the API. The macOS app will point its WebView at `http://127.0.0.1:<port>/` (or `localhost`), never at a file in its bundle and never through another host name, because the server refuses other `Host` and `Origin` values.
- No CDN, no external fonts, no analytics, error reporting or update checks; nothing in `index.html` or CSS refers to another origin. `npm run check:dist` (`scripts/check-dist.mjs`, plain Node) fails the gate if `dist/index.html` or any built CSS contains an absolute `http:`, `https:` or protocol-relative `//` URL, and checks the content security policy rules of decision 20. The black-box check with other origins blocked covers the scripts.
- No `alert`, `confirm`, `prompt` or `window.open` (a WebView shows none of them without extra native code); enforced by lint rules (`no-restricted-globals`, `no-restricted-properties`). The gate confirmation is an in-page element.
- No service worker; `prefers-color-scheme` works in WebKit's WebView and follows the system setting.
- Tested in a Chromium-based browser and in WebKit.

### 14. Backend follow-up: `add-web-app-serving`

The backend change `add-web-app-serving`, confirmed by the owner and written by another planner, makes the Kaban server serve the built app from the folder named by `KABAN_WEB_DIR`. It is built after the first slice is verified and archived. What this app relies on from it, and how they line up:

- `GET /`, `/index.html` and any page address outside `/api` and `/assets/` that names no file answer `index.html` with `Cache-Control: no-cache`, so `/boards/<key>` and reloads work. Board keys are lowercase letters and digits, so the app's addresses never contain the dot segments, encoded or doubled slashes or control characters that the server answers with a JSON 404.
- Files under `/assets/` are cached for a year as immutable, and a missing one answers 404, never `index.html`. Vite fingerprints every file it writes to `dist/assets/`, so a rebuild never changes a file under an old name. The favicon and icons live outside `/assets/` (copied from `public/`) and are served with `no-cache`.
- Every served file carries the content security policy and `nosniff` of decision 20; API responses carry neither.
- `/api` and everything under `/api/` stay the API; the app only calls `/api/v1/...`.
- The request-safety checks stay as they are; the app is same-origin, so its writes carry `Origin: http://127.0.0.1:4100` (or `localhost`) and pass. No CORS is needed, and the server answers `OPTIONS` outside the API with 405, which the app never sends.

When it lands, the same black-box checks run against `http://127.0.0.1:4100/` with `KABAN_WEB_DIR` set to `web/dist`, instead of the preview server, with no change to this app.

### 15. Developing and checking before the server serves the app

`vite.config.ts` binds the dev server to `127.0.0.1:5173` and the preview server to `127.0.0.1:4173`, both with `strictPort` and plain `http`, and both forward `/api` to `http://127.0.0.1:${KABAN_PORT ?? 4100}` (the Vite `server.proxy` and `preview.proxy` options).

Where the preview server and `add-web-app-serving` differ, and why the checks do not depend on it:

- The preview server sends the same `Content-Security-Policy` and `X-Content-Type-Options: nosniff` headers (Vite's `preview.headers`), so the content security policy is exercised before the backend change lands. The development server does not: `@vitejs/plugin-react` injects an inline script for fast refresh, which the policy forbids. That only affects the builder's own loop.
- The preview server answers every unknown path with `index.html`, including a missing file under `/assets/` and malformed paths; the real server answers those with a JSON 404. The app never requests a missing asset or a malformed path, and no scenario in this change uses one, so the checks pass the same way against both.
- The preview server's cache headers differ; no scenario depends on caching.

How this passes the server's request-safety checks:

- `Host`: the proxy keeps the browser's `Host` (`127.0.0.1:5173`) because `changeOrigin` stays off; the server accepts any port on `127.0.0.1` or `localhost`. Turning `changeOrigin` on would also pass (it sends `127.0.0.1:4100`), but leaving it off keeps the headers the browser sent.
- `Origin`: the browser sends `http://127.0.0.1:5173` (or `http://localhost:5173`) on POSTs, and the proxy passes it through unchanged; both are accepted.
- So the app must be opened at `http://127.0.0.1:5173/` or `http://localhost:5173/`, never over `https` (refused as `https://localhost`), never via a LAN address or another host name (the dev server does not listen there, and the API would answer 421). If it ever is, the app says so (spec `web-app-shell`).
- `Content-Type`: set by the client (decision 7).

Use:

- Day to day: start the Kaban server (`KABAN_DATA_DIR=... uv run --project server kaban`), then `npm run dev` in `web/`, and open `http://127.0.0.1:5173/`.
- Black-box checks before `add-web-app-serving`: `npm run build && npm run preview` in `web/` with a real server running, and the checks drive `http://127.0.0.1:4173/`. Scenarios that say "the API answers the next ... with ...", "refuses connections", "holds without answering" or "the stream connection is cut and held off" are produced by the checker intercepting that request in the browser; scenarios about "the page's clock" (archive age, marker expiry) use the browser's clock control; everything else reaches the real server.
- Task 3.7 checks that an event passes through the proxy within one second and that a POST through the proxy with the browser's `Origin` gets 201; task 1.3 checks that the preview server sends the policy header.

### 16. Quality gate

All run from `web/`; "passing" means each exits 0. `npm run check` runs them in this order:

- `npm ci`: installs exactly the lockfile, under the `.npmrc` in decision 3.
- `npm run typecheck`: `tsc --noEmit -p tsconfig.app.json && tsc --noEmit -p tsconfig.node.json`.
- `npm run lint`: `eslint . --max-warnings 0` with `@eslint/js` recommended, `typescript-eslint` `recommendedTypeChecked`, `react-hooks` recommended, the restricted globals in decision 13, and the content security policy rules in decision 20.
- `npm run format:check`: `prettier --check .`.
- `npm test`: `vitest run`; no skipped tests without a written reason.
- `npm run build`: `vite build`, then `npm run check:dist` (other origins, decision 13; inline code, decision 20).

Also, after any dependency change: `npm approve-scripts --allow-scripts-pending` lists nothing, and `npm audit signatures` passes.

### 17. Accessibility basics and the gate confirmation

- Each lane, the Archive rail and the Blocked section is a labelled group (`role="group"` with its name) containing a list; each card is a list item whose accessible name starts with its full id and title, even when the Compact face shows only the number. Meters use `role="meter"` with `aria-valuemin` 0, `aria-valuemax` 3 and a name such as `impact 2 of 3`; an unset meter is named `impact not set`. Icon-only indicators (source, type, dependency state) have text names.
- Cards are in the Tab order in lane order. Shift with the left or right arrow moves the focused card to the neighbouring lane. Each card also has a move button that opens a menu of the six other lanes, operated with the arrow keys, Enter and Escape; focus returns to the card in its new lane after a move.
- The gate confirmation is an in-page `<dialog>` element (an HTML element, not a browser dialog), naming the card, its lane and the target, with a confirm control named for the decision (`Approve`, `Send back`, `Drop`, `Accept`, `Reject` or `Move`, spec `web-card-moves`) and `Cancel`. As in the mock-up it is a popover next to the target lane rather than a modal; as built it is an open (non-modal) `<dialog>`, with focus moved to the confirm control; Enter confirms, Escape cancels, and focus returns to the card. It holds the card's lane and revision from when it opened: if either changes or the card disappears, it closes without sending and a notice says so; focus moves to the card only if it was inside the confirmation, since the confirmation is not modal and the user may be working elsewhere. While the connection is down its confirm control is disabled with a short explanation, and Enter does nothing; `Cancel` still works. It shows for drops and keyboard moves alike, and is not shown for moves arriving from elsewhere.
- `N` opens the composer only when focus is not in an input, a select or an editable element, no gate confirmation or move menu is open, and no modifier key is held.
- After a refused or unreachable move, focus goes to the rolled-back card. Each notice about a card keeps that card's id; closing it puts focus on that card if it still exists, so with two refused moves in a row each notice returns focus to its own card. Other notices remember the element that had focus before them and return it there. A shortened title carries its full text as a tooltip (`title`). The Archive hide control's accessible name contains its visible text.
- A polite live region announces completed moves, new cards, unblocked cards and connection changes. Each announcement is appended as its own entry and removed after about 15 seconds, so one written in the same instant as another is not lost (WebKit reports only the last change of a single text node). Notices use an alert role and sit in a region named `Notices`.
- The connection indicator is text, not colour alone; the mock-up's colours meet WCAG AA in both themes (task 5.4); a moving, blocked, `updated` or `unblocked` card is marked by more than colour.

### 18. Blocked state, archive age and markers

All in `board/derive.ts`, pure, with `now` passed in:

- Blocked: a card is blocked when some id in its `depends_on` names a card whose lane is not `archive`. An id the app does not hold (not possible through this API, since dependencies must exist on the same board) counts as open with the lane shown as unknown, so a missing card never silently unblocks work. An entry whose id does not match the id pattern counts as open too, shown as `unreadable dependency` on the card and in its description (owner's decision at Verify, 2026-11-28); the card stays blocked until a list read no longer has that entry, and is then marked `unblocked` like any other card leaving the blocked set. Blocked is computed for every card; only Implement is split by it, and other lanes show the per-dependency open or done markers.
- Blockers on a card are listed in `depends_on` order with each dependency's current lane name.
- Unblocking: after each state change, the reducer compares the blocked set of Implement cards with the previous one; a card that left it gets an `unblocked` marker expiring two minutes later, and the announcer says so. A card that enters it again simply moves to Blocked.
- Archive age: a card in Archive is "older" when `now - updated > 7 days` (604,800 seconds), with `updated` parsed from the API's `YYYY-MM-DDTHH:MM:SSZ`. Live events set `updated` from the event's `at`, so a card just archived from elsewhere is recent.
- A clock in `ui/` provides `now()` and a ticker every 30 seconds, which re-derives archive age and expires markers; tests use fake timers.
- Cost: every derivation is linear in cards times dependencies; at hundreds of cards this is far below a frame.

### 19. Composer

`compose/Composer.tsx` is a form at the top of Inbox with native controls: text inputs for `Title`, `Goal`, `Repo`, `Source` and `Duty name`, each with a `<datalist>` of the board's existing values for `Goal`, `Repo` and `Source`; `<select>` for `Type`, `Impact` and `Urgency`; and `compose/DependencyPicker.tsx`, a small combobox (input plus a list of matching cards by id or title, already picked ones excluded) with the picked cards as removable chips. It sends only set fields (decision 1), trims text, and runs `textProblem` on every text field; a duty name must be non-empty with no whitespace. When it sends, it clears every field and keeps focus in `Title`, so the next card can be typed while the create waits; on failure it puts back what was sent unless the user has typed since, in which case the typing stays untouched and the notice names the refused card by its title (owner's decision at Verify, 2026-11-28; no restore control). After a pick in `Depends on` the suggestion list closes, and the list is laid out so that it never covers `Add card` (it opens upward or pushes the controls below it down, as fits the layout). `Repo`, `Source` and `Depends on` sit behind a disclosure, as in the mock-up (owner's decision of 2026-11-28, "Toggle for optional fields"): a `<button>` named `More fields` with `aria-expanded` and `aria-controls`, closed each time the composer opens. While closed, the three fields are not rendered (so they are out of the Tab order), but their values stay in the composer's state and are sent; the button then reads `More fields (<n>)` with the number of the three that hold a value. It opens when a check before sending flags one of its fields, or when a refused or failed create puts a value back into one of them (the app does not parse the server's `error` text to find the field, since its wording is not part of the contract), and it closes after a successful create. The build's two-column layout stays for the fields shown at once.

Rejected: a combobox library (Downshift, React Aria) for one picker; the native `<datalist>` covers the free-text suggestions.

### 20. The content security policy

Every file the real server sends carries `Content-Security-Policy: default-src 'self'; img-src 'self' data:; font-src 'self' data:; object-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'` and `X-Content-Type-Options: nosniff` (`add-web-app-serving`), and the preview server sends the same. With no `script-src` or `style-src`, both fall back to `'self'`, so:

- No inline `<script>` or `<style>` in `index.html`: Vite's build links the entry script with `<script type="module" src>` and the stylesheet with `<link rel="stylesheet">`, both under `/assets/`. `index.html` has no inline code of its own, no `<base>` element, and its favicon links point at files in `public/`.
- No `style="..."` attributes or inline event handlers in shipped markup. Components use classes and `data-*` attributes; React's event handlers are attached by script, not as `on...` attributes. Lint forbids the JSX `style` prop and `dangerouslySetInnerHTML` (`no-restricted-syntax`). Where a value must be computed at run time (none is planned), it is set through the CSSOM (`element.style.setProperty`), which the policy allows.
- No `eval`, `new Function` or string timers: lint rules `no-eval`, `no-implied-eval`, `no-new-func`. Vite's production output and React use none.
- No native form submission (`form-action 'none'`): the composer and the create-board form are `<form>` elements whose `submit` handler always calls `preventDefault()` before anything else, so Enter in a field and the submit button run script without a navigation; no form uses `method="dialog"`, and the gate confirmation's buttons are plain buttons with click handlers.
- `data:` URLs only for images and fonts: `build.assetsInlineLimit` is `0`, so Vite writes every asset as a file and inlines nothing; SVG icons are elements, not `data:` URLs.
- Same-origin `fetch` and `EventSource` are allowed by `default-src 'self'`.
- `nosniff`: every file in `dist/` has an extension in the server's content type table (`.html`, `.js`, `.css`, `.svg`, `.png`), so no file is served as `application/octet-stream`.

`scripts/check-dist.mjs` enforces the build side: it fails if `dist/index.html` contains a `<script>` without `src`, a `<style>` element, a `style=` attribute, an `on...=` attribute or a `<base>` element; if any built CSS or HTML contains a `data:` URL; or if any file in `dist/` has an extension outside that table. The behaviour side is the `web-app-shell` scenario that runs the whole flow under the policy and expects no violation reports; component tests cannot see the policy, so that check is the browser's.

### 21. Board switcher and lane navigator

The top bar shows up to three boards (spec `web-boards`). `boards/recent.ts` is a pure function `shownBoards(allKeys, recent, current)` returning at most three keys: the current board, then the most recent others from `kaban.recentBoards` that still exist, topped up from all keys in key order, finally sorted by key so the buttons keep their places. Opening a board puts it first in the recency list; choosing one in `More` does the same, which pushes out the least recent shown board. When a board list re-read drops a key, the function is simply re-run. `More` is a menu button (`aria-haspopup="menu"`) listing every board with name and key and the `New board` item, re-reading the board list when opened.

The lane navigator (spec `web-board-view`) is shown only while some lane is outside the board's visible area, detected with an `IntersectionObserver` on each lane header against the board's scroll container; at 1440 pixels in Compact every lane is visible and the navigator does not render. Activating an entry calls `scrollIntoView` on the lane (opening the Archive rail first). Where it sits at narrow widths follows the mock-up.

### 22. Every board's cards, for the waiting badge

The waiting badge (spec `web-boards`) needs, for every board, how many of its cards are in `approve`, `verify` or `needs-input`, kept current as cards move anywhere. The backend offers no per-board summary, so the app keeps a small index itself:

- `boards/waiting.ts` holds, per board key, a map from card id to `{lane, revision}`, a pure module with no React. The badge count is the number of entries in the three lanes. The shown board's full cards live in its reducer (decision 8), which feeds the same index.
- Filling it: after the board list is read, and after every stream open, the app reads `GET /api/v1/boards/<key>/cards` for every board, in parallel with at most four requests in flight, and replaces each board's map (never lowering a revision, as in decision 8).
- Keeping it current: the stream is opened without a board filter, so every `card.moved` event arrives. Each event sets `{lane, revision}` for its card in its board's map when the revision is higher; a create event (`from: null`) simply adds the card, since the event carries its lane. No list read is needed for other boards between reconnects. An event naming a board the app does not know (a board created elsewhere) re-reads the board list and that board's cards.
- Opening `More` re-reads the board list (spec `web-boards`), and reads the cards of any board that is new.

What it costs: at start and after each reconnect, one list request per board, transferring every card of every board, Archive included; with a handful of boards of tens to hundreds of cards each that is a few hundred kilobytes at most on loopback. In between, only events: every board's moves, at the factory's rate of tens per minute. The page holds about forty bytes per card for the index. It grows with the number of boards and archived cards, like the Archive list in decision 18, and the same backend change (a list filter or a per-board summary) would shrink it.

Rejected: one filtered stream per board (as many connections as boards, against a browser limit of six per origin over HTTP/1.1, which the board's own fetches also need); polling each board's list (slower and heavier than the stream); showing badges only from data read when `More` opens (would go stale, which the owner ruled out).

### 23. Recorded deviations from this design, as built (2026-11-28)

The build was checked from outside and reviewed. These deviations were declared by the builder and are accepted as the design:

- Install safety: `fsevents`, the optional macOS-only file-watcher package, has its install script denied in `allowScripts` rather than an empty map (decision 3).
- The development and preview proxy closes the event stream towards the browser when the upstream connection closes uncleanly, so the app sees an error and reconnects instead of hanging (decision 15).
- The contract test covers request bodies, lane values and paths only, because the server's response schemas are untyped in its OpenAPI document (decision 6).
- Connection state lives outside the board reducer (decision 8).
- The gate confirmation is an open, non-modal `<dialog>` (decision 17).
- A card's source is an icon with text, not a link.
- A first `Connecting` state locks writes until the stream first opens (spec `web-live-updates`).
- Any address that is not `/`, `/index.html` or `/boards/<key>` shows a `Page not found` page (spec `web-app-shell`), rather than the board not-found view of decision 9.
- The board tabs show each board's name.
- In the Comfortable density, goal and type are labelled rows like the other fields.

Behaviours added after the independent code review are now in the specs; their mechanics are in decisions 7, 8, 11, 17 and 19.

## Risks / Trade-offs

Known limits accepted at Verify (2026-11-28), each stated here instead of as a scenario:

- [An open but silent stream while the machine is awake shows `Live` while nothing arrives] → cannot be detected until the server sends a named periodic event (decision 11); a need for a later backend change.
- [Enter in the composer while a create is in flight gives no feedback] → the create is already on its way and the composer is cleared for the next card; a visible "sending" state can come with the composer's next revision.
- [Closing the composer during a create that then fails loses the optional values] → the failure notice still names the card by its title, so the work is not lost without trace; re-entering a few optional fields is cheap.
- [Losing the connection is announced up to three times (the banner as an alert, a polite status entry, and the alert inside an open confirmation)] → redundant, not wrong; each says something true where the user may be.
- [The status region keeps only its last 10 entries] → entries leave after about 15 seconds anyway; ten covers any burst the board produces.


- [Every list read returns the whole board, including all of Archive, which only grows] → acceptable for months of one owner's work (hundreds of cards, tens of kilobytes); the page hides old archived cards but still transfers them. Fixed when the backend can filter the list by date or page it (proposal, excluded items); until then the re-read coalescing in decision 8 bounds how often it happens.
- [A silently dead stream (no close, no error) shows `Live` while nothing arrives] → rare on loopback; the `online` and visibility triggers cover sleep and wake; a `fetch`-based reader with a keep-alive watchdog is the fallback (decision 11).
- [The browser's clock decides the archive cut-off and marker expiry] → it is the owner's own machine; a wrong clock only shows or hides archived cards, nothing is written.
- [The app's blocked rule could drift from the one the backend adds later] → both come from the same confirmed rule; when the server returns a `blocked` flag, the app switches to it and drops `derive.ts`'s version.
- [Two clients moving one card: last write wins] → accepted until slice 2's stale-write refusal; the never-go-backwards rule keeps each page consistent with the server's latest revision.
- [Writes disabled while disconnected block work during short blips] → `Retry now` and a 10-second retry ceiling keep blips short; nothing is queued, so nothing is sent against a stale view.
- [Fields changed elsewhere are not shown until the next re-read] → only moves and creates exist in this slice, and both are covered.
- [TypeScript 6 is not the newest major] → dev-only; move to 7 when `typescript-eslint` supports it.
- [HTML drag and drop differences between Chromium and WebKit, including auto-scroll and the drag image] → checks run in both; the keyboard path does not depend on it.
- [`min-release-age` delays security fixes] → `npm audit fix` refuses loudly; add the package to `min-release-age-exclude` on purpose when a fix matters.
- [Vite's proxy buffering the stream or altering `Host` or `Origin`] → checked in task 3.7; if it misbehaves, the dev setup is fixed, not the specs.
- [Something in the app or a future dependency needs inline styles or `eval`, which the content security policy blocks] → lint rules, `check:dist` and the policy on the preview server catch it before the real server does; the policy is not loosened for convenience.
- [The preview server answers missing assets and malformed paths with `index.html` where the real server answers a JSON 404] → no scenario relies on either; the checks are rerun against the real server once `add-web-app-serving` is built.
- [Hand-written types drift from the server] → the contract test against the OpenAPI snapshot, refreshed whenever the backend changes.
- [The mock-up shows things this slice does not build (per-board counts on the board tabs, Undo, the live toast, the card panel)] → the proposal's table and `design/board-mockup/README.md` mark them as later; the builder leaves them out.
- [Relative links from the specs to `design/` break when the change is archived and its folder moves] → the pictures are illustrations only and the spec text stands without them; after archiving, the links are re-pointed once in the main specs.

## Migration Plan

None: `web/` is new and has no data. Rolling back means deleting `web/`. The server is not touched.
