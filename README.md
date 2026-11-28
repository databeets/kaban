# Kaban

Kaban is a kanban board that acts as the system of record for a personal "AI factory". Cards move through lanes (Inbox, Propose, Approve, Implement, Verify, Needs input, Archive), and moving a card triggers AI agent work.

Status: first backend slice built (boards, cards, move events, reading and editing a card) and the web board built, including a card panel; see `openspec/changes/`.

Stack: Python managed with `uv` (for now).

## Version 1 scope

- The backend, and a web board in `web/` (the app is described under "Web app" below).
- Cards stored as Markdown files with YAML frontmatter.
- An HTTP API over those cards.
- A stream of `card.moved` events (create and move), `card.updated` events (edits), `workflow.replaced` events and `run.changed` events (agent runs; see "Runs"), available live and by polling.
- Lanes come from each board's workflow. A board without one has the default: seven lanes (Inbox, Propose, Approve, Implement, Verify, Needs input, Archive) and every move allowed to everyone.

## Planned layout

- `server/`: the backend (first).
- `web/`: the web frontend (a single-page board app; see "Web app" below).
- `cli/`: the command-line client `kaban` (see "Command-line client" below).
- `design/`: the approved board mock-up (`design/board-mockup/`) and the Kaban logo (`design/logo/`), as references.
- The macOS app will live in its own repo.

## Setup

- Install the OpenSpec CLI, for example with Homebrew: `brew install openspec`.
- Turn off its usage telemetry before first use: `openspec config set telemetry.enabled false`. In containers and other non-interactive runs, set `OPENSPEC_TELEMETRY=0` instead.

## How work is done here

- Requirements live as OpenSpec changes in `openspec/`.
- Checks are written from the scenarios before the implementation.

## Running the server

From the repository root:

```
KABAN_DATA_DIR=/absolute/path/to/data uv run --project server kaban-server
```

The server's command was renamed from `kaban` to `kaban-server`: the plain name `kaban` now belongs to the command-line client.

Settings, all environment variables:

| Variable | Default | Meaning |
| --- | --- | --- |
| `KABAN_DATA_DIR` | `./data` | Where boards and cards are kept as Markdown files. Created if missing. |
| `KABAN_STORAGE` | `markdown` | Storage backend. `markdown` is the only one. |
| `KABAN_PORT` | `4100` | TCP port, 1 to 65535. |
| `KABAN_WEB_DIR` | unset (no app) | Folder of built web app files to serve outside the API. Must exist, hold an `index.html` and not overlap `KABAN_DATA_DIR`. A relative path is taken from the working directory. |
| `KABAN_TOKENS_FILE` | unset (identity off) | The tokens file. Set, actor identity is on and every write needs an access token (see "Actor identity"). Must be a valid tokens file outside `KABAN_DATA_DIR` and `KABAN_WEB_DIR`. A relative path is taken from the working directory. |

A bad value makes the server print one line to stderr and exit with status 2 without listening.

The server listens on `127.0.0.1` only. The HTTP API is under `/api/v1`; the API space is `/api` and every path under `/api/`, and an unknown path there answers 404. Every other path is reserved for the web app: without `KABAN_WEB_DIR` it answers 404; with it, `GET` and `HEAD` are answered with a file from that folder or `index.html` (see "Serving the web app"), and other methods with 405. The server is ready when `GET /api/v1/boards` answers.

Create the `factory` board:

```
curl -X POST localhost:4100/api/v1/boards -H 'Content-Type: application/json' -d '{"key":"factory","name":"Factory","actor":"owner"}'
```

Every request is checked in this order: `Host` must be `localhost` or `127.0.0.1` (421); a POST, PATCH or PUT with an `Origin` header needs a loopback origin (403); with actor identity on, a POST, PATCH or PUT in the API space needs a valid access token (401, or 503 when the tokens file cannot be used); a POST, PATCH or PUT must have `Content-Type: application/json` (415); the body must be at most 1,048,576 bytes (413). Then an unknown board, card or run is 404, and only then is the body validated (400). With identity on, an `actor` in the body that is not the token's actor is refused next (403). After that come the board workflow's rules (see "Board workflows": for a move, 409 when no transition allows it, then 403 for the wrong kind of actor; for a replacement, 403 for an actor who is not an owner, then 409 for lanes that hold cards), and last the other conflicts (409 for a stale `revision` or `lane_revision` or a file changed by hand). For runs, the dispatcher check of a claim and the reporter check of a report count as the workflow's rules (403), and every refusal with a `reason` as a conflict (409); see "Runs". With identity on, `GET /api/v1/whoami` has the token check of a write, right after the `Host` check.

The generated API description is at `http://127.0.0.1:4100/api/openapi.json` and a page to try it at `http://127.0.0.1:4100/api/docs`.

### Reading and editing a card

Create a card on the `factory` board, then read it. The answer has every card field and the `body`:

```
curl -X POST localhost:4100/api/v1/boards/factory/cards -H 'Content-Type: application/json' -d '{"title":"Fix the login page","body":"First draft","actor":"owner"}'
curl localhost:4100/api/v1/boards/factory/cards/task-0001
```

An edit is a `PATCH` on the card's address. It names the `revision` it is based on (the one just read), an `actor`, and the fields to change. Each named field is replaced whole (`body` and `depends_on` too), a field set to `null` is cleared, and fields not named keep their values:

```
curl -X PATCH localhost:4100/api/v1/boards/factory/cards/task-0001 -H 'Content-Type: application/json' -d '{"revision":1,"actor":"owner","body":"Decision: use files.","impact":2}'
```

The answer is the edited card with `revision` 2. Moving a card to another lane can name a `revision` the same way; without one, a move applies whatever the card's revision is.

