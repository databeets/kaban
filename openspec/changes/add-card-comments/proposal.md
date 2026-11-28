# Proposal

## Why

An agent working a card regularly needs a decision from the owner, and today it has nowhere to ask: it can only overwrite the card's text, and the owner has nowhere to answer except the same text. The workflow brief says an agent never moves its own card; it writes notes and results onto the card and reports an outcome, one of which is `needs-input`. That needs a place on the card for notes, questions and answers that is separate from the card's own fields, and a way for everyone watching the board to see that a card is waiting on an answer.

This change gives every card a thread of comments. Anyone may add a comment. A comment can be a question, and a later comment can answer one named question. A card with an unanswered question says so wherever the API returns the card. Kaban stays passive: asking a question moves nothing; parking the card in a lane that waits for the owner, and sending it back to the lane it came from, are ordinary moves under the board's workflow.

The change is done when, from outside, one can:

- as an agent with a shell, ask the owner a question on a card with `kaban card comment --question`;
- as the owner, see on the web board that the card has an open question, read it in the card panel, answer it, and send the card back to the lane it came from in the same step;
- as the agent, see on the event stream (`kaban watch --json`) that an answer arrived, and read it with `kaban card comments`;
- find every comment in a plain file beside the card's file, with the card's own file untouched.

## What Changes

