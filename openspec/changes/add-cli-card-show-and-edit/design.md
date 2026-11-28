# Design

## Context

See `proposal.md` for why and what, and the three delta specs for behaviour. This change sits on two approved changes, both archived before it is built:

- **`add-command-line-client`** built the client in `cli/`: the core package `kaban_client` (HTTP calls, errors, shape checks, stream reading, lane names; no printing) and the command package `kaban_cli` (argument walk and grammar, settings, commands, output, exit codes, the wait loop). Its design decisions 1 to 12 still hold; "client design, decision N" below points to them.
- **`add-card-read-and-edit`** added to the API:
  - `GET /api/v1/boards/<board>/cards/<id>`: the card with `body`, or 404;
  - `PATCH` on the same path, with `revision`, `actor` and at least one own field, where `null` clears an optional field;
  - 409 with `{"error", "card"}` for a stale revision, on an edit or on a move that names `revision`;
  - 409 with `{"error"}` only for a card file changed on disk;
  - the event type `card.updated`, with `fields` in place of `from`;
  - the read-only card key `lane_revision`.

The builder's code for the client as it stands (read for this design, not changed by it) has these points that matter here:

- `Client._call` maps a non-2xx answer through `_answer_error`, which keeps only `status` and the `error` text.
- `output.print_error` writes `{"error", "status"}`.
- `stream.parse_events` yields only messages of type `card.moved`, and `shapes.check_event` requires the key `from`.
- `wait._attempt` matches events on `card` and `lane` without looking at `kind`.
- `parser._option_tables` builds one table of value-taking options across all commands, which the argument walk (client design, decision 12) uses to bind option values literally.
- The contract test asserts that the move request's properties are exactly `lane` and `actor`.

## Goals / Non-Goals

**Goals:**

- Meet every scenario with small additions to the existing modules, in the same style, with no new module unless one earns its place.
- Keep `kaban_client` the whole contract with the server, so a later MCP server gets `get_card` and `edit_card` for free (client design, decision 10).
- Keep every existing scenario of the `cli-*` specs passing unchanged.

**Non-Goals:**

- Retrying a stale edit automatically, or merging. The client reports the conflict and hands over the current card; the caller decides.
- Showing a diff between the caller's change and the current card.
- A pager, colours or wrapping in `card show`.
- Comments, agent-run outcomes, per-board lanes (later changes, see the proposal).

## Decisions

### 1. Where the code goes

| Module | Addition |
| --- | --- |
| `kaban_client/client.py` | `get_card(board, card_id)`; `edit_card(board, card_id, revision, changes, actor)`; `move_card(..., revision=None)`, which adds `revision` to the body only when given. |
| `kaban_client/errors.py` | `ApiRefused` gains `card: JsonObject \| None = None`. |
| `kaban_client/client.py` (`_answer_error`) | On a 409 whose body holds `card` as a JSON object, passes it into `ApiRefused`. |
| `kaban_client/shapes.py` | `check_event` takes the event type and checks per kind, only the keys the text line prints: `card.moved` as today; `card.updated` requires `at`, `board`, `card`, `lane`, `actor` as strings and `fields` as a list of strings. Extra keys are never checked. `check_one_card` for the single-card read: `check_card`, plus `revision` an integer of at least 1 and not a boolean, and `body` a string. |
| `kaban_client/stream.py` | `parse_events(lines, wanted)` yields `(type, data)` for the message types in `wanted`, parsing and checking only those; other types are skipped unparsed, as today. |
| `kaban_cli/parser.py` | Subcommands `card show <id>` and `card edit <id>`; `--revision` on `card edit` and `card move`, and `--latest` on `card edit`, the two of `card edit` in a required mutually exclusive group; `--title`, `--clear` (append) and the shared field and body options on `card edit`; the edit help text of decision 4; `card show` and `card edit` in the command list. |
| `kaban_cli/commands.py` | `card_show`, `card_edit`; `card_move` passes `--revision`. The field options are declared once and shared by `card add` and `card edit`. |
| `kaban_cli/output.py` | `card_details(card)` (decision 6); `edited_line(card, based_on)`; `event_line` for both kinds (decision 8); `print_error` takes an optional `card`. |
| `kaban_cli/__main__.py` | Passes `error.card` for an `ApiRefused` to `print_error`. |
| `kaban_cli/wait.py` | Matches only events with `kind == "card.moved"`. |

No new module, and no new dependency: everything is the standard library, as before (client design, decision 2).