Repeating the same command now is refused, because the card has moved on to revision 2. The answer is `409` with the error and the card as it is now, so the client can show it, merge its change and send it again with the new revision:

```
{"error":"the card is at revision 2, not the revision sent","card":{"id":"task-0001","revision":2,"body":"Decision: use files.", ...}}
```

An edit that changes nothing answers 200 and writes nothing. An edit that changes something emits one `card.updated` event with the names of the changed fields (not their values). `lane_revision` on a card is the revision at which it entered its current lane; edits do not change it.

If someone edits a card's file by hand while the server runs (or deletes it, or it stops being a readable regular file), a move or edit of that card answers `409` with an error and leaves the file alone. The server does not pick the change up while it runs. A restart loads it, but only if the file is still a valid card file: if the edit made it invalid, for example by adding a frontmatter key the server does not know (such as `colour: red`), the server refuses to start and names the file. Fix or remove that file, then start again. Reading a tolerant file is a later change.

A card file made by hand for the id the server would use next is never overwritten: a create skips every id whose file exists in any board's `cards` folder, leaves that file unchanged, and does not use the skipped id later.

### Board workflows

Every board has one workflow: its lanes in board order (each with a `slug`, a `name`, a `kind` of `queue`, `agent`, `gate`, `waiting` or `done`, and a `display` of `column` or `rail`), the `start` lane new cards are created in, the `transitions` (allowed moves) and who may make each, and the `actors` names that count as `owner` or `dispatcher`. Every other actor name counts as `agent`. A board created without a workflow has the default one, which allows every move to every actor, so it behaves as boards always have.

Two examples are in `examples/workflows/`: `document-review.yaml` and `factory.yaml`. Create a board with one, converting the YAML to JSON first (from the repository root):

```
WORKFLOW=$(uv run --project server python -c 'import json, sys, yaml; print(json.dumps(yaml.safe_load(open(sys.argv[1]))))' examples/workflows/document-review.yaml)
curl -X POST localhost:4100/api/v1/boards -H 'Content-Type: application/json' -d "{\"key\":\"docs\",\"name\":\"Design reviews\",\"actor\":\"owner\",\"workflow\":$WORKFLOW}"
```

Read a board's workflow, always with every key (`display` defaults to `column`, an unset `skill` or `runner` is `null`):

```
curl localhost:4100/api/v1/boards/docs/workflow
```

Replace it with a `PUT` holding `actor` and `workflow`. What `GET` returned can be sent back as it is:

```
curl -X PUT localhost:4100/api/v1/boards/docs/workflow -H 'Content-Type: application/json' -d "{\"actor\":\"owner\",\"workflow\":$WORKFLOW}"
```

A replacement that changes something emits one `workflow.replaced` event (it names the board and the actor, not the definition, so a client reads the workflow again). One that changes nothing answers 200 and writes nothing.

A transition is `{"from": <lane or "*">, "to": <lane, "*" or "@previous">, "by": [<kinds>]}`. `"*"` means every lane, and `"@previous"` means the lane the card was in before its current one, which every card carries as `previous_lane`. A move to the card's current lane is not a transition: it always answers 200 and changes nothing.

Refusals:

| Status | When |
| --- | --- |
| 400 | The definition breaks a rule, or a move or a `?lane=` filter names a lane the board does not have. |
| 403 | A move the workflow allows, but not to the actor's kind; or a replacement by an actor who does not count as `owner` under the board's current workflow. |
| 409 | A move no transition allows from the card's lane. A replacement that would remove lanes that still hold cards: the body is `{"error": ..., "lanes": [...]}`, with those lanes in board order. A replacement after the workflow file was changed by hand. |

Actor kinds guard against mistakes, such as an agent moving its own card through a gate. With actor identity off, the default, they do not guard against a client that gives a false name: the `actor` is whatever the client sends. With identity on, the name the workflow judges is the one the access token proves (see "Actor identity").

A board given a workflow keeps it in `boards/<key>/workflow.yaml`, next to `board.md`, in the same form a request accepts, and reads it at start. A board with the default workflow has no such file. Prefer `PUT` to editing the file. If you do write it by hand, while the server is stopped:

