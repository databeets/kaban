# Design

## Context

See `proposal.md` for why and what, and the seven delta specs for behaviour. This change builds on five approved changes, all archived before it is built (proposal, "Order with the changes in flight"). References of the form "first design, decision N" point to the archived `2026-11-27-add-card-store-and-move-events`. "Workflow design, decision N" points to `add-board-workflows`, and "client design, decision N" to `add-command-line-client`.

The server as it will stand when this change is built:

- `safety.py` is an ASGI layer that runs the Host, Origin, content-type and size checks, in that order, for every request, before routing (first design, decision 19). POST, PATCH and PUT count as writes there (workflow design, decision 9).
- Every write goes through `BoardService`, under one writer lock (first design, decisions 9 and 21). Since the workflow change, `move_card` and `replace_workflow` ask the board's workflow for the kind of the actor's name (workflow design, decision 6).
- Request models in `requests.py` are strict Pydantic models with `actor: str` required, checked by the shared text rules in `text.py`.
- `__main__.py` reads settings from the environment (`config.py`), checks the web app folder, opens the store and runs uvicorn on `127.0.0.1` with uvicorn's default logging, which includes an access log line per request with its path and query.
- The console script is `kaban-server` (client design, decision 9).
- The client (`cli/`) uses the standard library only (client design, decision 2). Settings come from `settings.py`, HTTP from `kaban_client/client.py`, and errors are printed by `output.py`.
- The web app sends every request through `web/src/api/client.ts`, with `"actor": "owner"` in every write body.

## Goals / Non-Goals

**Goals:**

- One switch, `KABAN_TOKENS_FILE`. Without it the server runs exactly the code paths it runs today, apart from one branch that is skipped.
- One place where a token is checked, so that no write route can miss it, and one place where the body's `actor` is reconciled with the token's.
- Nothing secret at rest on the server: the tokens file holds hashes only.
- Formats a rewrite in another language can read and write with its standard library: the token, the tokens file and the HTTP behaviour.

**Non-Goals:**

- Protecting reads, encrypting transport, or anything for a server reachable from other machines.
- Rights per board, expiry, rotation schedules, or a token that may act as several names.
- Protecting against a program that runs as the owner's own user with his file access (see Risks).

## Decisions

### 1. The contract boundary

These become part of the contract (first design, decision 1), and a rewrite must keep them:

- the setting `KABAN_TOKENS_FILE`, its "set means on" rule, and every start refusal of `server-config`;
- the token form `kaban_` plus 64 lowercase hex characters;
- the tokens file: JSON with `version` 1 and `tokens`, the four entry keys and their forms, SHA-256 of the token's UTF-8 text in lowercase hex, mode 600 on creation, and "a regular file with one hard link, no group or other bits, no symbolic link" on reading, refused without waiting when it is a named pipe, a device or a folder;
- the `kaban-server token add | list | remove` commands, what goes to standard output and standard error, and their exit codes 0, 1 and 2;
- the header `Authorization: Bearer <token>` (scheme in any case), 401 with `WWW-Authenticate: Bearer realm="kaban"` and one fixed body, 403 for a mismatched `actor`, 503 for an unusable file, and their place in the order of checks;
- reads open; `actor` optional with identity on; events carrying the token's actor;
- the client's `KABAN_TOKEN` and `KABAN_TOKEN_FILE`, its plain-HTTP rule (`127.0.0.1` and `localhost` only, `localhost` meaning `127.0.0.1`), and the web app's storage key `kaban.accessToken` and its rule that only a page at `127.0.0.1` (or over HTTPS) takes a token.

