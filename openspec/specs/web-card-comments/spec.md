# web-card-comments Specification

## Purpose

Lets the owner read a card's comments in the web card panel, add a comment, answer an open question, and send the card back to the lane it came from in the same step. In the scenarios, "the panel" is the card panel of `web-card-panel`; `<a>` and `<b>` are cards of the board shown; board `alpha` has the default workflow and board `build` was created with the `factory` example, as in `web-board-workflow`; the live connection is up unless a scenario says otherwise; "the section `Comments`" is the region named `Comments` of "Comments in order"; and "the API answers the next ..." means the checker intercepts that request, as in the other web specs.

## Requirements

### Requirement: Comments are read with the card
Opening the panel SHALL send `GET /api/v1/boards/<key>/cards/<id>/comments` as well as the card read. Until it answers, the panel SHALL show a section `Comments` holding text containing `Loading comments`.

#### Scenario: Comments read on opening
- **GIVEN** card `<a>` on `alpha` has one comment
- **WHEN** the user opens the panel for `<a>`
- **THEN** the API receives `GET /api/v1/boards/alpha/cards/<a>/comments` from the page

#### Scenario: Slow comments read
- **GIVEN** the API takes 3 seconds to answer the next `GET /api/v1/boards/alpha/cards/<a>/comments`
- **WHEN** the user opens the panel for `<a>`
- **THEN** within 0.5 seconds of the card read's answer, the dialog shows `Title` with `<a>`'s title and a section `Comments` containing `Loading comments`

### Requirement: Comments in order
After the card's fields the panel SHALL show a region named `Comments`, with that heading, holding a list named `Comments on <id>` with one item per comment, oldest first. Each item SHALL show the comment's id, author and text, `Question` for a question, `Answer to <question id>` for an answer, and its time as a `time` element whose `datetime` is the API's `created`. Without comments the region SHALL show `No comments yet` and no item.

#### Scenario: Three comments in order
- **GIVEN** card `<a>` on `alpha` has, through the API, the comment `c1` with text `Started` by `agent:writer`, the question `c2` with text `Which store?` by `agent:writer` and the answer `c3` to `c2` with text `Files` by `owner`
- **WHEN** the user opens the panel for `<a>`
- **THEN** the list `Comments on <a>` in the region `Comments` has three items, in order: one with `c1`, `agent:writer` and `Started`; one with `c2`, `Question` and `Which store?`; one with `c3`, `owner`, `Answer to c2` and `Files`
- **AND** each item holds a `time` element whose `datetime` attribute is exactly the API's `created` of that comment

#### Scenario: No comments
- **GIVEN** card `<a>` on `alpha` has no comments
- **WHEN** the user opens the panel for `<a>`
- **THEN** the region `Comments` shows `No comments yet` and holds no list item

### Requirement: Names in the comments list isolated for text direction
In the comments list, a comment's author and the `Answer to <question id>` text SHALL be isolated for text direction, as "Names isolated for text direction" in `web-board-view` says of names that come from the server.

#### Scenario: Author isolated in the list
- **GIVEN** card `<a>` on `alpha` has, through the API, the comment `c1` with text `Started` by an actor whose name is the code point U+202E (RIGHT-TO-LEFT OVERRIDE) followed by `agent`
- **WHEN** the user opens the panel for `<a>`
- **THEN** inside the item for `c1`, the element whose text is exactly that name is a `bdi` element or has a computed `unicode-bidi` of `isolate` or `isolate-override`
- **AND** the text content of that item has that name before `Started`

### Requirement: Comment text is plain text
A comment's text SHALL be shown exactly as the API returns it, line breaks kept, as plain text. Markdown and markup in it SHALL NOT be rendered or interpreted.

#### Scenario: Markup in a comment
- **GIVEN** card `<a>` on `alpha` has a comment with the text `**Bold** <img src="/y.png">` followed by a line feed and `[link](http://example.com)`
- **WHEN** the user opens the panel for `<a>`
- **THEN** the comment shows `**Bold** <img src="/y.png">` and `[link](http://example.com)` on two lines, the dialog contains no image and no link, and the page requests no `/y.png`

### Requirement: Open questions in the panel
Each question without an answer SHALL show the text `Open question` and a control named `Answer <question id>`. A question that has an answer SHALL show neither.

#### Scenario: One open, one answered
- **GIVEN** card `<a>` on `alpha` has the questions `c1` and `c2`, and `c1` has the answer `c3`
- **WHEN** the user opens the panel for `<a>`
- **THEN** the item for `c2` shows `Open question` and a control `Answer c2`, and the item for `c1` shows neither, and no control `Answer c1` exists

