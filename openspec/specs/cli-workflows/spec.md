# cli-workflows Specification

## Purpose

Lets the owner of a board give it a workflow, read that workflow and replace it from the command-line client, with the workflow kept in a file he can copy, edit and send back, while the server alone judges whether a definition is valid. The scenarios use the setup of the `cli-basics` spec. In them, "the `factory` file" and "the `document-review` file" are the repository's `examples/workflows/factory.yaml` and `examples/workflows/document-review.yaml`, unchanged; "parsed as YAML" means read by a YAML reader into mappings, lists and strings; and "without its nulls" means a JSON value with every object key whose value is `null` removed, at every level.

## Requirements

### Requirement: Show a board's workflow
`kaban workflow show` SHALL send `GET /api/v1/boards/<board>/workflow`. Its text output SHALL be the workflow as YAML, which parsed as YAML equals the answer without its nulls. With `--json` it SHALL print the answer as "JSON output" in `cli-basics` says.

#### Scenario: Workflow as YAML
- **GIVEN** board `docs` was created with the `document-review` example through the API
- **WHEN** the checker runs `kaban workflow show --board docs`
- **THEN** the exit code is 0, standard error is empty, and standard output parsed as YAML equals the body of `GET /api/v1/boards/docs/workflow` through the API without its nulls

#### Scenario: Workflow as JSON
- **GIVEN** board `docs` was created with the `document-review` example through the API
- **WHEN** the checker runs `kaban workflow show --board docs --json`
- **THEN** the exit code is 0 and standard output is one line that parses as JSON equal to the body of `GET /api/v1/boards/docs/workflow` through the API, `null` values included

#### Scenario: The default workflow
- **GIVEN** a board `alpha` exists, created without a workflow
- **WHEN** the checker runs `kaban workflow show --board alpha`
- **THEN** the exit code is 0 and standard output parsed as YAML has `start` `inbox` and the lane slugs `inbox`, `propose`, `approve`, `implement`, `verify`, `needs-input` and `archive` in that order

#### Scenario: Workflow of an unknown board
- **WHEN** the checker runs `kaban workflow show --board nosuch`
- **THEN** the exit code is 4, standard output is empty, and standard error is not empty

### Requirement: Null values are left out of the shown workflow
In the text output of `workflow show`, an object key whose value is `null` SHALL be left out, at every level, and every other key SHALL be written.

#### Scenario: A lane without a skill
- **GIVEN** board `docs` was created with the `document-review` example through the API
- **WHEN** the checker runs `kaban workflow show --board docs`
- **THEN** in standard output parsed as YAML the lane `decided` has no key `skill` and no key `runner`, and the lane `revising` has `skill` `revise-document` and `runner` `writer`

### Requirement: The shown workflow has the file form
The text output of `workflow show` SHALL have the form "Workflow file form" and "Plain scalars in a workflow file" of the `board-workflows` spec require: no anchors, aliases, tags or merge keys, every scalar a string, and every unquoted scalar following those rules.

#### Scenario: Words that some readers take for booleans
- **GIVEN** a stand-in on port `Q` answers `GET /api/v1/boards/alpha/workflow` with 200 and the definition of the default workflow in which the lane `inbox` has the name `No` and the runner `y`, and the lane `propose` the name `12`
- **WHEN** the checker runs `kaban workflow show --board alpha --url http://127.0.0.1:Q`
- **THEN** the exit code is 0, the scalars `No`, `y` and `12` in standard output are quoted, and standard output parsed as YAML has those three values as strings

#### Scenario: No YAML features beyond the form
- **GIVEN** board `build` was created with the `factory` example through the API
- **WHEN** the checker runs `kaban workflow show --board build`
- **THEN** standard output read as a YAML node tree holds only mappings, sequences and scalars, no anchor, alias or tag, every scalar is a string, and every plain scalar follows "Plain scalars in a workflow file"
- **AND** the scalars `*` and `@previous` are quoted

### Requirement: The shown workflow keeps the answer's order
The text output of `workflow show` SHALL write the keys of each object in the order of the answer and the items of each list in their order.

