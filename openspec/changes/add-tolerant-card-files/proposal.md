# Proposal

## Why

Card files are meant to be opened and edited by hand, in a text editor or in Obsidian. Today the server makes that fragile:

- A card file with a frontmatter key the server does not know (a note-taking tool adds its own property, such as `tags`), or with Windows line endings, stops the whole server from starting.
- A card file changed by hand while the server runs is protected (moves and edits of it answer 409) but only read at the next start, so the owner has to restart to see his own edit, and the card is stuck until then.
- One bad card file takes every board down.

At the card read-and-edit review the owner chose "Honest message now, fix later": the refusal says so, and this is the later fix. The reviewer's findings named the same three problems.

The change is done when, from outside the server, one can:

- open a card's file in an editor, change its title or text, save, and see the API (and the stream) follow within 3 seconds, without restarting anything;
- let a note-taking tool add its own property to a card file and see nothing break and nothing lost, also after the server rewrites that file;
- start the server with one corrupt card file and use every other card, while the API names the bad file and the reason, and the web board shows it.

## What Changes

- **Keys the server does not know are kept.** A card file may hold frontmatter keys besides the server's own. The server reads the file, does not show those keys in the API, and keeps them whenever it rewrites the file: its own keys first in their usual order, then each kept key's lines exactly as written, in their original order (see "Remaining assumptions" 2 for what "in place" promises).
- **Tolerant reading.** A file whose first line ends with CR LF is read as if every CR LF were LF, a leading byte order mark is ignored, an empty or `null` value of an optional key means "not set", and a date or time written without quotes is read as the text written. When the server rewrites such a file it writes LF line endings and no byte order mark.
- **Hand edits are taken up while the server runs.** When the file of a card the server holds changes and is a valid card file whose own fields pass the edit rules, the server takes the file's own fields as the card's new values:
  - within 3 seconds of the change, or at the next read, edit or move of that card, whichever is first;
  - as an edit by the actor `hand-edit`: revision up by one, `updated` set, one `card.updated` event naming the changed fields; the file is rewritten with the new revision only once it has been quiet for 5 seconds (item 28);
  - the keys no client may set (`id`, `board`, `lane`, `previous_lane`, `revision`, `lane_revision`, `created`, `updated`) are ignored in a hand edit and written back as the server holds them; the lane still changes only through a move;
  - a change that alters no card value (an added property, other quoting, line endings) is not written over, raises nothing and emits nothing;
  - a client's edit or move based on the old revision is stale, as for any other edit; a move without a revision applies on top of the hand edit.
- **The never-overwrite rule stays for invalid files.** A held card whose file is missing, unreadable, not a valid card file, or whose own fields break the edit rules keeps answering reads as the server last held it, is listed as a problem, and its moves and edits answer 409 with the file left alone. Once the file is valid again it is taken up.
- **One bad card file no longer stops the start.** A card file that is not a valid card file at start is reported on standard error and the server starts. That card is **unavailable**: it is not in card lists, reading, editing or moving it answers 409 with the reason, its number is never given to a new card, a stored dependency on it is kept, and a new dependency on it is refused like one on a missing card. A bad board file still stops the start, as now.
- **Card file problems are listed.** `GET /api/v1/boards/<board>/card-problems` answers each card file of that board the server cannot use, with the card id, the file's path in the data directory and the reason. The web board shows them above the lanes.
- **Files the server does not hold are read at start only.** A card file that appears while the server runs for an id it does not hold, or a file that was unavailable at start and has since been fixed, is read at the next start.
- **Not in this change:** the same tolerance for comment files (`add-card-comments`) and workflow files (`board-workflows`); both keep their strict rules. Also not: watching the folder for new cards, a way to see kept keys through the API, and the command-line client listing problems.

