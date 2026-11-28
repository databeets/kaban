# Design

## Context

See `proposal.md` for why and what, and the delta specs (`cli-workflows`, `cli-basics`) for behaviour. The server side is built and archived (`add-board-workflows`, standing spec `board-workflows`):

- `POST /api/v1/boards` takes an optional `workflow` (a definition) beside `key`, `name` and `actor`; any actor may create a board.
- `GET /api/v1/boards/<key>/workflow` answers the definition with every key (`display`, `skill`, `runner` filled in; `null` where unset).
- `PUT` on the same path takes exactly `actor` and `workflow`. Refusals: 400 naming the path of the fault (`lanes[2].kind`); 403 for an actor who is not an owner; 409 `{"error", "lanes"}` for lanes that hold cards; 409 `{"error"}` for a workflow file changed by hand.
- The server keeps a board's workflow in `boards/<key>/workflow.yaml` in a strict form: one YAML document of mappings, lists and strings, no anchors, aliases, tags or merge keys, plain scalars only in a narrow safe form, at most 262,144 bytes. It reads that file from YAML's event stream, not from a loaded tree, and refuses anything outside the form with the line and path. It writes it from the request form, so a `null` is left out.

The client in `cli/` (read for this design, not changed by it) matters here as follows:

- `kaban_client` is the core (HTTP calls, errors, shape checks, stream reading; no printing); `kaban_cli` holds the grammar, settings, commands and output. Its `pyproject.toml` has `dependencies = []`, and `tests/test_packaging.py` asserts that.
- `Client._call(method, path, body, check)` sends JSON and runs a shape check on the parsed answer; `_answer_error` turns a 4xx with `{"error"}` into `ApiRefused`, which carries `card` for a 409 with a card object.
- `commands._body_text` is the model for reading a source: `-` is standard input, at most the limit plus one byte is read, an unreadable source or bad UTF-8 is a `UsageError`.
- `output.safe` escapes the characters of "Control characters in text output"; `output.print_error` writes the error line or JSON object, with `card` when given.
- `parser.prepare` and `bind_values` make option values literal for every option that takes one, across all commands, from the parser's own tables, so new options get that rule by being declared.
- `tests/openapi.snapshot.json` predates the workflow endpoints: it has no `/workflow` path.

Three planned changes touch the definition: `add-runs` (`outcomes`), `add-overview` (`aging`), `add-actor-identity` (a token on writes). All their new definition keys are strings, objects or lists of strings, and every key that may be `null` may also be left out. This change must not know any of them.

## Goals / Non-Goals

**Goals:**

- Meet every scenario with one new module and small additions to the existing ones, in their style.
- Keep `kaban_client` the whole contract with the server, so the planned MCP server gets the workflow calls and the file reader for free.
- Read exactly what the server would read from a file, by the same rules, so a file the client accepts is never refused by the server for its form, and a shown workflow written into a data directory by hand would load.
- Treat a definition as an opaque JSON value: no list of known keys anywhere in the client.

**Non-Goals:**

- Judging a definition. No lane, kind, transition, actor or key rule is checked by the client, not even as a hint.
- Editing a workflow interactively (`$EDITOR`), diffing two workflows, or patching one key: the loop is show, edit the text, replace.
- Printing an example without a board, and any web page.
- Keeping comments across show and replace: the server stores none, so `workflow show` has none to print.

## Decisions

### 1. The contract boundary

| Command | Request | Text output | `--json` |
| --- | --- | --- | --- |
| `board create KEY NAME [--workflow-file PATH \| --example NAME]` | `POST /api/v1/boards` with `key`, `name`, `actor`, plus `workflow` when a source is given | one line, key and name (unchanged) | the answer |
| `workflow show` | `GET /api/v1/boards/<board>/workflow` | the definition as YAML (decision 5) | the answer |
| `workflow replace (--workflow-file PATH \| --example NAME)` | `PUT /api/v1/boards/<board>/workflow` with exactly `actor` and `workflow` | one line: `<board>` and the lane slugs, `\t`-separated from the key and joined by spaces | the answer |