#### Scenario: Keys in an unusual order
- **GIVEN** a stand-in on port `Q` answers `GET /api/v1/boards/alpha/workflow` with 200 and a definition whose top-level keys come in the order `actors`, `transitions`, `lanes`, `start`, whose lanes are `b` then `a`
- **WHEN** the checker runs `kaban workflow show --board alpha --url http://127.0.0.1:Q`
- **THEN** the exit code is 0, the top-level keys appear in standard output in the order `actors`, `transitions`, `lanes`, `start`, and the lane `b` comes before the lane `a`

### Requirement: Control characters in the shown workflow
In the text output of `workflow show`, each string that holds a character "Control characters in text output" of `cli-basics` names SHALL be written in double quotes, with that character written as `\u` and four lowercase hexadecimal digits, so that the text parsed as YAML holds the character itself.

#### Scenario: Escape sequences in a lane name
- **GIVEN** a stand-in on port `Q` answers `GET /api/v1/boards/alpha/workflow` with 200 and the definition of the default workflow in which the lane `inbox` has the name `In\u001b]0;x\u0007\u202ebox` in JSON escapes (a real ESC, BEL and U+202E)
- **WHEN** the checker runs `kaban workflow show --board alpha --url http://127.0.0.1:Q`
- **THEN** the exit code is 0, standard output holds none of the characters U+001B, U+0007 and U+202E, contains the plain text `\u001b]0;x\u0007\u202e`, and parsed as YAML gives the lane `inbox` the name with its real ESC, BEL and U+202E

#### Scenario: A line feed in a value
- **GIVEN** a stand-in on port `Q` answers `GET /api/v1/boards/alpha/workflow` with 200 and the definition of the default workflow in which the lane `inbox` has the skill `a` followed by a line feed and `start: archive`
- **WHEN** the checker runs `kaban workflow show --board alpha --url http://127.0.0.1:Q`
- **THEN** the exit code is 0, no line of standard output starts with `start: archive`, and standard output parsed as YAML has `start` `inbox` and gives the lane `inbox` that skill with its real line feed

### Requirement: Keys the client does not know are shown
`workflow show` SHALL write every key of the answer's definition and of everything in it, whether or not the client knows the key, under the same rules as known keys.

#### Scenario: Keys of a later server
- **GIVEN** a stand-in on port `Q` answers `GET /api/v1/boards/alpha/workflow` with 200 and the definition of the default workflow plus `"outcomes": {}`, `"aging": {"approve": {"stuck_after": "2d", "run_stuck_after": null}}` and `"zz": {"list": ["x", "Y z"], "map": {"k": "v"}}`
- **WHEN** the checker runs `kaban workflow show --board alpha --url http://127.0.0.1:Q`, and again with `--json`
- **THEN** both runs exit 0; the first one's standard output parsed as YAML equals the stand-in's definition without its nulls, so `aging.approve` is `{"stuck_after": "2d"}` and `outcomes` is `{}`; and the second one's standard output parses as JSON equal to the stand-in's definition

### Requirement: A workflow that cannot be shown as YAML
When the answer's definition holds a number, `true`, `false`, or `null` as an item of a list, at any level, or a key of more than 1,000 characters once written in the file form, the text output of `workflow show` SHALL be an unexpected answer: exit 6, nothing on standard output, and a message on standard error that names `--json`. With `--json` the answer SHALL be printed as usual.

#### Scenario: A number in a definition
- **GIVEN** a stand-in on port `Q` answers `GET /api/v1/boards/alpha/workflow` with 200 and the definition of the default workflow plus `"aging": {"approve": {"stuck_after": 2}}`; in later runs plus `"zz": true` instead, and plus `"zz": ["a", null]` instead
- **WHEN** the checker runs `kaban workflow show --board alpha --url http://127.0.0.1:Q` against each, and again with `--json`
- **THEN** each run without `--json` exits 6 with standard output empty and standard error containing `--json`; each run with `--json` exits 0 and prints JSON equal to the stand-in's definition

#### Scenario: A key too long for the file form
- **GIVEN** a stand-in on port `Q` answers `GET /api/v1/boards/alpha/workflow` with 200 and the default workflow's definition to which a key of 1,100 letters `k` with the value `"v"` has been added
- **WHEN** the checker runs `kaban workflow show --board alpha --url http://127.0.0.1:Q`, and then the same with `--json`
- **THEN** the first run exits 6 with nothing on standard output and standard error containing `--json`, and the second exits 0 with standard output parsing as JSON that holds that key

