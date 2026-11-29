# board-deletion Specification

## Purpose

Lets an owner of a board delete it without erasing anything: the board leaves the server at once and for every reader, its whole folder is kept in a place for deleted boards inside the data directory, from which a person can restore it by hand, and its key is free again. In the scenarios of this spec, board `alpha` has the default workflow and holds cards `<a>` and `<b>`, created in that order; "the deleted place" is the folder `deleted-boards/` in the data directory; "identity on" and `<O>` and `<D>` are as the `actor-identity` spec defines them.

## Requirements

### Requirement: Delete a board
`POST /api/v1/boards/<key>/delete` with a JSON body `{"actor": <string>, "confirm": <string>}` SHALL delete the board and answer 200 with exactly the keys `board` (the board object as it was), `cards` (the number of cards its card list held) and `moved_to` (where its folder went, see "The deleted place"). The board SHALL no longer be listed by `GET /api/v1/boards`.

#### Scenario: Delete a board
- **WHEN** a client sends `POST /api/v1/boards/alpha/delete` with `{"actor": "owner", "confirm": "alpha"}`
- **THEN** the response status is 200 and the body has exactly the keys `board`, `cards` and `moved_to`
- **AND** `board` equals the entry for `alpha` that `GET /api/v1/boards` returned before the delete, and `cards` is 2

#### Scenario: Board no longer listed
- **GIVEN** boards `alpha` and `beta` exist
- **WHEN** a client deletes `alpha` with `{"actor": "owner", "confirm": "alpha"}`
- **THEN** `GET /api/v1/boards` lists `beta` and not `alpha`

#### Scenario: A board without cards
- **GIVEN** board `empty` exists and has no cards
- **WHEN** a client deletes `empty` with `{"actor": "owner", "confirm": "empty"}`
- **THEN** the response status is 200 with `cards` 0

#### Scenario: The last board
- **GIVEN** `alpha` is the only board
- **WHEN** a client deletes `alpha` with `{"actor": "owner", "confirm": "alpha"}`
- **THEN** the response status is 200 and `GET /api/v1/boards` answers `{"boards": []}`

### Requirement: The confirmation repeats the key
The delete's body SHALL have exactly the keys `actor` and `confirm` (with identity on, `actor` MAY be left out or `null`), and `confirm` SHALL be a string equal to the key in the address, compared exactly, letter case included and nothing trimmed. Any other body SHALL be refused with 400 and the JSON `{"error": ...}` body, and SHALL change nothing and emit no event.

#### Scenario: Another board's key
- **GIVEN** boards `alpha` and `beta` exist and a subscriber is connected to the stream
- **WHEN** a client sends `POST /api/v1/boards/alpha/delete` with `{"actor": "owner", "confirm": "beta"}`
- **THEN** the response status is 400 with a JSON `error` body
- **AND** `GET /api/v1/boards` still lists `alpha` and `beta`, every file under `boards/alpha/` is byte-for-byte unchanged, there is no `deleted-boards/` in the data directory, and the subscriber receives no event within 2 seconds

#### Scenario: No confirmation
- **WHEN** a client sends `POST /api/v1/boards/alpha/delete` with `{"actor": "owner"}`
- **THEN** the response status is 400 and `GET /api/v1/boards` still lists `alpha`

#### Scenario: Letter case counts
- **WHEN** a client sends `POST /api/v1/boards/alpha/delete` with `{"actor": "owner", "confirm": "Alpha"}`
- **THEN** the response status is 400 and `GET /api/v1/boards` still lists `alpha`

#### Scenario: Spaces count
- **WHEN** a client sends `POST /api/v1/boards/alpha/delete` with `{"actor": "owner", "confirm": " alpha"}`
- **THEN** the response status is 400 and `GET /api/v1/boards` still lists `alpha`

