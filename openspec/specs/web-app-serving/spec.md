# web-app-serving Specification

## Purpose

Lets the server answer requests outside its API with a built single-page web app from a configured folder, so the app and the API share one loopback address and the app's own page addresses survive a reload, without ever disclosing a file outside that folder. In the scenarios, `W` is the folder named by `KABAN_WEB_DIR`, filled by the checker before the server starts; the server is running unless a scenario says otherwise, and "a JSON `error` body" means a JSON object whose `error` is a non-empty string.

## Requirements

### Requirement: Files in the folder are served
A `GET` of a path outside the API space that names a regular file in `W` SHALL answer 200 with exactly that file's bytes. The path is percent-decoded and taken relative to `W`; the query string SHALL be ignored.

#### Scenario: A file under assets
- **GIVEN** `W` holds `index.html` and `assets/app-1a2b3c.js`
- **WHEN** a client sends `GET /assets/app-1a2b3c.js`
- **THEN** the response status is 200 and the body is exactly the bytes of `W/assets/app-1a2b3c.js`

#### Scenario: A file at the top and a nested file
- **GIVEN** `W` holds `index.html`, `favicon.ico` and `assets/fonts/body-9f8e.woff2`
- **WHEN** a client sends `GET /favicon.ico` and `GET /assets/fonts/body-9f8e.woff2`
- **THEN** each response is 200 with exactly the bytes of that file

#### Scenario: index.html by name
- **WHEN** a client sends `GET /index.html`
- **THEN** the response status is 200 and the body is exactly the bytes of `W/index.html`

#### Scenario: Query string is ignored
- **GIVEN** `W` holds `assets/app-1a2b3c.js`
- **WHEN** a client sends `GET /assets/app-1a2b3c.js?v=2`
- **THEN** the response status is 200 and the body is exactly the bytes of `W/assets/app-1a2b3c.js`

#### Scenario: Percent-encoded file names
- **GIVEN** `W` holds `assets/my file.txt` and `assets/café.txt`
- **WHEN** a client sends `GET /assets/my%20file.txt` and `GET /assets/caf%C3%A9.txt`
- **THEN** each response is 200 with exactly the bytes of that file

#### Scenario: Binary file is sent unchanged
- **GIVEN** `W` holds `assets/logo-77aa.png`, containing every byte value from 0 to 255
- **WHEN** a client sends `GET /assets/logo-77aa.png`
- **THEN** the response status is 200 and the body is exactly the bytes of that file

### Requirement: Page addresses answer index.html
A `GET` of a path outside the API space and outside `/assets/` that names no regular file in `W` SHALL answer 200 with exactly the bytes of `W/index.html` and the content type `text/html; charset=utf-8`.

#### Scenario: The root
- **WHEN** a client sends `GET /`
- **THEN** the response status is 200, the body is exactly the bytes of `W/index.html`, and the media type is `text/html`

#### Scenario: Reloading a board page
- **GIVEN** board `factory` exists and no board `nosuch` exists
- **WHEN** a client sends `GET /boards/factory`, `GET /boards/factory/`, `GET /boards/factory?from=bookmark` and `GET /boards/nosuch`
- **THEN** each response is 200 with exactly the bytes of `W/index.html` and the media type `text/html`

#### Scenario: Unknown file name outside assets
- **GIVEN** `W` holds no `robots.txt` and no `missing.png`
- **WHEN** a client sends `GET /robots.txt` and `GET /missing.png`
- **THEN** each response is 200 with exactly the bytes of `W/index.html`

#### Scenario: Paths that only start like the API
- **WHEN** a client sends `GET /apix`, `GET /api.json` and `GET /v1/boards`
- **THEN** each response is 200 with exactly the bytes of `W/index.html`

### Requirement: Missing assets answer 404
A `GET` of a path beginning with `/assets/` that names no regular file in `W` SHALL answer 404 with the JSON `{"error": ...}` body, never with `index.html`.

#### Scenario: Missing fingerprinted file
- **GIVEN** `W` holds `assets/app-1a2b3c.js` but no `assets/app-000000.js`
- **WHEN** a client sends `GET /assets/app-000000.js`
- **THEN** the response status is 404 with a JSON `error` body, and the body is not the bytes of `W/index.html`

#### Scenario: Assets folder itself
- **WHEN** a client sends `GET /assets/`
- **THEN** the response status is 404 with a JSON `error` body