### Requirement: A workflow answer that is not usable
An answer to the client's read or replacement of a workflow that is not a JSON object whose `lanes` is a list of objects each with a string `slug` SHALL be an unexpected answer: exit 6 with nothing on standard output, with or without `--json`. Nothing else in the answer SHALL be checked.

#### Scenario: An answer without lanes
- **GIVEN** a stand-in on port `Q` answers every request with 200 and `{"start": "inbox"}`; in a second run with 200 and `{"lanes": [{"slug": 1}]}`; in a third with 200 and `[]`
- **WHEN** the checker runs `kaban workflow show --board alpha --url http://127.0.0.1:Q`, and `kaban workflow replace --example factory --board alpha --actor owner --url http://127.0.0.1:Q --json`, against each
- **THEN** each run exits 6 and its standard output is empty

#### Scenario: Other keys are not checked
- **GIVEN** a stand-in on port `Q` answers `GET /api/v1/boards/alpha/workflow` with 200 and `{"lanes": [{"slug": "todo"}], "start": ["odd"]}`
- **WHEN** the checker runs `kaban workflow show --board alpha --url http://127.0.0.1:Q --json`
- **THEN** the exit code is 0 and standard output parses as JSON equal to the stand-in's body

### Requirement: Replace a board's workflow
`kaban workflow replace` SHALL send `PUT /api/v1/boards/<board>/workflow` with a JSON body of exactly `actor` and `workflow`, the definition from its source. Its text output SHALL be one line holding the board's key and the `slug` of every lane of the answer, in order. With `--json` it SHALL print the answer.

#### Scenario: Change a lane's name in the text
- **GIVEN** board `docs` was created with the `document-review` example through the API, the checker ran `kaban workflow show --board docs` into a file, and replaced in that file the text `Revising` with `Rewriting`
- **WHEN** the checker runs `kaban workflow replace --workflow-file <that file> --board docs --actor owner`
- **THEN** the exit code is 0, standard output is one line containing `docs` and `drafted`, `open-for-comment`, `revising`, `awaiting-decision` and `decided` in that order, and `GET /api/v1/boards/docs/workflow` through the API has the lane `revising` with `name` `Rewriting`

#### Scenario: Replacement emits the server's event
- **GIVEN** board `docs` was created with the `document-review` example through the API and a subscriber is connected to the stream through the API
- **WHEN** the checker runs `kaban workflow replace --example factory --board docs --actor owner`
- **THEN** the exit code is 0 and the subscriber receives one `workflow.replaced` event whose `actor` is `owner`

#### Scenario: Replacement as JSON
- **GIVEN** a board `alpha` exists, created without a workflow
- **WHEN** the checker runs `kaban workflow replace --example factory --board alpha --actor owner --json`
- **THEN** the exit code is 0 and standard output parses as JSON equal to the body of `GET /api/v1/boards/alpha/workflow` through the API, whose first lane is `backlog`

#### Scenario: The request sent
- **GIVEN** a stand-in on port `Q` records every request it receives and answers `PUT /api/v1/boards/alpha/workflow` with 200 and the default workflow's definition, and a file holds the `document-review` file's text
- **WHEN** the checker runs `kaban workflow replace --workflow-file <that file> --board alpha --actor owner --url http://127.0.0.1:Q`
- **THEN** the exit code is 0 and the stand-in received exactly one request, a `PUT` to `/api/v1/boards/alpha/workflow` whose JSON body has exactly the keys `actor` and `workflow`, `actor` `"owner"` and `workflow` equal to the `document-review` file parsed as YAML

### Requirement: Show and replace round trip
The text output of `workflow show`, given unchanged to `workflow replace`, SHALL be accepted by the client and SHALL send a definition equal to the shown one without its nulls. The same SHALL hold for the output of `workflow show --json`.

