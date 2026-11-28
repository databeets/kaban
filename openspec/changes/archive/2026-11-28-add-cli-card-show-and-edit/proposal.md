# Proposal

## Why

The command-line client `kaban` can list, add and move cards, but it cannot read one card's text or change it. Those are the two things agents and the owner most need from it: an agent writes what happened onto a card and reads what the owner decided there, and the owner writes his decision. Today that means a hand-written `GET`, then a `PATCH` that must carry the right `revision`, which is the easiest request of the API to get wrong.

The server side now exists (`add-card-read-and-edit`): one card can be read with its `body`, an edit names the revision it is based on, and a stale edit is refused with the card as it is now. This change gives the client the two commands it left for later, `card show` and `card edit`, plus `--revision` on `card move` and `card.updated` events in `watch`.

The change is done when, against a running Kaban server that has card reading and editing, an agent or the owner can read a card, change it without overwriting someone else's change, and tell from the exit code alone what happened: changed, unchanged, refused, not found, or in conflict.

## What Changes

- **`kaban card show <id>`** sends `GET /api/v1/boards/<board>/cards/<id>`.
  - Text output: one `name: value` line for every card field in a fixed order, with `-` for a field that is not set, then an empty line and the body in full, with its line breaks. A card with an empty body prints the field lines only.
  - With `--json`: exactly the API's JSON for the card.
- **`kaban card edit <id>`** sends `PATCH /api/v1/boards/<board>/cards/<id>` with the actor, the revision and only the fields named on the command line.
  - The field options are those of `card add`, with the same names and value rules, plus `--title` (the title is positional in `card add`).
  - The body comes from `--body`, or from `--body-file` with a path or `-` for standard input, as in `card add`. Empty contents from `--body-file` are refused; `--body ""` empties the body on purpose.
  - `--clear <field>`, which may be repeated, clears an optional field. Clearing and setting the same field in one command is a usage error.
  - Every edit states what it is based on, with exactly one of two options. `--revision N` bases it on revision N. `--latest` bases it on the card as it is at that moment: the client reads the card and then writes, which guards only against a change between that read and the write; the help says exactly that. Neither or both is a usage error naming both options, so an agent cannot overwrite a change it never saw by forgetting an option.
  - An edit that names no field is a usage error before any request. An edit that changes nothing succeeds, and its text output says `unchanged`.
- **Conflicts carry the current card.** When a refusal is a 409 whose body holds `card` (a stale edit, or a stale move), the JSON error object on standard error holds that `card` as well as `error` and `status`, so a script can merge and retry without another request. In text mode the message names the card's current revision. A 409 without `card` (a card file changed by hand) keeps today's error shape. The exit code is the existing conflict code, 5.
- **`kaban card move` gains `--revision N`**, sent as `revision`. Without it the move is sent exactly as today.
- **`kaban watch` prints `card.updated` events** as well as `card.moved`, since both arrive on the same stream: as text, one line naming the card, the word `updated`, its lane, the actor and the changed field names; with `--json`, the event object as received. Events of any other kind are skipped. There is no option to filter by kind; a script branches on the event's `kind`.
- **`kaban card wait`** keeps reacting to moves only; an edit of the awaited card does not end it.
- Everything the client's existing rules say applies unchanged to the new commands and options: settings, exit codes 0 to 7, error forms, escaping of control characters in text output, literal option values and `--`, UTF-8 arguments, time limits on the clock, and text sent exactly as given.
- Not in this change, each a later change:
  - comments on a card;
  - reporting the outcome of an agent run;
  - anything about boards with their own lanes;
  - an MCP server on the client core.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

These three capabilities are created by `add-command-line-client`, which is being built now and is archived before this change is built (see Impact, Order).

- `cli-basics`:
  - Changed: "Command and help" (names `card show` and `card edit`), "Board setting" and "Actor" (cover the new commands), "Control characters in text output" (the line feeds and tabs of a body printed by `card show` are kept; direction marks and line and paragraph separators are escaped too), "Errors carry the server's message" (refers to the conflict card).
  - Added: "A conflict carries the current card".
- `cli-boards-and-cards`:
  - Added: show a card; its text layout; the body in text output; edit a card; edit field options; clearing a field; the edit's body; the size of a body source; a card read that is not usable; the revision an edit is based on (exactly one of `--revision` and `--latest`); an edit at a stated revision; an edit at the latest revision; the help on `--latest`; an edit must name a field; edit output; edit of a card that does not exist; a move based on a revision.
- `cli-events`:
  - Changed: "Watch events" (prints `card.updated` too, skips other kinds, checks only the keys it prints).
  - Added: text and JSON form of an edit event in `watch`; `card wait` ignores edits, malformed or not.

The client consumes the API as `add-card-read-and-edit` defines it (`cards`, `card-events`, `card-files`, `request-safety`) and changes nothing on the server.

## Impact

- **Order.** This change is built on top of two approved changes: `add-command-line-client` (the client, whose specs it modifies) and `add-card-read-and-edit` (the API it calls). Both are archived before this change is built, and this change is archived after both. Its MODIFIED requirements copy the text of `add-command-line-client`'s deltas as they stand; if either change is amended before it is archived, this change's deltas are re-checked against the archived specs before the build starts.
- `cli/`: two client methods (`get_card`, `edit_card`) and an optional revision on `move_card`; two commands; the error type carries the conflict card; the event stream yields both event kinds. No new dependency. The OpenAPI snapshot is refreshed from a server with card editing, and the contract tests cover the new paths and request properties.
- `server/` and `web/`: no change.
- `README.md`: the "Command-line client" section gains `card show`, `card edit`, `card move --revision`, the conflict card in JSON errors, and `card.updated` in `watch`.
- **For the verifier** (the checks repository, not edited by this change): new checks for the added and changed requirements. They need a server with `add-card-read-and-edit` built.
- **For scripts that use `kaban watch --json`:** lines of kind `card.updated` now appear. A script that treats every line as a move must branch on `kind`. No script outside this repository uses the client yet.