#### Scenario: Confirmation that is not a string
- **WHEN** a client sends `POST /api/v1/boards/alpha/delete` with `{"actor": "owner", "confirm": true}`
- **THEN** the response status is 400 and `GET /api/v1/boards` still lists `alpha`

#### Scenario: Extra key in a delete
- **WHEN** a client sends `POST /api/v1/boards/alpha/delete` with `{"actor": "owner", "confirm": "alpha", "force": true}`
- **THEN** the response status is 400 and `GET /api/v1/boards` still lists `alpha`

#### Scenario: Missing actor with identity off
- **WHEN** a client sends `POST /api/v1/boards/alpha/delete` with `{"confirm": "alpha"}`
- **THEN** the response status is 400 and `GET /api/v1/boards` still lists `alpha`

### Requirement: Only an owner deletes a board
A delete SHALL be made only by an actor that counts as `owner` under the board's workflow (`board-workflows`, "Actor kinds"; with identity on, the token's actor). Any other actor SHALL be refused with 403 and the JSON `{"error": ...}` body, and the refusal SHALL change nothing and emit no event.

#### Scenario: An agent is refused
- **GIVEN** a subscriber is connected to the stream
- **WHEN** a client deletes `alpha` with `{"actor": "agent:writer", "confirm": "alpha"}`
- **THEN** the response status is 403 with a JSON `error` body
- **AND** `GET /api/v1/boards` still lists `alpha`, every file under `boards/alpha/` is byte-for-byte unchanged, and the subscriber receives no event within 2 seconds

#### Scenario: A dispatcher is refused
- **WHEN** a client deletes `alpha` with `{"actor": "dispatcher", "confirm": "alpha"}`
- **THEN** the response status is 403 and `GET /api/v1/boards` still lists `alpha`

#### Scenario: Letter case of the owner's name counts
- **WHEN** a client deletes `alpha` with `{"actor": "Owner", "confirm": "alpha"}`
- **THEN** the response status is 403 and `GET /api/v1/boards` still lists `alpha`

#### Scenario: An owner named by the board's workflow
- **GIVEN** board `docs` was created with the `document-review` example of the `board-workflows` spec with `actors.owner` `["desk"]`
- **WHEN** a client deletes `docs` with `{"actor": "owner", "confirm": "docs"}`, and then with `{"actor": "desk", "confirm": "docs"}`
- **THEN** the first response is 403 and the second 200

#### Scenario: The dispatcher's token cannot delete
- **GIVEN** identity is on
- **WHEN** a client sends `POST /api/v1/boards/alpha/delete` with `<D>` and `{"confirm": "alpha"}`
- **THEN** the response status is 403 and `GET /api/v1/boards` still lists `alpha`

#### Scenario: The owner's token deletes
- **GIVEN** identity is on and a subscriber is connected to the stream
- **WHEN** a client sends `POST /api/v1/boards/alpha/delete` with `<O>` and `{"confirm": "alpha"}`
- **THEN** the response status is 200 and the subscriber receives a `board.deleted` event whose `actor` is `owner`

#### Scenario: No token with identity on
- **GIVEN** identity is on
- **WHEN** a client sends `POST /api/v1/boards/alpha/delete` with `{"actor": "owner", "confirm": "alpha"}` and no `Authorization` header
- **THEN** the response status is 401 and `GET /api/v1/boards` still lists `alpha`

### Requirement: Refused while an agent is working
While any card of the board has a run in state `claimed` or `running` (`card-runs`), a delete SHALL be refused with 409 and a JSON body with exactly `error` and `cards`: the ids of those cards in ascending card number, each of which `error` also names. The refusal SHALL change nothing and emit no event. Runs that have ended SHALL NOT block a delete.