#### Scenario: Unchanged text sent back
- **GIVEN** board `build` was created with the `factory` example through the API, the checker ran `kaban workflow show --board build` into a file, and a subscriber is connected to the stream through the API
- **WHEN** the checker runs `kaban workflow replace --workflow-file <that file> --board build --actor owner`
- **THEN** the exit code is 0, `GET /api/v1/boards/build/workflow` through the API returns the same as before, `boards/build/workflow.yaml` is byte-for-byte unchanged, and the subscriber receives no event within 2 seconds

#### Scenario: Unchanged JSON sent back
- **GIVEN** board `docs` was created with the `document-review` example through the API, and the checker ran `kaban workflow show --board docs --json` into a file
- **WHEN** the checker runs `kaban workflow replace --workflow-file <that file> --board docs --actor owner`
- **THEN** the exit code is 0 and `boards/docs/workflow.yaml` is byte-for-byte unchanged

#### Scenario: Through a pipe
- **GIVEN** board `docs` was created with the `document-review` example through the API
- **WHEN** the checker runs `kaban workflow show --board docs` and gives its standard output, with `Drafted` replaced by `First draft`, as standard input to `kaban workflow replace --workflow-file - --board docs --actor owner`
- **THEN** the second run exits 0 and `GET /api/v1/boards/docs/workflow` through the API has the lane `drafted` with `name` `First draft`

#### Scenario: Keys of a later server sent back
- **GIVEN** a stand-in on port `Q` records every request it receives, answers `GET /api/v1/boards/alpha/workflow` with the definition of "Keys of a later server", and answers `PUT` on the same path with 200 and that definition; and the checker ran `kaban workflow show --board alpha --url http://127.0.0.1:Q` into a file
- **WHEN** the checker runs `kaban workflow replace --workflow-file <that file> --board alpha --actor owner --url http://127.0.0.1:Q`
- **THEN** the exit code is 0 and the `PUT` body's `workflow` equals the stand-in's definition without its nulls, `zz` and `aging` included

### Requirement: Where a workflow comes from
`workflow replace` SHALL take its definition from exactly one of `--workflow-file <path>`, where the path `-` means standard input, and `--example <name>`. Neither or both SHALL exit 2 without a request, with a message naming both options.

#### Scenario: No source
- **GIVEN** a stand-in on port `Q` records every request it receives
- **WHEN** the checker runs `kaban workflow replace --board alpha --actor owner --url http://127.0.0.1:Q`
- **THEN** the exit code is 2, standard output is empty, standard error contains `--workflow-file` and `--example`, and the stand-in has received no request

#### Scenario: Two sources
- **GIVEN** a stand-in on port `Q` records every request it receives, and a file holds the `factory` file's text
- **WHEN** the checker runs `kaban workflow replace --workflow-file <that file> --example factory --board alpha --actor owner --url http://127.0.0.1:Q`, then `kaban board create beta Beta --workflow-file <that file> --example factory --url http://127.0.0.1:Q`
- **THEN** each run exits 2, standard output is empty, and the stand-in has received no request

### Requirement: Create a board with a workflow
`kaban board create <key> <name>` SHALL take at most one of `--workflow-file <path>` and `--example <name>`, and with one SHALL send the definition as `workflow` in `POST /api/v1/boards`, besides `key`, `name` and the actor. Without either it SHALL send no `workflow`. Its text output SHALL stay as "Create a board" in `cli-boards-and-cards` says.

#### Scenario: A board with lanes of the owner's own
- **GIVEN** a file holds the lines `start: todo`, `lanes:`, `  - {slug: todo, name: To do, kind: queue}`, `  - {slug: doing, name: Doing, kind: agent}`, `  - {slug: done, name: Done, kind: done}`, `transitions:`, `  - {from: "*", to: "*", by: [owner]}`
- **WHEN** the checker runs `kaban board create mine "My board" --workflow-file <that file> --actor owner`
- **THEN** the exit code is 0, standard output is one line holding `mine` and `My board`, and `GET /api/v1/boards/mine/workflow` through the API has `start` `todo` and the lane slugs `todo`, `doing` and `done` in that order

#### Scenario: A board from an example
- **WHEN** the checker runs `kaban board create docs "Design reviews" --example document-review --actor owner`
- **THEN** the exit code is 0 and `GET /api/v1/boards/docs/workflow` through the API equals the body a server answers for a board created through the API with the `document-review` file's content as JSON