- every key and value is text, and may be left unquoted only if it starts with a letter, holds only letters, digits, spaces, `-`, `_` and `.` (any script's letters and decimal digits; not characters such as superscripts or fractions), does not end with a space, and is not `y`, `n`, `yes`, `no`, `on`, `off`, `true`, `false` or `null` (in any letter case); quote everything else, such as `"*"`, `"@previous"`, `"No"`, `"12"` or `"a: b"`;
- the file is one YAML document of mappings and lists, with comments if you like, and no anchors, aliases, tags or merge keys (`&`, `*name`, `!!str`, `<<`); it is at most 262,144 bytes;
- any key the format does not define is refused, and so is a key given twice;
- an invalid file, or a card file whose `lane` is not a lane of its board's workflow, stops the server from starting with a message naming the file and the place of the fault (such as `workflow.lanes[2].kind`), and no file is changed.

A workflow file changed by hand while the server runs (or added, or removed) is not picked up until a restart, and a replacement is refused with 409 rather than overwrite it. A `workflow.yaml` left in `boards/<key>/` for a board the server does not hold blocks creating that board (409) until it is removed.

#### Outcomes

A workflow may name, for each lane of kind `agent`, the lane a card goes to after each outcome of a run (see "Runs"): `done`, `needs-input` and `failed`. Each target must be another lane of the workflow, and a move from the agent lane to it must be one the transitions allow a `dispatcher` (a `"@previous"` row does not count). The server stores, checks and returns outcomes and never acts on them: the dispatcher reads them and makes the move. `GET .../workflow` always has `outcomes`, `{}` when there are none, and every listed lane with all three keys, `null` where unset. In a request or the file, `outcomes`, a lane's entry and each outcome may be left out.

The `factory` example (`examples/workflows/factory.yaml`) has this block; `document-review.yaml` has none:

```yaml
outcomes:
  propose:
    done: approve
    needs-input: needs-input
    failed: needs-input
  implement:
    done: verify
    needs-input: needs-input
    failed: needs-input
```

It also shows the way round for another attempt. A card has at most one run per visit to a lane, so a failed run is retried in a new visit: the dispatcher moves the card to `needs-input` (the `failed` outcome), the owner moves it back with `"@previous"`, which starts a new visit to the lane, and a dispatcher claims it again there. Create a board with it as shown above, with `examples/workflows/factory.yaml` and the key `build`:

```
WORKFLOW=$(uv run --project server python -c 'import json, sys, yaml; print(json.dumps(yaml.safe_load(open(sys.argv[1]))))' examples/workflows/factory.yaml)
curl -X POST localhost:4100/api/v1/boards -H 'Content-Type: application/json' -d "{\"key\":\"build\",\"name\":\"Build\",\"actor\":\"owner\",\"workflow\":$WORKFLOW}"
curl localhost:4100/api/v1/boards/build/workflow
```

A board that adopted the `factory` example before outcomes existed keeps the workflow it has, without outcomes, until the owner replaces it again (one `PUT` with an `outcomes` block).

### Actor identity

With identity off, the default, every write names its `actor` and the server believes it. With identity on, every write must carry an access token, and the write is made as that token's actor, whatever the body says. A board's workflow then judges the proven name, so the dispatcher's token cannot make a move the workflow keeps for the owner, and only an owner's token can replace a workflow.

Reads stay open: board and card lists, cards, workflows, runs, the event stream and the web app need no token, with identity on or off. The one exception is `GET /api/v1/whoami` (below). The server listens on `127.0.0.1` only, so other machines cannot reach it, and its `Host` and `Origin` checks keep other sites' pages from writing through your browser. A web page you open can still make your browser send it requests the Origin check lets through, such as reads, so tokens keep nothing private: they decide who may change the board, not who may see it.

With identity on, any valid token may create a board, and so name itself an owner of that new board: rights come from each board's own workflow, which says which names are owners and dispatchers. A token is not limited to the boards that exist when it is made.

What identity does not stop: a program that runs as your own user, with your file access, can still read your token from your shell's file or environment or from the browser's profile, add its own token for `owner` with `kaban-server token add`, edit card files in the data directory directly, or restart the server without `KABAN_TOKENS_FILE`. Identity separates actors only when they run without your file access, such as an agent in a sandbox or a container that is handed only its own token.

A token is `kaban_` followed by 64 lowercase hexadecimal characters, for example `kaban_0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef` (made up; a real one is random). The tokens file is JSON and holds, for each token, an `id`, the `actor`, the time it was `created` and the `sha256` of the token, never the token itself. It must be a regular file (not a symbolic link) that neither group nor others may read or write, and it must lie outside the data directory and the web app folder. Keep it in a private folder of its own; the commands do not create folders:

```
mkdir -m 700 ~/.config/kaban
export KABAN_TOKENS_FILE=~/.config/kaban/tokens.json
```

Manage tokens with the server's own command, run from the repository root with the same `KABAN_TOKENS_FILE`, whether or not the server is running:

```
(umask 077; uv run --project server kaban-server token add owner > ~/.config/kaban/owner-cli-token)
uv run --project server kaban-server token add dispatcher
uv run --project server kaban-server token list
uv run --project server kaban-server token remove 0a1b2c3d
```

- `token add <actor>` creates the tokens file if needed (mode 600), prints the new token alone on standard output, and its `id` on standard error. The token is shown only then, so save it at once: `>` writes exactly the token and a line break to a file, and `umask 077` in the same subshell makes that file private from the moment it exists. Concurrent `token add` and `token remove` commands take turns, through a lock file beside the tokens file (`tokens.json.lock`); it holds no data, and a command that cannot get it within 10 seconds changes nothing and exits 2. An actor name is at most 100 characters. An actor may have several tokens, each with its own `id`.
- `token list` prints one line per token: `id`, `actor` and `created`, separated by tabs. It never prints a token or a hash.
- `token remove <id>` removes one token; exit code 1 when no token has that `id`.
- Exit code 2 for a usage error, an unset `KABAN_TOKENS_FILE`, a folder that does not exist, or a tokens file that cannot be used. `kaban-server` with any argument other than `token ...` is a usage error and starts nothing.

A token added or removed takes effect at the next write, without a restart: the server reads the tokens file again for every write. Prefer the commands to editing the file by hand.

Over plain HTTP a token goes only to `127.0.0.1`: the client connects there for `localhost`, and the web board takes a token only at `127.0.0.1`. HTTPS to `localhost` is not pinned to `127.0.0.1`; there the certificate check is what protects the token.

With identity on:

| Status | When |
| --- | --- |
| 401 | A POST, PATCH or PUT in the API space has no valid token: no `Authorization` header, a malformed one, two of them, or a token the file does not hold. The answer is always the same, with `WWW-Authenticate: Bearer realm="kaban"`. Send the token as `Authorization: Bearer <token>`; one in the address is never accepted. This check comes after `Host` and `Origin` and before everything else. |
| 403 | The body's `actor` is not the token's actor (letter case counts). This check comes after body validation (400) and before the workflow's rules. |
| 503 | The tokens file is missing, unreadable, open to group or others, or invalid while the server runs. Writes are refused until it is fixed; reads go on, and no restart is needed. |

`actor` may be left out of a write body, or be `null`: the token's actor stands in for it, and events carry that name. With identity off, `actor` is still required.

Switching identity on, before anything runs unattended:

1. Create the private folder and set `KABAN_TOKENS_FILE` in your shell, as above.
2. `(umask 077; kaban-server token add owner > ~/.config/kaban/owner-cli-token)`, and set `KABAN_TOKEN_FILE` to that file in your shell profile (see "Command-line client").
3. `kaban-server token add owner` again for the web board, and keep the printed token at hand for the first change you make there.
4. `kaban-server token add <name>` for each agent or dispatcher name, and hand each token to that actor only.
5. Start the server with `KABAN_TOKENS_FILE` set. It names the actors it found in one line on standard error. A start with a bad tokens file, or one inside the data directory or the web app folder, prints one line naming the setting or the file and exits 2.
6. In the web board, make one change; when the `Access token` dialog opens, paste the web token, then make the change again.

Switching it off: start the server without `KABAN_TOKENS_FILE`. The tokens and the file stay for later. The server never writes a token it receives into a response, an event, a card, the tokens file or its log, and it hides any token-shaped text (64 hexadecimal characters) in its log.

Ask which actor a token acts as with `GET /api/v1/whoami`. With identity off it answers `{"identity":false,"actor":null}` whatever it is sent. With identity on it is the one read that needs a token: it answers `{"identity":true,"actor":"dispatcher"}` for the dispatcher's token, and refuses a missing or unknown token as a write is refused (401 with the same `WWW-Authenticate` header and one error text for every refused token, or 503 while the tokens file cannot be used; the log line says `request refused` where a write's says `write refused`), so a program can check its token before its first write:

