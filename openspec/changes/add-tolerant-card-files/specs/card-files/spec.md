# Spec Delta

## ADDED Requirements

### Requirement: Keys the server does not know
A card file MAY hold frontmatter keys besides the server's own keys named in "File format" and `lane_entered` ("Lane entry time in a card file"). The server SHALL read such a file like any other, SHALL NOT show those keys in the API, and SHALL keep them as "Kept keys on rewrite" states. It SHALL NOT interpret a kept key's value: whatever its tag or form (a custom tag such as `!foo` included), the file stays valid as long as its frontmatter can be split into top-level entries.

#### Scenario: Unknown key at start
- **GIVEN** the server is stopped, and a person adds the line `colour: red` after the `title` line of card `<id>`'s file on `alpha`
- **WHEN** the server is started and a client sends `GET /api/v1/boards/alpha/cards/<id>`
- **THEN** the server starts, the response status is 200, the card has exactly the card field keys and `body`, with the same values as before the stop, and the file is byte-for-byte as the person left it

#### Scenario: Property added by a note-taking tool while the server runs
- **GIVEN** the server is running and card `<id>` on `alpha` is at revision 1
- **WHEN** a person adds the lines `tags:` and `- kaban` after the `updated` line of its file and saves, and 5 seconds later a client reads the card
- **THEN** the card is at revision 1 with the same values as before, it has no key `tags`, and the file is byte-for-byte as the person left it

#### Scenario: A custom tag on a kept key
- **GIVEN** the server is stopped, and a person adds the line `colour: !foo red` after the `title` line of card `<id>`'s file on `alpha`, which is in `inbox`
- **WHEN** the server is started, a client reads the card, and then moves it to `propose`
- **THEN** the server starts, the read answers 200 with the card's values as before the stop, the move answers 200, and the file's frontmatter still holds the line `colour: !foo red`

### Requirement: Kept keys on rewrite
When the server rewrites a card file that holds keys it does not know, the frontmatter SHALL hold the server's own keys first, as "File format" and "Lane entry time in a card file" order them, then each kept key's entry in its original order. An entry is the key's line and every following line up to the next key line or the closing `---`; its text SHALL be unchanged except that line endings become LF. Other lines SHALL NOT be kept.

#### Scenario: Move keeps the kept keys
- **GIVEN** the server is running, card `<id>` on `alpha` is in `inbox`, and a person has added, after the `title` line of its file, the three lines `colour: "red"  # chosen by me`, `aliases:` and `  - Login fix`, and saved
- **WHEN** a client moves the card to `propose` and receives the 200 response
- **THEN** the file's frontmatter has `lane: propose`, and its last three lines before the closing `---` are exactly `colour: "red"  # chosen by me`, `aliases:` and `  - Login fix`, in that order, after the `updated` line

#### Scenario: Edit keeps the kept keys
- **GIVEN** the server is running and card `<id>` on `alpha`, at revision 1, has a file to which a person added the line `colour: red` and saved
- **WHEN** a client sends `PATCH /api/v1/boards/alpha/cards/<id>` with `{"revision": 1, "actor": "owner", "body": "Done."}` and receives the 200 response
- **THEN** the file's frontmatter has exactly one line `colour: red`, its text after the closing `---`, trimmed, is `Done.`, and the response has no key `colour`

#### Scenario: Comment after a kept key travels with it
- **GIVEN** the server is running, card `<id>` on `alpha` is in `inbox`, and a person has added, after the `updated` line of its file, the line `colour: red` followed by the line `# keep this`, and saved
- **WHEN** a client moves the card to `propose`
- **THEN** the file's frontmatter has the line `colour: red` directly followed by the line `# keep this`

#### Scenario: Comment among the server's keys is not kept
- **GIVEN** the server is running, card `<id>` on `alpha` is in `inbox`, and a person has added the line `# about the title` directly after the `title` line of its file, and saved
- **WHEN** a client moves the card to `propose`
- **THEN** the file holds no line `# about the title`