### Requirement: The API space is never the app
No request in the API space (the path `/api` and every path beginning with `/api/`, compared after percent-decoding) SHALL be answered with a file from `W` or with `index.html`; it SHALL be answered exactly as it would be without `KABAN_WEB_DIR`.

#### Scenario: Unknown API path
- **WHEN** a client sends `GET /api/v1/nosuch`, `GET /api` and `GET /api/`
- **THEN** each response is 404 with a JSON `error` body, and no body is the bytes of `W/index.html`

#### Scenario: A file in the folder under api
- **GIVEN** `W` holds `api/x.js` and `api/v1/boards`
- **WHEN** a client sends `GET /api/x.js` and `GET /api/v1/boards`
- **THEN** the first response is 404 with a JSON `error` body
- **AND** the second is 200 with the JSON body `{"boards": [...]}` of the `boards` spec, not the file's bytes

#### Scenario: Encoded API prefix
- **WHEN** a client sends `GET /%61pi/v1/nosuch`
- **THEN** the response status is 404 with a JSON `error` body, not the bytes of `W/index.html`

#### Scenario: API writes still work
- **WHEN** a client sends `POST /api/v1/boards` with `{"key": "alpha", "name": "Alpha", "actor": "owner"}`, then `POST /api/nosuch` with `{"actor": "owner"}`, then `DELETE /api/v1/boards`
- **THEN** the responses are 201, then 404 with a JSON `error` body, then 405 with a JSON `error` body

### Requirement: Content types
A served file SHALL carry the `Content-Type` that its extension, compared case-insensitively, maps to in the scenario "Content type table", and `application/octet-stream` for any other extension or none. Values are compared case-insensitively, ignoring spaces around `;`.

#### Scenario: Content type table
- **GIVEN** `W` holds a file under `assets/` for each extension below
- **WHEN** a client sends a `GET` for each
- **THEN** each response's `Content-Type` is the value listed:
  - `.html`: `text/html; charset=utf-8`
  - `.js` and `.mjs`: `text/javascript; charset=utf-8`
  - `.css`: `text/css; charset=utf-8`
  - `.json` and `.map`: `application/json`
  - `.webmanifest`: `application/manifest+json`
  - `.txt`: `text/plain; charset=utf-8`
  - `.svg`: `image/svg+xml`
  - `.png`: `image/png`
  - `.jpg` and `.jpeg`: `image/jpeg`
  - `.gif`: `image/gif`
  - `.webp`: `image/webp`
  - `.avif`: `image/avif`
  - `.ico`: `image/x-icon`
  - `.woff2`: `font/woff2`
  - `.woff`: `font/woff`
  - `.ttf`: `font/ttf`
  - `.otf`: `font/otf`
  - `.wasm`: `application/wasm`

#### Scenario: Unknown and missing extensions
- **GIVEN** `W` holds `assets/data.xyz` and `assets/LICENSE`
- **WHEN** a client sends `GET /assets/data.xyz` and `GET /assets/LICENSE`
- **THEN** each response's `Content-Type` is `application/octet-stream`

#### Scenario: Extension case does not matter
- **GIVEN** `W` holds `assets/APP-1A2B.JS`
- **WHEN** a client sends `GET /assets/APP-1A2B.JS`
- **THEN** the response's `Content-Type` is `text/javascript; charset=utf-8`

### Requirement: HEAD requests
A `HEAD` of a path outside the API space SHALL answer with the status, `Content-Type`, `Cache-Control`, `Content-Security-Policy` and `X-Content-Type-Options` that a `GET` of the same path answers with, and with an empty body.

#### Scenario: HEAD of a file and of a page address
- **GIVEN** `W` holds `assets/app-1a2b3c.js`
- **WHEN** a client sends `HEAD /assets/app-1a2b3c.js` and `HEAD /boards/factory`
- **THEN** each response has the same status and the same values of those five headers as the `GET` of the same path, and an empty body

#### Scenario: HEAD of a missing asset
- **WHEN** a client sends `HEAD /assets/missing.js`
- **THEN** the response status is 404 and the body is empty

### Requirement: Caching
A response with `index.html`, whether by name or for a page address, and a response with any file outside `/assets/` SHALL carry `Cache-Control: no-cache`. A response with a file under `/assets/` SHALL carry `Cache-Control: public, max-age=31536000, immutable`.