```
curl localhost:4100/api/v1/whoami -H "Authorization: Bearer $(cat ~/.config/kaban/owner-cli-token)"
```

### Runs

A run is the record of one agent attempt on a card while it sits in a lane of kind `agent`. Kaban stays passive: it records runs and emits events, and never starts an agent or moves a card for an outcome. A dispatcher (a separate program, acting as an actor of kind `dispatcher`) claims a card's run, the agent (or the dispatcher) marks it running and reports how it ended, and the dispatcher then moves the card as the workflow's `outcomes` say.

The examples use a board `runs` with the default workflow, whose `agent` lanes are `propose` and `implement`. Create it and a card, and move the card to `propose` (from the repository root; `CARD` keeps the new card's id):

```
curl -X POST localhost:4100/api/v1/boards -H 'Content-Type: application/json' -d '{"key":"runs","name":"Runs","actor":"owner"}'
CARD=$(curl -s -X POST localhost:4100/api/v1/boards/runs/cards -H 'Content-Type: application/json' -d '{"title":"Write the parser","actor":"owner"}' | uv run --project server python -c 'import json, sys; print(json.load(sys.stdin)["id"])')
curl -X POST localhost:4100/api/v1/boards/runs/cards/$CARD/move -H 'Content-Type: application/json' -d '{"lane":"propose","actor":"owner"}'
```

The move answers the card with `lane_revision` 2: the revision at which it entered `propose`, which names this visit to the lane (the `revision` of the `card.moved` event is the same number). Claim the visit, naming the agent that will report; then start the run and report `done` with a note and a cost in US dollars:

```
curl -X POST localhost:4100/api/v1/boards/runs/cards/$CARD/runs -H 'Content-Type: application/json' -d '{"actor":"dispatcher","lane_revision":2,"reporter":"agent:planner"}'
curl -X POST localhost:4100/api/v1/boards/runs/cards/$CARD/runs/r1/report -H 'Content-Type: application/json' -d '{"actor":"agent:planner","state":"running"}'
curl -X POST localhost:4100/api/v1/boards/runs/cards/$CARD/runs/r1/report -H 'Content-Type: application/json' -d '{"actor":"agent:planner","state":"done","note":"Proposal written.\nSee the comments.","cost_usd":0.42}'
```

A run has exactly the keys `id` (`r1`, `r2`, ... per card), `board`, `card`, `lane`, `lane_revision`, `state`, `skill` and `runner` (the lane's, as they were at the claim), `claimed_by`, `reporter`, `claimed`, `started`, `ended`, `end_reason` (`reported`, or `card-moved`), `ended_by`, `cost_usd`, `question` and `note`; an unset value is `null`. Its state goes `claimed`, then `running`, then `done`, `needs-input` or `failed`, which end it. An outcome may also be reported straight from `claimed`. A run is never reopened, and a repeated `running` answers the run unchanged and emits nothing. A report never moves the card, and a claim or report never changes the card, its revision or its file.

Every card object has `run`, the run of the card's current visit to its lane, open or ended, as `id`, `state`, `runner`, `claimed_by`, `claimed`, `started` and `ended`; `null` when this visit has none. An agent is working on the card when `run.state` is `claimed` or `running`:

```
curl localhost:4100/api/v1/boards/runs/cards
```

A card has at most one run per visit to a lane. A second claim of the same visit, whatever the first run's state, is refused with 409, and its body carries that run, so a dispatcher whose claim answer was lost sees whether the run is its own:

```
curl -X POST localhost:4100/api/v1/boards/runs/cards/$CARD/runs -H 'Content-Type: application/json' -d '{"actor":"dispatcher","lane_revision":2}'
# 409 {"error":"...","reason":"run-exists","run":{"id":"r1","state":"done",...}}
```

Another attempt is a new run in a new visit: the card leaves the lane and enters it again (on the `factory` example, through `needs-input` and the owner's move back; see "Outcomes"). That is also how a failed run, or a stuck run cleared as `failed`, is retried.

After the outcome, the dispatcher reads `outcomes` from the board's workflow and moves the card with the `lane_revision` it acted on, so the move is refused (409, with the card as it is now, exactly like a stale `revision`) if the card has left that visit meanwhile. An edit of the card raises `revision` but not `lane_revision`, so it does not make this move stale:

```
curl -X POST localhost:4100/api/v1/boards/runs/cards/$CARD/move -H 'Content-Type: application/json' -d '{"lane":"approve","actor":"dispatcher","lane_revision":2}'
```

A move that takes a card with an open run out of its lane ends that run as `failed` with `end_reason` `card-moved` and `ended_by` the mover, in the same step; a move within the lane, an edit and a workflow replacement leave runs alone. The server writes the ended run before the moved card, so if the card's file cannot be written, the move answers with the error and the card stays where it was, but its run stays ended (`failed`, `card-moved`, announced by `run.changed`) and that visit has had its run. The server never ends a run because of its age.

Read a card's runs (newest first), one run, and a board's open runs (by card number, so a restarting dispatcher finds what it had claimed):

```
curl localhost:4100/api/v1/boards/runs/cards/$CARD/runs
curl localhost:4100/api/v1/boards/runs/cards/$CARD/runs/r1
curl localhost:4100/api/v1/boards/runs/open-runs
```

Who may do what:

- Only an actor of kind `dispatcher` under the board's workflow may claim (403 otherwise).
- `running`, `done` and `needs-input` may be reported by the run's claimer or its `reporter`, names compared exactly; `failed` also by any actor of kind `owner` or `dispatcher`, which is how a stuck run is cleared. Anyone else gets 403.
- With identity off this guards against mistakes, such as an agent reporting under another run's id; any client can give any name. With identity on the names are the tokens' actors: an agent's token can report only runs that name it as `reporter` and cannot claim, and the owner's token can only end an open run as `failed`.

A report body is `{"actor", "state", "note"?, "cost_usd"?, "question"?}`. `note` is 1 to 4,000 characters, not blank, with the card body's character rules (tabs and line breaks allowed); `cost_usd` is a JSON number from 0 to 100,000; both come only with an outcome. `question`, only with `needs-input`, names a question comment of the card (`c1`, ...). A claim body is `{"actor", "lane_revision", "reporter"?}`. Unknown keys are 400, and `null` for an optional key means not given.

A claim refused by the state of the card answers 409 with `{"error", "reason"}`, checked in this order:

| `reason` | When |
| --- | --- |
| `not-agent-lane` | The card's lane is not of kind `agent`. |
| `lane-revision` | The `lane_revision` sent is not the card's. |
| `run-exists` | This visit already has a run, open or ended; the body also holds `run`. |
| `blocked` | The card depends on a card that is not in a lane of kind `done`. Moves are never refused for dependencies. |
| `runs-full` | The card holds 200 runs, the most. |
| `file-changed` | The card's runs file was changed by hand. |

A report is refused with 409 and `reason` `run-ended` for a run that has ended, or `file-changed`. An unknown run is 404, like an unknown card, before the body is looked at. Each claim, start and end of a run emits one `run.changed` event on the stream, with the run's values and never its note; a move that ends a run emits its `run.changed` and then its `card.moved`.

A card's runs live in `boards/<key>/cards/<id>.runs.jsonl`, beside its card file, created with its first claim: one JSON object per line, oldest first, each the run as the API returns it. The server replaces the whole file in one step on each change and never touches the card's own file for a run. Like a card file, a runs file changed by hand (or deleted, or made for a card with no runs) while the server runs is never overwritten: claims and reports on that card answer 409 with `reason` `file-changed`, and so does a move that would end its open run (its body then holds exactly `error` and `reason`), until a restart. The server keeps answering from what it last read or wrote, reads the file again at the next start, and refuses to start, naming the file, when it is invalid, belongs to no card, holds two runs for one `lane_revision`, or holds an open run whose lane or lane revision is not the card's. Runs open when the server stops are still open after a start.

One data directory is served by one server process, and the server makes sure of it: at start, before it reads any board, it locks the file `.kaban.lock` in the data directory (created empty if missing, never written to or deleted, and not part of any board) and holds the lock until it exits. A second server on a directory in use stops at once, with one line on standard error naming the data directory, and listens on nothing; the lock goes away with the first process, also when it is killed.

### Serving the web app

Build the app, then start the server with the built folder, from the repository root:

```
(cd web && npm run build)
KABAN_WEB_DIR=web/dist uv run --project server kaban-server
```

Open `http://127.0.0.1:4100/`. The app's own addresses such as `/boards/factory` answer with `index.html`, so a reload works. A missing file under `/assets/` answers 404. Files are read on each request, so a rebuild is served without a restart. Files under `assets/` are sent with `Cache-Control: public, max-age=31536000, immutable`, so every file there must have a fingerprinted name (Vite does this); a file whose bytes change under the same name would stay stale in browsers for a year.

Quality gate, run from `server/`:

```
uv run ruff format --check .
uv run ruff check .
uv run mypy
uv run pytest
```

## Command-line client

`kaban` works a board from any shell, through the server's HTTP API alone. It is a separate `uv` project in `cli/` with no dependencies beyond the Python standard library, and it imports nothing from the server.

Run it from the repository root without installing anything:

```
uv run --project cli kaban board list
```

Or install it once, so `kaban` is on your `PATH` (`--editable` makes it follow the checkout; after a change to `cli/pyproject.toml` add `--reinstall`):

```
uv tool install --editable ./cli
```

If the server was ever installed as a `uv` tool before it was renamed, that tool also owns the command `kaban` and the install above refuses. Run `uv tool uninstall kaban` first, then check that the remaining `kaban` is the client: `uv tool list` shows `kaban-cli`, and `command -v kaban` points into `uv`'s tool directory. An old checkout environment that is still activated can shadow the client until `uv sync --project server` is run again.

Settings, each a flag or an environment variable (the flag wins), set once in the shell profile or the agent's environment:

| What | Flag | Environment | Default |
| --- | --- | --- | --- |
| Server address | `--url` | `KABAN_URL`, else `KABAN_PORT` (meaning `http://127.0.0.1:<port>`) | `http://127.0.0.1:4100` |
| Board | `--board`, `-b` | `KABAN_BOARD` | none: card commands refuse |
| Actor | `--actor` | `KABAN_ACTOR` | none: every write refuses (use `owner`, or `agent:<name>`), unless an access token is set |
| Access token | none | `KABAN_TOKEN`, else the file named by `KABAN_TOKEN_FILE` | none |
| Output | `--json` | none | readable text |

An address is `http://` or `https://`, a host and an optional port, with no path. The settings flags may come before or after the command. Proxy variables are ignored.

For a server with actor identity on (see "Actor identity"), give the client your access token in `KABAN_TOKEN`, or put it in a file and name the file in `KABAN_TOKEN_FILE` (the file holds the token, with at most one line break at its end). There is no option for it, so it never shows in the process list; an empty setting counts as unset, and setting both is a usage error. Keep the file private (`chmod 600`), and hand an agent only its own token, preferably as a file mounted into its sandbox:

```
export KABAN_TOKEN_FILE=~/.config/kaban/owner-cli-token
```

Prefer `KABAN_TOKEN_FILE`. Do not type a real token into an `export KABAN_TOKEN=...` line: the shell keeps it in its history file. `KABAN_TOKEN` is meant for a harness that sets the environment itself.

The token is sent as `Authorization: Bearer <token>` on writes only (`board create`, `card add`, `card edit`, `card move`, `run claim`, `run start`, `run report`) and on `whoami`; reads, `watch` and `card wait` never send it and never look at the settings. With a token set, `--actor` and `KABAN_ACTOR` are optional: without them no `actor` is sent and the server uses the token's, and with them the server refuses a name that is not the token's (403). A token that is not `kaban_` and 64 lowercase hexadecimal characters, an unreadable token file, or plain `http://` to a host other than `127.0.0.1` or `localhost` is a usage error (exit 2) before any request; so is `http://[::1]`, because the server does not listen there and any local program could. For `http://localhost` with a token, the client connects to `127.0.0.1` alone, whatever the name resolves to. The client never prints the token. A write refused with 401 keeps exit code 1, and its text line ends with which setting to look at: `(this server needs an access token: set KABAN_TOKEN or KABAN_TOKEN_FILE)`, or `(the access token from KABAN_TOKEN was refused)`. With `--json` the error object is as for any refusal, with `status` 401.

Commands, with the board and actor taken from the settings above (examples are for a server on port 4100):

```
export KABAN_ACTOR=owner KABAN_BOARD=factory
kaban board create factory "The factory"       # one line: key and name
kaban board list                               # one line per board, ordered by key
kaban card add "Fix the login page" --body "The button does nothing."
kaban card add "Write tests" --type duty:triage --impact 2 --urgency 3 --depends-on task-0001
echo "A longer text" | kaban card add "From a pipe" --body-file -
kaban card list --lane inbox                   # id, lane and title per card
kaban card show task-0001                      # every field, then the body
kaban card edit task-0001 --title "Fix the login form" --latest
kaban card edit task-0001 --body-file - --revision 1 < notes.md
kaban card edit task-0001 --clear goal --clear depends-on --revision 2
kaban card move task-0001 needs_input          # id, lane and revision
kaban card move task-0001 approve --revision 3 # refused (exit 5) if the card has changed since
kaban card wait task-0001 approve --timeout 600  # returns once the card is in the lane
kaban watch                                    # one line per card move, edit or run change, as they happen
```

`card show` prints one `name: value` line for each of the 18 card fields (`-` for one that is not set), then an empty line and the whole body. Line feeds and tabs in the body are kept, other control characters are escaped as everywhere in text output; a card with no body prints the field lines only:

```
id: task-0001
board: factory
title: Fix the login form
lane: needs-input
type: -
goal: -
impact: 2
urgency: -
source: -
repo: -
change: -
depends_on: -
ai_budget_usd: -
external_ref: -
revision: 4
lane_revision: 3
created: 2026-11-28T09:00:00Z
updated: 2026-11-28T10:12:03Z

The button does nothing.
```

`card edit` changes only the fields it is given: `--title`, the field options of `card add`, `--body` or `--body-file` (a path, or `-` for standard input), and `--clear <field>`, repeatable, which empties an optional field (`goal`, `depends-on`, `ai-budget-usd`, `external-ref`, and the others of the field options; `_` may stand for `-`). Title and body cannot be cleared, and a field cannot be set and cleared in one command. Empty contents from `--body-file` are refused (an empty pipe would otherwise wipe a card's text); to empty a body on purpose, use `--body ""`. Every edit must say what it is based on, with exactly one of `--revision N` (refused with exit code 5 if the card is no longer at revision N) and `--latest` (the client reads the card and then writes). **`--latest` is checked only against a change between the client's own read and its write**, so an agent that read a card, decided, and then edits passes the revision it read with `--revision`, never `--latest`. An edit that changes nothing succeeds and says `unchanged`; the text line otherwise is the id, the lane and `revision <n>`. `card move` takes an optional `--revision N` in the same way, and `--lane-revision N` (see the `run` commands below).

A conflict (exit code 5) from a stale revision carries the card as it is now: with `--json` the error object on standard error has a third key, `card`, holding the card as the server sent it, so a script can merge and retry; in text the line ends with `(the card is now at revision 4)`. A 409 without a `card` key means the card's file was changed by hand on the server, and no retry with a newer revision will help until that is sorted out.

```
$ kaban card edit task-0001 --title "Late" --revision 1 --json
{"error":"...","status":409,"card":{"id":"task-0001","title":"Fix the login form","revision":4, ...}}
```

`card add` also takes `--goal`, `--source`, `--repo`, `--change`, `--external-ref`, `--ai-budget-usd` and a repeatable `--depends-on`. Lane names are accepted in any letter case with `_` or a space for `-`, so `needs_input` and `"Needs input"` both mean `needs-input`; the server judges the result. `watch` prints a line for each edit too: the same first three columns as a move (time, board, card), then `updated` where a move has its old lane, then the lane, the actor and the changed field names joined by `,`; `cut -f5` is the lane for both. With `--json` it prints each event as received, so a script that read only moves must now branch on `kind` (`card.moved` or `card.updated`). `card wait` still ends only on a move. `watch` follows one board (`--board` or `KABAN_BOARD`) unless `--all-boards` is given, and ends with exit code 3 when the connection is lost, because the stream has no replay: restart it and read the card list again.

A value follows its option after a space or `=` (a short option glued to its value, `-balpha`, is refused), and is always taken as it is, also when it starts with `-` (`--body "-v"`). Any other argument that starts with `-` must be an option (`-WIP`, `-5` and `-` are refused with exit code 2); text that starts with `-` goes after `--`, which comes after the command and its options (a `--` before the command is refused): `kaban card add --board factory -- "-WIP"`. With `--json`, standard output is only ever the API's JSON, so `--help` together with `--json` is a usage error (exit code 2). Text that cannot be encoded as UTF-8 in an argument is also a usage error.

Text output is for people and may change; control characters and direction overrides in what the server sends are written as `\u001b` or `\u202e` in it and in error lines (a tab inside a title too). With `--json`, a command prints exactly the API's JSON response on one line (`watch` prints one event per line), and errors go to standard error as `{"error": "...", "status": 404}` with `status` `null` when there was no HTTP answer. **Agents should use `--json`, and `--timeout` on `card wait`** (a harness may cut off a long call; exit code 7 tells "still waiting" apart from failure).

Exit codes:

| Code | Meaning |
| --- | --- |
| 0 | success |
| 1 | refused: the server answered 4xx other than 404 and 409; its own message is on standard error |
| 2 | usage error, found before any request |
| 3 | server unreachable (nothing listens, no complete answer in 10 seconds, `watch` lost its connection, or `card wait` could not reach the server at its start) |
| 4 | not found (404) |
| 5 | conflict (409) |
| 6 | unexpected answer: a 3xx or 5xx, or something that is not the Kaban API (often a wrong `--url`) |
| 7 | `card wait` ran out of time (the limit is on the whole call; after the server has once answered, `card wait` reconnects until then) |

The `run` commands record agent attempts (see "Runs" for the rules); they act on the board from `--board` or `KABAN_BOARD`. `run claim`, `run start` and `run report` need an actor (or a token); `run list`, `run show` and `run open` do not. Examples for the board `runs` of "Runs", where `$CARD` is in `propose` at `lane_revision` 2:

```
kaban run claim $CARD --lane-revision 2 --reporter agent:planner --board runs --actor dispatcher
kaban run start $CARD r1 --board runs --actor agent:planner      # card, run and state
echo "Proposal written." | kaban run report $CARD r1 done --note-file - --cost-usd 0.42 --board runs --actor agent:planner
kaban run list $CARD --board runs        # id, state, lane, runner, claimed_by, claimed; newest first
kaban run show $CARD r1 --board runs     # one key: value line per key, then the note
kaban run open --board runs              # card, run, state, lane, runner, claimed_by of each open run
kaban card move $CARD approve --lane-revision 2 --board runs --actor dispatcher
kaban whoami                             # identity off, or identity on and the token's actor
```

A dispatcher takes the `lane_revision` from the `card.moved` event it acts on (its `revision`) or from the card, and passes it both to `run claim` and to the outcome's `card move --lane-revision`, which is refused (exit 5, with the card) once the card has left that visit; an edit does not make it stale. `--lane-revision` on `run claim` is required, a positive whole number. The outcome of `run report` is `done`, `needs-input` or `failed`, written in any letter case with `_` or a space for `-`. `--note` or `--note-file` (a path, or `-` for standard input; empty contents are refused) gives the note, `--cost-usd` the cost as a decimal number (sent with the digits as written; `1e3` is refused), and `--question` the id of the question comment, for `needs-input`. A claim refused because the visit already has a run exits 5 and names that run: in text the line ends with `(run r1 is failed, claimed by dispatcher)`, and with `--json` the error object has a third key, `run`. Other refusals keep the usual exit codes: 409 is 5, 404 (an unknown card or run) is 4, and 400 or 403 is 1. `run show` keeps the line feeds and tabs of the note and escapes other control characters. `whoami` needs no board or actor; it takes the token as a write does, so a bad token setting is exit 2 and a refused token exit 1 with the hint above.

`watch` prints a run change as one line too: time, board, card, `run`, the run's id, its state, the run's lane and the actor. A move that ends a run prints the run's line (`failed`) before the move's. With `--json` the event is printed as received (`kind` `run.changed`). `card wait` ignores run events.

Quality gate, run from `cli/`:

```
uv run ruff format --check .
uv run ruff check .
uv run mypy
uv run pytest
```

The tests include a contract check against `cli/tests/openapi.snapshot.json`, a saved copy of the server's OpenAPI document. After any change to the server's API, start the server and run `uv run python scripts/snapshot_openapi.py [address]` from `cli/` to refresh it. Save a second copy from a server with actor identity on (`KABAN_TOKENS_FILE` set; a file with no tokens will do) with `uv run python scripts/snapshot_openapi.py <address> openapi.identity.snapshot.json`: the contract tests read both. An end-to-end test starts the real server with `uv run --project ../server kaban-server`.

## Web app

The board is a single-page app in `web/` (React, TypeScript and Vite). Node 26 and npm 11 are needed for development only; the built app is static files. Everything below runs from `web/`.

The board draws the lanes of each board's own workflow, read from `GET /api/v1/boards/<key>/workflow`, in the workflow's order and with its names. A board is drawn only once its workflow and its cards have been read; a failed read says so and offers `Retry`. A lane whose display is `rail` shows as a narrow rail with its name and card count, closed each time the board is shown, and opens on demand; a lane of kind `done` counts `<recent>/<total>` and hides cards older than a week. The app acts as the actor name `owner` and counts as the kind its workflow gives that name (`actors.owner` and `actors.dispatcher`; any other name is an agent), and it offers only the moves the workflow allows that kind: in each card's move control, as drop targets, and for Shift with an arrow key. A card with no allowed move has its move control disabled. Moving a card out of a `gate` lane asks first, except out of the lane `needs-input`. The waiting count on other boards counts each board's own `gate` lanes. When a board's workflow is replaced while it is open (the `workflow.replaced` event), the board redraws without a reload and keeps an open card panel, the composer's text (a start lane drawn as a rail is opened for it) and open rails. New cards land in the workflow's start lane. A server without `add-board-workflows` is not drawn.

A card opens in a panel over the board: click it, or press Enter while it has keyboard focus. The panel shows all of the card, including its text, as plain text, and edits and saves it (`Save`, or Control or Command with Enter). The open card is part of the address, `/boards/<key>/cards/<id>`, so a reload or a pasted address shows the same card, and the browser's back button closes the panel. The panel needs a server with the change `add-card-read-and-edit` (reading and editing one card, the `revision` of a move, and `card.updated` events); an older server cannot read a card for it.

```
npm ci
```

Start a Kaban server first (see above), then either of:

| Command | Address | Use |
| --- | --- | --- |
| `npm run dev` | `http://127.0.0.1:5173/` | Day-to-day work, with live reload. |
| `npm run build && npm run preview` | `http://127.0.0.1:4173/` | The built app, as the server will serve it. |

Both forward `/api` to the Kaban server at `http://127.0.0.1:${KABAN_PORT:-4100}`; set `KABAN_PORT` when the server listens on another port, for example `KABAN_PORT=4111 npm run dev`.

Open the app at `http://127.0.0.1:<port>` or `http://localhost:<port>`, never over `https`, a LAN address or another host name: the Kaban server refuses any other `Host` or `Origin` (421 and 403), and the app then tells you which address to use.

Against a server with actor identity on, the board asks for an access token the first time a change is refused for the lack of one: the change is undone, a notice explains why, and the `Access token` dialog opens. Paste a token made with `kaban-server token add owner` (it must belong to `owner`, the name the board sends), choose `Save token`, then make the change again; the board does not repeat it by itself. Open the board at `http://127.0.0.1:<port>` when you use a token: over plain HTTP the page takes, keeps and sends a token only at that address (or over HTTPS). At `localhost` or any other host the dialog offers no field, only a link to the same page at `127.0.0.1`, and changes go without a token. The token is kept in this browser's local storage under `kaban.accessToken`; if the browser refuses to store it, it lasts until the page is reloaded, and the dialog says so before you save. It is sent on changes only, never on reads, and never shown again: the top bar's `Access token` control opens the dialog to replace it (`Save token`) or remove it (`Forget token`). Against a server with identity off, none of this appears.

The preview server sends the same `Content-Security-Policy` and `X-Content-Type-Options: nosniff` as the Kaban server will when it serves the app (the policy allows no inline scripts or styles, no `eval` and no form submission). The development server does not, because its live-reload code is injected inline, so check policy problems on the preview server. The server itself serves the built app only after the change `add-web-app-serving`; until then use the two commands above.

The app's API types are written by hand in `src/api/types.ts` and checked against the server's OpenAPI document. With a server running, `npm run api:snapshot` saves that document to `src/api/openapi.snapshot.json` (it uses `KABAN_PORT` too); the contract test reads the saved file. Save the copy from a server with actor identity on with `npm run api:snapshot openapi.identity.snapshot.json`; the contract test reads both.

Quality gate, all of which must exit 0 (`npm run check` runs them in this order, then `npm run check:contrast`):

```
npm ci
npm run typecheck
npm run lint
npm run format:check
npm test
npm run build
```

`npm run build` also runs `npm run check:dist`, which fails when the build refers to another origin, holds inline code or a `data:` URL, or contains a file type the server does not serve. `npm run check:contrast` checks the colour pairs the app draws against WCAG AA in both themes.

Dependencies are pinned to exact versions in `package.json` and `package-lock.json`, and `.npmrc` sets `min-release-age=14` (only versions published more than 14 days ago are resolved), `strict-allow-scripts=true` (a dependency install script nobody approved fails the install), `save-exact=true` and `engine-strict=true`. After any dependency change, check that `npm approve-scripts --allow-scripts-pending` lists nothing and that `npm audit signatures` passes. Install scripts are approved or denied with `npm approve-scripts`, recorded in `allowScripts` in `package.json`.

## Licence

Not chosen yet. Not released.