### Requirement: Windows line endings
A card file whose first line is `---` followed by CR LF SHALL be read as if every CR LF in it were LF. When the server rewrites such a file, it SHALL write every line ending as LF.

#### Scenario: Card file with Windows line endings at start
- **GIVEN** the server is stopped, and card `<id>`'s file on `alpha`, with title `Fix the login page` and body `Line one` and `Line two` on two lines, is rewritten with CR LF in place of every LF
- **WHEN** the server is started and a client sends `GET /api/v1/boards/alpha/cards/<id>`
- **THEN** the server starts, `title` is `"Fix the login page"`, `body` is `"Line one\nLine two"` (a JSON escape: one line feed, no carriage return), and the file is byte-for-byte unchanged

#### Scenario: Rewritten with LF
- **GIVEN** the server was started with card `<id>`'s file on `alpha` written with CR LF line endings as above
- **WHEN** a client moves the card to `propose` and receives the 200 response
- **THEN** the file contains no carriage return character, and its text after the closing `---`, trimmed, is `Line one`, a line feed, and `Line two`

### Requirement: Byte order mark
A card file that starts with the UTF-8 byte order mark SHALL be read as if the mark were not there. When the server rewrites such a file, it SHALL write it without the mark.

#### Scenario: File with a byte order mark
- **GIVEN** the server is stopped, and the three bytes EF BB BF are put before the first `---` of card `<id>`'s file on `alpha`
- **WHEN** the server is started, a client reads the card, and then moves it to `propose`
- **THEN** the server starts, the read answers 200 with the card's values as before the stop, and after the move the file starts with the three characters `---`

### Requirement: Tolerant values
In a card file, an optional key of the server's whose value is empty or `null` SHALL be read as not set. A value written without quotes that looks like a date or a time SHALL be read as the text written.

#### Scenario: Empty optional value
- **GIVEN** card `<id>` on `alpha` was created with `goal` `g2`, the server is stopped, and the line `goal: g2` in the card's file is replaced by the line `goal:`
- **WHEN** the server is started and a client reads the card
- **THEN** the server starts and the card's `goal` is `null`

#### Scenario: Timestamp without quotes
- **GIVEN** the server is stopped, and the `created` line of card `<id>`'s file on `alpha` is rewritten as `created: <the same timestamp>` without quotes
- **WHEN** the server is started and a client reads the card
- **THEN** the server starts and the card's `created` is the same string as before the stop

### Requirement: Valid card file
A card file SHALL be valid when it is a regular UTF-8 file that starts with a `---` line and has a closing `---` line, with between them a YAML mapping in block style whose keys each start a line, with no key twice and no anchor or alias, holding the server's required keys with values that follow the `cards` rules (`lane` a lane of its board's workflow), `id` equal to the file name without `.md` and `board` equal to its board's key.

#### Scenario: Key written twice
- **GIVEN** the server is stopped, and a second line `title: Other` is added to card `<id>`'s file on `alpha`
- **WHEN** the server is started and a client sends `GET /api/v1/boards/alpha/card-problems`
- **THEN** the server starts and `problems` holds an entry with `card` `"<id>"`

#### Scenario: Alias in the frontmatter
- **GIVEN** card `<id>` on `alpha` was created with `goal` `g2` and no `source`, the server is stopped, and in the card's file the line `goal: g2` is replaced by `goal: &g g2` and the line `source: *g` is added
- **WHEN** the server is started and a client sends `GET /api/v1/boards/alpha/card-problems`
- **THEN** the server starts and `problems` holds an entry with `card` `"<id>"`

#### Scenario: Id that does not match the file name
- **GIVEN** the server is stopped, and the `id` line of card `<id>`'s file on `alpha` is changed to name another number
- **WHEN** the server is started and a client sends `GET /api/v1/boards/alpha/card-problems`
- **THEN** the server starts and `problems` holds an entry with `card` `"<id>"`

