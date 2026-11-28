# Design

## Context

See `proposal.md` for why and what, and the two delta specs for behaviour. This change sits on the first slice, `add-card-store-and-move-events`, as built in `server/`:

- `__main__.py` reads `Settings` from the environment (`config.py`), builds the store, the event hub and the board service, calls `create_app(service, hub)` and runs uvicorn on `127.0.0.1` with one worker. A `ConfigError` or `StoreError` prints one line and exits with status 2.
- `create_app` (`api.py`) builds a FastAPI app with `redirect_slashes=False`, adds the pure ASGI `RequestGuard` (`safety.py`) with `add_middleware`, registers the error handlers that turn every refusal into `{"error": ...}`, and includes one `APIRouter(prefix="/api/v1")`. `/api/docs` and `/api/openapi.json` are FastAPI's own routes.
- A path no route matches reaches the router's default handler, which raises a 404 `HTTPException`; the error handler turns it into `{"error": "Not Found"}`. A path a route matches with the wrong method gets 405 from the router.
- uvicorn runs with its plain `h11` protocol (no `[standard]` extras). It puts the percent-decoded path in `scope["path"]` (with `%2F` decoded to `/`) and the bytes as sent in `scope["raw_path"]`, and does not normalise `.` or `..`.

The web app (`add-web-board`, decision 13) builds with Vite to `web/dist/`: one `index.html` with root-relative references, and fingerprinted files under `assets/`. It must run in a WebView with no network beyond the Kaban server.

## Goals / Non-Goals

**Goals:**

- Meet every scenario in both specs with one small, plain module that the owner can review in one sitting.
- Leave the API, its router and the request-safety middleware exactly as they are, including the order of checks and every API status code.
- Make path traversal impossible by construction, not by a single check that might be bypassed.
- Keep the behaviour language-neutral, so a Go rewrite can pass the same checks.

**Non-Goals:**

- Conditional requests (304), compression, precompressed files, `Range` as a contract (decision 9).
- Shipping the built app inside the server's package or the macOS app (decision 10).
- Any change to `web/` or to `add-web-board`.
- A Content Security Policy on API responses (it would break `/api/docs`, which loads its script from a CDN).

## Decisions

### 1. Where the web app sits: the router's default handler

The web app is a plain ASGI callable, `WebApp`, in a new module `web.py`. `create_app` takes an optional `web_dir: Path | None`; when it is given, it sets `app.router.default = WebApp(web_dir)`. Nothing else in `create_app` changes.

Starlette's router tries every route first. A full match is handled by its route; a partial match (right path, wrong method) answers 405 as today; only when no route matches at all does the router call `default`. So:

- Every API route, `/api/docs` and `/api/openapi.json` are untouched, and `DELETE /api/v1/boards` still answers 405 from the router.
- The request has already passed `RequestGuard` (Host 421, Origin 403, content type 415, size 413), because the guard wraps the whole FastAPI app. The order of checks in the `request-safety` spec is therefore kept without any new code.
- `WebApp` runs inside FastAPI's exception middleware, so it refuses by raising `HTTPException(404)` or `HTTPException(405, headers={"Allow": "GET, HEAD"})`, and the existing handler writes the JSON body. Errors in `WebApp` hit the existing 500 handler.

Without `KABAN_WEB_DIR`, `default` stays the router's own `not_found`, so the server is byte-for-byte the same as today.

Rejected:

- `app.mount("/", ...)` after the API router. A mount at `/` fully matches every path, and the router stops at the first full match, before it would use a partial one. `DELETE /api/v1/boards` would then reach the mount instead of answering 405, which changes the API.
- A catch-all route `/{path:path}` for `GET` and `HEAD`. Its partial match would turn `POST /api/nosuch` from 404 into 405, again changing the API.
- A new outer ASGI layer that splits by path before FastAPI. It works, but it moves `RequestGuard` out of `create_app` and duplicates error handling for the web side.
- Handling the app in the 404 exception handler. It works, but serving files from an error handler hides the main path of the feature in the wrong place.

