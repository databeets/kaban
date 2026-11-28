# Design

## Context

See `proposal.md` for why. This design is written against the code as it will stand once the changes listed under "Order with the changes in flight" are built: card reads and edits, workflows with `previous_lane`, the web card panel and board lanes, `card show` and `card edit` in the client, and actor identity.

What shapes the approach:

- **The server** (`server/src/kaban/`) has one writer: `BoardService` checks, builds, saves and publishes under one `asyncio.Lock`. `MarkdownStore` holds every board and card in memory, loads all files at start, writes a card file by writing a temporary file and replacing the old one in one step, and keeps a fingerprint (length and SHA-256) of each card file as last read or written, refusing a write with `CardFileChanged` when the file on disk differs. Events are dataclasses in `events.py` with `to_json`, published to `EventHub`, with ids from one `EventIdGenerator`. Request bodies are strict models in `requests.py`; `safety.py` applies the request-safety checks to every POST, PATCH and PUT.
- **The client** (`cli/src/`) is split into `kaban_client` (HTTP calls, the stream reader, shape checks, errors) and `kaban_cli` (parser, settings, commands, output), standard library only.
- **The web app** (`web/src/`) has hand-written API types in `api/types.ts` checked against a saved OpenAPI snapshot, a client in `api/client.ts`, one stream in `live/stream.ts` feeding the board reducer in `board/state.ts`, card tiles in `board/CardTile.tsx`, and the panel in `web/src/panel/` (`CardPanel.tsx`, `PanelFields.tsx`, `usePanelCard.ts`, `draft.ts`). The page computes the moves it offers with `allowedTargets` (`web/src/workflow/rules.ts`) from the board's workflow and the card's `previous_lane`.
- AGENTS.md: the HTTP API, the event shape and the file formats stay free of anything Python-specific.

## Goals / Non-Goals

**Goals:**

- A comment thread per card whose files any program can read and append to.
- `open_questions` on every card object at no extra cost per request.
- A comment never touches the card's file, revision or edit conflicts.
- Each project (server, client, web) buildable and checkable on its own, server first.

**Non-Goals:**

- Editing, deleting or threading comments beyond "answers one question".
- Picking up a hand-edited comments file while the server runs.
- Any rule linking comments to lanes, moves or actor kinds.
- Paging the comment list (bounded by the 500-comment limit).

## Decisions

### 1. The contract

**Comment object** (API and file line, the same thing):

```
{"id": "c2", "kind": "question", "answers": null, "author": "agent:writer", "created": "2026-11-28T10:00:00Z", "text": "Which store?"}
```