#### Scenario: Without a workflow nothing changes
- **GIVEN** a stand-in on port `Q` records every request it receives and answers `POST /api/v1/boards` with 201 and `{"key": "alpha", "name": "Alpha", "created": "2026-01-02T03:04:05Z"}`
- **WHEN** the checker runs `kaban board create alpha Alpha --actor owner --url http://127.0.0.1:Q`
- **THEN** the exit code is 0 and the stand-in received one `POST` whose JSON body is exactly `{"key": "alpha", "name": "Alpha", "actor": "owner"}`

#### Scenario: The definition sent on a create
- **GIVEN** the stand-in of "Without a workflow nothing changes", and a file holds the `factory` file's text
- **WHEN** the checker runs `kaban board create alpha Alpha --workflow-file <that file> --actor owner --url http://127.0.0.1:Q`
- **THEN** the exit code is 0 and the stand-in received one `POST` whose JSON body has exactly the keys `key`, `name`, `actor` and `workflow`, with `workflow` equal to the `factory` file parsed as YAML

### Requirement: Shipped example workflows
`--example` SHALL accept exactly the names `factory` and `document-review`, each standing for the definition of the example file of that name that the repository ships, and SHALL work from any working directory. Any other name SHALL exit 2 without a request, with a message naming both names.

#### Scenario: Examples outside the repository
- **GIVEN** the checker's working directory is a new empty folder outside the repository, and a stand-in on port `Q` records every request it receives and answers `PUT /api/v1/boards/alpha/workflow` with 200 and the default workflow's definition
- **WHEN** the checker runs `kaban workflow replace --example factory --board alpha --actor owner --url http://127.0.0.1:Q`, then the same with `--example document-review`
- **THEN** each run exits 0, and the two `PUT` bodies' `workflow` values equal the `factory` file and the `document-review` file parsed as YAML

#### Scenario: Unknown example
- **GIVEN** a stand-in on port `Q` records every request it receives
- **WHEN** the checker runs `kaban workflow replace --example Factory --board alpha --actor owner --url http://127.0.0.1:Q`, then `kaban board create beta Beta --example kanban --url http://127.0.0.1:Q`
- **THEN** each run exits 2, standard output is empty, standard error contains `factory` and `document-review`, and the stand-in has received no request

### Requirement: A workflow file is sent whole
A workflow file SHALL be read as YAML in the form "Workflow file form" and "Plain scalars in a workflow file" of the `board-workflows` spec define, comments and flow style included, and its content SHALL be sent as the definition with every key and value as read, in the file's order, whether or not the client knows the key.

#### Scenario: Keys the client does not know are sent
- **GIVEN** a stand-in on port `Q` records every request it receives and answers `PUT /api/v1/boards/alpha/workflow` with 200 and the default workflow's definition, and a file holds the `factory` file's text followed by the lines `# limits`, `aging:`, `  approve: {stuck_after: "2d"}`, `outcomes: {}` and `colour: Red`
- **WHEN** the checker runs `kaban workflow replace --workflow-file <that file> --board alpha --actor owner --url http://127.0.0.1:Q`
- **THEN** the exit code is 0 and the `PUT` body's `workflow` equals that file parsed as YAML, with `aging`, `outcomes` and `colour` and no trace of the comment

#### Scenario: Lane slugs are sent as written
- **GIVEN** the stand-in of "Keys the client does not know are sent", and a file holds the `document-review` file's text with `start: drafted` replaced by `start: Drafted`
- **WHEN** the checker runs `kaban workflow replace --workflow-file <that file> --board alpha --actor owner --url http://127.0.0.1:Q`
- **THEN** the exit code is 0 and the `PUT` body's `workflow.start` is `"Drafted"`

### Requirement: What a workflow file may not hold
A YAML workflow file holding an anchor, an alias, a tag, a merge key, a block of text (`|` or `>`), more than one document, or a key given twice in one mapping SHALL exit 2 without a request, with a message on standard error that names the line of the fault as `line <n>`.