**BREAKING, for checks of the old rule only:** a valid hand edit no longer blocks the card. The standing scenarios of "Hand-edited file is not overwritten", and the scenarios elsewhere that used a valid hand edit to get a 409 (in `card-comments`, `cli-basics`, `web-card-panel` and `request-safety`), now use invalid hand edits; checks written from the old scenarios with a valid hand edit (a changed title or body) must be updated with this change.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `card-files`:
  - Changed requirements: "Hand-edited file is not overwritten" (only a file that is not a valid hand edit is refused), "File format" (no other keys but those kept from the file; new scenario with a kept key) and "Obsidian-compatible properties" (binds the keys the server writes of its own; kept keys are written as the person wrote them; new scenario with a kept `tags`).
  - Changed requirement "Files without a lane entry time" (from `add-overview`): its text is unchanged; its scenario "Lane entry time that is not a timestamp" now shows the card unavailable, not a refused start.
  - `lane_entered` (from `add-overview`) counts as one of the server's own keys and is one of the fields a hand edit cannot change (new scenario "Lane entry time changed by hand").
  - Added requirements (with "Shapes that are not a card file" and "A hand edit is taken up once the file has settled" since the build, items 20 and 21): keys the server does not know, kept keys on rewrite, Windows line endings, byte order mark, tolerant values, valid card file, invalid card file does not stop the start, card file problems, hand edits are taken up, fields a hand edit cannot change, hand edit that changes no card value, writes after a hand edit, taking up is not part of the request, invalid hand edit keeps the held card, files the server does not hold.