A rewrite may change freely: the error texts (apart from the 403 naming the token's actor), the log lines and their wording, how the tokens file is cached or re-read (as long as a change applies at the next write), the id generator, and the module layout.

### 2. Token format, generation and hashing

- **Generation:** `"kaban_" + secrets.token_hex(32)`. `secrets` uses the operating system's random source and is the standard library's documented choice for security tokens. Checked in this session: `secrets.token_hex(32)` returns 64 characters on the project's Python.
- **Hashing:** `hashlib.sha256(token.encode("utf-8")).hexdigest()`. A single fast hash is the right tool here. Slow password hashes (scrypt, PBKDF2, Argon2) exist to make guessing low-entropy passwords expensive. A 256-bit random token cannot be guessed, so a slow hash would only add tens of milliseconds to every write. A keyed hash (HMAC with a second secret, a "pepper") was rejected: the second secret would need a file of its own with the same permissions, and it gains nothing while the tokens file is readable by its owner only.
- **Comparison:** the server hashes the presented token, then compares the digest with every entry's `sha256` using `hmac.compare_digest`, without stopping at the first match, and keeps the matching entry. Timing can then reveal at most something about a hash, from which no token can be recovered. The specs leave this out, because it cannot be observed from outside without measuring timing.
- **Form check first:** a header value that does not have the token form is refused before hashing. It gets the same 401 as any other refused token (`actor-identity`, "One answer for every refused token").
- **Not verified online in this planning session:** current published guidance (OWASP and others) on hashing high-entropy API tokens with a fast hash. The reasoning above follows the standard library's documentation and common practice for API tokens, such as prefixed tokens stored as SHA-256. The builder needs nothing beyond `secrets`, `hashlib` and `hmac`.
- **Ids:** `secrets.token_hex(4)`, drawn again if it collides with an id in the file. The id is independent of the token, so listing ids reveals nothing about any token.

### 3. The tokens file

```json
{
  "version": 1,
  "tokens": [
    {
      "id": "0a1b2c3d",
      "actor": "owner",
      "created": "2026-01-02T03:04:05Z",
      "sha256": "<64 lowercase hex characters>"
    }
  ]
}
```

**Reading** (`tokens.py`, used by the start, every write and every token command):

1. `os.open(path, O_RDONLY | O_NOFOLLOW | O_NONBLOCK)`, so a symbolic link fails here, no check-then-open race exists, and opening a named pipe or a device does not wait for a writer (orchestrator's decision, proposal item 33).
2. `os.fstat` on the open descriptor, before any read: it must be a regular file with `st_nlink == 1` and `st_mode & 0o077 == 0`. Anything else is closed unread. A folder opens on some systems and fails `S_ISREG` here; on others the open fails. Either way the answer is immediate.
3. Read it all. The file is limited to 1 MiB; anything larger is invalid.
4. Parse as UTF-8 JSON with an `object_pairs_hook` that refuses repeated keys (the API's rule).
5. Validate:
   - exactly the keys `version` and `tokens`, `version` being the integer 1, not a boolean;
   - each entry with exactly `id`, `actor`, `created` and `sha256`;
   - `id` matching `^[0-9a-f]{8}$` and unique;
   - `actor` passing the request rules for `actor` (`text.py`) and at most 100 code points;
   - `created` in the `cards` timestamp form;
   - `sha256` matching `^[0-9a-f]{64}$` and unique.

Each failure raises `TokensFileError` with a message naming the file and the reason, never a value from the file.

**Writing** (token commands only; the server never writes the file):

1. Create a temporary file in the same folder with `os.open(..., O_WRONLY | O_CREAT | O_EXCL, 0o600)`.
2. Write the JSON (two-space indent, a trailing line break), `fsync`, then `os.replace` it onto the path and `fsync` the folder.

A crash leaves either the old file or the new one, and at worst a stray temporary file named `.tokens-*.tmp`. A later command ignores and removes such files, which are its own.

**When the server reads it:**

- **At start,** after the settings and the web app folder are checked: the file must be readable and valid, and must not lie inside the data directory or the web app folder. "Inside" is judged by file identity, not by path text (proposal item 34): the `(st_dev, st_ino)` of the data directory and of the web app folder are taken with `os.stat`, and the tokens file's folder and each of its parents up to the root is `os.stat`ed and compared with them. That holds whatever the letter case of a path on a file system that ignores case, and through any symbolic link. A hard link inside either folder is caught by `st_nlink == 1` in step 2. Any failure is `_fail(...)`, exit 2, as for other settings.
- **On every write,** in the safety layer (decision 4). Reading a file of a few hundred bytes costs well under a millisecond, which is nothing next to writing a card file.
  - A cache keyed on `(st_ino, st_mtime_ns, st_size)` was considered and rejected: an edit in place within the clock's granularity could keep a removed token alive. The token commands replace the file, so its inode changes, but a hand edit might not.
  - If a profile ever shows the read to matter, a cache keyed on those values plus `st_ctime_ns` is the next step. It is invisible from outside.
- **While running,** a read failure refuses that write with 503 and logs one line naming the file and the reason. It does not stop the server. Reads go on.

### 4. Where the check sits

**The token check** runs in `safety.py`, after the Origin check and before the content-type check. It applies to a request when identity is on, its method is POST, PATCH or PUT, and its path is in the API space (`/api` or under `/api/`). It reads headers only:

1. Exactly one `Authorization` header, else refuse.
2. It splits into a scheme and the rest at the first run of spaces. The scheme, compared case-insensitively, must be `bearer`, and the rest must have the token form, with nothing after it.
3. The tokens file is read (decision 3); a failure answers 503.
4. The token is hashed and compared (decision 2). No match answers 401.
5. On a match, the safety layer puts the entry's actor name into the ASGI scope (`scope["state"]["kaban_actor"]`, read as `request.state.kaban_actor`).

Every route lies behind this layer, so every write entry point gets the check, including routes added later. A test walks the app's routes and sends each write route a request without a token, so a route that escaped the layer would fail it (tasks 2.4).

**Reconciling `actor`** happens in `BoardService`, because the order of checks puts it after body validation, and some 400s (a lane the board lacks, a bad dependency) are decided in the service, after the 404. Each write method of the service takes an `ActorClaim(proven: str | None, declared: str | None)` in place of the actor string. At the step after its existing 400 checks and before the workflow's rules, it calls `claim.resolve()`:

| Identity | `declared` | Result |
| --- | --- | --- |
| off (`proven` is None) | a string | that string, as today |
| off | None | `InvalidValue("actor: required")`, so 400, as today |
| on | None | `proven` |
| on | equal to `proven` | `proven` |
| on | another string | `ActorMismatchError` (403), whose message names `proven` |

The resolved name is then used exactly where the actor string is used today: the workflow's `actor_kind`, and the event's `actor`. So the workflow code is unchanged.

**The request models.** `actor` becomes `str | None = None` in every write model. It is still checked by the text rules when it is a string, and `null` means unset, as for other optional fields. The route passes `ActorClaim(request.state.kaban_actor or None, body.actor)`.

- With identity off, a body without `actor` still answers 400. The error now comes from `resolve()` instead of the model. The order "404 before 400" keeps holding, because the service checks existence first.
- `board-workflows` "Replacement body without an actor" stays 400 with identity off by the same path.

A later entry point (an MCP tool) must build an `ActorClaim` from its own proof of identity. The service gives it no other way to name an actor.

### 5. Status codes and bodies

- **401**, the same answer for every case: `{"error": "a valid access token is needed for changes: send Authorization: Bearer <token>"}` with `WWW-Authenticate: Bearer realm="kaban"`. RFC 6750 would allow `error="invalid_token"` when a token was sent, but that would tell a missing token from a wrong one. The specs ask for one answer.
- **403** for a mismatch: `{"error": "actor \"owner\" does not match the access token, which belongs to \"dispatcher\""}`, with both names escaped by the JSON encoder.
  - The Origin check and the workflow's rules also answer 403. They cannot be confused: the Origin check is for browser pages and comes before any token, and the workflow's 403 comes after the actor is reconciled. The messages differ.
- **503** for an unusable tokens file: `{"error": "the server cannot use its tokens file; see the server's log"}`. 500 was rejected because nothing failed inside the server: a file it depends on is unusable and can be fixed without a restart.
- `api.py` adds 401, 403 and 503 to the OpenAPI error responses of every write. It declares a `bearer` HTTP security scheme on write operations, through the OpenAPI document only: FastAPI's `HTTPBearer` dependency is not used to enforce anything, because it answers 403 for a missing header.

### 6. What the server logs

- **At start with identity on:** one line on standard error, `kaban: actor identity is on: <n> tokens (<actor names, sorted, distinct>)`. With zero tokens, it adds `every write will be refused until a token is added`.
- **On each 401:** one line, `kaban: write refused: no valid access token (<missing | malformed | unknown>) <METHOD> <path>`, with the path and without the query. The log is the owner's, on his machine, so the reason may be finer there than in the answer. It never holds the header's value.
- **On each 503:** one line naming the file and the reason.
- **Request text** in any line (the 401 line above and uvicorn's access line) is the raw path and query as received (`scope["raw_path"]` and `scope["query_string"]`, never the decoded `scope["path"]`), and header values as received (proposal item 32). The access line is written by the server's own access logger in place of uvicorn's, which prints the decoded path.
- **Redaction and escaping:** a `logging.Filter` on the `uvicorn`, `uvicorn.error`, `uvicorn.access` and `kaban` loggers. It formats each record (`record.getMessage()`), then:
  1. replaces every match of `[0-9a-f]{64}` (and so every token, with or without its prefix) by `<hidden>`;
  2. finds every run of characters and percent escapes that, once its escapes are decoded, matches `[0-9a-f]{64}`, and replaces that run as written by `<hidden>`; the text is not otherwise decoded;
  3. writes every control character (U+0000 to U+001F, U+007F to U+009F) and U+2028 and U+2029 as `\x` and two hexadecimal digits, or `\u` and four;
  4. sets the result as the message with no arguments.

  This covers the access line, which holds the query string, so a token sent in the address, plain or encoded, never reaches the log, and no request can start a line of its own or send an escape sequence to a terminal.
  - Other 64-hex texts would be hidden too. Nothing the server logs today is one, and hiding one by mistake costs nothing.
  - The filter is installed whether identity is on or off, so a token sent to a server without identity stays out of the log as well.
- Standard output and standard error of `kaban-server token` hold only what the `access-tokens` spec says. `token add` writes the token with one `sys.stdout.write`, and nothing else ever touches it.

### 7. The server's command

`__main__.main()` looks at `sys.argv[1:]`:

- **Empty:** serve, as today.
- **`token add <actor>`, `token list`, `token remove <id>`:** run in `token_commands.py` and exit. These never import uvicorn or the app.
- **Anything else,** including `--help`: one usage line on standard error naming `kaban-server` and `kaban-server token add|list|remove`, and exit 2.

`argparse` was considered. It prints help to standard output and exits 0 for `--help`, and adds its own option grammar. A three-command dispatcher is shorter written by hand and easier to keep exact.

The token commands take `KABAN_TOKENS_FILE` from the environment, resolved against the working directory, and nothing else. They do not check the data directory or the web app folder: they may run from another working directory than the service, where `./data` would mean something else. The start makes that check.

- **One at a time** (proposal item 35): `add` and `remove` take an exclusive `fcntl.flock` on the folder that holds the tokens file (opened read-only as a folder) before reading the file, and keep it until the replacement is in place and the folder is synced. `list` takes no lock: the replacement is atomic, so it reads the old file or the new one. The lock creates no file, so "create nothing" and "`T` still does not exist" keep holding. The server never takes the lock, for the same reason as `list`.
- `add` validates the actor with `text.py` and its length (at most 100 code points, proposal item 36), reads the file (or starts from an empty list when it does not exist and its folder does), appends the entry, and writes (decision 3). It prints the token on standard output and `kaban-server: added token <id> for <actor>; it is shown only now` on standard error.
- `list` prints `id`, `actor` and `created`, separated by tabs. Every line the token commands print that holds an actor (the notes of `add` and `remove`, and `list`) passes it through the same escaping as the client's text output (`cli-basics`, "Control characters in text output"): the file's rules already refuse control characters and separators, but direction marks, overrides and isolates are allowed in a name and would disguise the line.
- `remove` exits 1 with `kaban-server: no token with id <id>` when the id is unknown, and writes nothing.

### 8. The command-line client

- `settings.py` gains `token_from(env) -> Token | None`, called only for `board create`, `card add`, `card edit` and `card move`.
  - It reads `KABAN_TOKEN`, else `KABAN_TOKEN_FILE`. An empty value counts as unset, and both set is a `UsageError`.
  - The file is read as UTF-8, one trailing `\n` or `\r\n` is removed, and the rest must have the token form. Errors name the setting or the path, never the value.
  - It returns the value and the name of the setting it came from.
- **The plain-HTTP rule** is checked in `settings.py` once the address and the token are known: an `http://` address whose host is not `127.0.0.1` or `localhost` raises `UsageError`. `[::1]` is refused (proposal item 31): the server listens on `127.0.0.1` only, so any local process may listen on `[::1]` at the same port.
- **`localhost` means `127.0.0.1`.** With a token and an `http://localhost` address, `kaban_client.Client` connects to `127.0.0.1` at that port (an `http.client.HTTPConnection` to `127.0.0.1`, with the `Host` header still `localhost:<port>`, which the server accepts), so name resolution, which may return `::1` first, never decides where the token goes.
- `kaban_client.Client` gains an optional `token`. `_call` adds the `Authorization` header when the method is POST, PATCH or PUT and a token is set. `get_card`, list calls and `open_stream` never add it. `kaban_client` stays free of settings and printing.
- **Actor.** The settings' actor becomes optional when a token is set. The client then builds write bodies without `actor`. This is the only body change.
- **Output.** `ApiRefused` already carries the status. `output.py` gets the token's source from the command, and for a 401 in text mode appends one of:
  - ` (this server needs an access token: set KABAN_TOKEN or KABAN_TOKEN_FILE)`
  - ` (the access token from KABAN_TOKEN was refused)`
  - ` (the access token from KABAN_TOKEN_FILE was refused)`

  The JSON error object is unchanged.
- **`--token`** is not defined, so the existing parser refuses it as an unknown option, with exit 2.
- **Help:** `kaban --help` gains a "Settings" paragraph that lists `KABAN_URL`, `KABAN_PORT`, `KABAN_BOARD`, `KABAN_ACTOR`, `KABAN_TOKEN` and `KABAN_TOKEN_FILE`.

### 9. The web board

- **Where a token is taken** (proposal item 31): `tokenAllowed()` is true when `location.hostname` is `127.0.0.1` or `location.protocol` is `https:`. When it is false, `getToken()` returns `null` without touching storage, `saveToken` is never offered, and no `Authorization` header is sent.
- **`web/src/api/token.ts`** keeps the token: `getToken()`, `saveToken(t)`, `forgetToken()` and `storageWorks()`. It stores in `localStorage` under `kaban.accessToken`, with every access in `try`/`catch`, and falls back to a module-level variable when storage throws. The display settings already handle refused storage the same way.
  - `storageWorks()` probes by writing and removing a test key, so storage that reads but refuses writes counts as not working (proposal item 37). `saveToken` returns whether the write to storage succeeded; the dialog says "A token is saved in this browser." only after one that did, and otherwise says the token is kept for this page only.
- **`client.ts`** adds `Authorization: Bearer <token>` to POST, PATCH and PUT when `getToken()` returns one. For a 401 it raises `AccessTokenRefused { hadToken: boolean }`, a subclass of the existing refusal error, so every caller's existing undo path runs unchanged.
- **The app shell** listens for that error in one place. Callers already pass refusals to the shared notices; the shell checks for the subclass there. On it, the shell adds the notice and opens the dialog:
  - "Changes on this server need your access token. Enter it, then repeat the change." when no token was sent;
  - "The server refused your saved access token. Enter a new one, then repeat the change." when one was.

  It also sets `askedForToken`, which, with `getToken() !== null`, shows the top bar's `Access token` control.
- **`AccessTokenDialog`** is a modal in the page, built like the card panel's dialog: focus is trapped, Escape and `Cancel` close it, and focus returns to the control that opened it, or to the board when it opened on its own.
  - It has an `<input type="password" autocomplete="off" spellcheck="false">` labelled `Token`, `Save token`, `Cancel`, and, when a token is saved, the text "A token is saved in this browser." and `Forget token`.
  - When storage does not work, it shows "This browser will not remember the token after a reload."
  - When `tokenAllowed()` is false, it shows instead of the field and `Save token`: "To use an access token, open this board at http://127.0.0.1:<port>." with that address as a link to the same path and query, which takes the focus when the dialog opens.
  - The field is never filled from the saved token.
- **No automatic retry,** for the reason in the proposal (assumption 28).
- **Content security policy:** no inline code or styles, as for the rest of the app. The dialog's colours are added to `check:contrast`.
- **The 403 address message** (`web-app-shell`, "Address refused by the server") answers every 403. A token that belongs to another name would therefore show that message instead of a token problem. This change does not alter that requirement (see Risks, item 6).

### 10. Why reads stay open, and what that means

Reads stay open because the server is loopback-only, and the Host and Origin checks already keep web pages and rebound names out. A token on reads would protect nothing from a local program that can read the card files directly. It would also force the macOS app, the stream clients and every `curl` to carry a token for no gain. The README says plainly that tokens decide who may change the board, not who may see it.

### 11. Dependencies

None added, in any project. The server uses `secrets`, `hashlib`, `hmac`, `json`, `os` and `stat`; the client uses the standard library, as before; the web app uses `localStorage` and its existing React code. Rejected: `argon2-cffi` or `bcrypt`, since a slow hash is pointless for random tokens (decision 2), and a JWT library, since signed self-contained tokens would need key management and could not be revoked by removing a line.

### 12. Quality gate

Each command must exit 0, as the README documents.

- **Server,** from `server/`:

  ```
  uv run ruff format --check .
  uv run ruff check .
  uv run mypy
  uv run pytest
  ```

- **Client,** from `cli/`: the same four commands.
- **Web,** from `web/`:

  ```
  npm ci
  npm run typecheck
  npm run lint
  npm run format:check
  npm test
  npm run build
  npm run check:contrast
  ```

- After the server change, with a server running, refresh `web/src/api/openapi.snapshot.json` (`npm run api:snapshot`) and the client's `cli/tests/openapi.snapshot.json` (`uv run python scripts/snapshot_openapi.py` from `cli/`). Then check that the web contract test still passes: `actor` becomes optional in the server's schema, which a client that always sends it satisfies.

### 13. Deliberately simple in this slice

The builder must not build these:

- **No cache of the tokens file** (decision 3).
- **No token labels, expiry, last-used time or rotation command.** Rotation is `add`, then hand the new token out, then `remove`.
- **No folder creation by the token commands,** and no check of the folder's permissions. The README says to create a folder with mode 700.
- **No permission check on the client's `KABAN_TOKEN_FILE`.** Agent harnesses mount files with modes the client cannot choose. The README says to keep it private.
- **No automatic retry in the web board,** and no identity endpoint for the page to ask whether identity is on.
- **No rate limit on refused tokens.** 256 bits cannot be guessed, and the server is loopback-only.

## Risks / Trade-offs

1. [A program that runs as the owner's own user can still do everything he can do] → stated in the README. Such a program can:
   - read his token from his shell's file or environment, or from the browser's profile;
   - add its own token for `owner` with `kaban-server token add`;
   - edit card files in the data directory directly;
   - restart the service without `KABAN_TOKENS_FILE`.

   Identity therefore separates actors only when they run without the owner's file access: an agent in a sandbox or a container that is handed only its own token, and an unattended dispatcher given only the dispatcher's token. Deploying them that way is the dispatcher's change.
2. [A token in the environment of an agent is visible to other processes of the same user] → the same boundary as item 1. A token file passed into a sandbox is the better form, and the README shows it.
3. [The web board's token sits in `localStorage`, readable by any script on the page's origin] → the page loads only its own scripts under a strict content security policy (`web-app-shell`), renders card text as plain text, and loads nothing from elsewhere. Browser extensions with page access can still read it.
4. [Switching identity on breaks every writer that has no token yet, including the owner's own scripts and agents] → Migration Plan: create and hand out tokens first, then switch on. Switching off again is removing one setting and restarting.
5. [A removed token keeps working until the next write reads the file] → reads happen on every write, so "until" is no time at all. A write that is already past the check finishes.
6. [The web board shows "open Kaban at http://127.0.0.1:..." for every 403, including a token for another name and the workflow's own 403s] → the owner's web token belongs to `owner`, so the mismatch does not happen in normal use. Telling 403s apart in the page belongs to the change that draws a board's own workflow, which has to show the workflow's refusals anyway.
7. [`actor` becomes optional in the OpenAPI document, for identity off too, where it is still required] → the requirement is stated in the specs and enforced by the service. The schema says what a request may look like on either kind of server.
8. [A hand-edited tokens file that breaks a rule stops the next start, and refuses writes with 503 while the server runs] → the same strict rule as for card and workflow files. Each message names the file and the rule. The README recommends the commands over hand edits.
9. [The redaction filter hides any 64-hex run in the log, not only tokens] → nothing the server logs today is one. If a future log line needs a SHA-256, it can print a shorter prefix.
10. [Plain HTTP on loopback] → loopback traffic cannot be read without administrator rights on the machine. Anything beyond the machine is out of scope (proposal). Only `127.0.0.1` gets a token over plain HTTP, since `[::1]` at the same port may belong to another process.
11. [With identity on, any valid token may create a board, and its actor may then be named an owner of that new board] → a known limit (proposal item 38). Rights come from each board's workflow, and existing boards are unaffected. A right to create boards belongs with rights per board, a later change.

## Migration Plan

- **Deploy.** Build and redeploy as for any server change. With no `KABAN_TOKENS_FILE` in the service's environment, nothing changes. The data directory is not touched.
- **Switching identity on,** done by the owner when he chooses, before anything runs unattended:
  1. Create a private folder for the tokens file, for example `mkdir -m 700 ~/.config/kaban`.
  2. Set `KABAN_TOKENS_FILE` to `~/.config/kaban/tokens.json` in his shell for the commands.
  3. Run `kaban-server token add owner > ~/.config/kaban/owner-cli-token` and set `KABAN_TOKEN_FILE` to that file in his shell profile, then `chmod 600` it.
  4. Run `kaban-server token add owner` again for the web board, and keep the printed token at hand for the first write.
  5. Run `kaban-server token add <name>` for each agent or dispatcher name, and hand each token to that actor only.
  6. Add `KABAN_TOKENS_FILE` to the background service's environment (in the service's own repository, outside this one) and restart it.
  7. Open the web board at `http://127.0.0.1:<port>` (at `localhost` the dialog only links there), make one change, and when the `Access token` dialog opens, paste the web token.
- **Switching it off:** remove `KABAN_TOKENS_FILE` from the service's environment and restart. Tokens and the file stay for later.
- **Rolling back the server across this change:** an older server ignores `KABAN_TOKENS_FILE` and every `Authorization` header, and needs `actor` in every body. The command-line client then needs `KABAN_ACTOR` again. Data needs no change.