Rejected: a separate `kaban_cli/edit.py`. The edit command is about forty lines of option handling plus one or two calls. It fits `commands.py`, as `card add` does.

### 2. The edit request

`commands.card_edit` builds `changes` from the parsed arguments, in this order, before any request:

1. **Board and actor**, as for every write (`settings.board_key`, `settings.actor_name`). A missing one is exit 2.
2. **Set fields**: `--title`, each field option given (with `card add`'s integer and number parsers, so `--impact two` fails in `argparse` with exit 2), `--depends-on` as a list in the order given.
3. **Body**: `_body_text(args)`, shared with `card add`. It reads at most 1,048,576 + 1 bytes from the file or standard input; more than 1,048,576 is `UsageError` ("--body-file holds more than 1,048,576 bytes"), for both commands, before the UTF-8 check. Then, for `card edit` only: empty contents from `--body-file` raise `UsageError` ("--body-file gave no text; to empty the body, use --body \"\""). `--body ""` is not a file and passes.
4. **Cleared fields**: each `--clear` value is normalised by replacing `_` with `-` and looked up in the table of field option names (`type`, `goal`, `impact`, `urgency`, `source`, `repo`, `change`, `depends-on`, `ai-budget-usd`, `external-ref`). An unknown name is `UsageError`, naming the names that can be cleared. A known one maps to the API key (`-` to `_`) with value `None`, sent as JSON `null`. The cleared keys are a set, so `--clear external-ref --clear external_ref` clears the field once and sends one key.
5. **Set and cleared at once**: if a cleared key is also set, `UsageError`.
6. **Nothing named**: if `changes` is empty, `UsageError`.

Only then is a request made. So every usage error of the edit is exit 2 with no request, as the specs require. The checks in steps 3 to 6 need no server.

`edit_card` sends `{"revision": n, "actor": actor, **changes}`. The keys come from a `dict`, so they cannot repeat, and the values are sent exactly as given (client design, decision 2). Values are never compared with the card's current ones in the client: "changes nothing" is the server's judgement, reported by an unchanged `revision`.

### 3. What an edit is based on: `--revision` or `--latest`

Every edit names its base with exactly one of the two options. In `parser.py` they form a required, mutually exclusive `argparse` group, so neither or both fails in `argparse` with exit 2 before any request. The group's error message is replaced by one that names both options ("card edit needs --revision N or --latest, not both"), so it reads the same with and without `--json`. This check comes before the checks of decision 2, as an `argparse` error does.

```
revision = args.revision
if args.latest:
    revision = client.get_card(board, id)["revision"]   # 404 here: exit 4, no PATCH
card = client.edit_card(board, id, revision, changes, actor)
```

- Two independent requests, each with its own 10-second limit on the clock (`cli-basics`, "Server unreachable"). There is no overall limit for the pair, because the edit command has no `--timeout`, and two bounded requests are bounded.
- The read, for `card show` and for `card edit --latest`, uses `check_one_card`: a `revision` that is not an integer of at least 1 (a boolean, a fraction or a string), or a `body` that is missing or not a string, is `UnexpectedAnswer` with the answer's status, exit 6. So `--latest` never sends an edit based on a revision it could not trust, and `card show` never prints a card without its text.
- `--latest` protects against exactly one race: someone else's write between the client's own read and its write. It does not protect a caller who read the card earlier and decided on what it read; that caller passes `--revision`. Because `--latest` has to be typed, choosing it is a deliberate act, never the result of a forgotten option.

Rejected:

- Reading the card when `--revision` is missing (the first plan). An agent that forgot the option would silently overwrite a change it never saw; the orchestrator rejected it.
- Requiring `--revision` always, with no `--latest`. It makes the owner's one-line fix at a terminal a two-step job (show, then edit).
- Retrying once on 409 after a fresh read. It would turn "someone else changed the card" into "the client overwrote their change", which is the failure revisions exist to prevent.

### 4. The help of `card edit`

The help's description says: "Every edit needs --revision N or --latest. --revision N: the edit is refused if the card is no longer at revision N; pass the revision you read when you decided. --latest: the client reads the card and then writes, which protects only against a change between that read and the write." The epilog lists the names `--clear` accepts and repeats the `--` rule for an id that starts with `-`. The spec fixes only that the help holds `--revision`, `--latest` and `between that read and the write`.

### 5. The conflict card in the error

The JSON error today is `{"error": <text>, "status": <status>}` (`cli-basics`). The conflict card is added as a third key, `card`, only when the server sent one. So:

- every existing error keeps exactly its old shape, and every existing scenario and script that reads `error` and `status` keeps working;
- a script tells a stale revision (with `card`) from a hand-edited file (without) by the key's presence, with no need to parse the message;
- the card is passed on as parsed, not checked or reshaped, like every other JSON the client prints. It goes through `json_text`, as `--json` output does.

In `_answer_error`, `card` is taken only for status 409 and only when it is a JSON object, whichever command made the request; for every other status it is never taken, even when the body holds one. Any other `card` value is ignored, and the refusal is still a 409 with exit 5. A refusal is judged by its `error` text alone, as today, so a malformed `card` never turns a conflict into exit 6.

In text mode, `print_error` writes `kaban: <error> (the card is now at revision <n>)` on one line, where `<n>` is the card's `revision` passed through `safe()` like all answer text. When the card has no `revision`, the parenthesis is left out.

Rejected:

- Printing the conflict card on standard output. Standard output on failure stays empty (`cli-basics`), and a script reading standard output for success would mistake it for one.
- A new exit code for "stale". Code 5 already means conflict, and the presence of `card` says which conflict.
- Nesting the server's whole body under a key such as `detail`. It would hide `card` one level deeper for no gain, and the body has no other key.

### 6. The text layout of `card show`

```
id: task-0042
board: factory
title: Decide the storage format
lane: needs-input
type: -
goal: g2
impact: 2
urgency: -
source: agent
repo: kaban
change: -
depends_on: task-0040, task-0041
ai_budget_usd: 2.5
external_ref: -
revision: 5
lane_revision: 4
created: 2026-11-28T09:00:00Z
updated: 2026-11-28T10:12:03Z

Question: files or a database?
...
```

- The keys are the API's names, in the API's order, so what a person reads at the terminal matches what a script reads with `--json` and what the card file holds.
- Every field is printed, `-` for one that is not set (`null`, an empty `depends_on`, or a key the answer lacks; only `id`, `lane`, `title` and `revision` are required, by the existing `check_card`), so every card has the same 18 lines and a person can find a field at the same place. A string value that is literally `-` looks the same as an unset one. Text output is not a contract, and `--json` tells them apart.
- Values: strings as they are, passed through `safe()`; integers in decimal; `ai_budget_usd` with Python's `repr` of the float (`2.5`, `1.0`), the shortest form that reads back as the same number; `depends_on` joined by `, `.
- The body follows one empty line, in full, never shortened, wrapped or paged, because a long card is what `card show` is for, and the reader may be a script or an agent that wants the whole text. When the body does not end with a line feed, one is added, so the shell prompt starts on its own line. An empty body prints nothing after the field lines, and no empty line, so "the card has no text" is visible at once.
- Escaping: the field values go through `safe()` as usual. The body goes through `safe(body, keep="\n\t")`: the line feeds and tabs are what make a Markdown body readable, and neither can rewrite the terminal. Carriage return is still escaped, since it can make a line overwrite the one before it. The set `safe()` escapes gains U+061C, U+200E and U+200F (direction marks, which reorder text like the overrides) and U+2028 and U+2029 (line and paragraph separators, which some terminals and viewers show as a line break, so a title could fake a field line). This is the one exception the modified "Control characters in text output" requirement allows.

Rejected: printing only the fields that are set (shorter, but a person cannot tell a missing field from one the client forgot), YAML frontmatter (it suggests the output is a card file, which it is not quite), and a table (the body does not fit one).

### 7. The output of `card edit` and `card move --revision`

- `card edit` prints `<id>\t<lane>\trevision <n>`, and a fourth column `unchanged` when the answer's `revision` equals the revision the edit was based on. The client has both numbers, so this costs nothing. With `--json`, the API's answer as received.
- `card move --revision N` adds `revision` to the move body. Its output does not change.
- A stale move carries its card in the error, by decision 5, with no move-specific code.

### 8. Two event kinds on one stream

`parse_events` keeps its structure, with one change: each consumer names the message types it acts on, and only those messages are parsed and checked (`check_event(type, data)`, which checks only the keys the text line prints). Every other message is dropped without being parsed, so an event a command ignores can never fail it, however malformed. Extra keys are never an error. A malformed message of a type the consumer acts on is `UnexpectedAnswer` with status 200, exit 6, as today. This also keeps `watch` working against a later server that adds a kind.

The consumers branch on the message's type:

- `watch` asks for both types and prints both. With `--json`, the object as received. As text, a move keeps its line, and an edit gets the same first three columns, then `updated` where a move has its old lane, then the lane, the actor, and the changed field names joined by `,`:

  ```
  2026-11-28T10:12:03Z<TAB>factory<TAB>task-0042<TAB>inbox<TAB>propose<TAB>agent:triage
  2026-11-28T10:13:40Z<TAB>factory<TAB>task-0042<TAB>updated<TAB>propose<TAB>agent:orchestrator<TAB>body,goal
  ```

  `cut -f5` gives the lane for both kinds. No lane is called `updated`, so the fourth column cannot be mistaken.
- `card wait` asks for `card.moved` only, so `card.updated` messages are dropped unparsed. An edit cannot change the lane, so it can never be what the wait is for, and matching only moves keeps the loop's meaning exact even if a server sent an edit event naming the target lane.

No `--kind` option on `watch`: a script filters on `kind` in one expression, and the option can be added later without breaking anyone.

### 9. Keeping in step with the API

- The OpenAPI snapshot `cli/tests/openapi.snapshot.json` is refreshed with `scripts/snapshot_openapi.py` from a server that has `add-card-read-and-edit` built.
- The contract tests (client design, decision 7) gain:
  - `GET` and `PATCH` on `/api/v1/boards/{board}/cards/{card_id}` must be present (the path parameter names as the snapshot has them);
  - the edit request's properties must equal the client's set: `revision`, `actor`, `title`, `body` and the field option keys;
  - the move request's properties must be exactly `lane`, `actor` and `revision`. The existing negative test that adds `revision` to the move request and expects a failure is changed to add an unknown property instead.
- The end-to-end test against the real server gains: `card show` text and JSON; `card edit` with `--revision`, with `--latest`, a clear, a body from standard input; a stale edit with its card in the JSON error; a stale `card move --revision`; and a `watch` that receives one `card.updated` line.

### 10. Quality gate

As documented for `cli/`, run from `cli/`, all exiting 0:

```
uv run ruff format --check .
uv run ruff check .
uv run mypy
uv run pytest
```

The server is not changed, so its gate is not part of this change. The end-to-end test starts it with `uv run --project ../server kaban-server`, as it does now.

### 11. What is deliberately simple

- No merge, retry or diff on a conflict. The error hands over the card, and the caller decides.
- No client-side comparison with the current values: the server decides "unchanged".
- No `--kind` filter, no pager, no colours, no wrapping.
- `--clear` takes field names, not a mini-language. There is no "append to body" option: an agent that appends reads the card, appends, and edits with `--revision`, and on exit 5 re-reads and re-appends (the API design's decision 12 for agents).

## Risks / Trade-offs

- [A caller uses `--latest` after deciding on an earlier read, and overwrites a change it never saw] → it has to type `--latest` to do so; the help and the README's agent notes say that a decision based on an earlier read passes `--revision`.
- [Every edit at a terminal needs one more option] → `--latest` is short, and the error names both options.
- [Empty `--body-file` contents are refused in `card edit` but accepted in `card add`] → the difference is stated in both helps and the README. An agent harness's empty standard input would otherwise wipe a card's text, and `--body ""` remains for the deliberate case.
- [`watch --json` scripts written for moves only now see `card.updated` lines] → no such script exists outside this repository yet. The README says to branch on `kind`.
- [The text layout prints `-` for an unset field and for a value that is `-`] → text is not a contract; `--json` is exact.
- [The base changes are amended again before they are archived, and this change's MODIFIED blocks no longer match] → `openspec validate` reports that archive would refuse these deltas until `cli-basics` and `cli-events` exist as main specs. Before the build starts, after both base changes are archived, the MODIFIED blocks are compared with the archived requirements (tasks 1.1).
- [A long body is printed in one write] → the body is at most 1 MiB by the API's size limit, so memory is not a concern. A reader that closes the pipe early is handled as today (`BrokenPipeError`, exit 0).
- [The snapshot is refreshed from a server whose OpenAPI path parameter names differ from the client's assumptions] → the contract test reads the names from the snapshot.

## Migration Plan

- Build order: archive `add-command-line-client` and `add-card-read-and-edit`, then build this change, then archive it.
- Installed clients follow the checkout (`uv tool install --editable ./cli`), so a pull is enough. A server without card reading and editing answers the new commands with 404 or 405, which the client reports as exit 4 or 1 with the server's message.
- Rollback: revert the commit. Nothing is stored by the client, and the server is unchanged.