#### Scenario: Anchors and aliases
- **GIVEN** a stand-in on port `Q` records every request it receives, and a file holds the `document-review` file's text in which line 4, `    name: Drafted`, is replaced by `    name: &n Drafted`; a second file the same with line 7, `    name: Open for comment`, replaced by `    name: *n` as well
- **WHEN** the checker runs `kaban workflow replace --workflow-file <file> --board alpha --actor owner --url http://127.0.0.1:Q` with each file
- **THEN** each run exits 2, standard output is empty, standard error contains `line 4` for the first file, and the stand-in has received no request

#### Scenario: Tags, merge keys and blocks of text
- **GIVEN** a stand-in on port `Q` records every request it receives, and three files hold the `document-review` file's text in which line 4 is replaced by `    name: !!str Drafted`, by `    <<: {name: Drafted}`, and by the two lines `    name: |` and `      Drafted`
- **WHEN** the checker runs `kaban workflow replace --workflow-file <file> --board alpha --actor owner --url http://127.0.0.1:Q` with each file
- **THEN** each run exits 2, standard output is empty, standard error contains `line 4`, and the stand-in has received no request

#### Scenario: A key given twice
- **GIVEN** a stand-in on port `Q` records every request it receives, and a file holds the `document-review` file's text with the line `    name: Again` inserted after line 4
- **WHEN** the checker runs `kaban workflow replace --workflow-file <that file> --board alpha --actor owner --url http://127.0.0.1:Q`
- **THEN** the exit code is 2, standard error contains `line 5` and `name`, and the stand-in has received no request

#### Scenario: Two documents
- **GIVEN** a stand-in on port `Q` records every request it receives, and a file holds the `document-review` file's text, then a line `---`, then the `factory` file's text
- **WHEN** the checker runs `kaban workflow replace --workflow-file <that file> --board alpha --actor owner --url http://127.0.0.1:Q`
- **THEN** the exit code is 2 and the stand-in has received no request

### Requirement: Unquoted words in a workflow file
A YAML workflow file holding an unquoted scalar that "Plain scalars in a workflow file" of the `board-workflows` spec does not allow SHALL exit 2 without a request, with a message that names the line as `line <n>` and the scalar's place in the form "Refusals name the place" of that spec uses.

#### Scenario: A word some readers take for a boolean
- **GIVEN** a stand-in on port `Q` records every request it receives, and a file holds the `document-review` file's text in which line 4 is replaced by `    name: off`
- **WHEN** the checker runs `kaban workflow replace --workflow-file <that file> --board alpha --actor owner --url http://127.0.0.1:Q`
- **THEN** the exit code is 2, standard output is empty, standard error contains `line 4` and `lanes[0].name`, and the stand-in has received no request

#### Scenario: A number and a null without quotes
- **GIVEN** a stand-in on port `Q` records every request it receives, and two files hold the `document-review` file's text in which line 4 is replaced by `    name: 12`, and in which `start: drafted` is replaced by `start: null`
- **WHEN** the checker runs `kaban workflow replace --workflow-file <file> --board alpha --actor owner --url http://127.0.0.1:Q` with each file
- **THEN** each run exits 2 with standard output empty, standard error contains `lanes[0].name` for the first file and `start` for the second, and the stand-in has received no request

#### Scenario: Quoted words are text
- **GIVEN** the board `docs` was created with the `document-review` example through the API, and a file holds the `document-review` file's text in which line 4 is replaced by `    name: "off"`
- **WHEN** the checker runs `kaban workflow replace --workflow-file <that file> --board docs --actor owner`
- **THEN** the exit code is 0 and `GET /api/v1/boards/docs/workflow` through the API has the lane `drafted` with `name` `"off"`

### Requirement: A workflow file in JSON
A workflow file whose first character other than white space, and other than a byte order mark at its very start, is `{` SHALL be read as JSON and never as YAML. When its whole content is valid JSON, its object SHALL be sent as the definition unchanged, whatever JSON values it holds. When it is not valid JSON, or holds a key given twice in one object, `NaN`, `Infinity` or `-Infinity`, the client SHALL exit 2 without a request.

#### Scenario: JSON with nulls
- **GIVEN** the stand-in of "Keys the client does not know are sent", and a file holds `{"start": "todo", "lanes": [{"slug": "todo", "name": "To do", "kind": "queue", "skill": null}, {"slug": "done", "name": "Done", "kind": "done"}], "transitions": [{"from": "todo", "to": "done", "by": ["owner"]}], "actors": null}`
- **WHEN** the checker runs `kaban workflow replace --workflow-file <that file> --board alpha --actor owner --url http://127.0.0.1:Q`
- **THEN** the exit code is 0 and the `PUT` body's `workflow` equals that file's JSON, `null` values included