- **Comments on a card.** A comment belongs to one card and has an id (`c1`, `c2`, ... in the order added), a kind (`comment`, `question` or `answer`), an author (the request's actor), a creation time and a text. Comments are added, never edited or removed, in this change.
  - `GET /api/v1/boards/<board>/cards/<id>/comments` answers `{"comments": [...]}`, oldest first.
  - `POST /api/v1/boards/<board>/cards/<id>/comments` with `{"actor", "text"}` adds a comment and answers 201 with it. `"kind": "question"` makes it a question. `"kind": "answer"` with `"answers": "<question id>"` makes it the answer to that question.
  - An answer to a comment that does not exist or is not a question is refused with 400; an answer to a question that already has one is refused with 409.
  - Comments are allowed on a card in any lane, including a `done` lane, and by any actor. Nothing is checked against the workflow.
- **A comment does not change the card.** Its own fields, `revision`, `lane_revision`, `updated` and its file all stay as they were, so a comment never makes someone's edit or gate decision stale.
- **The card says what is open.** Every card object gains two read-only keys: `comment_count` and `open_questions`, the ids of its questions without an answer, oldest first. The card list carries them, so a board can mark a card without reading its comments.
- **A new event, `card.commented`,** for each added comment: the card, its lane, the new comment's id and kind, the question it answers, the new `comment_count` and `open_questions`, a key and the actor. It carries no text, as `card.updated` carries no values. It shares the one id order and honours the board filter.
- **Limits.** A comment's text follows the card body's rules (the 1 MB request limit; tabs and line breaks allowed; other control characters refused) and must not be empty or only whitespace. A card holds at most 500 comments and at most 10 MiB of comment text in all; a comment past either limit is refused with 409. Every refused request changes nothing and emits nothing.
- **Plain files.** A card's comments live in `boards/<board>/cards/<id>.comments.jsonl`, created with the first comment: one JSON object per line, each exactly the comment as the API returns it. The server writes it by replacing the whole file in one step and never touches the card's own file for a comment.
  - A comments file changed by hand while the server runs is never overwritten: adding a comment to that card is refused with 409, and the change is read at the next start.
  - At start, an invalid comments file, or one for a card that does not exist, stops the server and names the file, as an invalid card file does.
- **The command-line client** gains `kaban card comments <id>` (list) and `kaban card comment <id>` (add; `--question`, or `--answers <comment id>`), with the text from `--text`, `--text-file <path>` or `--text-file -` for standard input, in text and as JSON, under the client's existing settings, error forms and exit codes. `kaban watch` also prints `card.commented` events.
- **The web card panel** shows the card's comments in order under its fields, as plain text, and lets the owner add a comment and answer an open question. When the card is in a `gate` lane and the move back to its previous lane is one the page offers, the answer can be sent together with that move (`Send answer and send back to <lane>`): the answer is saved first, then the move follows the panel's existing rules. Comments follow live updates, failures and the offline rule of the panel.
- **The web board** marks a card with an open question (`Question` on its face, `open question` in its description), and follows `card.commented` events without a reload.

**BREAKING, for exact-key checks only:** card objects gain the keys `comment_count` and `open_questions`. Clients that ignore unknown keys are unaffected. The black-box checks of `cards` "Created card has every field" and "Read a card with its body" must be updated with this change, and the `cli-events` check "Other event types are skipped" uses another unknown event type, since `card.commented` is now printed.

## Capabilities

### New Capabilities

- `card-comments`: a card's comments through the API: adding and listing them, their ids and order, questions and answers, open questions on the card, what a comment leaves unchanged, limits and refusals.
- `web-card-comments`: the comments section of the web card panel: showing comments, adding one, answering an open question, answering and sending the card back, failures, offline, and comments made elsewhere.

### Modified Capabilities

- `cards`: changed "Card fields" and "Read one card" (two new keys).
- `card-events`:
  - Changed: "Live stream" (a fourth event type).
  - Added: `card.commented` emission and shape, its board filter, and its place in the one id order.
- `card-files`: added the comments file, its format, its place, comments surviving a restart, an invalid comments file stopping the start, and a hand-edited comments file not being overwritten.
- `request-safety`:
  - Changed: "Characters in text" and "Single-line strings" (a comment's text has the card body's rules).
  - Added: where the comment refusals sit in the order of checks.
- `cli-basics`: added the comment commands in the help, their board and actor settings, and comment text in text output.
- `cli-boards-and-cards`: added list comments, their text layout, add a comment, a question and an answer, the text sources, and the add output.
- `cli-events`:
  - Changed: "Watch events" (prints `card.commented` too).
  - Added: comment events as text and as JSON, and `card wait` ignoring comments.
- `web-board-view`: added the open-question marker and its description.
- `web-live-updates`: added comments made elsewhere.

`boards`, `board-workflows`, `server-config`, `web-app-serving`, `web-app-shell` and the other `web-*` specs do not change.

## Order with the changes in flight

This change is written against the specs as they will stand after these approved changes are built and archived, all before this one is built:

- `add-card-read-and-edit` (archived): card reads, `card.updated`, the hand-edit rule for card files.
- `add-board-workflows` (archived): `previous_lane`, lane kinds, `"@previous"`, `workflow.replaced`, and the texts of "Card fields", "Read one card" and "Live stream", which this change modifies further.
- `add-web-card-panel` (archived): the card panel, its save, refusal, offline and closing rules that the comments section follows.
- `add-web-board-lanes`: the panel's move control on the board's workflow, the gate confirmation and its control names, the moves the page offers (including the way back to the previous lane) and the lane names from the workflow.
- `add-cli-card-show-and-edit` (archived): the text of "Watch events", which this change modifies further, and the `--body-file` rules the text sources copy.
- `add-actor-identity`: adding a comment is a POST in the API space, so with identity on it needs a token and is made as the token's actor, and the comment's `author` is that actor. Listing comments is a read and needs none. This change states it where its own texts would otherwise contradict it: the author (with a scenario), a missing `actor` being refused only with identity off, and `card comment` needing no actor when a token is set.

No delta of those changes is edited here. On 2026-11-28 every MODIFIED requirement of this change was re-checked against the standing specs and against today's amendments of `add-actor-identity` and `add-web-board-lanes`: neither of those changes modifies a requirement this change modifies, and each MODIFIED block still carries the standing text and every standing scenario, changed only where this change means to. Two MODIFIED texts are worded more tightly than their source so that they stay within the length strict validation allows, with the same meaning: "Card fields" (its opening words and the sentence on `body`), and "Live stream", which no longer lists the event kinds in its text; its scenarios name each kind, so a later kind needs only a scenario. If any of them is amended before it is archived, this change's MODIFIED requirements are re-checked against the archived specs before the build starts.

## Impact

- **New API surface:** `GET` and `POST` on `/api/v1/boards/<board>/cards/<id>/comments`, the card keys `comment_count` and `open_questions`, and the `card.commented` event. The OpenAPI document lists them; the client's and the web app's saved snapshots are refreshed.
- **Data directory:** a new optional file per card, `boards/<board>/cards/<id>.comments.jsonl`. Existing data directories load unchanged; no file is written until a card gets its first comment. Card files never change for a comment.
- **Server (`server/`):** a comment model, the comments file in the Markdown store, two routes, a service method under the existing writer lock, one event type. No new dependency.
- **Client (`cli/`):** two commands and one more event kind in `watch`. No new dependency.
- **Web (`web/`):** a comments section in the card panel, the board marker, and `card.commented` on the stream. No new dependency.
- **macOS app:** ignores the new keys and event type; showing a question's text there is a later change.
- **`README.md`:** the API, the comments file, the two client commands and `watch`.
- **For the verifier** (the checks repository, not edited here): new checks for the two new capabilities and the added and changed requirements, and the exact-key checks named above.
- **Not in this change, each a later change:**
  - editing and deleting comments;
  - rendering comment text as Markdown (with rendering the card's text);
  - mentions and notifications;
  - the overview across boards and the owner's "waiting on you" list, which will count cards in `gate` lanes and can show `open_questions` from the card objects;
  - runs and outcomes (a later change records an agent's outcome and may point at a question comment);
  - a client command that waits for an answer;
  - the macOS app showing a question's text;
  - picking up a hand-edited comments file without a restart.

## Remaining assumptions

The owner reviews this change once, at the end. Everything below was settled without asking him. Items 1 to 10 were decided by the orchestrator in his place; items 11 onward by the planner. Each says why.

1. **Orchestrator: a comment** belongs to one card and has an author (the actor), a time and a text. Comments are added, never edited or removed, in this change. Adding one does not change the card's own fields or its revision. Reason: an append-only thread is the smallest useful form, and a comment must never make someone's card edit stale.
2. **Orchestrator: a question** is a comment marked as a question; **an answer** is a comment that answers one named question. A card with an unanswered question has an open question, and the card says so in what the API returns for it. Reason: a board, an app or a client can then show it without reading every comment.
3. **Orchestrator: Kaban stays passive.** A question moves nothing. Parking a card in a lane that waits for the owner, and sending it back, are moves under the workflow, with `"@previous"` from `add-board-workflows`. Nothing is added to the move rules. Reason: the workflow brief: the dispatcher makes the move the workflow names for an outcome.
4. **Orchestrator: comments live in plain files,** one per card, beside the card's file and separate from it, readable by a person and appendable and parseable in any language. The server never rewrites a card's file for a comment. Format and hand-edit rules in the spirit of the card file rules (settled in items 18 to 22).
5. **Orchestrator: an event** tells listeners that a card got a comment, with enough to show a count or a marker and without the text. Reason: as `card.updated` names fields without values.
6. **Orchestrator: the client** can add a comment, a question and an answer, with text from an option, a file or standard input, and list a card's comments, in text and as JSON, under its existing rules.
7. **Orchestrator: the web card panel** shows comments in order under the fields, lets the owner add a comment and answer an open question, and offers to send the card back in the same step where the workflow allows the owner that move; the answer is saved first, then the move follows the panel's rules. Text is plain text.
8. **Orchestrator: the board** marks a card that has an open question.
9. **Orchestrator: limits and safety** follow the card body's: the same size limit and character rules, a limit on comments per card, and the request-safety rules as they stand.
10. **Orchestrator: the "waiting on you" list** is not in this change; the overview across boards will be.
11. **Comment ids are `c<n>`,** `c1` for a card's first comment and one more for each comment after it, per card. Reason: short enough to type in a shell (`--answers c2`), ordered, and a key `<card>:comment:c<n>` can never equal a `card.moved` key (`<card>:<lane>:<revision>` ends in a number) or a `card.updated` key.
12. **The comment object has exactly `id`, `kind`, `answers`, `author`, `created` and `text`.** `answers` is `null` unless `kind` is `answer`. No card or board key, since a comment is always read under its card's address. Reason: the fewest keys that say everything decided above.
13. **A request names the kind with `kind`, default `comment`;** `answers` is required with `kind: "answer"` and refused with any other kind. `null` for either counts as not given. Reason: one explicit field, no guessing from which keys are present.
14. **One answer per question.** A second answer to the same question is refused with 409, and the answerer can add a plain comment instead. Reason: "the question has an answer" then has one meaning, and an agent waiting on an answer reads exactly one.
15. **An answer naming a comment that does not exist, or that is not a question, is 400;** a question already answered is 409. Reason: the first is a wrong request, like a `depends_on` naming no card; the second clashes with the card's state, like a stale revision.
16. **Comments are allowed in every lane, `done` lanes included, by every actor, also on a board with strict rules.** Reason: the simplest rule that keeps Kaban passive; notes after a card is done are normal, and an agent must be able to ask whatever lane its card is in.
17. **`comment_count` and `open_questions` are on every card object,** in the list, reads, creates, moves, edits and the card in a 409. Reason: one rule for card objects, and the board needs them in the list.
18. **A comment's text has the card body's rules,** with one addition: it must hold at least one character that is not whitespace. Reason: an empty comment says nothing, and an empty standard input is a common agent mistake.
19. **At most 500 comments per card,** the 501st refused with 409 and nothing written. Reason: generous for any real card, and it bounds a card's comment list; the size of each comment stays the request limit, as the orchestrator decided.
34. **Orchestrator (after review): at most 10 MiB of comment text per card,** the sum of the `text` values in UTF-8 bytes. A comment that would pass it is refused with 409 and an error saying the card's comments are full, and nothing changes. Reason: with 500 comments of up to 1 MB each, one card's comments could otherwise reach about 500 MB in one file and one answer.
20. **The comments file is `boards/<board>/cards/<id>.comments.jsonl`, JSON Lines:** one comment object per line, with the keys in the order of item 12, UTF-8, each line ending with a line feed, U+2028 and U+2029 written as JSON escapes, and created only with the first comment. Reason: every language has a JSON parser and can append a line; one object per line is readable in any editor; escaping the two separators keeps naive line splitters right.
21. **The server writes the comments file by replacing it whole, in one step,** not by appending. Reason: a crash can then never leave half a line, with the same write path card files use; the format still lets other programs append.
22. **A comments file changed by hand while the server runs** (changed, deleted, replaced by something that is not a regular file, or created for a card that had none) is never overwritten: a new comment on that card is refused with 409 and the file is left as it is. Reads answer the comments the server holds. A restart reads the file. Reason: the card file rule, applied to this file.
23. **At start, an invalid comments file stops the server,** naming the file and changing nothing, and so does a comments file for a card id with no card file in the same folder. An empty file is valid and holds no comments. Ids in a file must increase, and the next comment takes the highest plus one. Reason: the strict rule for card and workflow files; guessing would hide a mistake.
24. **Errors in the order of checks:** a comment's invalid body is 400 after 404 for the card; the 409s (already answered, card full, hand-edited comments file) come after it. Reason: the existing order, with comment refusals placed in it.
25. **The client's commands are `card comments <id>` and `card comment <id>`,** with `--question` or `--answers <comment id>` (not both, exit 2), and the text from exactly one of `--text` and `--text-file` (exit 2 otherwise). Empty contents read through `--text-file` are exit 2. Reason: one command for all three kinds, and the `--body` and `--body-file` rules of `card edit`.
26. **`card comments` text output** is a header line per comment (id, time, author, kind, `answers <id>` for an answer, `open` for an open question, separated by tabs as item 55 says), then the text with each line indented by two spaces, with line feeds and tabs kept as `card show` keeps them in a body. Reason: readable in a terminal, and an indented text cannot be mistaken for a header.
27. **`watch` prints `card.commented`** as one line with the time, board, card, `commented`, the comment id and kind, `answers <id>` for an answer, and the actor; `card wait` ignores comments. Reason: the same stream and the same rules as `card.updated`.
28. **No client command waits for an answer** in this change. An agent follows `kaban watch --json` or reads `card comments`. Reason: the scope asks for the event stream; a dedicated wait is easy to add later without breaking anyone.
29. **The panel offers "send back" only when the card is in a `gate` lane,** its `previous_lane` is set, and that lane is among the moves the page offers the card (`web-board-workflow`). Reason: only gate lanes wait for the owner; on a board with the default workflow every move is allowed, and without this condition answering a question asked from, say, Implement would offer to move the card back a step for no reason.
30. **The panel's controls:** a `Comments` section after the fields, a field `New comment` with `Add comment`, a control `Answer <comment id>` on each open question, which opens `Answer to <comment id>` with `Send answer`, `Send answer and send back to <lane name>` where item 29 allows, and `Cancel`. Reason: plain names in the panel's manner, each naming what it acts on.
31. **Typed comment or answer text counts as unsaved for closing:** closing the panel with it asks the existing question, but it does not enable `Save` or show `Unsaved changes`, which stay about the card's fields. Reason: a typed answer must not be lost without the owner's choice, and `Save` must not send it.
32. **When the answer is saved but the move fails,** the answer stays saved and shown, and the refused move is handled as any refused move from the panel. Reason: the answer is the owner's decision and the move only follows it; nothing is undone.
33. **The board's marker is the text `Question` on the card face in both densities,** and `open question` in the card's description; a `card.commented` event updates it from the event's `open_questions` without a read, and a comment does not mark the card `updated`. Reason: the card itself did not change.

Items 35 to 48 were decided by the orchestrator on the verifier's questions about the scenarios (2026-11-28), before the build:

35. **Orchestrator (verifier's question): the help names each comment command on its own.** Its scenario asks for `card comment` at a place not followed by `s`, so a help listing only `card comments` fails. Reason: `card comment` is a substring of `card comments`.
36. **Orchestrator (verifier's question): the panel's comments are a list.** The region `Comments` holds a list named `Comments on <id>` with one item per comment, oldest first; each item's time is a `time` element whose `datetime` is exactly the API's `created`. Reason: a list is what assistive technology reads as a thread and what a check can count; the exact value is the simplest machine-readable form.
37. **Orchestrator (verifier's question): cancelling the gate confirmation that an answer started** sends no move and leaves the panel open as it was: the answer saved and listed, the question answered, the card in its lane, focus in `New comment`. Reason: the answer is the owner's decision and is already saved; the move only follows it, as in item 32.
38. **Orchestrator (verifier's question): a question answered elsewhere while the owner types an answer** keeps the answer field, its text and its send controls, and the panel says at the field that the question is `already answered`. Sending it is refused by the server with 409, as "One answer per question" makes true, and shown with the server's words; nothing moves. Reason: nothing typed is lost without the owner's choice, and the panel does not guess what he wants instead; he can copy the text into `New comment` or cancel.
39. **Orchestrator (verifier's question): an answer or comment being typed counts as unsaved for closing,** as an edit does, while `Save` and `Unsaved changes` stay about the card's fields (item 31). Its scenario reads `Save` before the question is shown, so how the question covers the panel stays the panel's own rule.
40. **Orchestrator (verifier's question): focus.** Opening an answer field moves keyboard focus into it; `Cancel` puts it on `Answer <id>`; a saved answer puts it on `New comment`, also after the gate confirmation that the answer started closes. Reason: keyboard users are never left without focus, and the field the owner opened is where he types.
41. **Orchestrator (verifier's question): limits are inclusive.** A card's comments may total exactly 10,485,760 bytes of text, and a comment request of exactly 1,048,576 bytes is accepted, each with a scenario. Reason: "at most" means the limit itself is allowed; the request limit is `request-safety`'s.
42. **Orchestrator (verifier's question): which 409 is answered when several apply** (question already answered, comments full, comments file changed by hand) is not part of the contract. Reason: each is a conflict with the card's state and each changes nothing; fixing an order would add rules no client needs.
43. **Orchestrator (verifier's question): comment refusals in the panel follow a refused save.** A 404 shows `no longer exists` and disables the send control; "no usable answer" is as "Save without an answer" defines it, 10 seconds included; after any refusal, of a comment or an answer, the panel reads the comments again. Reason: the panel's existing rules for edits, applied to comments.
44. **Orchestrator (verifier's question): ids are counted per card, with no promise that an id is never used again.** A person may remove the last lines of a stopped server's comments file, and the next id is then the highest left plus one. Reason: a promise the hand-edit rule cannot keep is not stated.
45. **Orchestrator (verifier's question): `answers` must be a string;** any other type is 400. The server writes characters outside ASCII in a comments file as they are, as design decision 2 already said, with a scenario.
46. **Orchestrator (verifier's question): every SHALL of this change has a scenario,** among them a board that does not exist, bodies that are not objects, blank actors, non-string text, each null and kind combination of `answers`, the card in a move, an edit and a 409, start failures for a directory, an unreadable file, a bad time, a second answer, 501 lines and 11 MB of text, a file replaced by a directory while running, the next id after a gap, client text and header escaping, the empty line between comments, long text, the stand-in checks of what the client sends and prints, and in the browser a refused comments read, Command with Enter, the control and broken character checks, a 404 and a 10-second wait on a comment, Enter in the answer field, an unanswered move after an answer, an offline comment, closing with a typed comment, a list entry without the new keys and a comment on a card the page does not hold.
47. **Orchestrator (verifier's question): "no event is emitted"** in the `card-files` and `request-safety` scenarios of this change means what the `card-comments` Purpose says: no event within 2 seconds.
48. **Orchestrator (verifier's question): readings confirmed as written.** Every other reading the verifier listed for the server, the comments file, the client and the browser (CM2, CM3, CM5 and CM7 of its questions) is the intended one; where a scenario was unclear it now says so (a board `alpha` exists in the unknown-card scenarios, a header line starts with the comment's id, the `Answered elsewhere first` card has its `previous_lane`).

Items 49 to 56 were decided by the orchestrator on points found by the independent code review of the built change (2026-11-28):

49. **Orchestrator (code review): the page's comment keys follow the highest count.** Whenever the page replaces a card it holds (list read, card read, the answer to a move or a save, an event), it takes `comment_count` and `open_questions` together from whichever has the higher `comment_count`, on a tie from the later one. Reason: a count only grows, so an older read arriving after a comment event can never remove a `Question` marker.
50. **Orchestrator (code review): an answer saved, the card not sent back.** When the combined control saved the answer but the move is not sent (the card moved elsewhere, a move pending, the connection lost), a notice containing `not sent back` says so and focus goes to `New comment`. Reason: honest to the owner, who asked for both steps.
51. **Orchestrator (code review): names in the comments list are isolated for text direction:** the author and the `Answer to <id>` text, under the standing rule for names from the server.
52. **Orchestrator (code review): a comments file larger than 33,554,432 bytes stops the start,** naming the file, without being read whole. Reason: 500 comments of at most 10 MiB of text cannot need more, and the start must not read an unbounded file.
53. **Orchestrator (code review): a file among a board's cards named `*.comments.jsonl` that does not begin with a card id stops the start,** as a comments file that belongs to no card.
54. **Orchestrator (code review): a comment on a card whose card file is missing or was changed by hand is refused with 409,** as an edit or a move of that card is; nothing is written and no event emitted. Reason: the server must not keep adding to a card it no longer knows to be the one on disk.
55. **Orchestrator (code review): `card comments` separates the fields of a header line with a tab,** like the client's other text outputs.
56. **Orchestrator (code review): the separator rule of the comments file is about the lines the server writes.** A line a person wrote, for example with a raw U+2028, is kept byte for byte when the server rewrites the file.