#### Scenario: A claimed run blocks the delete
- **GIVEN** card `<a>` on `alpha` is in `propose` and a client claimed it with actor `dispatcher` and its `lane_revision`, so its run `r1` is `claimed`, and a subscriber is connected to the stream
- **WHEN** a client deletes `alpha` with `{"actor": "owner", "confirm": "alpha"}`
- **THEN** the response status is 409 with a body that has exactly the keys `error` and `cards`, `cards` `["<a>"]`, and `error` containing `<a>`
- **AND** `GET /api/v1/boards` still lists `alpha`, every file under `boards/alpha/` is byte-for-byte unchanged, the run is still `claimed`, and the subscriber receives no event within 2 seconds

#### Scenario: Running runs on two cards
- **GIVEN** cards `<a>` and `<b>` on `alpha` are each in `propose` with a run that was claimed and then reported `running`
- **WHEN** a client deletes `alpha` with `{"actor": "owner", "confirm": "alpha"}`
- **THEN** the response status is 409 with `cards` `["<a>", "<b>"]`

#### Scenario: An ended run does not block
- **GIVEN** card `<a>` on `alpha` is in `propose` with a run that was claimed and then reported `done`
- **WHEN** a client deletes `alpha` with `{"actor": "owner", "confirm": "alpha"}`
- **THEN** the response status is 200

#### Scenario: Ending the run first
- **GIVEN** card `<a>` on `alpha` is in `propose` with the claimed run `r1`, and a delete of `alpha` by `owner` was refused with 409
- **WHEN** a client reports `r1` as `failed` with actor `owner`, and then deletes `alpha` with `{"actor": "owner", "confirm": "alpha"}`
- **THEN** the report answers 200 and the delete 200

### Requirement: The deleted place
A delete SHALL move the board's folder `boards/<key>/` to `deleted-boards/<key>-<time>/` in the data directory, creating `deleted-boards/` when it is missing. `<time>` SHALL be the `at` of the delete's `board.deleted` event written as `YYYYMMDDTHHMMSSZ`. `moved_to` SHALL be that folder's path relative to the data directory, with `/` as separator and no trailing `/`.

#### Scenario: Where the folder goes
- **GIVEN** a subscriber is connected to the stream
- **WHEN** a client deletes `alpha` with `{"actor": "owner", "confirm": "alpha"}` and the subscriber receives the `board.deleted` event with `at` `<YYYY>-<MM>-<DD>T<hh>:<mm>:<ss>Z`
- **THEN** `moved_to` is `"deleted-boards/alpha-<YYYY><MM><DD>T<hh><mm><ss>Z"`, and the data directory holds a folder at that path

#### Scenario: Name of the folder
- **WHEN** a client deletes `alpha` with `{"actor": "owner", "confirm": "alpha"}`
- **THEN** `moved_to` matches `^deleted-boards/alpha-[0-9]{8}T[0-9]{6}Z$`

### Requirement: A taken name gets a number
When the folder name for a delete already exists in the deleted place, the delete SHALL use the first of `<key>-<time>-2`, `<key>-<time>-3` and so on that does not exist, and SHALL leave every existing entry of the deleted place unchanged.

#### Scenario: The name is taken
- **GIVEN** for every second `<t>` of the next two minutes, written as `YYYYMMDDTHHMMSSZ`, a person created the folder `deleted-boards/alpha-<t>/` holding one file `keep.txt` with the text `Mine`
- **WHEN** a client deletes `alpha` with `{"actor": "owner", "confirm": "alpha"}` within those two minutes
- **THEN** the response status is 200 and `moved_to` matches `^deleted-boards/alpha-[0-9]{8}T[0-9]{6}Z-2$`
- **AND** the folder without the `-2` still holds exactly the one file `keep.txt` with the text `Mine`, and the folder `moved_to` names holds `board.md`

### Requirement: The folder is moved whole
The folder in the deleted place SHALL hold exactly the entries that `boards/<key>/` held before the delete, at the same relative paths, each file byte-for-byte as it was, whether the server wrote it or not, hidden entries included, and no `boards/<key>` SHALL remain. The move SHALL replace nothing: the server SHALL make the target folder itself under a free name, then move the board onto it; if anything appears in it first, the delete SHALL fail as "A move that fails changes nothing" says.

