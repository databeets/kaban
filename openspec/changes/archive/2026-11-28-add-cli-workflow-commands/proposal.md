# Proposal

## Why

Boards have their own workflows now (`board-workflows`), but the only way to give a board one, read it or change it is a hand-written HTTP request with the YAML converted to JSON first. The command-line client, which is how the owner and his agents work the board, cannot do any of it: `board create` has no workflow option and there is no command to read or replace a workflow.

The change is done when the owner, with `kaban` alone, can create a board with lanes of his own from a file, read its workflow back as a file he can edit, change a lane's name in that text and send it back, and when every refusal of the server reaches him in words he can act on.

## What Changes

- **`kaban board create <key> <name>`** gains two options, of which at most one may be given:
  - `--workflow-file <path>`: the workflow is read from that file, or from standard input for `-`;
  - `--example <name>`: one of the shipped example workflows, `factory` or `document-review`, which the client carries with it, so it works wherever the client is installed.
  - The definition is sent as `workflow` in `POST /api/v1/boards`. Without either option the request is exactly as today.
- **`kaban workflow show`** sends `GET /api/v1/boards/<board>/workflow`.
  - Text output: the definition as YAML in the workflow file form (the form the server keeps on disk and the examples ship in), which `workflow replace` accepts back unchanged. Keys holding `null` are left out, as the server's own file leaves them out.
  - With `--json`: exactly the API's JSON.
- **`kaban workflow replace`** sends `PUT /api/v1/boards/<board>/workflow` with the actor and a definition from `--workflow-file` or `--example` (exactly one). Text output is one line: the board's key and its lanes, in order. With `--json`: exactly the API's JSON.
- **The workflow file** a person writes is YAML in the strict form of the `board-workflows` spec ("Workflow file form", "Plain scalars in a workflow file"), or JSON of the same shape. The client refuses, before any request and with a message naming the line, what the server would refuse to read from a file: anchors, aliases, tags, merge keys, blocks of text, more than one document, a key given twice, and unquoted words that some readers take for something other than text. It is at most 262,144 bytes.
- **The server judges the definition.** The client checks only what it must to read the file. Every rule about lanes, kinds, transitions and actors is left to the server, whose refusal is shown with its own message and the usual exit codes.
- **Nothing is lost on the way through.** Every key of a definition, known to the client or not, is sent as read and printed as received, so the planned `outcomes` and `aging` keys pass through without a change to the client.
- **A refusal because lanes still hold cards** names those lanes: in text at the end of the error line, and with `--json` as a `lanes` key of the error object.
- Everything the client's existing rules say applies unchanged to the new commands and options: settings, exit codes, error forms, escaping of control and direction characters in text output, literal option values and `--`, UTF-8 arguments, time limits.
- Not in this change: a command that prints a shipped example without a board; a web page for editing workflows; any server change.

## Capabilities

### New Capabilities

- `cli-workflows`: the client's commands for a board's workflow (create a board with one, show it, replace it), the workflow file it reads and writes, and the shipped examples it carries.

### Modified Capabilities

- `cli-basics`:
  - Changed: "Command and help" (names `workflow show` and `workflow replace`), "Board setting" (covers both), "Actor" (covers `workflow replace`), "Errors carry the server's message" (refers to the lanes in a conflict).
  - Added: "A conflict names the lanes that hold cards".

`cli-boards-and-cards` is not changed: its "Create a board" stays true as it stands, and the workflow options of `board create` are requirements of `cli-workflows`.

## Impact