### 2. What `WebApp` does with a request

In this order; the first rule that applies answers:

1. **API space.** If the decoded path is `/api` or begins with `/api/`, raise 404. (Only reached when no API route matched, so this is exactly today's answer.)
2. **Method.** If the method is not `GET` or `HEAD`, raise 405 with `Allow: GET, HEAD`. This comes before any path check, so a write never touches the file system.
3. **Malformed path.** Raise 404 if `raw_path` contains `%2F` or `%5C` in any case; if `urllib.parse.unquote_to_bytes(raw_path)` is not valid UTF-8; or if the decoded path contains `\`, a character of category Cc, or `//`, or has a segment equal to `.` or `..`. `raw_path` is used for the encoded-slash and UTF-8 rules because uvicorn has already decoded `%2F` and replaced invalid bytes in `scope["path"]`.
4. **Find the file.** Split the decoded path on `/`, dropping the leading empty part and a trailing empty part. If any segment starts with `.`, there is no file. Otherwise resolve `root = web_dir.resolve()` and `candidate = root.joinpath(*segments).resolve()`, both on this request. The candidate is a file only if `candidate.is_relative_to(root)`, it is not `root` itself, and `candidate.is_file()` (a regular file after following links).
5. **Answer with the file** if there is one: a `FileResponse` with the content type from the table (decision 4), the cache header (decision 5) and the two security headers (decision 6).
6. **Missing asset.** If the decoded path begins with `/assets/`, raise 404.
7. **Page address.** Otherwise apply step 4 to `index.html`; if it is a file, answer with it as `text/html; charset=utf-8`, `Cache-Control: no-cache` and the security headers; if not, raise 404.

Why traversal is impossible by construction: the only paths ever opened are `resolve()`d and then checked to be inside the `resolve()`d root, so `..`, symbolic links (to files or folders) and absolute segments cannot escape, whatever slipped past step 3. Step 3 is defence in depth and makes the refusal visible as a 404 instead of a silent fallback. Joining segments (never the raw string) means a segment can never be an absolute path. Resolving the root on every request lets the operator point `KABAN_WEB_DIR` at a symbolic link and swap its target for a new release.

The file is opened by `FileResponse` after the check, so a file swapped for a link between check and open (a race) could in theory be read. The folder is written only by the owner's own build, on the owner's machine; this is accepted and noted under Risks.

### 3. Fresh reads, start-time check once

Files are looked up and read on every request; nothing is cached in memory. A rebuild (`npm run build` replaces `index.html` and adds new `assets/` files) is served at once, and a missing file is found missing at once. The cost is a few `stat` calls and a `realpath` per request, which is nothing at this scale.

The start-time check (decision 7) catches a wrong setting before the server listens. After start, a vanished `index.html` makes page addresses answer 404 rather than stopping the server, because a rebuild deletes and rewrites `dist/` for a moment.

Rejected: reading the folder into memory at start. It gives an allow-list for free, but a rebuild would then serve an `index.html` that names deleted assets until a restart, which is the most common development mistake with a long-lived server.

### 4. Content types from a fixed table

`web.py` holds the table in the `web-app-serving` spec as a dictionary keyed by lowercase extension. Anything else is `application/octet-stream`.

Rejected: Python's `mimetypes`. It reads the operating system's MIME files, so the same file could get different types on a Mac, in a container and on Linux, and a rewrite could not match it. A fixed table is the contract and is the same everywhere. Text types carry `charset=utf-8`, because Vite writes UTF-8 and a browser otherwise guesses.

### 5. Caching

- `index.html`, and every file outside `/assets/`: `Cache-Control: no-cache`. The browser may keep a copy but must ask again before using it, so a rebuild shows on the next load.
- Files under `/assets/`: `Cache-Control: public, max-age=31536000, immutable`. Vite puts a content hash in every file name under `assets/`, so a name never gets different bytes; a year is the usual maximum.

The server relies on that naming rule and does not check it. If someone puts an unfingerprinted file under `assets/`, browsers may keep an old copy for a year; the `README.md` section says so.

`FileResponse` also sends `ETag` and `Last-Modified`, which let a browser revalidate cheaply if a later change adds 304 support. They are not part of the contract.

### 6. Security headers on served files

Every answer with a file or `index.html` carries:

- `Content-Security-Policy: default-src 'self'; img-src 'self' data:; font-src 'self' data:; object-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'`
- `X-Content-Type-Options: nosniff`

Why each part:

- `default-src 'self'` covers scripts, styles, `fetch`, `EventSource`, workers and the manifest: the app may load and connect only to its own origin. This is what the app must do anyway to work in a WebView with no network (`add-web-board` decision 13), and it blocks inline scripts and `eval`, so an injected card title cannot run code even if a rendering bug lets markup through. Inline `<style>` and `style="..."` in markup are blocked; styles set through the CSSOM are allowed. `add-web-board` decision 20 lists how the app keeps to this, and its build check fails on inline scripts and styles.
- `img-src` and `font-src` add `data:` because Vite by default inlines small images and fonts as `data:` URLs. The web board's build turns that inlining off and inlines nothing (`add-web-board` decision 20), so the allowance is unused by today's app; it is kept as confirmed at review, so a build setting does not need a server change.
- `object-src 'none'` and `base-uri 'none'`: the app uses no plugins and no `<base>`; both are standard hardening.
- `form-action 'none'`: the app's forms are handled in script and never submitted natively; a native submission would be a bug.
- `frame-ancestors 'none'`: the Host check does not stop a foreign page from framing `http://127.0.0.1:4100/` in the owner's browser, because the framed request's `Host` is the loopback name. Without this, a foreign page could overlay the board and trick the owner into dragging cards.
- `nosniff`: with a fixed table and an `application/octet-stream` fallback, the browser must not guess a type and run a file as a script or a page.

The policy is also sent on files, not only on `index.html`: an SVG under `/assets/` opened directly is a document that could run script.

Not added, for lack of a testable reason: `Referrer-Policy` (the app makes no requests to other origins), `X-Frame-Options` (superseded by `frame-ancestors`, which both target engines support), `Cross-Origin-*-Policy` (nothing secret in the app's files, and the data is behind the API's own checks), HSTS (plain HTTP on loopback).

### 7. Configuration and the start-time check

`Settings` gains `web_dir: Path | None`. `load_settings` reads `KABAN_WEB_DIR`: unset is `None`, the empty string is a `ConfigError`, anything else is a `Path` (relative to the working directory, like `KABAN_DATA_DIR`).

A new function `check_web_dir(web_dir, data_dir)` in `web.py` raises `ConfigError` when:

- `web_dir` is not an existing folder (after following links);
- `index.html` is not a file by the rule of decision 2 step 4 (a regular file, inside the resolved folder after following links);
- `web_dir.resolve()` and `data_dir.resolve()` are equal or one `is_relative_to` the other. `resolve()` works for a data directory that does not exist yet.

`main()` calls it right after `load_settings` and before `make_store`, so a bad web folder neither creates the data directory nor listens; the existing `except` prints one line and exits with status 2. The check creates nothing.

The setting is read once at start, like the others; the folder's contents are not (decision 3).

### 8. No new dependency

Everything needed is already installed: Starlette's `FileResponse` (streams the file, sets `Content-Length`, answers `HEAD` with headers only), `HTTPException`, and `pathlib` and `urllib.parse` from the standard library. Rejected: Starlette's `StaticFiles`. It has no fallback to `index.html`, redirects folders to a trailing slash when `html=True`, answers a wrong method with a plain-text 405 that is not the JSON error body, and takes content types from `mimetypes`. Adapting it would be more code than the module it replaces.

### 9. What is deliberately not promised

`FileResponse` honours `Range` (206) and sends `Accept-Ranges`, `ETag` and `Last-Modified`. The specs neither require nor forbid these, so a rewrite may drop them. No 304 handling, no gzip or Brotli, no precompressed `.gz` or `.br` files: on loopback the transfer cost is negligible.

### 10. How the built app gets to the folder

- **Development:** unchanged from `add-web-board` decision 15. Day to day the owner uses Vite's dev server on `127.0.0.1:5173`, which proxies `/api` to Kaban. To try the built app on Kaban itself: `npm run build` in `web/`, then start Kaban with `KABAN_WEB_DIR=web/dist` (relative to the repository root, where the README's start command runs). A later rebuild is picked up without a restart.
- **Black-box checks of the web board:** once this change lands, they can run against `http://127.0.0.1:4100/` with `KABAN_WEB_DIR` naming a fresh `web/dist`, instead of the preview server.
- **Release:** this change only serves a folder the operator names. Bundling `web/dist` into the Python wheel (as package data, with a default for `KABAN_WEB_DIR`) is left for later, because it would make building the server need Node and couples two release cycles. The planned `add-macos-background-service` change sets an absolute `KABAN_DATA_DIR`; it will set `KABAN_WEB_DIR` the same way, to wherever the release puts the built files. Whether the macOS app carries its own copy of the files and points the server at them is for that app's repo.

