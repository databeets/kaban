# Proposal

## Why

Every write to Kaban names its `actor` in the request body, and the server believes it. Since `add-board-workflows`, a board's workflow says which kind of actor (`owner`, `dispatcher`, `agent`) may make each move, but any caller can write `"actor": "owner"`, so those rules catch mistakes and stop nothing. Before anything runs unattended (a dispatcher that moves cards on its own, agents that must never move their own card past a gate), the server has to know who is writing instead of being told.

This change gives actors tokens. The owner creates a token for an actor name with a command of the server program. With identity switched on, every write must carry a valid token, and the write is made as that token's actor, whatever the body says. With identity off, which is the default, nothing changes.

The change is done when, from outside the server, one can:

- create, list and remove tokens with `kaban-server token`, and find only hashes of them in the tokens file;
- start the server with a tokens file and see a write without a token, or with an unknown one, refused without effect, while every read still works without a token;
- see a write made with the dispatcher's token refused when the board's workflow reserves the move for the owner, whatever `actor` the body names, and the same move succeed with the owner's token;
- add or remove a token while the server runs and see it take effect at the next write;
- use the command-line client and the web board against such a server, each with its own way of holding the token;
- start the server without a tokens file and see every standing check pass as before.

## What Changes

- **Actor identity, off by default.** The new setting `KABAN_TOKENS_FILE` names a tokens file. When it is not set, identity is off and the server behaves exactly as today, including ignoring any `Authorization` header. When it is set, identity is on for the whole server.
- **Writes need a token when identity is on.** Every POST, PATCH and PUT in the API space must carry `Authorization: Bearer <token>`.
  - A write with no token, a malformed one, or one the server does not know is refused with 401 and one fixed error body, the same for every case, before anything changes.
  - A token in the address is never accepted.
  - Writes outside the API space answer as today.
- **The write is made as the token's actor.** `actor` in the body may be left out (or be `null`); if given, it must equal the token's actor exactly, or the write is refused with 403. Events carry the token's actor.
- **The workflow judges the proven name.** A board's workflow still maps names to kinds; with identity on, the name it judges is the token's actor. So the dispatcher's token cannot make an owner's move, and only an owner's token can replace a workflow.
- **Reads stay open.** Lists, single cards, workflows, the event stream and the web app's files need no token, with identity on or off. The server listens on the loopback address only, and the Host and Origin checks stay as they are. Tokens prove who writes; they do not keep anything private.
- **Order of checks.** The token check comes after Host (421) and Origin (403) and before content type (415), size (413) and everything else. The actor check (403) comes after body validation (400) and before the workflow's rules.
- **Tokens.** A token is `kaban_` followed by 64 lowercase hexadecimal characters (256 random bits): easy to tell from other text and safe to paste into a shell or a form.
- **The tokens file** is JSON. For each token it holds an id, the actor name, the time of creation and the SHA-256 of the token, never the token itself.
  - It must be a regular file with a single hard link that neither group nor others may read or write, and it must lie outside the data directory and the web app folder, judged by file identity rather than by the text of the paths.
  - A named pipe, a device, a folder or a symbolic link at that path is refused without waiting on it.
  - A missing, unreadable, invalid or too open file stops the server from starting.
  - The server reads it again for every write, so adding or removing a token needs no restart. If the file becomes unusable while the server runs, writes are refused with 503 and reads go on.
- **Server commands.** `kaban-server token add <actor>` prints a new token once on standard output and stores only its hash; the actor is at most 100 code points. `kaban-server token list` prints id, actor and creation time, with control and direction characters in the actor escaped. Commands that change the file run one at a time. `kaban-server token remove <id>` removes one token. Bare `kaban-server` starts the server as before. Any other argument is a usage error and starts nothing.
- **Never shown again.** The server never writes a token in a response, an event, a card, the tokens file or a log line, and it hides anything that looks like a token in its log, plain or percent-encoded. Request text in a log line is written with control characters escaped and percent escapes left as they are.
- **The command-line client** takes the token from `KABAN_TOKEN`, or from a file named by `KABAN_TOKEN_FILE`, never from an option. It sends the token on writes only.
  - With a token, `--actor` and `KABAN_ACTOR` become optional.
  - A 401 keeps exit code 1 and gets a message of its own that names the two settings.
  - A malformed token, or plain `http://` to a host other than `127.0.0.1` or `localhost`, is a usage error with no request sent. For `localhost` it connects to `127.0.0.1` only.
