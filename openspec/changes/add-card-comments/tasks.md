# Tasks

The black-box checks are written by a separate verifier from the delta specs. The builders do not write or edit them. Each group is built and checked on its own, in order: server, then client, then web. "The server gate", "the client gate" and "the web gate" are the commands of design decision 9, all exiting 0.

## 1. Server: comment model and rules

- [x] 1.1 Add `Comment`, `COMMENT_KINDS`, `MAX_COMMENTS = 500`, `parse_comment` and `comment_json` to `models.py` (design decisions 1 and 6): id `^c[1-9][0-9]*$`, kind, `answers` only for an answer, author by the actor rules, `created` in the timestamp form, text by the body rules and not blank; verify unit tests for each valid and invalid value, including whitespace-only text, U+0007 in text, tabs and line breaks kept, and U+2028 accepted in text but refused in `answers`
- [x] 1.2 Add `CommentThread` (comments, next number, open question ids in order, answered set, running sum of text bytes in UTF-8) with `add` enforcing "one answer per question", "answers names a question of this card", the 500 limit and the 10,485,760-byte text limit; verify unit tests for open questions after questions and answers in any order, a second answer refused, an answer to a plain comment refused, the 501st comment refused, a comment reaching exactly 10,485,760 bytes accepted and one byte more refused (multi-byte characters counted in bytes), and that the refusal's message says the comments are full

## 2. Server: the comments file

- [x] 2.1 Serialise a thread to JSON Lines with keys in the order `id, kind, answers, author, created, text`, non-ASCII as is, U+2028 and U+2029 escaped, and a line feed after each line (design decision 2); verify unit tests that each line parses back to the same comment and that the bytes hold no raw control character other than the line ends and no raw U+2028 or U+2029
- [x] 2.2 Load `cards/<card-id>.comments.jsonl` files at start through `parse_comment` (design decision 4): an empty file is valid; a missing card, a non-regular or unreadable file, invalid UTF-8, a missing final line feed, a bad line, ids not increasing, a bad answer or more than 500 lines fail the load with a message naming the file and line, and no file is written; verify unit tests for each case and that the next id after a hand-written file is the highest plus one
- [x] 2.3 Add `add_comment` to the store protocol and `MarkdownStore` with the fingerprint check and whole-file replace or create (design decision 3), raising `CommentsFileChanged` for a changed, deleted, replaced or newly appeared file; verify unit tests for each of those cases, that nothing is written then, that the card's `.md` file is byte-for-byte unchanged by every add, and that a restart after a hand edit loads it and allows adds again
- [x] 2.4 Make the start fail cleanly on a comments load error, as for an invalid card file (one line on standard error naming the file, non-zero exit, nothing listening); verify a test that starts the server on a data directory with a bad comments file and one with a comments file for a missing card

## 3. Server: API and events

- [x] 3.1 Add the strict `CommentIn` model in `requests.py` (`actor`, `text`, optional `kind` and `answers`, `null` meaning not given, unknown keys refused); verify unit tests for every refusal in "Invalid comment is refused without effect" and "Kind and answers agree"
- [x] 3.2 Add `BoardService.list_comments` and `BoardService.add_comment` under the writer lock in the order of design decision 6 (404, 400, 409 answered or full, 409 changed file, write, publish); verify unit tests with an in-memory store for each path, including that refusals leave the store and the hub untouched and that the card's revision, `updated` and file do not change
- [x] 3.3 Add `CommentedEvent` (fourteen keys, key `<card>:comment:<id>`, no text) and publish it once per added comment through the one id generator; verify unit tests for "card.commented shape", including an answer's `answers`, `comment_count` and `open_questions`
- [x] 3.4 Add `card_json(card, thread)` and use it for every card the API returns (list, read, create, move, edit and the card in a 409), adding `comment_count` and `open_questions`; verify `TestClient` tests for the modified "Card fields" and "Read one card" scenarios and the "Open questions on the card" scenarios
- [x] 3.5 Add `GET` and `POST /api/v1/boards/{board}/cards/{id}/comments` (200 and 201, 404 for an unknown board or card or a card on another board, 400 and 409 with the JSON error body) with OpenAPI descriptions; verify `TestClient` tests for every scenario of `card-comments` and that `/api/openapi.json` describes both routes, the request body and the 201, 400, 404 and 409 answers
- [x] 3.6 Exempt a comment's `text` from the single-line and tab and line-break checks exactly as the card `body` is; verify unit tests for "Bell character in a comment", "Line separator in an answer's question id" and the four "Comment refusals in the order of checks" scenarios
- [x] 3.7 Send `card.commented` on the stream with its event type, honouring the board filter; verify a real-socket test in `test_stream.py` receiving a move, a comment and an edit in that order with increasing ids, and a filtered connection that gets only its board's comment events
- [x] 3.8 Document comments in `README.md`: a `curl` question, an answer, the comments list, the card's `open_questions`, the comments file and its hand-edit rule (refused while running, read at the next start, an invalid file stops the start); verify the documented commands work when copied as written
- [x] 3.9 Run the server gate; verify all four commands exit 0

## 4. Client