#### Scenario: index.html is not cached
- **WHEN** a client sends `GET /`, `GET /index.html` and `GET /boards/factory`
- **THEN** each response carries `Cache-Control: no-cache`

#### Scenario: Assets are cached for a long time
- **GIVEN** `W` holds `assets/app-1a2b3c.js` and `assets/fonts/body-9f8e.woff2`
- **WHEN** a client sends a `GET` for each
- **THEN** each response carries `Cache-Control: public, max-age=31536000, immutable`

#### Scenario: Other files are not cached
- **GIVEN** `W` holds `favicon.ico`
- **WHEN** a client sends `GET /favicon.ico`
- **THEN** the response carries `Cache-Control: no-cache`

### Requirement: Security headers
Every response with a file or `index.html` SHALL carry `X-Content-Type-Options: nosniff` and a `Content-Security-Policy` with exactly the directives `default-src 'self'`, `img-src 'self' data:`, `font-src 'self' data:`, `object-src 'none'`, `base-uri 'none'`, `form-action 'none'` and `frame-ancestors 'none'`. Responses in the API space SHALL NOT carry a `Content-Security-Policy`.

#### Scenario: Headers on the app
- **GIVEN** `W` holds `assets/app-1a2b3c.js` and `assets/logo.svg`
- **WHEN** a client sends `GET /`, `GET /boards/factory`, `GET /assets/app-1a2b3c.js` and `GET /assets/logo.svg`
- **THEN** each response carries `X-Content-Type-Options: nosniff`
- **AND** each carries one `Content-Security-Policy` header which, split on `;` with surrounding spaces removed and empty parts dropped, is exactly the seven directives of this requirement, in any order

#### Scenario: No policy on the API
- **WHEN** a client sends `GET /api/v1/boards`
- **THEN** the response status is 200 and it carries no `Content-Security-Policy` header

### Requirement: Malformed paths are refused
A `GET` or `HEAD` outside the API space SHALL answer 404 with the JSON `{"error": ...}` body, never a file or `index.html`, when its raw path contains `%2F` or `%5C` (any case), or its percent-decoded path is not valid UTF-8, contains a backslash, a control character (U+0000 to U+001F, U+007F to U+009F) or `//`, or has a `.` or `..` segment.

#### Scenario: Dot segments
- **WHEN** a client sends, exactly as written and without normalising them, `GET /../index.html`, `GET /assets/../index.html`, `GET /./index.html` and `GET /boards/..`
- **THEN** each response is 404 with a JSON `error` body

#### Scenario: Encoded dot segments
- **WHEN** a client sends `GET /%2e%2e/index.html`, `GET /assets/%2E%2E/index.html` and `GET /.%2e/index.html`
- **THEN** each response is 404 with a JSON `error` body

#### Scenario: Encoded slashes and backslashes
- **WHEN** a client sends `GET /assets%2Fapp-1a2b3c.js`, `GET /assets%2fapp-1a2b3c.js`, `GET /assets%5Capp-1a2b3c.js` and `GET /assets\app-1a2b3c.js`
- **THEN** each response is 404 with a JSON `error` body

#### Scenario: Doubled slashes
- **WHEN** a client sends `GET //index.html` and `GET /assets//app-1a2b3c.js`
- **THEN** each response is 404 with a JSON `error` body

#### Scenario: Control characters and bad encodings
- **WHEN** a client sends `GET /index.html%00.js`, `GET /boards/%0Afactory` and `GET /%FF%FE.txt`
- **THEN** each response is 404 with a JSON `error` body

### Requirement: Nothing outside the folder is disclosed
No response SHALL contain the contents of a file outside `W`, whatever the path. A symbolic link inside `W` SHALL count as a file only when its target, after following every link, is a regular file inside `W`; `W` itself MAY be a symbolic link.

#### Scenario: Traversal attempts
- **GIVEN** `W` is the folder `P/web` and the file `P/secret.txt` holds the unique text `kaban-secret-marker`
- **WHEN** a client sends, without normalising them, `GET /../secret.txt`, `GET /assets/../../secret.txt`, `GET /%2e%2e/secret.txt`, `GET /..%2Fsecret.txt`, `GET /..%5Csecret.txt`, `GET //<P>/secret.txt` and `GET /%2F<P>/secret.txt`, where `<P>` is the absolute path of `P` without its leading slash
- **THEN** no response body contains `kaban-secret-marker`, and each response is 404 with a JSON `error` body