- **The web board** asks for the token the first time a write is refused with 401.
  - It takes and sends a token only when opened at `127.0.0.1` (or over HTTPS); at `localhost` the dialog links to the same page at `http://127.0.0.1:<port>` instead.
  - It keeps the token in this browser's local storage for its origin and sends it on writes only, and says it is saved only when storing it worked.
  - It offers a control to replace or forget the token, and never shows a saved token.
  - It keeps sending `"actor": "owner"`, so the owner's token must belong to `owner`.
  - With identity off the page looks and behaves as today.
- **The macOS app** only reads, so it needs nothing.

## Capabilities

### New Capabilities

- `actor-identity`: identity on and off; which requests need a token and how it is sent; the 401 refusal; the write made as the token's actor and the `actor` field; reads staying open; tokens never echoed or logged; request text escaped in the log; a tokens file that becomes unusable while running, without a write ever waiting on it.
- `access-tokens`: what a token looks like; the tokens file's format and permissions; `kaban-server token add`, `list` and `remove`; the actor's length and its escaping in output; token commands one at a time; several tokens per actor; changes taking effect without a restart.
- `web-access-token`: how the web board asks for, sends, keeps, replaces and forgets the token, at which addresses it takes one, and what it shows when a write is refused for it.

### Modified Capabilities

- `server-config`:
  - Changed: "Start command" (no arguments).
  - Added: the arguments of the server command (the `token` subcommands; other arguments are a usage error), the `KABAN_TOKENS_FILE` setting, the start refused for a bad tokens file, a tokens file without tokens, the tokens file kept apart from the data and the web app folder, a tokens file with one hard link only, and a tokens path that is not a regular file refused without waiting.