- The board comes from `--board` / `KABAN_BOARD`, the actor from `--actor` / `KABAN_ACTOR` (replace only). Both are checked before the source is read, so a missing setting is reported first, and both before any request.
- Exit codes are the existing ones: 2 for anything wrong with the command line or the source, before any request; 1, 4, 5 and 6 from the answer as today; 3 when unreachable.
- A 409 whose body holds `lanes` as a list of strings becomes `ApiRefused(..., lanes=[...])`. `print_error` adds `lanes` to the JSON object, and in text ends the line with ` (lanes that hold cards: implement, verify)`, each slug passed through `safe`. `card` and `lanes` never come together from today's server; if both did, both are added.
- Answer check (`shapes.check_workflow`): a JSON object whose `lanes` is a list of objects each with a string `slug`, else `UnexpectedAnswer` (exit 6, status of the answer). Used for both `GET` and `PUT`, with or without `--json`, like every other check of the client. Nothing else is looked at.

Rejected: a positional key (`workflow show KEY`), because every other board-scoped command uses the board setting; and a positional source (`workflow replace FILE`), because `-` as a positional argument is refused by the existing rules ("Text is sent unchanged") and would need `--`.

### 2. Where the code goes

```
cli/src/kaban_client/
  workflow_file.py     new: read a source's bytes into a definition; write a definition as YAML
  examples/            new: factory.yaml, document-review.yaml (copies, decision 6)
  client.py            create_board(key, name, actor, workflow=None); get_workflow(board);
                       replace_workflow(board, workflow, actor)
  errors.py            ApiRefused gains lanes: list[str] | None
  shapes.py            check_workflow
cli/src/kaban_cli/
  parser.py            the `workflow` group (show, replace); --workflow-file and --example on
                       board create and workflow replace; command list in the help
  commands.py          board_create reads the source; workflow_show; workflow_replace;
                       _workflow_source (the one place that turns options into a definition)
  output.py            workflow_line; print_error(lanes=...)
  __main__.py          passes ApiRefused.lanes to print_error
```

- `workflow_file.py` sits in the core because reading and writing the file is part of talking to the server in its own form, and an MCP server would need it too. It raises its own `WorkflowFileError(message)`; `commands` turns that into `UsageError`. The core still prints nothing.
- `_workflow_source(args)` returns `None` (no option), or a definition: from `--example` through `workflow_file.example(name)`, from `--workflow-file` through `read_source(path)` (with `-` for standard input), which reads at most 262,144 + 1 bytes like `_body_text` and then calls `definition_from_bytes`.
- `board create` keeps sending exactly `key`, `name`, `actor` when `workflow` is `None`: the key is added only when given.

### 3. YAML: add a reader, write by hand

The client needs to read YAML a person writes, refusing exactly what the server refuses, and to write YAML the server's rules accept.

**Reading: PyYAML, exactly `pyyaml==6.0.3`, as the client's first runtime dependency.** It is the reader the server already uses, at the version the server's lock holds; 6.0.3 was published on 2025-09-25, long before the client's `exclude-newer = "2026-11-13T00:00:00Z"`, so `uv lock` resolves it under the project's rule. It has no dependencies of its own and a pure-Python fallback. The pin is exact (`==`), not a range, because `uv tool install ./cli` resolves without the lock file; an exact pin keeps the promise of the earlier client design that "nothing can be broken by a third-party release". `tests/test_packaging.py` changes from "no dependencies" to "exactly this one".

The reader walks YAML's event stream (`yaml.parse` with the safe loader), never builds PyYAML's object tree, and refuses as it goes, with the line (`line <n>`, from the event's start mark, counted from 1) and, for scalars, the path in the form of "Refusals name the place" (`lanes[0].name`; the top is the empty path, so a top-level key's path is its name):

- more than one document; anchors; aliases; tags; merge keys (`<<` as a plain key);
- block scalars (`|`, `>`);
- a plain scalar outside "Plain scalars in a workflow file": category L first, then L, Nd, space, `-`, `_`, `.`; no trailing space; not one of `y n yes no on off true false null` in any case;
- a key that is not a scalar, a key given twice in one mapping, nesting deeper than 16 levels;
- an empty document, or a top that is not a mapping;
- YAML syntax errors, reported with YAML's own one-line message, which carries the line.

