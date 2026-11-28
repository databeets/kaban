# Tasks

Start only after `add-card-store-and-move-events` is verified and archived (see `proposal.md`, "Order of the two changes"). A separate verifier writes the external black-box checks from the scenarios in `specs/`. They are not part of these tasks, and the builder does not write, edit or delete them. "The quality gate" means the four commands in the first slice's design decision 6, run from `server/`, all exiting 0. No new dependency is added (design decision 8).

## 1. Setting and start-time check

- [x] 1.1 Add `web_dir: Path | None` to `Settings` and read `KABAN_WEB_DIR` in `load_settings` (unset is `None`, the empty string is a `ConfigError`, anything else a `Path`); verify unit tests in `test_config.py` cover unset, empty, an absolute and a relative value, and that the three existing settings behave as before
- [x] 1.2 Add `check_web_dir(web_dir, data_dir)` in a new module `web.py` as in design decision 7; verify unit tests in a temporary directory raise `ConfigError` for a missing path, a regular file, a folder without `index.html`, an `index.html` that is a folder, an `index.html` linked to a file outside the folder, the same folder for both, data inside web and web inside data (including a data directory that does not exist yet), and accept sibling folders, an `index.html` linked to a file inside the folder, and a web folder that is itself a symbolic link; and that no check creates anything on disk
- [x] 1.3 Call `check_web_dir` in `main()` after `load_settings` and before `make_store`, and pass `settings.web_dir` to `create_app`; verify by running `kaban` with `KABAN_WEB_DIR` naming a missing folder and getting exit status 2, one line on stderr, no listening socket and no data directory created, and with a valid folder getting 200 from `GET /api/v1/boards`

## 2. Answering web app requests

- [x] 2.1 Add the content type table and the `application/octet-stream` fallback to `web.py` (design decision 4); verify a unit test checks every extension in the spec's "Content type table" scenario, an uppercase extension, an unknown extension and a name with no extension
- [x] 2.2 Add the malformed-path check of design decision 2 step 3, working on both `raw_path` and the decoded path; verify unit tests refuse every path in the spec's "Malformed paths are refused" scenarios (dot segments plain and encoded, `%2F`/`%2f`/`%5C`, a raw backslash, `//`, `%00`, `%0A`, `%FF%FE`) and accept `/`, `/boards/factory/`, `/assets/my%20file.txt` and `/assets/caf%C3%A9.txt`
- [x] 2.3 Add the file lookup of design decision 2 step 4 (hidden segments, resolve the root and the candidate on each request, inside-root and regular-file checks); verify unit tests in a temporary directory find a top-level file, a nested file and a link inside the folder, and find nothing for a folder, a hidden file, a hidden folder, a link to a file outside and a link to a folder outside, and that a file added or removed after the first lookup is found or not found on the next
- [x] 2.4 Add the `WebApp` ASGI callable with the order of design decision 2 (API space 404, 405 with `Allow: GET, HEAD`, malformed 404, file, missing asset 404, `index.html` or 404), the `Cache-Control` values of decision 5 and the two security headers of decision 6 on every file and `index.html` answer; verify unit tests with a test client over a minimal app using `WebApp` as its router default cover one case of each spec requirement in `web-app-serving` from "Files in the folder are served" to "Only GET and HEAD outside the API", including `HEAD` with an empty body and the same headers as `GET`, and the removal and restoring of `index.html`

## 3. Wiring into the app

- [x] 3.1 Give `create_app` an optional `web_dir` and set `app.router.default = WebApp(web_dir)` when it is given (design decision 1); verify the whole existing test suite still passes unchanged, and new tests in `test_api.py` show, with a web folder set: `GET /` answers `index.html`; `GET /api/v1/boards` answers the boards JSON even when the folder holds `api/v1/boards`; `GET /api`, `GET /api/`, `GET /api/v1/nosuch` and `GET /%61pi/v1/nosuch` answer the JSON 404; `POST /api/nosuch` answers 404 and `DELETE /api/v1/boards` 405, as without the folder; `GET /api/v1/boards` has no `Content-Security-Policy`; and, without a web folder, `GET /` and `POST /boards` still answer the JSON 404
- [x] 3.2 Add tests in `test_safety.py` (or `test_api.py`) that the request-safety checks run before `WebApp`: 421 for `GET /` with a foreign `Host`, 403 for `POST /boards` with a foreign `Origin`, 415 for `POST /boards` with `text/plain`, 413 for `POST /boards` with 1,048,577 bytes of JSON, and 405 for the same `POST` once it passes all four; and that no answer outside `/api/` carries an `Access-Control-` header, including `OPTIONS /boards/factory` with preflight headers; verify they pass
- [x] 3.3 Add a test that runs uvicorn in a background thread on a free port with a temporary web folder (as the stream test in the first slice does) and sends raw HTTP request lines over a socket for `/../secret.txt`, `/assets/../../secret.txt` and `//<absolute path>/secret.txt`, so that no client library normalises them; verify each answer is 404 and none contains the secret file's text

## 4. Documentation

- [x] 4.1 Add `KABAN_WEB_DIR` to the settings table in `README.md` (default: unset, no app), replace the sentence "every other path outside `/api/` answers 404" with what happens with and without the setting, and add a short "Serving the web app" section: `npm run build` in `web/`, then the start command with `KABAN_WEB_DIR=web/dist`, open `http://127.0.0.1:4100/`, rebuilds are served without a restart, and files under `assets/` must be fingerprinted because they are cached for a year; verify the documented commands work when copied as written (with a placeholder folder holding an `index.html` if `web/` is not built yet)

## 5. Integration

- [ ] 5.1 Run the quality gate on the whole project; verify all four commands exit 0
- [ ] 5.2 Build the web app if `web/` exists (otherwise use a hand-made folder with `index.html` and `assets/app-1a2b3c.js`), start the server with `KABAN_WEB_DIR` naming it, and with `curl` only check `GET /`, `GET /boards/factory`, one file under `/assets/` and `GET /assets/missing.js`; verify the statuses, the `Cache-Control`, `Content-Type`, `Content-Security-Policy` and `X-Content-Type-Options` headers match the spec, and that `GET /api/v1/boards` still answers 200
- [ ] 5.3 If the web app is built, open `http://127.0.0.1:4100/boards/factory` in a Chromium-based browser and in Safari, reload the page, and watch the developer console; verify the board loads after the reload and the console shows no Content Security Policy violation (report any to the owner rather than loosening the policy)

## Workflow follow-up

- Archive this change after `add-card-store-and-move-events` is archived and this change's checks pass, so its MODIFIED requirement applies to the archived `server-config` spec.