- `cli/`: three client methods (create a board with a workflow, read and replace a workflow); one new module that reads and writes the workflow file; two copies of the example files packaged with the client; the refusal error carries `lanes`; the `workflow` command group and the two options of `board create`. **One runtime dependency is added**, a YAML reader, pinned exactly (see `design.md`, decision 3); until now the client had none.
- The OpenAPI snapshot is unchanged (the server's API is not changed); the contract tests gain the workflow paths.
- `server/` and `web/`: no change.
- `README.md`: the "Command-line client" section gains the workflow commands and options and the show, edit, replace loop; its "standard library only" sentence changes; "Board workflows" shows `kaban board create --example` beside the `curl` form.
- **Order.** The change modifies only standing specs. `add-runs`, `add-overview` and `add-actor-identity` may be built before or after it: it needs no knowledge of their keys, and a replacement is a `PUT`, which `add-actor-identity`'s client rules already cover ("Token sent on writes only", "A token stands in for the actor").
- **For the verifier** (the checks repository, not edited by this change): new checks for `cli-workflows` and the changed `cli-basics` requirements, against a server with `board-workflows` built and stand-ins.

## Remaining assumptions

The owner has suspended per-change approval; these were decided without him.

Orchestrator's decisions, taken in the owner's place:

1. **Three things from the client:** create a board with a workflow, read a board's workflow, replace it. The planner named them `board create --workflow-file / --example`, `workflow show` and `workflow replace`.
2. **The file is YAML in the server's file form**, JSON accepted as input of the same shape. `workflow show` prints YAML that `workflow replace` accepts back unchanged, and the API's JSON with `--json`. The client refuses what the server would refuse to read from a file, naming the place, before any request.
3. **The server judges the definition.** The client checks only what it needs to read the file; the server's refusals are shown with their message and the usual exit codes (a conflict for lanes that hold cards lists them; a non-owner gets the refused exit code).
4. **Shipped examples by name** (the orchestrator leaned to yes; the planner took it): `--example factory` and `--example document-review`, carried inside the client, so they work when it is installed apart from the repository.
5. **Nothing is lost on the way through:** keys the client does not know are kept, in both directions.
6. **No server change, no web change.**

Planner's decisions:

7. **Option names `--workflow-file <path>` and `--example <name>`, the same on `board create` and `workflow replace`.** They mirror `--body` and `--body-file`: a path, `-` for standard input. One spelling for both commands is less to learn than `--file` on one and `--workflow-file` on the other.
8. **`workflow show` and `workflow replace` take the board from `--board` or `KABAN_BOARD`**, like the card commands, not as a positional key: the board is usually set once in the environment.
9. **A YAML reader is added as the client's first dependency**, pinned exactly; the alternative, a hand-written reader of the small form, was rejected (design decision 3). Specs stay free of library names.
10. **The examples are packaged as copies** inside the client, kept equal to `examples/workflows/` by a test of the client. Two small files are cheaper than a build step that reaches outside `cli/`.
11. **No command that prints an example without a board** (`workflow example`). The owner starts from an example with `board create --example factory` and then `workflow show`; a printing command would also need a new exception to "JSON output", which promises the API's answer. It can be added later.
12. **A key holding `null` is left out of the YAML**, as the server's file leaves it out; in the request form `null` and a left-out key mean the same for every key that may be `null` (`board-workflows`, and the `outcomes` and `aging` keys of the planned changes). Every other value outside the file form (a number, `true` or `false`, a `null` in a list) cannot be shown as YAML: `workflow show` then exits 6 and points to `--json`.
13. **The YAML written is block style, keys in the answer's order**, a string unquoted only when "Plain scalars in a workflow file" allows it and otherwise in double quotes, with every character that text output escapes written as `\u` and four hex digits inside the quotes. That keeps the text output rule and the round trip both exact.
14. **JSON is told from YAML by content:** a file whose first character other than white space is `{` and that is valid JSON is read as JSON, which may hold any JSON value (`null` included, so `workflow show --json` output can be sent back). Anything else is read as YAML.
15. **A file the client cannot read is a usage error, exit 2, before any request**, like an unreadable `--body-file`: missing or unreadable, not UTF-8, empty, larger than 262,144 bytes (the server's file limit), not one mapping at the top, or holding what the file form forbids. JSON with a key given twice, `NaN` or an infinity is refused the same way.
16. **The text line of `workflow replace` is the board's key and the lane slugs in order.** It does not say `unchanged`: the answer is the same either way, and finding out would cost a second request.
17. **A 409 whose body holds `lanes` as a list of strings** adds `lanes` to the JSON error and, in text, ends the line with those lanes. A 409 without it (a hand-edited workflow file) keeps today's error.
18. **An answer to a workflow read or replacement must be a JSON object whose `lanes` is a list of objects each with a string `slug`**, else it is an unexpected answer (exit 6); nothing else in it is checked.
19. **Lane slugs in a file are sent as written**, without the forgiving lane-name rule of `cli-basics`, which is for lanes typed as arguments.