- `board-workflows`: changed requirements "Invalid workflow data stops the start" (a card file naming a lane its board's workflow does not have no longer stops the start: that card is unavailable; its scenario now shows this) and "Lanes that hold cards stay" (an unavailable card holds the lane its file's frontmatter names; two new scenarios).
- `cards`: added requirements "Unavailable card", "Numbers of unavailable cards", "Dependencies on an unavailable card" and "Comments and runs of an unavailable card" (their reads and writes answer 409, the card is in no open-runs list and no overview group, and its comments and runs files are judged at start without the runs' agreement with the card).
- `card-comments`: changed requirement "Card file changed by hand" (only a missing file, a file that is not a valid hand edit, or an unavailable card refuses a comment; two new scenarios).
- `cli-basics`, `web-card-panel`, `request-safety`: changed requirements "A conflict carries the current card", "Card file changed by hand" and "A stale lane revision in the order of checks", each copied in full with one scenario now using an invalid hand edit (the whole file replaced by `oops`), since a valid one is now taken up.
- `card-events`: added requirements "Hand edit emits card.updated", "Card file problems emit card.problem" and "card.problem shape" (item 32).
- `cli-events`: added "Card file problems in watch" (item 32).
- `boards`: added requirement "Invalid board file stops the start" (today's behaviour, now stated).
- `web-board-view`: added requirements "Card file problems are shown" and "Card file problems follow events" (item 32).

## Impact

- **New API surface:** `GET /api/v1/boards/<board>/card-problems`; 409 for an unavailable card on read, edit and move; the actor `hand-edit` in `card.updated` events.
- **Card files:** any file the server rewrites may now carry kept keys after its own; files are rewritten with LF line endings.
- **Server code:** `frontmatter.py` (tolerant parser keeping entries), `markdown_store.py` (tolerant load, problems, kept entries, hand-edit reading), `board_service.py` (taking up hand edits, a scan every second), `api.py` (the new route, 409 for unavailable cards, starting the scan). No new dependency.
- **Web:** a section above the lanes listing the shown board's card file problems; `src/api/types.ts`, its contract test and the OpenAPI snapshot.
- **Command-line client:** no code change; its OpenAPI snapshot is refreshed. `card show`, `card edit` and `card move` of an unavailable card exit 5 with the server's message, as for any 409 without `card`.
- **Clients of the stream:** `card.updated` events with actor `hand-edit` appear; every client already handles `card.updated`. The web board shows a hand edit live once `add-web-card-panel` ("Edits made elsewhere") is built; until then on its next list read (see design, decision 10).
- **Board workflows (archived):** a card file naming a lane its board's workflow does not have no longer stops the start; that card is unavailable, like any other invalid card file. A workflow replacement still may not remove a lane that holds cards, and an unavailable card whose file names that lane counts. See design, decision 11.
- **Changes archived first:** `add-card-comments`, `add-runs`, `add-stream-ping`, `sort-done-lanes-by-recency`, `add-overview`, `add-web-overview`, `add-board-delete` and `add-mcp-server`, in that order. The MODIFIED blocks here are copied in full from the specs as those changes leave them (re-based on 2026-11-28); task 0.1 re-checks them right before the build.

## Remaining assumptions

Decided while writing, in the owner's place (per-change approval is suspended; he reviews at the end).

1. **Kept keys are not shown in the API**, not even read-only: the API's card shape stays fixed, and a client has nothing to do with another tool's properties.
2. **What "in place" promises:** each kept key's text (its key line, the lines of its value, and comment or blank lines up to the next key) is written back unchanged, quoting and comments included, except that line endings become LF. Kept keys keep their order among themselves, but are written after the server's own keys, not between them. Since the code review (item 31), full-line comments and lines before the first key are kept too, after the server's keys; only a comment at the end of a server key's line is lost. Keeping each kept key at its exact position among the server's keys would need a rewriter that edits YAML text in place; the order of properties means nothing to Obsidian or to YAML.
3. **Line endings:** only a file whose first line ends with CR LF is read with CR LF as the line ending. A file the server wrote always starts with `---` and LF, so a body with CR characters sent through the API still survives a restart unchanged. The server writes LF only, so a Windows file becomes an LF file at its first rewrite.
4. **Tolerant values** are limited to what editors are known to do: empty values for cleared properties, and unquoted dates. Other YAML oddities (for example `yes` read as a boolean) keep making a file invalid.
5. **A valid card file** must be a block mapping with each key at the start of a line, no key twice, and no YAML anchors or aliases, because those are what the server needs to keep kept keys apart safely. Obsidian writes none of them.
6. **When a hand edit is noticed:** the server looks at the files of the cards it holds once a second, and also at the next read (`GET` of that card), edit or move of it. The bound in the specs is 3 seconds. Card lists do not look at files: reading every file on each list would cost more than it gives, with the scan a second away.
7. **The hand-edit actor is `hand-edit`**, a name no client is expected to use. It is not checked against the actor rules of a client write, and a workflow's actor kinds do not apply, because a hand edit is never a move.
8. **Fields no client may set are ignored and written back,** not refused: this keeps a card usable when an editor saves an old copy after the server has rewritten the file (its revision would be stale). A person who changes `lane` by hand sees it put back; the lane changes only through a move.
9. **Writing back without a change:** when a hand edit changed only those fields (for example an old `revision`), the server writes its own values back without raising the revision or emitting an event, so the file is right for the next start. A file without `lane_revision` is read as before and does not count as changed.
10. **Taking up at a request happens before the request is judged** and stays even if the request is refused; the "refused without effect" rules apply to the request's own change.
11. **An unavailable card answers 409** on read, edit and move, after the 404 and the body checks as the order of checks says, with an `error` that names the file and no `card` key, so the command-line client's existing rule ("a 409 without `card` means the file was changed by hand") applies as it is. 404 would wrongly say the card does not exist.
12. **A card file whose name is not a card id** (for example `notes.md` in a `cards` folder, which stops the start today) is listed as a problem with `card` `null`, and is otherwise left alone.
13. **Files the server does not hold are read at start only**, including a fixed unavailable file: picking up new cards live would need a create-like event with a revision above 1 and its own rules. Its problem entry keeps the reason found at start until the next start.
14. **Problems are listed per board, at their own address,** rather than in the card list, so the card list's shape (modified by changes in flight) stays as it is. The web board reads them with each read of the shown board's cards.
15. **The web section** is plain text above the lanes, titled `Card files with problems`, and silent when the list is empty or cannot be read.
16. **Board files stay strict,** unknown keys included: a board file is written by the server alone and holds three keys, and a board that cannot be read leaves its cards without a home. The new `boards` requirement states today's behaviour so a check can hold it.
17. **The web board shows no mark on a card whose hand edit is invalid;** the section above the lanes names it. A mark on the tile would touch the card face, which three changes in flight modify.
18. **An unavailable card holds the lane its file names** for the rule that a workflow replacement may not remove a lane holding cards, when the file's frontmatter can be read as a mapping with a string `lane`. That is the safe reading: removing the lane would leave the card unavailable for one more reason after it is fixed. A file whose frontmatter cannot be read names no lane and holds none, since there is nothing to protect.
19. **`previous_lane` is put back like `lane`:** a client never sets it, it decides where `@previous` moves go, so a hand change of it is ignored and written back, and a hand-added one on a card without it is removed.

### After the build (2026-11-28)

The builder found places where the plan had to catch up; the orchestrator decided them.

20. **Orchestrator (build): a hand edit is taken up only once the file has settled.** A changed card file is taken up, or counted as damage, only when it was steady while read and its content has been unchanged for at least half a second; a file that has gone missing must stay missing for half a second before it counts as a problem; a request that touches such a card waits for the file to settle, at most 2 seconds. An editor's save in two steps is therefore never taken as an edit or as damage. The 3-second bound still holds. Known limit: an editor that pauses for more than half a second in the middle of a save. Supersedes "no debounce" in the design.
21. **Orchestrator (build): three file shapes are not a card file:** an indented top-level mapping, an explicit key entry (`? `) and a merge key (`<<`). The card is unavailable, or its hand edit is not taken up, and the file is left alone and listed as a problem.
22. **Orchestrator (build): a kept key's value is never interpreted.** A key the server does not know keeps the file valid whatever its value's tag or form (a custom tag such as `!foo` included), as long as the frontmatter can be split into top-level entries.
23. **Orchestrator (build): a failed or malformed problems read shows no section on the page,** as `web-board-view` says; the design's "keep the last good answer" is withdrawn.
24. **Orchestrator (build): a rewrite that carries kept keys is checked before it is written.** The server parses its own output back and writes nothing if it would not read back as the same card with the same kept keys; the card is then listed as a problem.
25. **Orchestrator (build): `previous_lane: null` in a file reads as not set,** like any other optional key written as `null`.

### After the code review (2026-11-28)

The independent code review made the server overwrite a person's text in three ways; the orchestrator decided each point in the owner's place.

26. **Orchestrator (code review): a server write never replaces bytes it did not expect.** A write of a card file prepares the new file completely (text, read-back, written and synced under a temporary name), puts it in place by an atomic exchange with the existing file where the system offers one, and checks that what came out of the exchange is byte for byte what the server last read or wrote; if not, it exchanges back and refuses the write as for a file changed by hand, with the person's file in place untouched. Where the system has no exchange, it re-checks just before replacing.
27. **Orchestrator (code review): a card file larger than 4,194,304 bytes is not read as a card:** unavailable at start or a problem while running, with a reason that says it is too large, and the file left alone.
28. **Orchestrator (code review): a take-up does not rewrite the file at once.** The content is taken up in memory (revision, `updated`, the event, as before) and the file is written, to record the new `revision` and `updated`, only once it has been unchanged for 5 seconds, by the write of item 26; a further change before that is the next take-up; a clean stop writes the pending ones; after a crash the file's own content stands at the next start. An API write on such a card writes at once and carries the taken-up content. Every scenario that read the file's `revision` soon after a hand edit now allows 4 to 10 seconds.
29. **Orchestrator (code review): a save from an older copy is not taken up.** The server knows, per card, the revision it last wrote to the file. A file whose `revision` is lower than that and whose own fields differ from the card's stays as it is, the card stays as held, and the file is listed as a problem naming both revisions. Setting the file's `revision` to the card's current one makes it a hand edit that is taken up; making its fields equal to the server's clears the problem. The file's `revision` is still never taken as the card's.
30. **Orchestrator (code review): one wait per request.** A request that touches a card whose file is unsettled waits at most 2 seconds in all; a write then answers 409 saying the file is being written.
31. **Orchestrator (code review): comment lines are kept,** byte for byte and in order, after the server's keys, with the kept keys in their original order among themselves; a comment at the end of a line holding one of the server's own keys is not kept. Reverses "Other lines SHALL NOT be kept" and the old scenario "Comment among the server's keys is not kept".
32. **Orchestrator (code review): a new event, `card.problem`,** when a file of a board becomes a problem and when it stops being one, with `board`, `card` (or `null`), `file`, `state` (`"listed"` or `"cleared"`) and an id in the one sequence; `watch` prints it; the web board reads its problems again on it.
33. **Orchestrator (code review): line ends and doubled keys.** Frontmatter that holds a lone carriage return, U+0085, U+2028 or U+2029 is not a card file; a kept key equal to one of the server's keys under any tag or quoting is a duplicate and refused; a refusal by the server's own read-back check (item 24) is listed as a problem.