### Requirement: Comments read fails
When the comments read gets no usable answer (as defined for moves in `web-card-moves`), the section `Comments` SHALL show `Could not reach the Kaban server`; when it is refused with another status, the API's `error` text. In both cases it SHALL show a control `Retry comments` that reads them again, and the card's fields SHALL stay shown.

#### Scenario: Comments unreachable
- **GIVEN** the API refuses connections for the next `GET /api/v1/boards/alpha/cards/<a>/comments` only
- **WHEN** the user opens the panel for `<a>`
- **THEN** the section `Comments` shows `Could not reach the Kaban server` and a control `Retry comments`, and the dialog shows `Title` with `<a>`'s title

#### Scenario: Comments read refused
- **GIVEN** the API answers the next `GET /api/v1/boards/alpha/cards/<a>/comments` with 500 and `{"error": "comments unreadable"}`
- **WHEN** the user opens the panel for `<a>`
- **THEN** the section `Comments` shows `comments unreadable` and a control `Retry comments`, and the dialog shows `Title` with `<a>`'s title

#### Scenario: Retry comments
- **GIVEN** the section `Comments` for `<a>` shows `Retry comments`, `<a>` has one comment with text `Started`, and the API now answers normally
- **WHEN** the user activates `Retry comments`
- **THEN** the API receives another `GET /api/v1/boards/alpha/cards/<a>/comments` and the section lists the comment `Started`

### Requirement: Add a comment
The section SHALL have a multi-line field `New comment` and a control `Add comment`. Activating `Add comment`, or Command or Control with Enter in `New comment`, SHALL send one `POST /api/v1/boards/<key>/cards/<id>/comments` with `{"actor": "owner", "text": <the field as typed>}`. Enter alone SHALL start a new line.

#### Scenario: The owner adds a comment
- **GIVEN** the panel for `<a>` on `alpha` has loaded with its comments
- **WHEN** the user types `Looks fine`, presses Enter, types `Go on` into `New comment` and activates `Add comment`
- **THEN** the API receives exactly one `POST /api/v1/boards/alpha/cards/<a>/comments` with body `{"actor": "owner", "text": "Looks fine\nGo on"}` (key order aside)

#### Scenario: Command with Enter adds the comment
- **GIVEN** the panel for `<a>` on `alpha` has loaded with its comments
- **WHEN** the user types `Hi` into `New comment` and presses Command (the Meta key) with Enter
- **THEN** the API receives exactly one `POST /api/v1/boards/alpha/cards/<a>/comments` with body `{"actor": "owner", "text": "Hi"}` (key order aside)

### Requirement: Comment added
On a 201 answer, the panel SHALL empty `New comment`, show the new comment at the end of the list, and add an entry containing the card's id and `comment added` to the page's status region. The card's fields and any unsaved changes in them SHALL stay as they were.

#### Scenario: Comment shown after adding
- **GIVEN** the panel for `<a>` has loaded and the user replaced `Goal` with `g2` without saving
- **WHEN** the user adds the comment `Looks fine` and the API answers 201
- **THEN** `New comment` is empty, the last item in `Comments` shows `Looks fine` and `owner`, `Goal` holds `g2`, and `Unsaved changes` is still shown
- **AND** the status region holds an entry containing `<a>` and `comment added`

### Requirement: Checks before sending a comment
Before sending a comment or an answer, the panel SHALL check its text, and on a failure send nothing and show the message as "Problems at the field" in `web-card-panel` says: not blank (`Write something first.`), no control character but tab and line breaks (`Contains a control character, which cannot be sent.`), no broken character (`Contains a broken character, which cannot be sent.`), and a request of at most 1,048,576 bytes (`Too long to send: a comment can be at most 1 MB.`).

#### Scenario: Blank comment
- **GIVEN** the panel for `<a>` has loaded
- **WHEN** the user types three spaces into `New comment` and activates `Add comment`
- **THEN** `New comment` is exposed as invalid with `Write something first.` in its accessible description, it has keyboard focus, and the API receives no `POST` to the card's comments

#### Scenario: Control character in a comment
- **GIVEN** the panel for `<a>` has loaded
- **WHEN** the user pastes `Ring` followed by U+0007 into `New comment` and activates `Add comment`
- **THEN** `New comment` shows `Contains a control character, which cannot be sent.` and the API receives no `POST` to the card's comments