### 11. What a Go rewrite must preserve

Added to the contract of the first slice's decision 1:

- The setting `KABAN_WEB_DIR`, unset meaning no app; the start-time refusals (empty, missing, not a folder, no `index.html` file, overlap with the data directory) with a non-zero exit before listening.
- The API space: `/api` and every path under `/api/`, after percent-decoding, never answered by the web app.
- The order: request-safety checks, then 405 for any method but `GET` and `HEAD`, then the malformed-path 404, then file, missing-asset 404 or `index.html`.
- The malformed-path rules, hidden segments, folders never listed or redirected, symbolic links only inside the resolved folder, fresh reads.
- The content type table and `application/octet-stream` fallback; the two `Cache-Control` values; the exact CSP directives and `nosniff`; `Allow: GET, HEAD` on 405; no `Access-Control-*` headers.

A rewrite may change freely: error wording, whether `ETag`, `Last-Modified`, `Accept-Ranges` and ranges are supported, chunking, and how it guards against the check-then-open race (Go's `os.Root`, for example, opens files without leaving the folder).

## Risks / Trade-offs

- [A file swapped for an outside link between the check and the open] → only the owner writes the folder; a rewrite can open within the root atomically; revisit if the folder ever comes from elsewhere.
- [A hard link inside the folder to a file outside cannot be told apart from a normal file] → same as above: the folder is the owner's own build output.
- [On a case-insensitive file system (macOS default), `/ASSETS/APP.JS` may find `assets/app.js`] → it is still a file inside the folder, so nothing leaks; the path is outside `/assets/` as written, so it gets `no-cache`, which is harmless.
- [An unfingerprinted file put under `assets/` is cached for a year] → documented in the README; Vite fingerprints everything it writes there.
- [The CSP blocks something the app's build needs, such as an inline script added by a plugin] → `add-web-board` requires the app to run under exactly this policy with no violations, checks its build for inline scripts and styles, and sends the same policy from its preview server, so a violation shows before this change lands as well as after.
- [A rebuild empties `dist/` for a moment and page loads answer 404] → expected and visible; reload after the build finishes.
- [Setting `router.default` relies on a Starlette router attribute] → it is a documented constructor argument (`default=`) of Starlette's router, read on every unmatched request; a unit test pins the behaviour, and a framework upgrade that breaks it fails that test.

## Migration Plan

None for data. The setting is off by default, so deploying this change alters nothing until `KABAN_WEB_DIR` is set. Rolling back means unsetting it, or reverting the change.