#### Scenario: Every file goes with the board
- **GIVEN** board `docs` was created with the `document-review` example; it holds card `<c>`, with a comment and a run that ended `done`; a person wrote `boards/docs/notes.txt` and `boards/docs/cards/.draft.md` while the server ran; and the checker recorded every path and content under `boards/docs/`
- **WHEN** a client deletes `docs` with `{"actor": "owner", "confirm": "docs"}`
- **THEN** under the folder `moved_to` names, the checker finds exactly the recorded relative paths, each file with exactly its recorded bytes, `workflow.yaml`, `notes.txt`, `cards/.draft.md` and the card's comments and runs files among them
- **AND** the data directory has no `boards/docs`

#### Scenario: A card file changed by hand goes as it is
- **GIVEN** the server is running and a person changed the frontmatter of `boards/alpha/cards/<a>.md` on disk into something that is not a valid card file
- **WHEN** a client deletes `alpha` with `{"actor": "owner", "confirm": "alpha"}`
- **THEN** the response status is 200 and `cards/<a>.md` in the folder `moved_to` names holds exactly the person's bytes

### Requirement: Everything of the board is gone
After a delete has answered, every request under `/api/v1/boards/<key>/` for that key SHALL answer as for an unknown board (404), the stream's board filter SHALL answer 404 for it, and no answer of the server SHALL hold any of its cards, its workflow, comments, runs or card file problems, the overview's included, until a board with that key is created again.

#### Scenario: Its cards cannot be read
- **WHEN** a client deletes `alpha` and then sends `GET /api/v1/boards/alpha/cards`, `GET /api/v1/boards/alpha/cards/<a>` and `GET /api/v1/boards/alpha/workflow`
- **THEN** each of the three answers 404

#### Scenario: Its cards cannot be changed
- **GIVEN** card `<a>` on `alpha` is in `inbox`
- **WHEN** a client deletes `alpha` and then moves `<a>` with `{"lane": "propose", "actor": "owner"}`
- **THEN** the move answers 404 and the data directory has no `boards/alpha`

#### Scenario: Its runs, comments and problems cannot be read
- **GIVEN** card `<a>` on `alpha` has a comment and a run that ended `failed`
- **WHEN** a client deletes `alpha` and then sends `GET /api/v1/boards/alpha/cards/<a>/comments`, `GET /api/v1/boards/alpha/cards/<a>/runs`, `GET /api/v1/boards/alpha/open-runs` and `GET /api/v1/boards/alpha/card-problems`
- **THEN** each answers 404

#### Scenario: Gone from the overview
- **GIVEN** card `<a>` on `alpha` is in `approve` and card `<d>` on board `beta` is in `approve`, and `GET /api/v1/overview` lists both in `waiting-on-me`
- **WHEN** a client deletes `alpha`, and then sends `GET /api/v1/overview`
- **THEN** `waiting-on-me` has `count` 1 and lists `<d>` only, and no group lists a card of `alpha`

#### Scenario: Stream filter on a deleted board
- **WHEN** a client deletes `alpha` and then sends `GET /api/v1/events/stream?board=alpha`
- **THEN** the response status is 404

#### Scenario: A deleted board's card cannot be a dependency
- **GIVEN** a client deleted `alpha` and created a new board `alpha`
- **WHEN** a client creates a card on the new `alpha` with `"depends_on": ["<a>"]`
- **THEN** the response status is 400

### Requirement: The board goes in one step
A request handled while a delete is under way SHALL see the board either whole, with every card it held, or not at all (404), never with only some of its cards; and once the delete has answered, no request SHALL see the board.