#### Scenario: Broken character in a comment
- **GIVEN** the panel for `<a>` has loaded
- **WHEN** the value of `New comment` becomes `a`, an unpaired U+D800 and `b`, set as one input event as a paste would, and the user activates `Add comment`
- **THEN** `New comment` shows `Contains a broken character, which cannot be sent.` and the API receives no `POST` to the card's comments

#### Scenario: Comment over the limit
- **GIVEN** the panel for `<a>` has loaded
- **WHEN** the user pastes 1,100,000 characters `a` into `New comment` and activates `Add comment`
- **THEN** `New comment` shows `Too long to send: a comment can be at most 1 MB.` and the API receives no `POST` to the card's comments

### Requirement: While a comment is sent
While a comment or an answer waits for its answer, its send control SHALL be disabled and read `Sending`, its field SHALL NOT accept changes, and no second request SHALL be sent for it.

#### Scenario: Slow comment
- **GIVEN** the API takes 3 seconds to answer the next `POST /api/v1/boards/alpha/cards/<a>/comments`, and the user typed `Hi` into `New comment`
- **WHEN** the user activates `Add comment` and at once presses Control with Enter and types `x`
- **THEN** until the answer, `Add comment` is disabled and reads `Sending`, `New comment` does not contain the typed `x`, and the API receives exactly one `POST` to the card's comments

### Requirement: Comment refused or unanswered
When a comment or an answer is refused, the panel SHALL keep the text as typed, show the API's `error` text, or for 404 text containing `no longer exists` with its send control disabled, and read the card's comments again. When it gets no usable answer (as "Save without an answer" in `web-card-panel` defines it, 10 seconds included), the panel SHALL show `Could not reach the Kaban server`, keep the text, and let the user send again.

#### Scenario: Comment refused
- **GIVEN** the API answers the next `POST /api/v1/boards/alpha/cards/<a>/comments` with 409 and `{"error": "the card holds 500 comments"}`, and the user typed `One more` into `New comment`
- **WHEN** the user activates `Add comment`
- **THEN** the dialog shows `the card holds 500 comments` and `New comment` holds `One more`
- **AND** the API then receives `GET /api/v1/boards/alpha/cards/<a>/comments` from the page

#### Scenario: Comment on a card that is gone
- **GIVEN** the API answers the next `POST /api/v1/boards/alpha/cards/<a>/comments` with 404 and `{"error": "card not found"}`, and the user typed `Hi` into `New comment`
- **WHEN** the user activates `Add comment`
- **THEN** the dialog shows text containing `no longer exists`, `New comment` holds `Hi`, and `Add comment` is disabled

#### Scenario: Comment without an answer
- **GIVEN** the API refuses connections for the next `POST /api/v1/boards/alpha/cards/<a>/comments`, and the user typed `Hi` into `New comment`
- **WHEN** the user activates `Add comment`
- **THEN** the dialog shows `Could not reach the Kaban server`, `New comment` holds `Hi`, and `Add comment` is enabled

#### Scenario: No answer to a comment within 10 seconds
- **GIVEN** the API holds the next `POST /api/v1/boards/alpha/cards/<a>/comments` without answering, and the user typed `Hi` into `New comment`
- **WHEN** the user activates `Add comment`
- **THEN** no later than 11 seconds after that, the dialog shows `Could not reach the Kaban server`, `New comment` holds `Hi`, and `Add comment` is enabled

### Requirement: Answer a question
Activating `Answer <question id>` SHALL show a multi-line field `Answer to <question id>` with the controls `Send answer` and `Cancel`. `Send answer`, or Command or Control with Enter in the field, SHALL send one `POST` to the card's comments with `{"actor": "owner", "kind": "answer", "answers": <question id>, "text": <as typed>}`. Enter alone in the field SHALL start a new line. `Cancel` SHALL remove the field and its text.

#### Scenario: The owner answers
- **GIVEN** card `<a>` on `alpha` has the open question `c1`, and its panel has loaded
- **WHEN** the user activates `Answer c1`, types `Use files.` into `Answer to c1` and activates `Send answer`
- **THEN** the API receives exactly one `POST /api/v1/boards/alpha/cards/<a>/comments` with body `{"actor": "owner", "kind": "answer", "answers": "c1", "text": "Use files."}` (key order aside)