## Remaining assumptions

The owner has suspended per-change approval; these were decided without him. The first seven were decided by the orchestrator in his place; the rest were settled by the planner as the simplest choice that fits the client's existing rules.

Orchestrator's decisions:

1. `card show <id>` prints one card with its text: readable text by default, and with `--json` exactly the API's JSON for the card.
2. `card edit <id>` changes a card's own fields with the option names `card add` uses for them, the text from an option, a file or standard input as `card add` does, and a way to clear an optional field.
3. An edit must state what it is based on (replaces the orchestrator's first decision 3, which read the card when `--revision` was missing). `--revision N` bases it on revision N. `--latest` bases it on the card as it is at that moment: the client reads, then writes, which protects against a change between its read and its write and nothing more, and the help says exactly that. Neither or both is exit 2 with no request, and the message names both options. `card move` is not affected: there `--revision` stays optional, as the server's rule for moves has it.
4. A stale edit ends with the conflict exit code 5. With `--json` the error object also carries the card as the server sent it; in text mode the message says the card changed and names its current revision.
5. `card move` gains `--revision N`.
6. `watch` and its JSON output include `card.updated` events as well as `card.moved`. No filter by kind (planner's choice below, item 14).
7. The client's existing rules apply unchanged.

Planner's decisions:

8. **The title is `--title`** in `card edit`. It is positional in `card add` because a card always has one; an edit may leave it alone.
9. **Clearing is one repeatable option, `--clear <field>`**, taking an option's name without its dashes (`goal`, `ai-budget-usd`, `depends-on`), or with `_` for `-` (the API's key, `ai_budget_usd`). It is sent as `null`. One option is less to learn and document than ten `--no-<field>` options. Title and body cannot be cleared: a title is required, and `--body ""` empties the body. Any other name is a usage error.
10. **Clearing and setting the same field** in one command is a usage error (exit 2, no request), because the client cannot tell which was meant.
11. **An edit that names no field** is a usage error before any request, not a request the server refuses with 400: the client can tell, and a script then learns it from exit 2 without touching the server.
12. **Empty contents from `--body-file`** (a file or standard input) are refused in `card edit` with exit 2. An agent harness often gives a command an empty standard input, and a failed command upstream of a pipe gives empty output; either would otherwise wipe the card's text. `card add` is not changed: an empty body at creation loses nothing.
13. **`--revision` must be a positive integer** in `card edit` and `card move` (exit 2 otherwise, without a request), like `--timeout`, because no other value can ever be current.
14. **No `--kind` filter on `watch`.** Every event carries `kind`; a script that wants moves only filters on it. An option can be added later without breaking anyone.
15. **`watch` skips events of kinds it does not know**, so a later server that adds a kind does not break scripts that read the text or JSON lines.
16. **`card show` prints every field, with `-` for one that is not set**, so every card has the same lines in the same order. The body follows an empty line, in full, never cut or wrapped. Its line feeds and tabs are printed as they are, so the text reads as written; every other control character is still escaped, including carriage return, which could hide a line.
17. **The text output of `card edit`** is one line: the id, the lane and `revision N`, plus `unchanged` when the answer's revision equals the revision the edit was based on. The client knows both numbers, so "nothing changed" needs no extra request.
18. **A 409 holding `card` as a JSON object** passes that object on in the JSON error. A 409 without it (a hand-edited card file) has no `card` key, so a script tells the two conflicts apart by its presence. The rule applies to every command, so a stale `card move --revision` carries the card too.
19. **The text message of a conflict with a card** is the server's `error` text followed by the card's current revision, on one line.
20. **`card wait` reacts to `card.moved` events only.** An edit never changes the lane, so it cannot be what the wait is for.

Added at the first amendment, after an independent code review of the build. These were settled by the orchestrator as precision, not by the owner:

21. **A repeated `--clear`** of the same field, in either spelling (`-` or `_`), is the same as clearing it once. Setting and clearing the same field stays a usage error.
22. **The size of a body source:** the client reads at most 1,048,576 bytes of body through `--body-file`, from a file or standard input, in `card add` and `card edit`. A longer source is a usage error, exit 2, with no request. It is a new requirement, "Size of a body source", beside the standing "Card body" requirement, which is left unchanged.
23. **A card read that is not usable:** an answer to the client's read of one card whose `revision` is not a JSON integer of at least 1, or whose `body` is missing or not a string, is an unexpected answer, exit 6. After such a read, `card edit --latest` sends no edit.
24. **More characters escaped in text output:** the direction marks U+200E, U+200F and U+061C and the line and paragraph separators U+2028 and U+2029, in the same `\uXXXX` form, so that a title cannot fake a field line in `card show`.
25. **Events the client ignores are not validated:** `card wait` acts on moves only and never fails on an edit event, whatever its data; `watch` checks only the keys it prints as text, and an extra key in an event is never an error.
26. **The conflict's card** is carried in the JSON error for any refusal with status 409 whose body holds a `card` object, from any command, and never otherwise.