### Requirement: Shapes that are not a card file
A card file SHALL NOT be valid when its frontmatter's top-level mapping is indented, when it holds an explicit key entry (a line starting with `? `), or when it holds a merge key (`<<`). Such a card is unavailable at start, or its hand edit is not taken up while the server runs, and its file is left alone and listed as a problem.

#### Scenario: Merge key in the frontmatter
- **GIVEN** the server is stopped, and the line `<<: {goal: g2}` is added after the `title` line of card `<id>`'s file on `alpha`
- **WHEN** the server is started and a client sends `GET /api/v1/boards/alpha/card-problems`
- **THEN** the server starts, `problems` holds an entry with `card` `"<id>"`, and the file is byte-for-byte as the person left it

### Requirement: Invalid card file does not stop the start
Every non-hidden file whose name ends in `.md` in a board's `cards` folder SHALL count as a card file. When a card file is not a valid card file at start, the server SHALL still start, SHALL write a line naming the file to standard error, SHALL leave the file unchanged, and SHALL hold that card as unavailable (`cards` spec), serving every other card.

#### Scenario: One corrupt card file
- **GIVEN** the server is stopped, board `alpha` has cards `<a>` and `<b>`, and a person replaces the whole content of `<b>`'s file with the text `oops`
- **WHEN** the server is started on that data directory
- **THEN** the server starts listening, its standard error contains `<b>.md`, `GET /api/v1/boards/alpha/cards` lists exactly `<a>`, and `<b>`'s file still holds exactly `oops`

#### Scenario: The board stays usable
- **GIVEN** the server was started with `<b>`'s file on `alpha` holding `oops`, and card `<a>` on `alpha` is in `inbox`
- **WHEN** a client moves `<a>` to `propose`, edits its title, and creates a card on `alpha`
- **THEN** the move and the edit answer 200 and the create answers 201

#### Scenario: Unknown lane in a card file
- **GIVEN** the server is stopped, and the `lane` line of card `<b>`'s file on `alpha` is changed to `lane: done`
- **WHEN** the server is started and a client sends `GET /api/v1/boards/alpha/card-problems`
- **THEN** the server starts and `problems` holds an entry with `card` `"<b>"` whose `error` contains `lane`

#### Scenario: File whose name is not a card id
- **GIVEN** the server is stopped, and a person writes a file `boards/alpha/cards/notes.md` with the text `Ideas`
- **WHEN** the server is started and a client sends `GET /api/v1/boards/alpha/card-problems`
- **THEN** the server starts, `problems` holds an entry with `card` `null` and `file` `"boards/alpha/cards/notes.md"`, and the file still holds exactly `Ideas`

### Requirement: Card file problems
`GET /api/v1/boards/<board>/card-problems` SHALL answer 200 with `{"problems": [...]}`: one entry for each card file of that board that is unavailable or whose hand edit cannot be taken up, ordered by file name. Each entry SHALL have exactly `card` (the id the file name gives, or `null`), `file` (its path in the data directory, with `/`) and `error` (a non-empty single line). An unknown board SHALL answer 404.

#### Scenario: No problems
- **GIVEN** board `alpha` has two cards with valid files
- **WHEN** a client sends `GET /api/v1/boards/alpha/card-problems`
- **THEN** the response status is 200 and the body is `{"problems": []}`

#### Scenario: Entry for a corrupt file
- **GIVEN** the server was started with `<b>`'s file on `alpha` holding `oops`
- **WHEN** a client sends `GET /api/v1/boards/alpha/card-problems`
- **THEN** the response status is 200 and `problems` is one object with exactly the keys `card`, `file` and `error`, `card` `"<b>"`, `file` `"boards/alpha/cards/<b>.md"`, and `error` a non-empty string without a line break