This mirrors the server's `workflow_file.py` rule for rule; the code is written afresh in the client (the client imports nothing from the server), and a client test runs both example files and a table of refused inputs through it.

Rejected: **a hand-written reader of the small form, standard library only.** It would keep the client dependency-free, but the form still allows everything YAML allows for mappings, lists and quoted strings: flow collections over several lines (the examples use flow style), single- and double-quoted scalars with all of YAML's escapes (`\x`, `\u`, `\U`, `\N`, `\_`, `\L`, `\P`, line folding), plain scalars folded over several lines, comments anywhere, zero-indented sequences, and the BOM. Every gap between such a reader and the server's would make the client refuse a file the server reads, or accept one it refuses, which is the one thing this change must not do; a few hundred lines of parser are more to review and keep in step than one pinned package. Also rejected: loading with `yaml.safe_load`, which expands aliases and resolves `no` to `False` before anything can be refused.

**Writing: by hand, about fifty lines, no library.** The output is a small, fixed subset that is easy to state and to test:

- block style; two spaces per level; a list item that is a mapping starts on the `- ` line (`  - slug: inbox`); an empty mapping is `{}` and an empty list `[]` after the key;
- keys and values in the answer's order (the parsed JSON keeps it);
- a key whose value is `null` is left out (decision 4);
- a string is written plain when it passes the plain-scalar rule above (the same function the reader uses), else in double quotes, escaping `"` and `\`, and writing as `\u` and four lowercase hex digits every character that `output.safe` escapes, every lone surrogate, and every character YAML may not hold raw (outside `\t`, `\n`, `\r`, U+0020 to U+007E, U+0085, U+00A0 to U+D7FF, U+E000 to U+FFFD, U+10000 and up). Line feeds, tabs and carriage returns inside a string are escaped too, so every value stays on its line. Everything else, accents and emoji included, is written as it is;
- a number, `true`, `false`, or a `null` that is a list item raises `WorkflowFileError` naming the path; `workflow show` turns it into `UnexpectedAnswer` (exit 6) with the message `the workflow holds <path> = <value>, which a workflow file cannot hold; use --json`.

The writer is tested by reading its output back through the reader for both examples, the default workflow, and generated definitions with awkward strings (every escaped character, the boolean words, `*`, `@previous`, a leading digit, a trailing space, a key that needs quotes), and checking equality without nulls.

Rejected: writing with PyYAML's dumper, as the server does. With `allow_unicode` it writes U+202E and the other direction characters raw (it counts them as printable), which breaks "Control characters in text output"; without it, every accent becomes `é`. A custom dumper would end up as long as the hand-written writer and harder to read.

### 4. `null` in the shown workflow

`workflow show` leaves out a key whose value is `null`, at every level. This is what the server's own file does, and in the request form `null` and a missing key mean the same for every key that may be `null`, today and in `add-runs` and `add-overview`. So show then replace sends a definition the server reads as the same workflow, and "Replacement that changes nothing" makes the round trip write nothing. `--json` keeps every `null`, as it keeps everything.

Rejected: writing `null` unquoted, which the file form refuses and the client's own reader would then have to refuse too; and writing `~` or `""`, which would change the value.

### 5. JSON or YAML

`definition_from_bytes(raw)`:

1. More than 262,144 bytes: refused. Not UTF-8: refused.
2. If the first character other than white space is `{`, try JSON with `object_pairs_hook` refusing a repeated key and `parse_constant` refusing `NaN` and the infinities. Valid JSON whose top is an object is the definition, with every JSON value allowed. A repeated key or a constant is refused at once (it is JSON, just bad JSON). Any other JSON error is refused too, with exit 2 and a message that gives the position: a file whose first character other than white space (and other than a byte order mark at its very start) is `{` is JSON and never YAML, so a flow-style YAML mapping at the top, such as `{start: todo, lanes: [...]}`, is refused as invalid JSON (changed after the checks were written: falling through to YAML let a file such as one holding `NaN` be sent). A JSON file nested more than 64 levels deep, or holding a number the client cannot hold exactly as written, is refused the same way, in the client's own words.
3. Otherwise (the first such character is not `{`), the YAML reader of decision 3.

Rejected: telling the two apart by file extension, which standard input does not have.

### 6. The examples inside the client

The two files are copied byte for byte to `cli/src/kaban_client/examples/` and read with `importlib.resources`, so they are in the wheel and in an editable install. `--example` takes exactly `factory` or `document-review` (case-sensitive, like lane slugs on the server); the refusal names both. The example is read through the same YAML reader as a user's file, so a broken copy fails loudly in the client's tests rather than at the server.

A client test compares each copy with `../examples/workflows/<name>.yaml` and fails on any difference; it is skipped with a stated reason when the repository folder is not there (the test suite always runs in the checkout, so in practice it always runs). The cost: two files of about 1.5 KB each, and a second place to edit when an example changes, which the test makes impossible to forget.

Rejected: hatch `force-include` of `../examples` (a build that reaches outside `cli/` breaks the sdist and is fragile in editable installs), and moving the examples into `cli/` (the README, the server's docs and the `board-workflows` scenarios point to `examples/workflows/`).

### 7. Keeping in step with the API

The snapshot `cli/tests/openapi.snapshot.json` is refreshed from the current server (which has `board-workflows`) with `scripts/snapshot_openapi.py`. The contract tests gain:

- `get` and `put` on `/api/v1/boards/{board}/workflow`;
- the board-create request's properties equal `key`, `name`, `actor` and `workflow`;
- the workflow-replace request's properties equal `actor` and `workflow`;
- a negative test each: an extra replace property, and a missing `put`, are caught.

The definition itself is deliberately not compared with the snapshot: the client does not know its keys.

### 8. Quality gate

Run from `cli/`, all exiting 0 (as the README documents):

```
uv run ruff format --check .
uv run ruff check .
uv run mypy
uv run pytest
```

`mypy` is strict: PyYAML has no inline types, so `types-PyYAML` is added to the `dev` group, at a version published before the `exclude-newer` date. The end-to-end test starts the real server with `uv run --project ../server kaban-server` as today.

### 9. What is deliberately simple

- No client-side checking of a definition, not even "is `lanes` a list" before sending: the server's 400 names the path better than the client could.
- No comments in the output, no flow style, no line wrapping.
- No `unchanged` in the text of `workflow replace`: the answer does not say, and a second request is not worth it.
- No `workflow example` command; `board create --example` and `workflow show` cover "start from the factory example".
- One limit for every source, 262,144 bytes, from file or standard input, JSON or YAML.
- The text of `workflow replace` and `board create` is one line, like every other write.

## Risks / Trade-offs

- [The client now has a runtime dependency, which the first client design avoided on purpose] → one package, no transitive dependencies, exact pin, the same version the server runs; the packaging test pins the list. If the owner wants the client dependency-free again, decision 3's rejected alternative is the way back, with the reader tests kept as its acceptance tests.
- [The client's reader and the server's drift apart] → both follow the same two requirements of `board-workflows`; the client's tests run the refused inputs of that spec's scenarios; the end-to-end test sends a shown workflow back to the real server.
- [A later definition key that may hold a number or a boolean] → `workflow show` says which path and points to `--json`; the planned changes have none. A change that adds one has to extend the file form on the server anyway, and this writer with it.
- [A later key where `null` and "left out" differ] → the same: the server's own file would already lose that difference, so such a key would have to change the file form first.
- [`--example` copies go stale] → the equality test.
- [`workflow show` is text output, which "Text output" says may change] → its parsed content and acceptance by `workflow replace` are stated in `cli-workflows` and so fixed; only its layout may change.

## Migration Plan

Additive. Existing commands and outputs are unchanged, except that a 409 with `lanes` now carries them. After the build, reinstall the client (`uv tool install --editable --reinstall ./cli`), because `pyproject.toml` gains a dependency. Rollback is reverting the change; no data is touched.


## After the independent code review

- A workflow path that is not a regular file (a named pipe, a device, a directory) is refused with exit 2 without waiting for it to be written to; the file is opened so that it cannot block.
- `workflow show` refuses, with exit 6 and the hint to use `--json`, a definition with a key of more than 1,000 characters once written in the file form: the YAML library does not read longer simple keys back.
- An error message quotes at most a short piece of the offending text, never a whole scalar.
- The install step of the run-through (`uv tool install`) is not run during the build: it changes the owner's machine and is left for his acceptance.
