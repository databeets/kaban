# Proposal

## Why

The web board (`add-web-board`) builds to a folder of static files, but today the Kaban server answers every path outside `/api/` with a JSON 404, so the app can only be opened through its own development or preview server. The owner wants one address, `http://127.0.0.1:4100/`, that serves both the API and the app, so a browser tab or the macOS app's WebView needs nothing but a running Kaban server, and a reload of `/boards/factory` still works.

The change is done when, from outside the server, a server started with a folder of built files answers `/` and every page address of the app with its `index.html`, answers each file in the folder with that file and the right headers, still answers the API exactly as before, never discloses a file outside that folder, and, started without the setting, behaves exactly as today.

## What Changes

- A new setting, `KABAN_WEB_DIR`, naming the folder of built web app files. When it is not set, nothing changes: every path outside the API answers the JSON 404 as today. When it is set, the folder must exist and hold an `index.html` at start, and must not overlap the data directory; otherwise the server exits with a configuration error without listening, like the other settings.
- The API space is made exact: the path `/api` and every path beginning with `/api/`. Nothing in it is ever answered with the app or a file from the folder; an unknown API path keeps the JSON 404.
- With the setting, a `GET` or `HEAD` of any other path answers with the file it names in the folder, or with `index.html` when it names no file, so the app's own addresses (`/`, `/boards/<key>`) and reloads work. Missing files under `/assets/` answer 404 instead, because they are never page addresses.
- Files are read from the folder on each request, so a rebuild is served without a restart.
- Content types come from a fixed table of extensions, with `application/octet-stream` for anything else.
- Caching: `index.html` and other files outside `/assets/` carry `Cache-Control: no-cache`; files under `/assets/`, which the build fingerprints, may be cached for a year and are marked immutable.
- Two response headers on every served file: a content security policy that allows loading only from the app's own origin (plus inline `data:` images and fonts) and forbids framing by other sites, and `X-Content-Type-Options: nosniff`.
- Safety: path traversal is refused (dot segments, encoded slashes and backslashes, doubled slashes, control characters, invalid encodings), symbolic links pointing outside the folder and hidden files are never served, directories are never listed or redirected, methods other than `GET` and `HEAD` outside the API answer 405, and no CORS headers are added. The Host, Origin, content-type and size checks and their order, and loopback-only listening, are unchanged and apply to these requests too.
- **BREAKING (only with the new setting):** with `KABAN_WEB_DIR` set, paths outside `/api/` no longer answer 404: `GET` and `HEAD` are served as above and other methods answer 405. Without the setting there is no change.

## Capabilities

### New Capabilities

- `web-app-serving`: how the server answers requests outside the API when a web app folder is configured: which file or `index.html` answers, content types, caching and security headers, refused paths and methods, fresh reads, and that request safety still applies.

### Modified Capabilities

- `server-config`: the requirement "API base path" changes (the API space is defined exactly, and paths outside it answer 404 only while no web app folder is set), and two requirements are added for the `KABAN_WEB_DIR` setting and its start-time checks.

## Order of the two changes

`server-config` exists so far only as a delta in `add-card-store-and-move-events`, which is implemented but not yet verified or archived, so `openspec/specs/` is still empty. This change builds on that delta: its MODIFIED requirement is the "API base path" requirement as written there. Therefore:

1. `add-card-store-and-move-events` is verified and archived first, which creates `openspec/specs/server-config/spec.md`.
2. Only then is this change implemented on top of the committed first slice, and archived after it.

If the first change's "API base path" requirement is edited before it is archived, this change's MODIFIED block must be re-copied from the new text before this change is approved.

## Impact

- `server/`: a new module for answering web app requests, the new setting in the configuration, the start-time checks in the start command, and the app factory taking the optional folder. No new dependency.
- HTTP: with the setting, `GET`/`HEAD` outside the API answer 200 with files or `index.html`, or 404; other methods there answer 405 with `Allow: GET, HEAD`. The API under `/api/` is unchanged.
- Configuration: new `KABAN_WEB_DIR`; `README.md` gains it in the settings table and a short "serving the web app" section.
- `add-web-board`: when this lands, its black-box checks run against `http://127.0.0.1:4100/` instead of its preview server. That change already requires the built app to run under exactly the content security policy above with no violations, checks its build for inline scripts and styles, and sends the same policy from its preview server (its design decisions 14, 15 and 20).
- Releases: this change only serves a folder the operator names. Shipping the built files inside the server's package, or inside the macOS app, is left for a later change (see `design.md`).

## Confirmed at review

All seventeen assumptions of the draft were accepted as written. The specs and design follow them.

Setting and start-up:

1. The setting is `KABAN_WEB_DIR`. When it is unset the server serves no app and behaves exactly as before this change.
2. A relative `KABAN_WEB_DIR` is resolved against the server's working directory, like `KABAN_DATA_DIR`.
3. A `KABAN_WEB_DIR` that is empty, does not exist, is not a folder, or has no `index.html` file stops the server at start with a non-zero exit, without listening.
4. A web folder that is the data directory, lies inside it, or contains it also stops the server at start, so card files can never be served as web files.

Fresh reads:

5. Files are read from disk on every request; only the start-time check happens once. A rebuild of the app is served without restarting the server.
6. If `index.html` disappears after start, page addresses answer 404 with the JSON error body until it is back, and the server keeps running.

Which addresses get the app:

7. `/api` itself and every path under `/api/` belong to the API and are never answered with the app.
8. A missing file under `/assets/` answers 404; any other path that names no file answers `index.html`.
9. Paths with `.` or `..` segments, an encoded slash or backslash, a doubled slash, a backslash, a control character or an encoding that is not valid UTF-8 answer 404 outright, not `index.html`.

Hidden files and links:

10. Hidden files and folders (a path segment starting with `.`) are never served as files.
11. Symbolic links are followed only when their target is inside the folder; a link pointing outside counts as no file. The folder itself may be a symbolic link.

Caching:

12. `index.html` and every file outside `/assets/` carry `Cache-Control: no-cache`; files under `/assets/` carry `Cache-Control: public, max-age=31536000, immutable`. This relies on the build never changing a file under `/assets/` without changing its name.

Security policy:

13. Every served file carries the content security policy `default-src 'self'; img-src 'self' data:; font-src 'self' data:; object-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'` and `X-Content-Type-Options: nosniff`; API responses carry neither.

Packaging:

14. The built app is served from the folder named by `KABAN_WEB_DIR` (for example `web/dist`), set by the operator or by the later background-service change. Bundling the built app into the server's package is a later change.

Small defaults:

15. Outside the API only `GET` and `HEAD` are answered; every other method, `OPTIONS` included, answers 405 with `Allow: GET, HEAD`, after the existing Origin, content-type and size checks. There is no CORS preflight.
16. Content types come from the fixed table in the `web-app-serving` spec; anything else is `application/octet-stream`.
17. Neither compression nor conditional requests (304) are promised. The server may send validators and honour ranges, but nothing depends on that.