#### Scenario: JSON the client refuses
- **GIVEN** a stand-in on port `Q` records every request it receives, and two files hold `{"start": "a", "start": "b", "lanes": []}` and `{"start": "a", "lanes": [], "n": NaN}`
- **WHEN** the checker runs `kaban workflow replace --workflow-file <file> --board alpha --actor owner --url http://127.0.0.1:Q` with each file
- **THEN** each run exits 2, standard output is empty, and the stand-in has received no request

#### Scenario: A brace-first file that is not JSON
- **GIVEN** a stand-in on port `Q` records every request it receives, and a file holds `{start: todo, lanes: []}` (a YAML flow mapping with unquoted keys, which is not valid JSON)
- **WHEN** the checker runs `kaban workflow replace --workflow-file <that file> --board alpha --actor owner --url http://127.0.0.1:Q`
- **THEN** the exit code is 2, standard output is empty, standard error is not empty, and the stand-in has received no request

#### Scenario: JSON after a byte order mark
- **GIVEN** a stand-in on port `Q` records every request it receives and answers `PUT /api/v1/boards/alpha/workflow` with 200 and the default workflow's definition, and a file holds a byte order mark (the bytes `EF BB BF`) followed by `{"start": "a", "lanes": [], "n": 3}`
- **WHEN** the checker runs `kaban workflow replace --workflow-file <that file> --board alpha --actor owner --url http://127.0.0.1:Q`
- **THEN** the exit code is 0 and the stand-in received one `PUT` whose body parses as JSON equal to `{"actor": "owner", "workflow": {"start": "a", "lanes": [], "n": 3}}`

### Requirement: Limits of a workflow file in JSON
A JSON workflow file nested more than 64 levels deep, or holding a number that JSON allows but the client cannot hold exactly as written (a float outside the range of a double, or an integer of more than 400 digits), SHALL exit 2 without a request, with a message on standard error that says which, in the client's own words.

#### Scenario: JSON nested too deeply
- **GIVEN** a stand-in on port `Q` records every request it receives, and a file holds `{"start": "a", "lanes": [], "x": ` followed by 65 opening square brackets, 65 closing square brackets and `}`
- **WHEN** the checker runs `kaban workflow replace --workflow-file <that file> --board alpha --actor owner --url http://127.0.0.1:Q`
- **THEN** the exit code is 2, standard output is empty, standard error is not empty, and the stand-in has received no request

#### Scenario: A number too large
- **GIVEN** a stand-in on port `Q` records every request it receives, and a file holds `{"start": "a", "lanes": [], "n": 1e400}`
- **WHEN** the checker runs `kaban workflow replace --workflow-file <that file> --board alpha --actor owner --url http://127.0.0.1:Q`
- **THEN** the exit code is 2, standard output is empty, standard error is one line that does not contain `sys.`, and the stand-in has received no request

### Requirement: A workflow file that cannot be read
A workflow file that is missing or cannot be read, is not a regular file (a named pipe, a device or a directory), is not valid UTF-8, is empty or only white space and comments, or does not hold one mapping at its top SHALL exit 2 without a request, with a message on standard error, and without waiting for such a path to be written to. The same content rules SHALL hold for `--workflow-file -` and standard input.

#### Scenario: Files that are not workflows
- **GIVEN** a stand-in on port `Q` records every request it receives, and files hold the bytes `FF FE`, nothing at all, the text `# nothing`, the text `- a` followed by a line feed and `- b`, and the text `todo`
- **WHEN** the checker runs `kaban workflow replace --workflow-file <file> --board alpha --actor owner --url http://127.0.0.1:Q` with each file, then with a path that names no file
- **THEN** each run exits 2, standard output is empty, standard error is not empty, and the stand-in has received no request