- `request-safety`: changed "Order of checks" (the token check, 401 or 503, and the actor check, 403).
- `board-workflows`: changed "Actor kinds" (the name judged is the token's actor when identity is on).
- `cli-basics`:
  - Added: the token settings, an unusable token setting, a token standing in for the actor (an exception to "Actor"), the token sent on writes only, no token over plain HTTP to another host, a token to `localhost` going to `127.0.0.1`, the token never printed, and the message for a refused token.

`boards`, `cards`, `card-events` and `card-files` keep their requirement texts. For a server with identity off they hold unchanged. For a server with identity on, the `actor-identity` spec says where they change: a missing `actor` is no longer refused, and "the actor named in the request" means the token's actor. This avoids rewriting a dozen requirements that the changes in flight are still settling. The `web-*` specs other than the new one do not change.

## Order with the changes in flight

This change is written against the specs as they will stand after these approved changes are archived. All of them are archived before this one is built, and this change's deltas are re-checked against the archived specs before the build starts:

- `add-card-read-and-edit`: PATCH as a write, `card.updated`, and the order "400, then 409".
- `add-command-line-client`: the `kaban-server` command and its "Start command" requirement, which this change modifies, and the client's `cli-basics`.
- `add-cli-card-show-and-edit`: `card edit` and the conflict card in `cli-basics`. This change leaves its texts of "Actor" and "Errors carry the server's message" as they are, and states its exceptions to them in ADDED requirements.
- `add-board-workflows`: PUT as a write, the workflow's actor kinds, and the text of "Actor kinds" and of `request-safety` "Order of checks", which this change modifies further.
- `add-web-card-panel`: the page's PATCH writes, which carry the token like every other write.

As that change's design asked, nothing in `add-board-workflows` is undone. Names and kinds stay as they are, and the token only decides which name a request may use.

## Impact

- **New API behaviour, with identity on only:** the `Authorization` header on writes, 401 with `WWW-Authenticate: Bearer realm="kaban"`, 403 for a mismatched `actor`, and 503 for an unusable tokens file. The OpenAPI document shows `actor` as optional in every write body and lists the new responses.
- **Server:** a new setting, the `token` subcommands of `kaban-server`, a check in the request-safety layer, one place that resolves the actor for every write route, and a log filter. No new dependency: the standard library has the random source, SHA-256 and the constant-time comparison.
- **Data directory:** unchanged. The tokens file lives elsewhere, at a place the owner chooses.
- **Command-line client (`cli/`):** two settings, the header on writes, the optional actor, and the 401 message. No new dependency.
- **Web board (`web/`):** the token dialog, the header on writes and the refused-token handling. No new dependency. The OpenAPI snapshot is refreshed.
- **macOS app:** no change.
- **`README.md`:** a new section on actor identity covering the setting, the commands, the client's settings, the web board's token and what identity does and does not protect.
- **For the verifier** (the checks repository, not edited here): new checks for the three new specs and the changed requirements. They need a way to start the server with `KABAN_TOKENS_FILE`, and to run `kaban-server token` with the same environment.
- **The owner's background service:** unchanged until he chooses to switch identity on (see `design.md`, Migration Plan).
- **Not in this change, each a later change:**
  - rights per board beyond the workflow's actor kinds, such as an agent token limited to one board;
  - expiry and rotation schedules for tokens;
  - anything for a server reachable from other machines: transport encryption, logins, rate limits;
  - the dispatcher itself, and how it receives its token;
  - token handling in the macOS app, should it ever write;
  - a right to create boards: with identity on, any token may create a board (see assumption 38).

## Remaining assumptions

The owner reviews this change once, at the end. Everything below was settled without asking him. Items 1 to 8 were decided by the orchestrator in his place. Items 9 to 30 were decided by the planner. Items 31 to 38 were decided by the orchestrator after the built change's independent security review found the gaps they close; items 24 and 27 are corrected to match. Each says why.

1. **Orchestrator: actors get tokens, in this change, before anything runs unattended.** A token belongs to one actor name, and a write that carries a valid token is made as that token's actor. Reason: the brief requires that an unattended dispatcher cannot act as the owner, so identity must come first.
2. **Orchestrator: off by default, and then nothing changes.** Identity is switched on for the whole server by its configuration. Once it is on, every write must carry a token, and a write without a valid one is refused before anything changes. `actor` may be left out, and if given must equal the token's actor. Reason: every standing scenario stays valid for a server without identity. The rule for `actor` is the simplest safe one.
3. **Orchestrator: reads stay open,** and the specs say why (loopback only, Host and Origin checks unchanged). Reason: nobody should take tokens for a privacy measure.
4. **Orchestrator: tokens live in a file the server reads,** apart from the board data, holding only hashes, and managed with a command of the server program that prints a new token once. Reason: plain files, and nothing secret at rest.
5. **Orchestrator: the token travels in the `Authorization` header as a bearer token,** never in the address, a card, an event or a log line. Reason: the standard form, which logs and tools already treat as secret.
6. **Orchestrator: the clients.** The command-line client takes the token from the environment or a named file, not an option, with its own message within the existing exit codes. The web board asks once and keeps the token in the browser. The macOS app needs nothing. Reason: options show in the process list; the macOS app only reads.
7. **Orchestrator: the workflow's actor names stay as they are,** applied to the name the token proves. Reason: `add-board-workflows` must not be undone.
8. **Orchestrator: status codes.** A missing or unknown token is one refusal, and the workflow's own 403 stays as it is (settled in items 13 to 15).
9. **The switch is the setting `KABAN_TOKENS_FILE`.** Set, identity is on; unset, it is off. No separate on/off setting. Reason: one setting instead of two, and no state where identity is on with no file named. Deleting the file does not switch identity off: it stops the start, or makes writes fail with 503 while the server runs.
10. **No default place for the tokens file.** The README suggests `~/.config/kaban/tokens.json`. The file must not lie inside the data directory or the web app folder, or the start is refused. Reason: inside the data directory it would sit with files people edit and sync; inside the web app folder it could be served.
11. **Tokens file format:** JSON, `{"version": 1, "tokens": [...]}`. Each entry has exactly `id` (8 lowercase hex characters, random), `actor`, `created` (a timestamp in the `cards` form) and `sha256` (64 lowercase hex characters, the SHA-256 of the token's UTF-8 text). Reason: JSON is in every standard library, and with only strings nothing differs between readers. The id lets the owner list and remove a token without having it.
12. **Permissions:** the file must be a regular file, not a symbolic link, with no permission bits for group or others. The commands create it with mode 600 and replace it atomically. The folder it is in must exist: the commands do not create folders. Reason: a hash file readable by every local user is still a list of who has tokens. A symbolic link would be broken by an atomic replace. Creating folders silently could create them with the wrong permissions.
13. **401 for no token, a malformed one or an unknown one,** with exactly the same body and the header `WWW-Authenticate: Bearer realm="kaban"`. Reason: 401 is the status for "no valid credentials", and one fixed answer says nothing about how close a token was.
14. **403 when `actor` is given and differs from the token's actor.** The message names the token's actor. Reason: the caller is known but asks to be someone else, which is "not by you", like the workflow's 403. Naming the token's actor tells its holder nothing they could not learn by leaving `actor` out.
15. **Order:** the token check sits after Host and Origin and before content type. It reads headers only, so an unauthenticated caller never makes the server read a body, and it comes before 404. The actor check needs the body, so it sits after body validation (400) and before the workflow's rules. Reason: the cheapest check first, and one rule for every write path.
16. **`"actor": null` counts as left out** when identity is on. With identity off it is refused with 400 as today. Reason: the request models already treat `null` as unset for optional fields, and the result is equally safe.
17. **The tokens file is read again for every write;** there is no cache and no restart. While running, a missing or unusable file refuses writes with 503 and a fixed message, and reads go on. Reason: a removed token must stop working at once. The file is a few hundred bytes. Failing closed is the only safe answer when the server cannot check.
18. **An empty tokens file (no tokens) is valid.** Identity is on, and every write is refused until a token is added. Reason: failing closed is safe, and it lets the owner switch identity on before handing out tokens.
19. **Several tokens per actor** are allowed. Each has its own id and can be removed alone. Reason: the owner can have one token for his shell and one for the web board, and can replace a token without a gap.
20. **Token form:** `kaban_` plus 64 lowercase hex characters, 70 in all. Reason: the prefix makes it recognisable to people and secret scanners. Hex has no character that a shell, a URL or a double-click selection splits on, and 256 bits leave nothing to guess.
21. **The server hides anything in its log that has the token form,** including a token sent in the address, which is never accepted. Reason: the server cannot stop a client from putting a token in the address, but it can keep it out of the log.
22. **`kaban-server token` exit codes:** 0 for success, 1 for `remove` of an unknown id, 2 for a usage error or an unusable file or setting. `token add` writes the token alone on standard output and a note with the id on standard error. Reason: `kaban-server token add dispatcher > file` then saves exactly the token. Exit 2 already means a configuration error for the server.
23. **Client settings:** `KABAN_TOKEN` holds the token, and `KABAN_TOKEN_FILE` names a file whose content is the token, with one trailing line break allowed. An empty value counts as unset, and setting both is a usage error. Read commands ignore both settings. Reason: an environment variable suits agent harnesses, a file suits the owner's shell, and ignoring them on reads keeps reads working whatever the setting holds.
24. **The client refuses to send a token over plain `http://` to a host other than `127.0.0.1` or `localhost`** (exit 2, no request), and for `localhost` connects to `127.0.0.1` only (item 31). Reason: a mistyped `KABAN_URL` must not put the token on the network in clear text.
25. **The client checks the token's form before sending** (exit 2, no request), and its messages never contain the token. Reason: a pasted value with a typo then fails at once, without a round trip.
26. **With a token set, the client sends no `actor` unless `--actor` or `KABAN_ACTOR` gives one.** Reason: the server takes the name from the token, and a stray `KABAN_ACTOR` still gets the server's clear 403.
27. **The web board keeps the token in local storage under `kaban.accessToken`** for the page's origin, which can only be `http://127.0.0.1:<port>` (or an HTTPS address) since item 31. If storage is refused, or reads work but a write is refused, the token is kept for the open page only, and the dialog says before saving that it will not be remembered (item 37). Reason: "once on that machine" needs storage that survives a reload. Local storage is the plain choice for a page that loads only its own scripts under a strict content security policy.
28. **The web board asks only when needed.** The `Access token` control appears once a token is saved or a write has been refused with 401. On a 401, the change is undone as for any refusal, a notice explains it, and the token dialog opens. The write is not repeated automatically. Reason: a server with identity off shows nothing new, and repeating a write on its own could act on a board that has changed meanwhile.
29. **The web board keeps sending `"actor": "owner"`.** Reason: every standing web scenario stays valid. The owner's token for the web board belongs to `owner`, and a token for another name is refused with 403 at the first write.
30. **The web board and the client send the token on writes only,** never on reads or the stream. Reason: the token goes out only where it is needed, and reads stay exactly as they are.
31. **Orchestrator: a token never goes to `[::1]`.** The client sends a token over plain HTTP only to `127.0.0.1` and `localhost`, and for `localhost` connects to `127.0.0.1` and nothing else; `[::1]` is refused like any other host. The web board takes, keeps and sends a token only when opened at `127.0.0.1` (or over HTTPS); at `localhost` its dialog links to the same page at `http://127.0.0.1:<port>`, and a stored token is never read there. Reason, found by the security review: the server listens on `127.0.0.1` only, so the same port on `[::1]` is free for any local process, and `localhost` resolves to `::1` first on some systems; the review caught the client's token there.
32. **Orchestrator: log lines never carry request text raw.** Path, query and header values in a log line are written with control characters, line breaks and escape bytes escaped, and percent escapes are not decoded for printing; token-shaped text is hidden whether plain or percent-encoded. Reason, found by the security review: request text printed raw or decoded could put a line break or a terminal escape into the log, forging lines or acting on the terminal of whoever reads it, and a percent-encoded token could pass a filter that looks for plain text only.
33. **Orchestrator: a tokens path that is not a regular file never blocks.** A named pipe, a device, a folder or a symbolic link is refused: the start exits non-zero within 5 seconds without listening, and while running a write gets 503 within 5 seconds while reads go on. Reason, found by the security review: opening a named pipe for reading waits for a writer, so the start, or every write while running, could hang.
34. **Orchestrator: "inside the data directory or the web app folder" is judged by file identity,** whatever the letter case of the path as written and through any symbolic link, and a tokens file with more than one hard link is refused, at start and while running. Reason, found by the security review: a comparison of path texts misses a path that differs only in letter case on a file system that ignores case, and a hard link puts the same file inside the web app folder under another name.
35. **Orchestrator: every `token add` that exits 0 has stored its token.** Commands that change the tokens file run one at a time. Reason, found by the security review: two additions at the same moment could lose one, while both printed a token and exited 0, leaving a holder with a token the server refuses.
36. **Orchestrator: token actor names are at most 100 code points,** as in a workflow's actor lists, and the token commands print them with control and direction characters escaped, as `cli-basics` "Control characters in text output" does for the client. Reason, found by the security review: a name longer than a workflow can list could never be named an owner or dispatcher, and a direction override in a name could disguise `token list` output.
37. **Orchestrator: the web board says a token is saved in this browser only when writing it to storage worked.** Where storage can be read but a write is refused, the dialog says before saving that the token will not be remembered, as when storage does not work at all. Reason, found by the security review: the page could claim a saved token that a reload would lose.
38. **Orchestrator: a known limit, stated.** With identity on, any valid token may create a board, and its actor may then be named an owner of that new board in the board's workflow. Rights come from each board's workflow, and existing boards are unaffected. Reason, found by the security review: rights to create boards belong with rights per board, a later change; stating the limit keeps anyone from reading more into tokens than they give.