#### Scenario: Problems stay on their board
- **GIVEN** the server was started with `<b>`'s file on `alpha` holding `oops`, and board `beta` has only valid card files
- **WHEN** a client sends `GET /api/v1/boards/beta/card-problems`
- **THEN** the body is `{"problems": []}`

#### Scenario: Problems of an unknown board
- **WHEN** a client sends `GET /api/v1/boards/nosuch/card-problems` and no board `nosuch` exists
- **THEN** the response status is 404 with a JSON `error` body

### Requirement: Hand edits are taken up
When the file of a card the server holds changes on disk and is a valid card file whose own fields pass the rules of an edit, the server SHALL take the file's own fields as the card's new values, as an edit by the actor `hand-edit`: within 3 seconds of the change, or at the next read (`GET` of that card), edit or move of it if that comes first. The server SHALL then write the file with the new revision.

#### Scenario: Title changed in an editor
- **GIVEN** the server is running and card `<id>` on `alpha` has title `Old`, revision 1 and `lane_revision` 1
- **WHEN** a person replaces the line `title: Old` in its file with `title: Fixed by hand` and saves, and no client sends a request for 3 seconds
- **THEN** after those 3 seconds `GET /api/v1/boards/alpha/cards` shows the card with `title` `"Fixed by hand"`, `revision` 2 and `lane_revision` 1

#### Scenario: Body changed and read at once
- **GIVEN** the server is running and card `<id>` on `alpha` has body `First draft` at revision 1
- **WHEN** a person replaces the body in its file with `Written by hand.` and saves, and a client at once sends `GET /api/v1/boards/alpha/cards/<id>`
- **THEN** the response has `body` `"Written by hand."` and `revision` 2

#### Scenario: File written with the new revision
- **GIVEN** the server is running and card `<id>` on `alpha` at revision 1 has title `Old`
- **WHEN** a person changes its title to `New` in the file and saves, and a client then reads the card
- **THEN** the file's frontmatter has `title: New`, `revision: 2` and `updated` equal to the card's `updated`

#### Scenario: Optional field cleared by removing its line
- **GIVEN** the server is running and card `<id>` on `alpha` has `goal` `"g2"`
- **WHEN** a person deletes the line `goal: g2` from its file and saves, and a client then reads the card
- **THEN** the card's `goal` is `null` and its revision is one higher than before

### Requirement: A hand edit is taken up once the file has settled
A changed card file SHALL be taken up, or counted as a problem, only when it did not change while it was read and its content has been unchanged for at least half a second. A file that has gone missing SHALL count as a problem only once it has stayed missing for half a second. A request that touches a card whose file has not settled SHALL wait for it, at most 2 seconds, and SHALL then use the card as the server last held it. The bound of "Hand edits are taken up" SHALL still hold.

#### Scenario: A save in two steps
- **GIVEN** the server is running, card `<id>` on `alpha` has title `Old` at revision 1, and a client reads `GET /api/v1/boards/alpha/cards` and `GET /api/v1/boards/alpha/card-problems` every 100 ms
- **WHEN** a person truncates the card's file to zero bytes and, 0.3 seconds later, writes it in full with `title: New`
- **THEN** from the truncation until 3 seconds after the full write, no card problems answer lists `<id>` and every card list shows `<id>` with `title` `"Old"` or `"New"`
- **AND** 3 seconds after the full write the card has `title` `"New"` and revision 2

#### Scenario: Two saves close together
- **GIVEN** the server is running, card `<id>` on `alpha` has title `Old` at revision 1, and a subscriber is connected to the stream
- **WHEN** a person saves the card's file with `title: A` and, 50 ms later, with `title: B`
- **THEN** within 3 seconds of the second save the card has `title` `"B"` and revision 2, and the subscriber has received exactly one `card.updated` event for that card