#### Scenario: Reads racing the delete
- **GIVEN** board `big` holds 50 cards
- **WHEN** one client sends `GET /api/v1/boards/big/cards` again and again without pause, and another client deletes `big` while it does
- **THEN** every read answers either 200 with exactly 50 cards or 404, no read that answers 200 starts after the delete has answered, and the reads that answer 404 all come after the last read that answers 200

### Requirement: A move that fails changes nothing
When the board's folder cannot be moved into the deleted place, the delete SHALL answer 500 with the JSON `{"error": ...}` body, the board SHALL stay whole and served as before, every file SHALL stay as it was, and no event SHALL be emitted.

#### Scenario: The deleted place cannot be made
- **GIVEN** a person put a regular file named `deleted-boards` in the data directory, and a subscriber is connected to the stream
- **WHEN** a client deletes `alpha` with `{"actor": "owner", "confirm": "alpha"}`
- **THEN** the response status is 500 with a JSON `error` body
- **AND** `GET /api/v1/boards` still lists `alpha`, `GET /api/v1/boards/alpha/cards` lists `<a>` and `<b>`, every file under `boards/alpha/` is byte-for-byte unchanged, the file `deleted-boards` is unchanged, and the subscriber receives no event within 2 seconds

#### Scenario: The board works after a failed delete
- **GIVEN** a delete of `alpha` answered 500 as in the scenario above
- **WHEN** a client moves `<a>` to `propose` with actor `owner`, the person removes the file `deleted-boards`, and a client deletes `alpha` again with `{"actor": "owner", "confirm": "alpha"}`
- **THEN** the move answers 200 and the second delete 200

### Requirement: The deleted place stays inside the data directory
When `deleted-boards` in the data directory exists and is not a folder, a symbolic link to a folder included, a delete SHALL be refused with 500 and the JSON `{"error": ...}` body, SHALL move and change nothing, and the board SHALL stay whole and served. At start the server SHALL NOT read through a `deleted-boards` that is a symbolic link.

#### Scenario: The deleted place is a link to a folder outside
- **GIVEN** a folder `P` outside the data directory is empty, and a person made `deleted-boards` in the data directory a symbolic link to `P`
- **WHEN** a client deletes `alpha` with `{"actor": "owner", "confirm": "alpha"}`
- **THEN** the response status is 500 with a JSON `error` body
- **AND** `GET /api/v1/boards` still lists `alpha`, `GET /api/v1/boards/alpha/cards` lists `<a>` and `<b>`, every file under `boards/alpha/` is byte-for-byte unchanged, and `P` is still empty

### Requirement: The key is free again
After a delete, a board create with the same key SHALL succeed as for a key never used: the new board SHALL have no cards and the default workflow unless the create gives one, and the folder in the deleted place SHALL stay unchanged.

#### Scenario: Create the same key again
- **GIVEN** a client deleted `alpha`
- **WHEN** a client sends `POST /api/v1/boards` with `{"key": "alpha", "name": "Alpha again", "actor": "owner"}`
- **THEN** the response status is 201 and `GET /api/v1/boards/alpha/cards` answers `{"cards": []}`
- **AND** every file in the folder the delete's `moved_to` named is byte-for-byte as it was after the delete

#### Scenario: The new board has the default workflow
- **GIVEN** board `docs` was created with the `document-review` example and then deleted
- **WHEN** a client creates board `docs` again without a workflow
- **THEN** `GET /api/v1/boards/docs/workflow` answers the default workflow and the data directory has no `boards/docs/workflow.yaml`

#### Scenario: Delete the new board too
- **GIVEN** a client deleted `alpha`, created `alpha` again and created one card on it
- **WHEN** a client deletes `alpha` again with `{"actor": "owner", "confirm": "alpha"}`
- **THEN** the response status is 200 with `cards` 1, its `moved_to` differs from the first delete's, and both folders are in the deleted place

### Requirement: Other boards are untouched
A delete SHALL change no other board: their cards, workflows, comments, runs and files stay as they were, and their card numbers go on from the server's one counter. A card depends only on cards of its own board (`cards`, "Dependencies"), so no card of another board loses a dependency.