- `id`: `c` followed by a positive integer without leading zeros, `^c[1-9][0-9]*$`.
- `kind`: `comment`, `question` or `answer`; `answers`: a question's id when `kind` is `answer`, else `null`.
- `author`: the actor (with identity on, the token's actor, as `actor-identity` says for every write).
- `created`: the `cards` timestamp form. `text`: the card body's character rules, at least one non-whitespace character.

**Endpoints:**

- `GET /api/v1/boards/{board}/cards/{id}/comments` answers 200 `{"comments": [...]}`, oldest first.
- `POST` on the same path answers 201 with the comment. The body is `{"actor", "text", "kind"?, "answers"?}`, strict: unknown keys are 400, and `null` for `kind` or `answers` means not given.
- Refusals: 404 (board or card), 400 (body, or `answers` not naming a question of this card), 409 (question already answered, 500 comments or 10 MiB of text, comments file changed by hand). Every refusal has the `{"error"}` body and changes nothing. The limits are inclusive: exactly 500 comments, exactly 10,485,760 bytes of text and a request of exactly 1,048,576 bytes are accepted. When several 409s apply, which one is answered is not part of the contract (the service checks them in the order of decision 6). With identity on, `actor` may be left out and `author` is the token's actor (`actor-identity`).
- No `Location` header and no `card` in the 201 answer: the card's revision does not change, so a client holding a card keeps a valid revision and learns the new `open_questions` from the event.

**Card object:** two derived, read-only keys on every card the API returns, `comment_count` (integer) and `open_questions` (list of ids in comment order). They are never in a card file and never accepted in a request: the strict create and edit models already refuse unknown keys.

**Event `card.commented`:** fourteen keys:

```
{"id": "...", "at": "...", "source": "board", "kind": "card.commented", "board": "alpha", "card": "task-0007", "lane": "needs-input", "comment": "c3", "comment_kind": "answer", "answers": "c2", "comment_count": 3, "open_questions": [], "key": "task-0007:comment:c3", "actor": "owner"}
```

The key's last segment starts with `c`, so it can never equal a `card.moved` key (`<card>:<lane>:<revision>`, whose last segment is a number) or a `card.updated` key (whose middle segment is `updated`, a slug lanes may not use). `comment_kind` is not called `kind` because `kind` is the event's kind.

**Alternatives considered:**

- *Integer comment ids.* Rejected: the event key would need a reserved word against lane slugs, and `c3` is clearer in a shell and in text output.
- *A boolean `question` plus `answers`.* Rejected: one `kind` field says the same with no impossible combinations to refuse.
- *Answer inferred from the presence of `answers`.* Rejected: explicit is easier to refuse clearly and to read in a file.
- *Carrying the text in the event.* Rejected by the orchestrator's decision 5; the listener reads `GET .../comments`.

### 2. The comments file

`boards/<board>/cards/<id>.comments.jsonl`, JSON Lines: UTF-8, one comment object per line, keys in the order `id, kind, answers, author, created, text`, each line ending with `\n`, no blank lines. The server serialises with non-ASCII characters written as they are (readable), and escapes U+2028 and U+2029 (as JSON allows) so that line splitters that treat them as line ends still see one comment per line. JSON escapes every control character, so the only raw control character in the file is the line feed.

Why JSON Lines: every language has a JSON parser, appending is "write one line", each line stands alone, and the line is exactly the API's comment object, so there is one shape to learn. Markdown with headings was considered: friendlier in Obsidian, but parsing it back exactly (text that itself contains headings, trailing whitespace, line endings) needs rules every reader must reimplement. YAML documents were considered and rejected for the same reason and because types differ between YAML versions.

The file sits beside the card file, so copying a board's folder carries its comments. The card loader reads `cards/*.md` only, so the new file is invisible to it. The `.jsonl` extension keeps Obsidian from showing it as a note.

### 3. Writing: whole-file replace, guarded by a fingerprint

`MarkdownStore.add_comment(board, card_id, comment)`:

1. Check the card's own file against its fingerprint, as an edit or a move does: a missing or hand-changed card file raises `CardFileChanged` (409) and nothing is written. Then compare the comments file on disk with the thread's fingerprint (length and SHA-256 of the bytes last read or written, or "absent" for a card without comments). Any difference, including a missing file, a directory in its place or a file that appeared, raises `CommentsFileChanged`, and nothing is written.
2. Build the new bytes (the old bytes plus one line), write them to a hidden temporary file in the same folder, `fsync`, and replace the comments file in one step with the existing `_replace_file`, or create it with `_create_new_file` for the first comment, which refuses if a file appeared meanwhile.
3. Update the in-memory thread and fingerprint.

The new bytes are the old bytes plus one line, so a line a person wrote (for example with a raw U+2028, which JSON allows) is kept byte for byte; only the lines the server writes escape U+2028 and U+2029. A crash leaves either the old file or the new one, never half a line. A leftover temporary file is hidden (dot-prefixed), so it is ignored at start and swept as card temporaries are.

**Alternative: append with `O_APPEND`.** Cheaper for long threads, and the format allows it, but a crash can leave a partial last line, and then the server must either refuse to start or guess. With at most 500 comments, rewriting the file costs at most a few megabytes for realistic threads; one write path for every file is worth more. A later change can switch to appending without changing the format.

### 4. Loading at start

`MarkdownStore._load_board` reads `cards/*.md` as today, then every `cards/<card-id>.comments.jsonl` whose name matches the card id pattern; other files stay ignored. For each:

- no card with that id in the same folder: start fails, naming the file;
- not a regular file, unreadable, not UTF-8, not ending in `\n` (unless empty), a line that is not a JSON object with exactly the six keys, a value breaking the rules, ids not increasing, an answer naming no earlier question or a question already answered, more than 500 lines or more than 10 MiB of text: start fails, naming the file and the line number;
- a file larger than 33,554,432 bytes: start fails, naming the file, judged from its size before it is read;
- a file in `cards/` whose name ends in `.comments.jsonl` but does not begin with a card id (such as `notes.comments.jsonl`): start fails, naming the file, as a comments file that belongs to no card;
- otherwise the thread is built and its fingerprint stored.

Start failure uses the existing path (the store raises a load error; `__main__` prints one line naming the file to standard error and exits non-zero without listening). No file is written during load. Parsing uses the same `parse_comment` the request path's domain check uses, so a hand-written line is judged by the same rules as an API request. Key order in a hand-written line does not matter to the reader.

### 5. Keeping "open questions" correct and cheap

The store keeps, per card, a `CommentThread`: the list of comments, `next_number`, a dict from question id to "answered", and the ordered list of open question ids. It is built once at load and updated only by `add_comment` under the writer lock, so it cannot drift from the file the server wrote. Reading a card's `comment_count` and `open_questions` is a dictionary lookup; the card list does one lookup per card. Nothing is recomputed per request, and no request reads a comments file.

The card JSON is built by one function, `card_json(card, thread)`, used by every route that returns a card (list, read, create, move, edit, and the card inside a 409). `Card` itself (the dataclass written to the card file) does not change, so the card file format and its fingerprint are untouched by this change.

### 6. Where it sits on the server

| Module | Change |
| --- | --- |
| `models.py` | `Comment` dataclass, `COMMENT_KINDS`, `parse_comment` / `comment_json`, `check_comment_text` (body rules plus not blank), `MAX_COMMENTS = 500`, `MAX_COMMENT_TEXT_BYTES = 10_485_760`, `CommentThread`, which keeps the running sum of its texts' UTF-8 bytes and refuses an add that passes either limit. |
| `store.py` | Protocol gains `list_comments(board, card_id)`, `comment_summary(board, card_id)` and `add_comment(board, card_id, comment)`, documented to raise `CommentsFileChanged`. |
| `markdown_store.py` | Comments loading, fingerprint and write (decisions 3 and 4). |
| `requests.py` | Strict `CommentIn` model (`actor`, `text`, `kind`, `answers`). |
| `board_service.py` | `list_comments` and `add_comment`, the second under the lock, in the order: 404 (route), 400 (body, then `answers` names a question of this card), 409 (answered, full by count or by text bytes, then the store's changed file), write, publish. |
| `events.py` | `CommentedEvent` with `to_json` and `key`. |
| `api.py` | Two routes, the 201 status, OpenAPI descriptions, and `card_json` everywhere a card is returned. |
| `text.py` | The body rule for `text` is reused. The request-safety character checks that exempt `body` also exempt a comment's `text` (`request-safety` deltas). |

No new dependency: JSON, hashing and atomic replace are already in use.

### 7. The client

- `kaban_client/client.py`: `list_comments(board, card)` and `add_comment(board, card, actor, text, kind=None, answers=None)`. `shapes.py` checks a comment object and the comments list; a malformed answer is exit 6 as today.
- `kaban_cli/parser.py`: `card comments <id>`, and `card comment <id>` with `--text`, `--text-file`, `--question` and `--answers`. The text source logic is the one `card edit` uses for `--body` and `--body-file`, including "empty contents from a file are exit 2". `--question` with `--answers` is a usage error.
- `kaban_cli/output.py`: the add line, and the list layout: a header line whose fields are separated by one tab each, as in the client's other text outputs: `c3<TAB>2026-11-28T10:00:00Z<TAB>owner<TAB>answer<TAB>answers c2`, or `...<TAB>question<TAB>open` (`<TAB>` standing for one tab character), then the text lines indented by two spaces, with one empty line between comments. The existing escaping applies to every character taken from the answer, except line feeds and tabs inside a comment's text, as for a body in `card show`.
- `kaban_client/stream.py` yields `card.commented` events; `watch` prints them (text: time, board, card, `commented`, comment id, kind, `answers <id>`, actor). `card wait` keeps matching `card.moved` only.
- The OpenAPI snapshot `cli/tests/openapi.snapshot.json` is refreshed from a server with this change (`uv run python scripts/snapshot_openapi.py`), and the contract test covers the two new paths and the new card keys.

No new dependency.

### 8. The web app

- `api/types.ts` and `api/client.ts`: `Comment`, `listComments`, `addComment`; the card's `comment_count` and `open_questions` read as optional (absent means 0 and `[]`), as `previous_lane` is, so a page talking to an older server still shows its cards. The snapshot is refreshed with `npm run api:snapshot`.
- `live/stream.ts` listens to `card.commented`. `board/state.ts` sets the card's `open_questions` from the event, without marking it `updated` and without a read. A card list read replaces them, under the existing rule that a list read never loses newer facts (comment events carry no revision, so a list read taken after the event's arrival wins; one taken before is discarded by the existing request ordering).
- `board/CardTile.tsx`: the `Question` marker and `open question` in the description.
- `web/src/panel/`: a new `CommentsSection.tsx` and `useComments.ts` (read, retry, re-read on `card.commented` for the open card and after any refused send, send). Text checks reuse `api/text.ts` (the body rules) plus "not blank" and the 1 MB size check of the panel's edit, and show their message through the panel's "problems at the field" path. The section is a region named `Comments` holding a list named `Comments on <id>`, one `li` per comment, oldest first, each with a `<time datetime="<created>">`. A send without a usable answer uses the panel's save rules (10 seconds included); a 404 shows `no longer exists` and disables the send control.
- **Answer field.** Opening it moves focus into it; `Cancel` returns focus to `Answer <id>`; a saved answer moves focus to `New comment`. When a `card.commented` event shows that the field's question was answered elsewhere, the field keeps its text and its send controls and shows `This question was already answered elsewhere.`; a send then gets the server's 409 and is shown as any refused answer.
- **Send back.** `CommentsSection` asks the panel for `previousLaneTarget`: the card's `previous_lane` when the card's lane is of kind `gate`, `previous_lane` is set, and `allowedTargets(workflow, lane, previous_lane, appKind)` includes it; else none. The combined control sends the answer, waits for 201, then calls the panel's existing move function with that lane, so the gate confirmation, the `revision` in the body, the refused-move handling and the announcements are the panel's own. Cancelling that confirmation leaves the panel as it was after the answer (answer listed, card in its lane) and puts focus on `New comment`.
- **Comment keys.** The board state takes `comment_count` and `open_questions` together from whichever source has the higher `comment_count` whenever it replaces a card (list read, card read, move or save answer, event), and from the later one on a tie. A count only grows, so an older read arriving after a `card.commented` event never removes the marker.
- **Not sent back.** When the combined control has saved the answer but the move is not sent (the card moved elsewhere, a move of it pending, or the connection lost), a notice says `not sent back` and focus goes to `New comment`.
- **Direction.** The author and the `Answer to <id>` text in the comments list go through the page's isolation for names from the server (`bdi`).
- **Closing.** The panel's "has unsaved changes" check for closing becomes "fields differ, or a comment or answer field holds non-blank text"; the `Save` button and the `Unsaved changes` text keep using "fields differ" only. A typed answer or comment therefore asks before closing exactly as an edit does.

No new dependency.

### 9. Quality gates

Each project's documented gate, all exiting 0:

- server, from `server/`: `uv run ruff format --check .`, `uv run ruff check .`, `uv run mypy`, `uv run pytest`;
- client, from `cli/`: the same four commands, after refreshing `tests/openapi.snapshot.json` from a running server with this change;
- web, from `web/`: `npm ci`, `npm run typecheck`, `npm run lint`, `npm run format:check`, `npm test`, `npm run build` (`npm run check` runs them in order, then `npm run check:contrast`), after `npm run api:snapshot` against a running server with this change.

### 10. Deliberately simple

- One answer per question, no threads below that.
- No paging, no filter on the comment list, no "since" parameter: 500 comments at most.
- No new wait command in the client; agents follow `watch --json` or poll `card comments`.
- Whole-file replace instead of append.
- The board marks open questions only; no comment count on the tile.

## Risks / Trade-offs

1. [A card's comment list can be large] → Each comment may use the whole 1 MB request limit, but the card's comments hold at most 10 MiB of text in all (a 409 past it), so one file and one list answer stay around 10 MiB plus the JSON around the texts. The check also runs at start, so a hand-written file past it stops the start.
2. [Rewriting the whole file per comment is O(size) per add] → Bounded by risk 1's realistic sizes; the format allows a later switch to appending.
3. [A person or tool that appends to the comments file while the server runs blocks further comments on that card until a restart] → Same rule as card files, stated in the README with the fix (restart). The format being appendable is meant for tools working on a stopped server or a copy, and for a later change that picks up appends.
4. [A strict start refuses a data directory with one bad comments file] → The message names the file and line; this is the existing rule for card and workflow files.
5. [The card list and every card object gain two keys] → Exact-key checks are named in the proposal; the web client reads them as optional; the macOS app and `watch` scripts ignore unknown keys.
6. [The event carries `open_questions` but no revision, so a client cannot order it against a list read by revision] → The web app applies events in stream order and list reads by request time, as for edits; the next list read is authoritative.
7. [`card show` text output does not show `comment_count` or `open_questions`] → Its line list is fixed by `add-cli-card-show-and-edit`; `--json` carries both, and `card comments` shows open questions. A later change may add lines.
8. [Questions may be asked on cards in `done` lanes and stay open there] → Kept passive by decision; the later overview can choose to ignore `done` lanes.

## Migration Plan

- **Deploy:** server first, then the client, then the web app, each with its own gate. No data migration: no comments file exists until a card gets its first comment; card files are untouched.
- **The owner's background service:** redeploy after the merge as for any server change. The owner's board keeps its workflow; on the default workflow the panel offers "send back" from Approve, Verify and Needs input.
- **Rollback:** an older server ignores `*.comments.jsonl` files (its loader reads `*.md` only), so rolling back loses the comments from view but not from disk; rolling forward again shows them.

## Open Questions

None that change the specs, the approach or the tasks.