#### Scenario: Cancel an answer
- **GIVEN** the user activated `Answer c1` in the panel for `<a>` and typed `Maybe`
- **WHEN** the user activates `Cancel`
- **THEN** no field `Answer to c1` is shown, the control `Answer c1` is shown, and the API received no `POST` to the card's comments

#### Scenario: Enter in the answer field
- **GIVEN** card `<a>` on `alpha` has the open question `c1`, and its panel has loaded
- **WHEN** the user activates `Answer c1`, types `Use`, presses Enter, types `files.` into `Answer to c1` and activates `Send answer`
- **THEN** the API receives exactly one `POST /api/v1/boards/alpha/cards/<a>/comments` with body `{"actor": "owner", "kind": "answer", "answers": "c1", "text": "Use\nfiles."}` (key order aside)

### Requirement: Focus in the answer field
Opening an answer field SHALL move keyboard focus into it. `Cancel` SHALL put focus on `Answer <question id>`. When the field closes because its answer was saved, focus SHALL move to `New comment`, and when a gate confirmation started by that answer closes, focus SHALL return to `New comment`.

#### Scenario: The answer field takes focus
- **GIVEN** card `<a>` on `alpha` has the open question `c1`, and its panel has loaded
- **WHEN** the user activates `Answer c1`
- **THEN** `Answer to c1` has keyboard focus

#### Scenario: Focus after Cancel
- **GIVEN** the user activated `Answer c1` in the panel for `<a>` and typed `Maybe`
- **WHEN** the user activates `Cancel`
- **THEN** `Answer c1` has keyboard focus

#### Scenario: Focus after the answer is saved
- **GIVEN** card `<a>` on `alpha` has the open question `c1`, and the user typed `Yes` into `Answer to c1` in its panel
- **WHEN** the user activates `Send answer` and the API answers 201
- **THEN** no field `Answer to c1` is shown and `New comment` has keyboard focus

### Requirement: Answered
On a 201 answer to an answer, the panel SHALL remove the answer field, show the answer at the end of the list, stop showing `Open question` and `Answer <question id>` for that question, and add an entry containing the card's id and `answered` to the status region.

#### Scenario: Question no longer open
- **GIVEN** the user sent an answer to `c1` from the panel for `<a>`
- **WHEN** the API answers 201
- **THEN** no field `Answer to c1` is shown, the item for `c1` shows no `Open question`, the last item shows `Answer to c1`, and the status region holds an entry containing `<a>` and `answered`

### Requirement: Send back offered with the answer
When the card is in a lane of kind `gate`, its `previous_lane` is set, and the page offers that lane as a move for the card (`web-board-workflow`), the answer field SHALL also have a control `Send answer and send back to <lane name>`, named by the previous lane's name. Otherwise it SHALL NOT.

#### Scenario: Needs input on the factory board
- **GIVEN** card `<a>` on `build` was moved through the API to `propose` by `owner` and to `needs-input` by `dispatcher`, and has the open question `c1`
- **WHEN** the user opens the panel for `<a>` and activates `Answer c1`
- **THEN** the dialog shows a control `Send answer and send back to Propose`

#### Scenario: Not offered outside a gate lane
- **GIVEN** card `<a>` on `alpha` was moved through the API to `propose` and then to `implement`, and has the open question `c1`
- **WHEN** the user opens the panel for `<a>` and activates `Answer c1`
- **THEN** the dialog shows `Send answer` and no control whose name starts with `Send answer and send back`

#### Scenario: Not offered when the workflow does not allow the move
- **GIVEN** board `build3` was created with the `factory` example in which `actors` is `{"owner": ["desk"], "dispatcher": ["dispatcher"]}`, and card `<a>` on it was moved through the API to `propose` by `desk` and to `needs-input` by `dispatcher`, and has the open question `c1`
- **WHEN** the user opens the panel for `<a>` on `/boards/build3` and activates `Answer c1`
- **THEN** the dialog shows `Send answer` and no control whose name starts with `Send answer and send back`

### Requirement: Answer, then send back
`Send answer and send back to <lane name>` SHALL first send the answer as `Send answer` does and, only after its 201 answer, move the card to its previous lane as the panel's move control does, with the same gate confirmation and the body `{"lane": <previous lane>, "actor": "owner", "revision": <revision the panel last read>}`. Cancelling that confirmation SHALL send no move and leave the panel open as it was, with the answer saved and listed and the card in its lane.