#### Scenario: Another board's files
- **GIVEN** board `beta` holds card `<d>` and the checker recorded every file under `boards/beta/`
- **WHEN** a client deletes `alpha`
- **THEN** every file under `boards/beta/` is byte-for-byte as recorded and `GET /api/v1/boards/beta/cards/<d>` answers 200 with the same card as before

#### Scenario: Numbers go on
- **GIVEN** the last card created on the server has number `n` and is on `alpha`
- **WHEN** a client deletes `alpha` and creates a card on board `beta`
- **THEN** the new card's number is `n+1`

### Requirement: The deleted place is never read as boards
The server SHALL NOT load, list, serve, change or remove anything in the deleted place, at start or while it runs, apart from reading the names of card files there at start (`cards`, "Numbers of deleted cards"). Whatever the deleted place holds SHALL NOT stop the start.

#### Scenario: Start with deleted boards
- **GIVEN** the server is stopped; the deleted place holds a folder `gamma-20260101T000000Z` that is a complete board folder for key `gamma` with one card, a folder `junk` whose `board.md` is not a valid board file, a plain file `readme.txt`, and a file `alpha-20260101T000000Z/cards/.task-0001.md.tmp`; and the checker recorded every path and content in the deleted place
- **WHEN** the server is started on the data directory
- **THEN** it starts, `GET /api/v1/boards` lists exactly the boards under `boards/`, and `GET /api/v1/boards/gamma/cards` answers 404
- **AND** after a client has created a board and a card and deleted another board, every recorded path in the deleted place still exists with exactly its recorded bytes

#### Scenario: Not served
- **GIVEN** a client deleted `alpha` and its folder holds `board.md`
- **WHEN** a client sends `GET /deleted-boards/` followed by the folder's name and `/board.md`, to a server started with a web app folder
- **THEN** the answer is not the bytes of that `board.md`

### Requirement: Deletes survive a restart
After a delete, a server started again on the same data directory SHALL not serve the deleted board, SHALL leave its folder in the deleted place unchanged, and SHALL serve every other board as before.

#### Scenario: Restart after a delete
- **GIVEN** boards `alpha` and `beta` exist, a client deleted `alpha`, the checker recorded every file in the folder `moved_to` named, and the server was stopped
- **WHEN** the server is started again on the same data directory
- **THEN** `GET /api/v1/boards` lists `beta` and not `alpha`, `GET /api/v1/boards/alpha/cards` answers 404, and every recorded file is byte-for-byte unchanged

### Requirement: Restoring a board by hand
A folder moved out of the deleted place back to `boards/<key>` while the server is stopped, when no other board has that key, SHALL be served at the next start as the board it was: its name, cards, workflow, comments and runs, each as before the delete.

#### Scenario: Restore while stopped
- **GIVEN** board `docs` was created with the `document-review` example and holds card `<c>` with a comment; the checker recorded `GET /api/v1/boards/docs/cards/<c>`, its comments and the workflow; a client deleted `docs`; and the server was stopped
- **WHEN** a person moves the folder `moved_to` named to `boards/docs`, and the server is started again
- **THEN** `GET /api/v1/boards` lists `docs` with the same `name` and `created`, and `GET /api/v1/boards/docs/cards/<c>`, its comments and `GET /api/v1/boards/docs/workflow` answer as recorded

#### Scenario: A restored card keeps its number apart
- **GIVEN** the last card created on the server has number `n` and is on `alpha`; a client deleted `alpha`; the server was stopped and started again; a client created a card on `beta`, which got `n+1`; and the server was stopped
- **WHEN** a person moves the deleted folder back to `boards/alpha` and the server is started again
- **THEN** the start succeeds and `GET /api/v1/boards/alpha/cards` lists the card with number `n`, and `beta` the card with number `n+1`