- [x] 4.1 Add `list_comments` and `add_comment` to `kaban_client/client.py` and the comment shapes to `shapes.py`; verify unit tests against a stand-in server for both requests, the exact JSON sent (no `kind` for a plain comment), and exit 6 for a malformed answer
- [x] 4.2 Add `card comments <id>` and `card comment <id>` to the parser and help, with `--question`, `--answers`, `--text` and `--text-file` (exactly one text source, `-` for standard input, empty file contents refused, `--question` with `--answers` refused), the board and actor settings; verify unit tests for each usage error exiting 2 without a request
- [x] 4.3 Add the text output of both commands to `output.py` (design decision 7): the add line, header lines with `answers <id>` and `open`, two-space indented text keeping line feeds and tabs and escaping everything else; verify unit tests for the scenarios of "Comment headers as text", "Comment text as text" and "Comment text in text output"
- [x] 4.4 Make `watch` print `card.commented` as text and JSON and keep `card wait` on moves only; verify unit tests with a stand-in stream for a comment line, an answer line with `answers c1`, JSON passed through unchanged, an unknown kind still skipped, and a wait that a comment does not end
- [x] 4.5 Refresh `cli/tests/openapi.snapshot.json` from a server with group 3 built (`uv run python scripts/snapshot_openapi.py`) and extend the contract test to the two comment paths and the new card keys; verify the contract test passes and fails when a comment route is removed from the snapshot
- [x] 4.6 Extend the end-to-end test that starts the real server: ask a question with `card comment --question --json`, answer it as `owner`, and see `watch --json` print the answer's event and `card comments --json` list both; verify the test passes
- [x] 4.7 Document `card comments`, `card comment` and the new `watch` lines in the README's client section; verify each example runs as written against a running server
- [x] 4.8 Run the client gate; verify all four commands exit 0

## 5. Web: board marker and live updates

- [ ] 5.1 Add `Comment`, `listComments` and `addComment` to `api/types.ts` and `api/client.ts`, and read `comment_count` and `open_questions` as optional on cards (absent means 0 and `[]`); refresh the snapshot with `npm run api:snapshot`; verify client unit tests with a stubbed `fetch` for both calls, an old card without the keys still accepted, and the contract test passing
- [ ] 5.2 Handle `card.commented` in `live/stream.ts` and `board/state.ts`: set the card's `open_questions` from the event, no `updated` mark, no read, ignore other boards and unknown cards; verify reducer tests for a question, an answer, another board's event, and a later list read replacing the value
- [ ] 5.3 Show the `Question` marker in both densities and `open question` in the card's description in `board/CardTile.tsx`; verify component tests for both scenarios of "Open question marker" and that `npm run check:contrast` passes with the marker's colours in both themes

## 6. Web: comments in the panel

- [ ] 6.1 Add `panel/useComments.ts` (read on opening, `Loading comments`, `Retry comments` after an unreachable or refused read, re-read on `card.commented` for the open card) and `panel/CommentsSection.tsx` listing comments with id, author, time, `Question`, `Answer to <id>`, `Open question`, `No comments yet`, and plain text with line breaks; verify component tests for the scenarios of "Comments are read with the card", "Comments in order", "Comment text is plain text", "Open questions in the panel", "Comments read fails" and "Comments made elsewhere"
- [ ] 6.2 Add `New comment` and `Add comment` with the checks, `Sending`, the 10-second limit, refusals and the `comment added` announcement; verify component tests for every scenario of "Add a comment", "Comment added", "Checks before sending a comment", "While a comment is sent" and "Comment refused or unanswered"
- [ ] 6.3 Add `Answer <id>`, the `Answer to <id>` field, `Send answer`, `Cancel` and the `answered` announcement, and the combined `Send answer and send back to <lane name>` using `previousLaneTarget` and the panel's own move function (design decision 8); verify component tests for every scenario of "Answer a question", "Answered", "Send back offered with the answer", "Answer, then send back", "Answer kept when the move fails" and "Refused answer moves nothing", including that the move is sent only after the answer's 201
- [ ] 6.4 Disable the three send controls while the live connection is down, keep the typed text, and make typed comment or answer text ask before closing without enabling `Save`; verify component tests for "Comments wait for the connection" and "Closing with typed comment text asks first", and that the standing panel tests still pass
- [ ] 6.5 Check the section by keyboard alone and in a 600-pixel-wide window; verify a component test for "Keyboard-only answer" and that the standing "Panel in a narrow window" test still passes with three comments shown
- [ ] 6.6 Run the web gate (`npm run check`); verify every command exits 0, including `npm run check:dist` within the build
- [ ] 6.7 Add the focus rules of the answer field (into the field on opening, back to `Answer <id>` on `Cancel`, to `New comment` after a saved answer and after the gate confirmation it started) and the `already answered` notice that keeps the field, its text and its send controls when the question is answered elsewhere (design decision 8); verify component tests for every scenario of "Focus in the answer field" and "Question answered elsewhere while typing", then run the web gate again

## Workflow follow-up

- The orchestrator re-checks the MODIFIED requirements against the archived specs of the changes this one builds on before the build starts.
- The verifier writes the black-box checks from the delta specs.
- Archive the change after the owner's end-of-project review.