### Requirement: Fields a hand edit cannot change
In a hand edit, the values the file holds for `id`, `board`, `lane`, `previous_lane`, `revision`, `lane_revision`, `created`, `updated` and `lane_entered`, or their absence, SHALL be ignored: the card SHALL keep its own values, and the server SHALL write them back into the file. When the hand edit changes nothing else, writing them back SHALL NOT raise the revision or emit an event.

#### Scenario: Lane changed by hand
- **GIVEN** the server is running and card `<id>` on `alpha` is in `inbox` at revision 1 with title `Old`
- **WHEN** a person changes `lane: inbox` to `lane: verify` and `title: Old` to `title: New` in its file and saves, and a client then reads the card
- **THEN** the card has `lane` `"inbox"`, `title` `"New"` and `revision` 2, and the file's frontmatter has `lane: inbox`

#### Scenario: Previous lane changed by hand
- **GIVEN** the server is running and card `<id>` on `alpha`, moved from `inbox` to `propose`, is at revision 2 with title `Old` and `previous_lane` `inbox`
- **WHEN** a person changes `previous_lane: inbox` to `previous_lane: verify` and `title: Old` to `title: New` in its file and saves, and a client then reads the card
- **THEN** the card has `previous_lane` `"inbox"`, `title` `"New"` and `revision` 3, and the file's frontmatter has `previous_lane: inbox`

#### Scenario: Previous lane added by hand
- **GIVEN** the server is running and card `<id>` on `alpha`, never moved, is at revision 1 with `previous_lane` `null`, and a subscriber is connected to the stream
- **WHEN** a person adds the line `previous_lane: verify` to its file, changing nothing else, and saves
- **THEN** within 3 seconds the file's frontmatter has no key `previous_lane` again
- **AND** a client reading the card gets `previous_lane` `null` and `revision` 1, and the subscriber receives no event for that card within 5 seconds of the save

#### Scenario: Old revision saved by an editor
- **GIVEN** the server is running and card `<id>` on `alpha` is at revision 3, and a subscriber is connected to the stream
- **WHEN** a person changes `revision: 3` to `revision: 1` in its file, changing nothing else, and saves
- **THEN** within 3 seconds the file's frontmatter has `revision: 3` again
- **AND** a client reading the card gets `revision` 3, and the subscriber receives no event for that card within 5 seconds of the save

#### Scenario: Lane entry time changed by hand
- **GIVEN** the server is running, card `<id>` on `alpha` with title `Old` was moved to `approve`, answering with `updated` `U`, and then edited through the API one second later, so its file holds `lane_entered` equal to `U`
- **WHEN** a person changes that `lane_entered` line to a time 3 days earlier and `title: Old` to `title: New` in its file and saves, and a client then reads the card and sends `GET /api/v1/overview`
- **THEN** the card has `title` `"New"`, the overview's entry for it has `lane_entered` `U`, and the file's frontmatter has `lane_entered` equal to `U`

### Requirement: Hand edit that changes no card value
When a held card's file changes but neither the card's values nor the values "Fields a hand edit cannot change" names differ from the server's, the server SHALL NOT write the file, raise the revision or emit an event, and SHALL count the file as it now is as what it last read.

#### Scenario: Only a property added
- **GIVEN** the server is running, card `<id>` on `alpha` is at revision 1, and a subscriber is connected to the stream
- **WHEN** a person adds the line `colour: red` to its file and saves
- **THEN** 5 seconds later the file is byte-for-byte as the person left it, the card is at revision 1, and the subscriber has received no event for that card

#### Scenario: Only quoting changed
- **GIVEN** the server is running and card `<id>` on `alpha` with title `Old` is at revision 1
- **WHEN** a person replaces the line `title: Old` with `title: "Old"` and saves, and then a client moves the card to `propose`
- **THEN** the move answers 200 with `revision` 2

### Requirement: Writes after a hand edit
Once a hand edit is taken up, an edit or a move naming the revision before it SHALL be refused as stale (409 with the current card), and a move without a revision SHALL apply to the card as the hand edit left it.