#### Scenario: Symbolic link to a file outside
- **GIVEN** `W` is `P/web`, `P/secret.txt` holds `kaban-secret-marker`, and `W/leak.txt` and `W/assets/leak.txt` are symbolic links to `P/secret.txt`
- **WHEN** a client sends `GET /leak.txt` and `GET /assets/leak.txt`
- **THEN** neither body contains `kaban-secret-marker`
- **AND** the first response is 200 with exactly the bytes of `W/index.html`, and the second is 404 with a JSON `error` body

#### Scenario: Symbolic link to a folder outside
- **GIVEN** `W` is `P/web`, `P/secret.txt` holds `kaban-secret-marker`, and `W/out` is a symbolic link to `P`
- **WHEN** a client sends `GET /out/secret.txt`
- **THEN** the response is 200 with exactly the bytes of `W/index.html` and does not contain `kaban-secret-marker`

#### Scenario: Symbolic link inside the folder
- **GIVEN** `W` holds `assets/app-1a2b3c.js` and `assets/app.js`, a symbolic link to `app-1a2b3c.js`
- **WHEN** a client sends `GET /assets/app.js`
- **THEN** the response status is 200 and the body is exactly the bytes of `W/assets/app-1a2b3c.js`

#### Scenario: Folder named through a symbolic link
- **GIVEN** `P/release-1` holds `index.html` and `assets/app-1a2b3c.js`, and `KABAN_WEB_DIR` names `P/current`, a symbolic link to `P/release-1`
- **WHEN** the server is started and a client sends `GET /` and `GET /assets/app-1a2b3c.js`
- **THEN** each response is 200 with exactly the bytes of the matching file in `P/release-1`

### Requirement: Hidden files are not served
A path with a segment that starts with `.` SHALL count as naming no file, even when such a file exists in `W`.

#### Scenario: Hidden files
- **GIVEN** `W` holds `.env` with the text `kaban-hidden-marker`, `.git/config`, and `assets/.DS_Store`
- **WHEN** a client sends `GET /.env`, `GET /.git/config` and `GET /assets/.DS_Store`
- **THEN** no response body contains `kaban-hidden-marker` or the bytes of `W/.git/config`
- **AND** the first two responses are 200 with exactly the bytes of `W/index.html`, and the third is 404 with a JSON `error` body

### Requirement: Folders are not listed or redirected
A path that names a folder in `W` SHALL count as naming no file: the server SHALL NOT list a folder's contents or answer with a redirect.

#### Scenario: Folders
- **GIVEN** `W` holds `docs/guide.txt` and `assets/fonts/body-9f8e.woff2`
- **WHEN** a client sends `GET /docs`, `GET /docs/`, `GET /assets` and `GET /assets/fonts`
- **THEN** the first three responses are 200 with exactly the bytes of `W/index.html`, the fourth is 404 with a JSON `error` body
- **AND** no response is a redirect, carries a `Location` header, or contains the text `guide.txt` or `body-9f8e.woff2`

### Requirement: Files are read on each request
The server SHALL answer each request from the files in `W` at the time of that request: files added, replaced or removed after start SHALL be served, served with their new bytes, or no longer served, without a restart.

#### Scenario: Rebuild without a restart
- **GIVEN** `W` holds `index.html` and `assets/app-1a2b3c.js`
- **WHEN** after start `W/index.html` is replaced with new bytes, `W/assets/app-4d5e6f.js` is added and `W/assets/app-1a2b3c.js` is removed
- **THEN** `GET /` answers 200 with the new bytes of `W/index.html`, `GET /assets/app-4d5e6f.js` answers 200 with that file's bytes, and `GET /assets/app-1a2b3c.js` answers 404 with a JSON `error` body

### Requirement: index.html missing after start
When `W/index.html` is not a regular file at the time of a request that would be answered with it, the server SHALL answer 404 with the JSON `{"error": ...}` body and keep running.

#### Scenario: index.html removed and restored
- **GIVEN** `W` holds `index.html` and `assets/app-1a2b3c.js`
- **WHEN** after start `W/index.html` is removed and a client sends `GET /` and `GET /assets/app-1a2b3c.js`, and then `W/index.html` is written again and the client sends `GET /`
- **THEN** the first response is 404 with a JSON `error` body, the second is 200 with the file's bytes, and the third is 200 with the bytes of the new `W/index.html`