#### Scenario: Answer and back to Propose
- **GIVEN** card `<a>` on `build` is in `needs-input` at revision 3, with `previous_lane` `propose` and the open question `c1`, and its panel has loaded
- **WHEN** the user activates `Answer c1`, types `Use files.` and activates `Send answer and send back to Propose`
- **THEN** the API receives the `POST` of the answer and, after its 201 answer, one `POST /api/v1/boards/build/cards/<a>/move` with body `{"lane": "propose", "actor": "owner", "revision": 3}` (key order aside)
- **AND** after the move's 200 answer, the dialog is still shown, `Lane` shows `Propose`, the last comment shows `Answer to c1`, and on the board `<a>` is in `Propose`

#### Scenario: Confirmation after the answer
- **GIVEN** card `<a>` on `alpha` was moved through the API to `propose` and then to `approve`, and has the open question `c1`, and its panel has loaded
- **WHEN** the user answers `c1` with `Send answer and send back to Propose` and the answer is answered 201
- **THEN** the page shows the confirmation containing `<a>`, `Approve` and `Propose` with the controls `Send back` and `Cancel`, and the API has received no move request
- **AND** when the user activates `Cancel`, the confirmation is gone, the API receives no move request, the dialog is still shown with `Lane` showing `Approve`, the last item shows `Answer to c1`, the item for `c1` shows no `Open question`, no field `Answer to c1` is shown, `New comment` has keyboard focus, and on the board `<a>` is in `Approve`

### Requirement: Answer kept when the move fails
When the answer was saved and the move that follows is refused or gets no usable answer, the panel SHALL keep the answer listed and the question answered, and SHALL handle the move as a failed move from the panel (`web-card-panel`), leaving the card in its lane.

#### Scenario: Move refused after the answer
- **GIVEN** card `<a>` on `build` is in `needs-input` with `previous_lane` `propose` and the open question `c1`, and the API answers the next move of `<a>` with 409 and `{"error": "the card is at revision 4, not the revision sent", "card": <a> as it is}`
- **WHEN** the user answers `c1` with `Send answer and send back to Propose`
- **THEN** the answer is listed, `c1` shows no `Open question`, a notice containing `<a>` is shown, and on the board `<a>` is in `Needs input`

#### Scenario: Move unanswered after the answer
- **GIVEN** card `<a>` on `build` is in `needs-input` with `previous_lane` `propose` and the open question `c1`, and the API refuses connections for the next move of `<a>` while the live connection still shows `Live`
- **WHEN** the user answers `c1` with `Send answer and send back to Propose` and the answer is answered 201
- **THEN** the answer is listed, `c1` shows no `Open question`, a notice containing `<a>` and `Could not reach the Kaban server` is shown, and on the board `<a>` is in `Needs input`

### Requirement: Answer saved, card not sent back
When `Send answer and send back to <lane name>` has saved the answer but the move is then not sent, because the card was moved elsewhere meanwhile, a move of it is pending, or the live connection is lost, the app SHALL keep the answer listed, show a notice in the Notices region, as for a refused move, whose text contains the card's id and `not sent back`, and move keyboard focus to `New comment`.

#### Scenario: Card moved elsewhere while the answer is sent
- **GIVEN** card `<a>` on `build` is in `needs-input` with `previous_lane` `propose` and the open question `c1`, its panel has loaded, and the checker holds the page's next `POST /api/v1/boards/build/cards/<a>/comments` before it reaches the server
- **WHEN** the user answers `c1` with `Send answer and send back to Propose`, a client then moves `<a>` to `archive` through the API with actor `owner`, and once the page shows `<a>` in `Archive` the checker releases the held request, which the server answers 201
- **THEN** the answer is listed, the page sends no move request, the Notices region holds a notice containing `<a>` and `not sent back`, `New comment` has keyboard focus, and on the board `<a>` is in `Archive`

### Requirement: Refused answer moves nothing
When an answer is refused or gets no usable answer, the panel SHALL send no move, keep the answer field with its text and its controls, and handle the refusal as "Comment refused or unanswered" says.

#### Scenario: Answered elsewhere first
- **GIVEN** card `<a>` on `build` is in `needs-input` with `previous_lane` `propose` and the open question `c1`, the user typed `Mine` into `Answer to c1` in its panel, and a client then answered `c1` through the API with the text `Theirs`
- **WHEN** the user activates `Send answer and send back to Propose`
- **THEN** the API answers the page's `POST` with 409, the dialog shows the `error` text of that answer, `Answer to c1` holds `Mine`, the API receives no move request, and the list shows `Theirs` with `Answer to c1`