#### Scenario: Stale edit after a hand edit
- **GIVEN** the server is running, a client read card `<id>` on `alpha` at revision 1, and a person then changed its body in the file to `By hand.` and saved
- **WHEN** the client sends `PATCH /api/v1/boards/alpha/cards/<id>` with `{"revision": 1, "actor": "owner", "title": "X"}`
- **THEN** the response status is 409, its `card` has `revision` 2 and `body` `"By hand."`, and the file's body is still `By hand.`

#### Scenario: Move after a hand edit
- **GIVEN** the server is running, card `<id>` on `alpha` is in `inbox` at revision 1, and a person changed its body in the file to `By hand.` and saved
- **WHEN** a client moves the card to `propose` without a revision
- **THEN** the response status is 200 with `lane` `"propose"` and `revision` 3, and the file's frontmatter has `lane: propose` and its body is `By hand.`

#### Scenario: Move with the old revision after a hand edit
- **GIVEN** the server is running, card `<id>` on `alpha` is in `inbox` at revision 1, and a person changed its title in the file and saved
- **WHEN** a client sends `POST /api/v1/boards/alpha/cards/<id>/move` with `{"lane": "propose", "actor": "owner", "revision": 1}`
- **THEN** the response status is 409 with a `card` at `revision` 2 in `inbox`

### Requirement: Taking up is not part of the request
A hand edit taken up at a request SHALL be taken up before that request is judged, and SHALL stay taken up when the request is refused. The rules that a refused request writes nothing and emits no event SHALL apply to the request's own change only.

#### Scenario: Refused edit after a hand edit
- **GIVEN** the server is running, a subscriber is connected, and card `<id>` on `alpha` at revision 1 has just had its body changed in the file to `By hand.` by a person
- **WHEN** a client at once sends `PATCH /api/v1/boards/alpha/cards/<id>` with `{"revision": 2, "actor": "owner", "impact": 9}`
- **THEN** the response status is 400
- **AND** the card is at revision 2 with body `"By hand."`, and the subscriber has received exactly one event for that card, a `card.updated` with actor `"hand-edit"`

### Requirement: Invalid hand edit keeps the held card
When a held card's file is missing, unreadable, not a valid card file, or holds own fields that break the rules of an edit, the server SHALL go on answering reads with the card as it last held it, SHALL list the file in its board's card file problems, and SHALL take the file up as soon as it is a valid hand edit again.

#### Scenario: File broken while the server runs
- **GIVEN** the server is running and card `<id>` on `alpha`, created with `impact` 2, has title `Old`
- **WHEN** a person replaces the line `impact: 2` in its file with `impact: 9` and saves, and 3 seconds later a client reads the card list and the card problems
- **THEN** the list shows `<id>` with `title` `"Old"` and `impact` 2, and `problems` holds an entry with `card` `"<id>"`

#### Scenario: File fixed while the server runs
- **GIVEN** the server is running and card `<id>` on `alpha` has an entry in its card file problems because a person set `impact: 9` in its file
- **WHEN** the person changes it to `impact: 3` and saves, and 3 seconds later a client reads the card and the card problems
- **THEN** the card has `impact` 3, and `problems` holds no entry for `<id>`

### Requirement: Files the server does not hold
A card file that appears while the server runs for an id the server does not hold, or the file of a card that was unavailable at start, SHALL be read only at the next start: until then the server SHALL NOT list it as a card or take it up, and the card file problems SHALL keep the entry found at start.

#### Scenario: Card file made by hand while the server runs
- **GIVEN** the server is running, and a person copies card `<a>`'s file on `alpha` to `boards/alpha/cards/task-9000.md`, changing its `id` line to `id: task-9000`
- **WHEN** 5 seconds pass and a client reads `GET /api/v1/boards/alpha/cards`
- **THEN** the list has no card `task-9000`
- **AND** after the server is stopped and started again, the list has `task-9000`