### Requirement: Only GET and HEAD outside the API
A request outside the API space with a method other than `GET` or `HEAD` that passes the request-safety checks SHALL answer 405 with the JSON `{"error": ...}` body and the header `Allow: GET, HEAD`, whatever its path, and SHALL change no file in `W` and nothing in the data directory.

#### Scenario: Write methods are refused
- **GIVEN** `W` holds `index.html` and `assets/app-1a2b3c.js`
- **WHEN** a client sends `POST /boards` with `{"key": "other", "name": "Other", "actor": "owner"}`, `PUT /index.html` with `Content-Type: application/json` and `{}`, `DELETE /assets/app-1a2b3c.js` and `PATCH /` with `Content-Type: application/json` and `{}`
- **THEN** each response is 405 with a JSON `error` body and `Allow: GET, HEAD`
- **AND** every file in `W` is byte-for-byte unchanged and `GET /api/v1/boards` lists no board `other`

#### Scenario: Method is checked before the path
- **WHEN** a client sends `POST /../index.html` with `{"actor": "owner"}`, without normalising the path
- **THEN** the response status is 405 with a JSON `error` body

### Requirement: Request safety still applies
Requests outside the API space SHALL pass the checks of the `request-safety` spec (Host 421, Origin on POST, PATCH and PUT 403, content type on POST, PATCH and PUT 415, size 413) in that order, before any file is looked up or any method is refused.

#### Scenario: Foreign host on the app
- **GIVEN** `W` holds `assets/app-1a2b3c.js`
- **WHEN** a client sends `GET /`, `GET /boards/factory` and `GET /assets/app-1a2b3c.js`, each with `Host: rebind.example`
- **THEN** each response is 421 with a JSON `error` body, and no body is the bytes of a file in `W`

#### Scenario: Loopback host names are accepted
- **WHEN** a client sends `GET /` with `Host: localhost:<port>` and again with `Host: 127.0.0.1:<port>`
- **THEN** each response is 200 with exactly the bytes of `W/index.html`

#### Scenario: Origin, content type and size before the method
- **WHEN** a client sends `POST /boards` with `Origin: https://evil.example` and a JSON body; then `POST /boards` with `Content-Type: text/plain`; then `POST /boards` with a JSON body of 1,048,577 bytes
- **THEN** the responses are 403, 415 and 413, each with a JSON `error` body

#### Scenario: PATCH outside the API goes through the checks
- **WHEN** a client sends `PATCH /` with no `Content-Type` header and `{}`; then `PATCH /` with `Origin: https://evil.example`, `Content-Type: application/json` and `{}`
- **THEN** the responses are 415 and 403, each with a JSON `error` body

#### Scenario: PUT outside the API goes through the checks
- **WHEN** a client sends `PUT /index.html` with no `Content-Type` header and `{}`; then `PUT /index.html` with `Origin: https://evil.example`, `Content-Type: application/json` and `{}`
- **THEN** the responses are 415 and 403, each with a JSON `error` body, and `W/index.html` is byte-for-byte unchanged

#### Scenario: Reads of the app ignore the origin
- **WHEN** a client sends `GET /` with `Origin: https://evil.example`
- **THEN** the response status is 200 with exactly the bytes of `W/index.html`

### Requirement: No cross-origin access
No response to a request outside the API space SHALL carry an `Access-Control-Allow-Origin` header or any other header whose name begins with `Access-Control-`.

#### Scenario: Cross-origin read
- **WHEN** a client sends `GET /` and `GET /assets/app-1a2b3c.js`, each with `Origin: https://evil.example`
- **THEN** neither response carries a header whose name begins with `Access-Control-`

#### Scenario: Preflight is refused
- **WHEN** a client sends `OPTIONS /boards/factory` with `Origin: https://evil.example` and `Access-Control-Request-Method: GET`
- **THEN** the response status is 405 and it carries no header whose name begins with `Access-Control-`

### Requirement: Loopback only with the app
With `KABAN_WEB_DIR` set, the server SHALL still accept connections on the loopback address `127.0.0.1` only.

#### Scenario: App not reachable on another address
- **GIVEN** the server is running with `KABAN_WEB_DIR` set and the machine has a non-loopback IPv4 address
- **WHEN** a client connects to that address on the server's port
- **THEN** the connection is refused