### Requirement: Question answered elsewhere while typing
When the question of an open answer field gets an answer from elsewhere, the field SHALL stay with its text and its send controls, and the panel SHALL show at the field text containing `already answered`. Sending it then is refused by the server, as "One answer per question" in `card-comments` says, and handled as "Refused answer moves nothing" says.

#### Scenario: Answered elsewhere while typing
- **GIVEN** card `<a>` on `build` is in `needs-input` with `previous_lane` `propose` and the open question `c1`, and the user typed `Mine` into `Answer to c1` in its panel
- **WHEN** a client answers `c1` through the API with the text `Theirs`
- **THEN** within two seconds of the API's response, the list shows `Theirs` with `Answer to c1`, the item for `c1` shows no `Open question`, the dialog shows text containing `already answered`, `Answer to c1` holds `Mine`, and the controls `Send answer` and `Send answer and send back to Propose` are shown

### Requirement: Comments wait for the connection
While the live connection is not up, `Add comment`, `Send answer` and `Send answer and send back to <lane name>` SHALL be disabled, the comments SHALL stay shown, and the fields SHALL stay editable and keep what was typed.

#### Scenario: Offline answer
- **GIVEN** the user typed `Later` into `Answer to c1` in the panel for `<a>`
- **WHEN** the Kaban server is stopped
- **THEN** within five seconds `Send answer` is disabled, the dialog contains `until the connection is back`, `Answer to c1` holds `Later`, and Control with Enter in it sends nothing
- **AND** after the server is started again and the indicator shows `Live`, `Send answer` is enabled

#### Scenario: Offline comment
- **GIVEN** card `<a>` on `alpha` has one comment with text `Started`, and the user typed `Later` into `New comment` in its panel
- **WHEN** the Kaban server is stopped
- **THEN** within five seconds `Add comment` is disabled, the list still shows `Started`, and `New comment` holds `Later`
- **AND** when the user then types ` on`, `New comment` holds `Later on`

### Requirement: Comments made elsewhere
When the stream delivers a `card.commented` event for the open card, the panel SHALL read the card's comments again and show them within two seconds of the API's response to that comment, keeping the text in `New comment` and in any answer field as typed.

#### Scenario: An agent asks while the panel is open
- **GIVEN** card `<a>` on `alpha` has no comments, its panel has loaded, and the user typed `Draft` into `New comment`
- **WHEN** a client adds the question `Which store?` to `<a>` through the API
- **THEN** within two seconds of the API's response, the list shows `Which store?` with `Open question` and a control `Answer c1`, and `New comment` holds `Draft`

### Requirement: Closing with typed comment text asks first
Closing the panel while `New comment` or an answer field holds text other than whitespace SHALL ask as "Closing with unsaved changes asks first" in `web-card-panel` says: that text counts as unsaved, as an edit does. It SHALL NOT enable `Save` or show `Unsaved changes`.

#### Scenario: A typed answer does not enable Save
- **GIVEN** card `<a>` on `alpha` has the open question `c1`, its panel has loaded, and the user changed no field
- **WHEN** the user activates `Answer c1` and types `Half an answer` into `Answer to c1`
- **THEN** `Save` is disabled and the panel does not show `Unsaved changes`

#### Scenario: Close with a typed answer
- **GIVEN** the user typed `Half an answer` into `Answer to c1` in the panel for `<a>` and changed no field
- **WHEN** the user activates `Close`
- **THEN** the page shows text containing `unsaved changes` with `Discard` and `Keep editing`
- **AND** after `Keep editing`, `Answer to c1` holds `Half an answer`

#### Scenario: Close with a typed comment
- **GIVEN** the user typed `Draft` into `New comment` in the panel for `<a>` and changed no field
- **WHEN** the user activates `Close`
- **THEN** the page shows text containing `unsaved changes` with `Discard` and `Keep editing`
- **AND** after `Keep editing`, `New comment` holds `Draft`

### Requirement: Comments by keyboard alone
Every control and field of the section `Comments` SHALL be reachable with Tab and operable by keyboard alone.

#### Scenario: Keyboard-only answer
- **GIVEN** card `<a>` on `alpha` has the open question `c1` and has keyboard focus on the board
- **WHEN** the user, using only the keyboard, presses Enter, moves with Tab to `Answer c1` and presses Enter, types `Yes` and presses Control with Enter
- **THEN** the API receives a `POST` to `<a>`'s comments with `"kind": "answer"`, `"answers": "c1"` and `"text": "Yes"`