#### Scenario: Unavailable file fixed while the server runs
- **GIVEN** the server was started with `<b>`'s file on `alpha` holding `oops`, and a person then writes a valid card file for `<b>` in its place
- **WHEN** 5 seconds pass and a client sends `GET /api/v1/boards/alpha/cards/<b>`
- **THEN** the response status is 409
- **AND** after the server is stopped and started again, the same request answers 200

## MODIFIED Requirements

### Requirement: File format
A card file SHALL be a line `---`, YAML frontmatter, a line `---`, then the card's Markdown body. The frontmatter SHALL hold `id`, `board`, `title`, `lane`, `revision`, `lane_revision`, `created` and `updated`, plus each optional field that is set (`depends_on` only when not empty) and `previous_lane` when set, and no other keys but those kept from the file. `revision`, `lane_revision`, `impact` and `urgency` SHALL be integers, `ai_budget_usd` a number, timestamps strings in the `cards` form.

#### Scenario: File matches the created card
- **WHEN** a client creates a card on `alpha` with `{"title": "Fix the login page", "actor": "owner", "goal": "g2", "urgency": 3, "body": "The button does nothing."}`
- **THEN** the file `boards/alpha/cards/<id>.md` parses as frontmatter with exactly the keys `id`, `board`, `title`, `lane`, `revision`, `lane_revision`, `created`, `updated`, `goal` and `urgency`
- **AND** each value equals the same field in the create response
- **AND** the text after the closing `---`, with leading and trailing whitespace removed, is `The button does nothing.`

#### Scenario: Unset fields are absent
- **WHEN** a client creates a card on `alpha` with only `title` and `actor`
- **THEN** its file's frontmatter has exactly the keys `id`, `board`, `title`, `lane`, `revision`, `lane_revision`, `created` and `updated`

#### Scenario: Budget is a number in the file
- **WHEN** a client creates a card on `alpha` with `"ai_budget_usd": 2.5`
- **THEN** its file's frontmatter value for `ai_budget_usd` parses as the number 2.5, not a string

#### Scenario: File after a move
- **GIVEN** a card `<id>` on `alpha` created with only `title` and `actor`
- **WHEN** a client moves it to `verify`
- **THEN** its file's frontmatter has exactly the keys `id`, `board`, `title`, `lane`, `revision`, `lane_revision`, `previous_lane`, `created` and `updated`, with `lane` `verify` and `previous_lane` `inbox`

#### Scenario: File after a move keeps a kept key
- **GIVEN** a card `<id>` on `alpha` created with only `title` and `actor`, to whose file a person added the line `colour: red`
- **WHEN** a client moves it to `verify`
- **THEN** its file's frontmatter has exactly the keys `id`, `board`, `title`, `lane`, `revision`, `lane_revision`, `previous_lane`, `created`, `updated` and `colour`

### Requirement: Obsidian-compatible properties
The keys the server writes of its own in card and board frontmatter SHALL be valid Obsidian properties: a flat mapping whose values are each a string, a number or a list of strings, with no nested mappings. A list SHALL be written as a YAML block sequence, one `- <item>` line per item. None of them SHALL be `tags`, `aliases` or `cssclasses`, which Obsidian reserves. Keys kept from a card file are written as the person wrote them.

#### Scenario: Flat properties with a block list
- **GIVEN** card `<a>` exists on `alpha`
- **WHEN** a client creates a card on `alpha` with `"depends_on": ["<a>"]`
- **THEN** its file's frontmatter has a line `depends_on:` followed by a line `- <a>` (optionally indented)
- **AND** every frontmatter value is a string, a number or a list of strings

#### Scenario: No reserved keys
- **WHEN** a client creates board `alpha` and a card on it with every optional field set
- **THEN** neither `boards/alpha/board.md` nor the card's file has a frontmatter key `tags`, `aliases` or `cssclasses`