#### Scenario: A named pipe as the workflow file
- **GIVEN** a stand-in on port `Q` records every request it receives, and `<pipe>` is a named pipe that nothing writes to
- **WHEN** the checker runs `kaban workflow replace --workflow-file <pipe> --board alpha --actor owner --url http://127.0.0.1:Q`
- **THEN** within 5 seconds the client has exited with code 2, standard output is empty, standard error is not empty, and the stand-in has received no request

#### Scenario: Empty standard input
- **GIVEN** a stand-in on port `Q` records every request it receives
- **WHEN** the checker runs `kaban board create alpha Alpha --workflow-file - --actor owner --url http://127.0.0.1:Q` with empty standard input
- **THEN** the exit code is 2, standard output is empty, and the stand-in has received no request

### Requirement: Size of a workflow file
The client SHALL read at most 262,144 bytes of a workflow file, from a file or from standard input. A source that holds more SHALL exit 2 without a request.

#### Scenario: One byte too long
- **GIVEN** a stand-in on port `Q` records every request it receives, and a file holds the `factory` file's text followed by a comment line that makes the file 262,145 bytes long
- **WHEN** the checker runs `kaban workflow replace --workflow-file <that file> --board alpha --actor owner --url http://127.0.0.1:Q`, then the same with `--workflow-file -` and that file on standard input
- **THEN** each run exits 2, standard output is empty, and the stand-in has received no request

#### Scenario: At the limit
- **GIVEN** a stand-in on port `Q` records every request it receives and answers `PUT /api/v1/boards/alpha/workflow` with 200 and the default workflow's definition, and a file holds the `factory` file's text followed by a comment line that makes the file 262,144 bytes long
- **WHEN** the checker runs `kaban workflow replace --workflow-file <that file> --board alpha --actor owner --url http://127.0.0.1:Q`
- **THEN** the exit code is 0 and the `PUT` body's `workflow` equals the `factory` file parsed as YAML

### Requirement: The server judges the definition
The client SHALL send any definition it can read without judging lanes, kinds, transitions, actors or keys, and a refusal of the server SHALL be shown as "Errors carry the server's message" and "Exit codes" of `cli-basics` say.

#### Scenario: An invalid lane kind
- **GIVEN** a file holds the `document-review` file's text in which the `kind` of the lane `revising` is `robot`
- **WHEN** the checker runs `kaban board create docs "Design reviews" --workflow-file <that file> --actor owner`
- **THEN** the exit code is 1, standard output is empty, standard error contains `lanes[2].kind`, and `GET /api/v1/boards` through the API lists no board `docs`

#### Scenario: An unknown key is the server's refusal
- **GIVEN** board `docs` was created with the `document-review` example through the API, and a file holds the `document-review` file's text followed by the line `colour: Red`
- **WHEN** the checker runs `kaban workflow replace --workflow-file <that file> --board docs --actor owner`
- **THEN** the exit code is 1, standard error contains `colour`, and `boards/docs/workflow.yaml` is byte-for-byte unchanged

#### Scenario: Not an owner
- **GIVEN** board `docs` was created with the `document-review` example through the API
- **WHEN** the checker runs `kaban workflow replace --example factory --board docs --actor agent:writer`, then the same with `--json`
- **THEN** both runs exit 1 with standard output empty; the first one's standard error contains the `error` text the API answers for the same request; the second one's is one JSON object with `status` 403; and `GET /api/v1/boards/docs/workflow` through the API returns the same as before

#### Scenario: Replacement on an unknown board
- **WHEN** the checker runs `kaban workflow replace --example factory --board nosuch --actor owner`
- **THEN** the exit code is 4, standard output is empty, and `GET /api/v1/boards` through the API lists no board `nosuch`

#### Scenario: A workflow file changed by hand on the server
- **GIVEN** board `docs` was created with the `document-review` example through the API, and the checker then changed a lane name in `boards/docs/workflow.yaml` in the data directory
- **WHEN** the checker runs `kaban workflow replace --example factory --board docs --actor owner --json`
- **THEN** the exit code is 5, standard error is one JSON object with exactly the keys `error` and `status`, and the file still holds the checker's change

#### Scenario: A board key taken
- **GIVEN** a board `docs` exists
- **WHEN** the checker runs `kaban board create docs Other --example factory --actor owner`
- **THEN** the exit code is 5 and `GET /api/v1/boards/docs/workflow` through the API returns the same as before