#### Scenario: Reserved key kept as written
- **GIVEN** card `<id>` on `alpha` is in `inbox`, and a person added to its file the lines `tags:` and `  - kaban` after the `updated` line and saved
- **WHEN** a client moves the card to `propose`
- **THEN** the file's frontmatter still has the line `tags:` directly followed by the line `  - kaban`, and the response has no key `tags`

### Requirement: Hand-edited file is not overwritten
When a card's file on disk differs from what the server last read or wrote for it and is not a valid hand edit (see "Hand edits are taken up"), a move or an edit of that card, including one that would change nothing, SHALL be refused with 409 and the JSON error body, SHALL leave the file byte-for-byte unchanged, and SHALL emit no event.

#### Scenario: Edit after a hand edit
- **GIVEN** the server is running, card `<id>` on `alpha`, created with `impact` 2, is at revision 1, and a person then replaces the line `impact: 2` in the card file with `impact: 9`
- **WHEN** a client sends `PATCH /api/v1/boards/alpha/cards/<id>` with `{"revision": 1, "actor": "owner", "title": "X"}`
- **THEN** the response status is 409 with a JSON `error` body
- **AND** the card file still holds the person's change and no event is emitted

#### Scenario: Move after a hand edit
- **GIVEN** the server is running, card `<id>` on `alpha` is in `inbox`, and a person then deletes the card file's `title` line
- **WHEN** a client moves the card to `propose`
- **THEN** the response status is 409
- **AND** the card file still holds the person's change and no event is emitted

#### Scenario: Move to the same lane after a hand edit
- **GIVEN** the server is running, card `<id>` on `alpha` is in `inbox`, and a person then deletes the card file's `title` line
- **WHEN** a client moves the card to `inbox`
- **THEN** the response status is 409 with a JSON `error` body
- **AND** the card file still holds the person's change and no event is emitted

#### Scenario: Edit that changes nothing after a hand edit
- **GIVEN** the server is running, card `<id>` on `alpha` is at revision 1, and a person then replaces the card file's whole content with the text `oops`
- **WHEN** a client sends `PATCH /api/v1/boards/alpha/cards/<id>` with `revision` 1, an `actor`, and values that all equal the card's current ones
- **THEN** the response status is 409 with a JSON `error` body
- **AND** the card file still holds the person's change and no event is emitted

### Requirement: Files without a lane entry time
A card file without `lane_entered` SHALL be read as having entered its lane at its `updated`. A card file whose `lane_entered` is not a timestamp string in the `cards` spec's form SHALL count as an invalid card file. The server SHALL NOT rewrite a file because of this key until the card is next changed.

#### Scenario: Old card file
- **GIVEN** the server is stopped and a card file of board `alpha`, which has the default workflow, has `lane: approve`, `revision: 3`, `lane_revision: 2`, `updated` 1 day before now, and no `lane_entered` key
- **WHEN** the server is started and a client sends `GET /api/v1/overview`
- **THEN** the card's entry in group `waiting-on-me` has `lane_entered` equal to the file's `updated`, and the file is byte-for-byte unchanged

#### Scenario: Lane entry time read from the file
- **GIVEN** the server is stopped and a card file of board `alpha` in `approve` has been edited to add `lane_entered` 3 days before now, after its `updated` line
- **WHEN** the server is started and a client sends `GET /api/v1/overview`
- **THEN** the card's entry has that `lane_entered`, and the file is byte-for-byte unchanged

#### Scenario: Lane entry time that is not a timestamp
- **GIVEN** the server is stopped and a card file of board `alpha` has been edited to add the line `lane_entered: soon`
- **WHEN** the server is started on that data directory, and a client sends `GET /api/v1/boards/alpha/card-problems` and `GET /api/v1/overview`
- **THEN** the server starts listening, its standard error names that card file, `problems` holds an entry for that card, no group of the overview holds it, and every file in the data directory is byte-for-byte unchanged
