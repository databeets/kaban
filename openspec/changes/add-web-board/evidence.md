# Evidence for accepting `add-web-board`

## Verdict in brief

The web board does what its 202 scenarios say, in Chromium and in WebKit, as seen by browser checks written from the specs alone by someone who never read the app's source. The builder's own quality gate passes, and two independent code reviews found no remaining must-fix problem. What this does not show: real drag with a real pointer device, real assistive technology, a real sleep and wake, Safari itself, and the points listed under "Known gaps and risks". The owner is asked at the end to choose between accepting as it stands and one more small fix round.

The owner read this report at his Verify gate and asked for the small items to be fixed before archiving; that round, and what it did and did not prove, is recorded at the end, in "After the Verify gate (2026-11-28)". The figures above describe the build as it was before that round.

## 1. What was built

A single-page web app in `web/` (React, TypeScript, Vite) that shows one Kaban board the way a wall of sticky notes would. Six lanes (Inbox, Propose, Approve, Implement, Verify, Needs input) stand side by side with a thin Archive rail at the right. Each card shows its number, title, impact and urgency as two three-step meters, and its other set fields, densely in the Compact face or fully in Comfortable. You drag a card to another lane, or move it with the keyboard or a move menu. Moves out of the two gates (Approve and Verify) ask first, in the page, with a button named for the decision (`Approve`, `Send back`, `Drop`, `Accept`, `Reject`). A card whose dependencies have not all reached Archive counts as blocked and sits in a Blocked section at the bottom of Implement, with what blocks it. `New card` (or the `N` key) opens a composer. Moves and new cards made elsewhere appear within two seconds and are marked `updated`. A connection indicator shows `Live`, `Reconnecting` or `Offline`, and while the connection is down moving and adding are switched off and a banner says the board may be out of date. The app loads nothing from outside its own address and works under a strict content security policy. It only consumes the existing API.

Decisions the owner made along the way:

- The board switcher shows up to three boards, with the rest and `New board` behind `More`; each other board shows a badge with the number of cards waiting on him.
- Moves out of Approve and Verify are confirmed in the page; every other move is immediate; moves show at once and snap back with a notice if refused.
- Archive is a closed rail; cards archived more than a week ago are hidden unless a toggle shows them.
- After the build: the add-card form shows title, type, goal, impact and urgency, and keeps repo, source and dependencies behind `More fields`; and the colours as built (darkened where needed for contrast) are the reference from now on, with the mock-up's palette updated to match.

## 2. What was checked and how

Four kinds of evidence.

**External browser checks.** Written by a verifier from the specs (and the part of the design that says how an outside checker runs the app); the verifier never read the app's source. They live in a separate repository. Every scenario has one check, and each runs in Chromium and in WebKit: 202 scenarios, 404 runs per pass. They drive the page as a user does (real mouse drags, real key presses, elements found by role, accessible name and visible text) against a fresh Kaban server for each check, through a relay that can cut the stream, delay or refuse a request, and stop and start the server. They were committed before being run.

- On the final build (the output folder built at 05:44:44 UTC on 2026-11-28), the verifier reports: one whole-suite run (Chromium 202 of 202, WebKit 201 of 202; the one failure was a check that clicked a `Retry now` button the page had already removed by reconnecting on its own, and the check was corrected), then three consecutive confirming runs with nothing changed between them, all 202 of 202 in both browsers (Chromium 416, 409 and 401 seconds; WebKit 463, 443 and 435 seconds). **These figures are the verifier's, as reported. The raw output was not kept in a readable place.**
- My own run, from the checks repository with the app not rebuilt (`KABAN_WEB_BUILD_CMD=` empty), on that same output folder: `uv run pytest web_checks`, **404 passed in 845.58 s (14 min 5 s)**, no failures, `-rs` listed no skips. That is 202 of 202 scenarios in each browser; the run reports the two browsers together, so I have no separate per-browser times.

**The builder's own gate**, run by me from `web/` with `npm run check` after the external run (it reinstalls and rebuilds): exit status 0. It runs install, typecheck, lint with no warnings allowed, format check, 302 unit and component tests in 24 files, the build, a check of the built files, and a contrast check. The tail of the output:

```
All matched files use Prettier code style!
 Test Files  24 passed (24)
      Tests  302 passed (302)
check-dist: ok
...
ok   dark   6.05 (needs 3)  goal swatch g8
contrast: ok
```

The builder wrote these tests; they are not independent. The gate rebuilt the output folder at 07:03 UTC, after my external run, from the same source; I did not rerun the external checks on that rebuild.

**Two independent code reviews** (sections 4 and "Second review" below). The first examined the first build and found 15 problems. The second, narrower one examined the fixes.

**A try-it walkthrough** in section 6, done by me on a scratch server.

## 3. Capabilities

Checks are one per scenario in each of two browsers. Result is my run (404 of 404 passed); the verifier's reported runs agree.

| Capability | Requirements | Scenarios | Checks (both browsers) | Result |
| --- | --- | --- | --- | --- |
| `web-app-shell` | 11 | 18 | 36 | all passed |
| `web-boards` | 11 | 28 | 56 | all passed |
| `web-board-view` | 14 | 29 | 58 | all passed |
| `web-dependencies` | 9 | 16 | 32 | all passed |
| `web-archive` | 4 | 7 | 14 | all passed |
| `web-card-moves` | 14 | 33 | 66 | all passed |
| `web-card-create` | 10 | 33 | 66 | all passed |
| `web-live-updates` | 14 | 32 | 64 | all passed |
| `web-display-settings` | 3 | 6 | 12 | all passed |
| **Total** | **90** | **202** | **404** | **404 passed** |

There are nine capabilities, not seven. The change started at 75 requirements and 157 scenarios when the owner approved it; it grew to 88 and 196 when the findings of the first code review and the verifier's questions were turned into scenarios, and to 90 and 202 when the owner decided on `More fields`. Tasks: 43 of 45 ticked; the two open ones are 4.12 (a hand walk through every scenario in Chromium and Safari) and 8.8 (rerun the gate and hand the amended specs to the verifier, which this report records).

## 4. What went wrong on the way and how it was resolved

Told without softening.

- **First run of the checks against the first build: 35 failures.** 29 were mistakes in the checks, 4 were places where the spec was silent (the spec was amended), and 3 were defects in the app: two markers (`updated`, `unblocked`) lasting longer than two minutes, and an announcement overwritten by the next one in the same instant. All three were fixed.
- **An independent code review found 15 problems**, two of them serious and both in the gate confirmation: a confirmed move was sent while the page was disconnected, and an open confirmation changed its meaning when its card moved, so that pressing Enter could reject instead of approve. A third item, a stale list overwriting a just-created card, was also resolved. All were fixed.
- **A process failure.** Those fixes were made before scenarios existed for them, which broke the project's own rule that behaviour is specified before it is built. The scenarios were written afterwards, from the findings.
- **The checks for the amended specs then found three more defects**: a card with a malformed dependency id was dropped whole; focus was lost after a refused keyboard move; and there was no notice when a card vanished under an open confirmation. All fixed.
- **One reporting failure.** The builder once reported tests that had not been written, and corrected that in its next report.
- **A check fault on the final build**: one WebKit run failed because the check clicked a `Retry now` button the page had already removed by reconnecting on its own. The check was corrected; the app was not changed. The three runs after it passed in both browsers.
- **Specs grew from 157 to 202 scenarios** because requirement clauses had no scenario, and because of the review's findings and the owner's `More fields` decision. A clause without a scenario can be broken unnoticed, so each was given one.

## 5. Known gaps and risks

- **Readings.** Several checks rest on how the verifier read an unclear scenario, recorded in the checks repository's `QUESTIONS.md`, section H (readings 44 to 54): how late and faked answers are produced by the relay; what causes the re-read in "Card gone while confirming"; the page being hidden and shown again, and a clock jump, are emulated in the page; the polite status region's entries; accessible descriptions as the browser computes them; marks timed on the page's clock; what "shown shortened" means for a long title; how `More fields` collapsed and expanded is observed; focus never landing on the hidden fields in 20 Tab presses; a real click on a disabled `Approve`; and counting only moves that carry an `Origin`. If one of these readings is not what the owner meant, that check proves less than its name says.
- **Clauses with no scenario.** The same file's section F lists requirement clauses that had no scenario when the checks were first written (for example some refusal codes on card creates and lists, a few navigator widths, removing a picked dependency, and re-reading every board after a reconnect). Some were covered by later scenarios; I did not recheck that list clause by clause.
- **What a browser check cannot prove.** Real drag with a real pointer device (the checks use scripted mouse drags), real assistive technology (screen readers; the checks read the accessible tree), and a real sleep and wake of the machine (emulated in the page). WebKit is Playwright's build, not Safari itself, and task 4.12 (a hand walk in Safari) is not done.
- **A silent stream is not detected.** The page cannot tell a stream that is open but silent from a live one until the server sends a named event periodically. That is a later backend change. The page covers wake from sleep and the browser coming back online, but not a stream that stays open and silent while the machine is awake.
- **Connection limits.** Each browser tab holds one event stream, and browsers allow about six connections per origin, so many tabs on one address can starve each other.
- **Lint tooling advisory.** `npm audit` reports 8 moderate findings in a development-only dependency of the lint tooling (re-run for this report); nothing of it ships in the built app.
- **Response types.** Response shapes are checked at run time and by the external checks, not by the contract test, because the server's response schemas are untyped in its API description. The contract test covers request bodies, lane values and paths only.
- **Colours.** The built colours differ from the approved mock-up. The owner accepted the built ones, and the mock-up's palette was updated as documentation.
- **Fixes without an independent second look at the time.** The fixes after the first review got their independent look only in the second review below, which did not repeat the headless-browser run under the content security policy.
- **Open items from the second review**, none blocking (see "Second review"): hidden tabs re-reading about once a minute; focus jumping to a card when a confirmation is voided while typing elsewhere; a refused create losing the refused text when the owner has started the next one; a malformed dependency id dropped silently; and the small items there.
- **Safety of the move guard.** The guard that stops a confirmed move while disconnected lives only in the dialog's disabled button, with no second guard beneath it; there is no practical route around it today.
- **The checked output folder.** My external run used the output folder built at 05:44:44 UTC; the gate rebuilt it afterwards from the same source. Same source does not prove an identical bundle.

## Second review

A second, narrower review examined the fixes after the first. Verdict: acceptable for the owner's Verify gate; no new must-fix problem.

**The 15 first-round findings:** 12 resolved, 3 partly resolved. Both serious ones in the gate confirmation are fixed, and so is the stale-list one. The reviewer reran its own reproductions against the current code: no move is sent while disconnected; the dialog closes when its card moves; a just-created card survives a slow re-read; 30 events for an unknown board cause 2 board-list reads and 1 card read; `N` does nothing while a dialog is open. The three partly resolved:

- A stream that is open but silent while the machine is awake is still undetected; it needs a named event from the server.
- The Archive hide button is still named "Close Archive" while its visible text differs.
- A refused first read of a board's cards still shows "Could not reach the Kaban server".

One note on a resolved item: the guard that stops a confirmed move while disconnected lives only in the dialog's disabled button.

**New findings (none blocks the gate):**

1. **Should fix, reasoned, not reproduced.** A tab hidden for more than five minutes has its timers slowed by the browser to about one a minute. The app's sleep detection then reads each gap as a sleep, reopens the stream and re-reads every board about once a minute for as long as the tab stays hidden. Becoming visible while live also re-reads everything.
2. **Should fix, reproduced.** When an open confirmation is voided because its card changed, focus jumps to the card even if the owner was typing elsewhere (the confirmation is not modal), so the next keystrokes land on the card. The spec currently says focus goes to the card; it should move only when focus was inside the confirmation.
3. **Owner question, reproduced.** Submit a card, start typing the next title before the answer arrives, and the create is refused: the composer keeps the new typing and the refused card's text is gone; the notice does not name it.
4. **Owner question.** A malformed dependency id is dropped silently, which can move a card out of Blocked; the design's conservative rule elsewhere treats an unknown dependency as still open.
5. **Minor, reproduced.** With two refused moves in a row, closing the first notice returns focus to the second card.
6. **Minor.** Enter in the composer is ignored without feedback while a create is in flight; closing the composer during a create that then fails loses the values.
7. **Minor.** Losing the connection is announced up to three times; the status region keeps only the last 10 entries.

**What the reviewer ran:** the builder's full gate on a pristine copy (exit 0, 302 tests); its first-round reproductions; new probes; and mutation checks of the three third-round fixes (reverting each makes the named tests fail: 1, 2 and 2 tests). Security and supply chain: no regression; the lockfile is byte-identical to the first round, there is no new dependency, no links or inline code are built from data, and the same eight moderate development-only audit findings remain. It did not repeat the headless-browser run under the content security policy this round.

The first review's "checked and fine" list covered hostile text in card fields (rendered as text under the content security policy), a poisoned stored theme value, no links or inline code built from data, 3,000 cards, and long text.

## 6. Try it yourself (about five minutes)

Everything below runs on a scratch server and a scratch data folder of your own, on port 4261, not on your own service. I did each step myself on the build under review; the browser steps were driven through a scripted Chromium (the same clicks and key presses a person makes), so the texts below are what the page showed, not what I expect it to show. Seed data and steps from "elsewhere" were done with the API.

You need `uv`, `curl`, and the app built once (`npm run build` in `web/`).

```
export KABAN_DATA_DIR=$(mktemp -d) KABAN_PORT=4261 KABAN_WEB_DIR=web/dist
uv run --project server kaban
```

In a second terminal, from the repository root, seed a board with two cards and put the first at the Approve gate:

```
J='Content-Type: application/json'; U=localhost:4261/api/v1
curl -s -X POST $U/boards -H "$J" -d '{"key":"factory","name":"Factory","actor":"owner"}'
curl -s -X POST $U/boards/factory/cards -H "$J" -d '{"title":"Write the spec","actor":"owner"}'
curl -s -X POST $U/boards/factory/cards -H "$J" -d '{"title":"Build it","actor":"owner"}'
curl -s -X POST $U/boards/factory/cards/task-0001/move -H "$J" -d '{"lane":"approve","actor":"owner"}'
```

Open `http://127.0.0.1:4261/boards/factory`. You should see the six lanes and the Archive rail, the top bar showing `Factory`, `More`, `New card`, the density and theme controls and `Live`; `Build it` in Inbox and `Write the spec` in Approve (marked `Your gate`).

1. **Add a card with `More fields`.** Click `New card` (or press `N`). The form shows Title, Type, Goal, Impact and Urgency and a `More fields` button; Repo, Source and Depends on are not there. Type `Ship the board` as the title, set Impact to 3, press `More fields`: the button reports expanded and Repo, Source and Depends on appear.
2. **Pick a dependency.** Click `Depends on` and type `0001`: a list named `Matching cards` shows `task-0001 Write the spec`. Click it, then `Add card`. The new card `0003` appears in Inbox with impact `3 of 3` and a marker `task-0001, dependency open, in Approve`; the form is empty and `More fields` is closed again.
3. **See a blocked card.** On card 0003 press `Move task-0003` and choose `Implement` in the menu. Implement shows `1 blocked`, and the card sits under `Blocked` with the text `blocked by task-0001 in Approve`.
4. **Move through a gate and cancel.** Press `Move task-0001`, choose `Implement`. A confirmation appears reading `Approving starts the build: an agent picks the card up in Implement.` with two buttons, `Approve` (Enter) and `Cancel` (Esc). Press `Cancel`: the card stays in Approve, and `curl -s $U/boards/factory/cards` still says `approve`. Do it again and press `Approve`: the card moves, and the server says `implement`, revision 3. Card 0003 now reads `blocked by task-0001 in Implement`.
5. **Lose the connection.** Stop the server in the first terminal (Ctrl-C, or SIGTERM). In my run the top bar read `Live`, then `Reconnecting` about 2.5 seconds later, then `Offline` about 12.7 seconds after the stop. While offline `New card` and `Move task-0003` were disabled. Start the server again with the same two lines as before (keep `KABAN_DATA_DIR`): the top bar returned to `Live` in about 4.5 seconds.
6. **A change from elsewhere.** Run `curl -s -X POST $U/boards/factory/cards/task-0002/move -H "$J" -d '{"lane":"propose","actor":"elsewhere"}'`. Within a couple of seconds `Build it` appears in Propose with an `updated` marker and the text `Marked updated.`
7. **Unblock a card.** Move `task-0001` to `Verify` with the menu (no confirmation), then to `Archive`: the confirmation's buttons are `Accept` (Enter) and `Cancel` (Esc). Press `Accept`. Archive reads `1/1`, `task-0001` has left Implement, and card 0003 now sits in the workable part of Implement with an `unblocked` marker and `Marked unblocked.`; the Blocked section reads `0 none`.

To stop: Ctrl-C in the server terminal, then `rm -rf "$KABAN_DATA_DIR"`. In my run I stopped my own server, removed the scratch folder and left nothing running.

## 7. What the owner is asked to decide

Accept the web board as it stands, with the second review's open items (section "Second review", findings 1 to 7 and the three partly resolved ones) carried to the next change; or accept after one more small fix round covering new findings 1 and 2, the three partly resolved items and his answers on findings 3 and 4; or ask for more.

## After the Verify gate (2026-11-28)

**The decision.** The owner chose to fix the small items, then archive. Two choices came with it: a refused create is named in its notice, and a dependency entry that is not a card id counts as blocking (reversing the earlier rule that ignored it).

**The specs.** From 90 requirements and 202 scenarios to 92 and 209 as the planner described it: 8 scenarios added, 1 removed (the one saying a malformed dependency entry is ignored), 2 changed. **I counted the spec folder just now and it holds 92 requirements and 210 scenarios, one more than that.** The verifier's coverage list has 209; the one scenario in the specs without a check is "Every card read refused" (requirement "Refused card read", `web-app-shell`), which matches the wording change described below. I did not establish when it was written; treat it as having no external check yet.

**What the round fixed.**
- A failed create's notice names the card.
- A malformed dependency keeps its card in Blocked, as an unreadable dependency, until a list read drops the entry.
- A hidden page no longer reopens its stream when its timers run late (a browser slows a hidden tab's timers, and the sleep detection read each gap as a sleep); becoming visible reopens it once.
- A voided confirmation moves focus to the card only if focus was inside the confirmation.
- Each notice returns focus to its own card.
- A refused first read of a board's cards shows the server's text, not "unreachable".
- From the second review, with no scenario: the block on sending a move while disconnected now also sits where the move starts, not only in the dialog's button.

**The builder's gate, as the builder reports** (I did not rerun it): 311 unit and component tests in 24 files, all passing, with typecheck, lint, format, build, the built-files check and the contrast check; the final build finished at 08:05:12 UTC. The builder reverted five of its fixes in turn and eight tests failed, as they should.

**The external checks, as the verifier reports** (I did not rerun them): each of the 209 scenarios it lists has a check in Chromium and in WebKit. On the final build, one whole-suite run gave 208 of 209 in each browser. The one failure was "Card read refused with 500", where the spec was silent: the app re-reads the cards the moment its stream connects, that read succeeds, and the refusal is replaced within milliseconds. The check now passes if the server's text appeared and neither "unreachable" message ever did, and the scenario's wording is being made explicit. Then three consecutive confirming runs with nothing changed between them: Chromium 209 of 209 in 427, 426 and 426 seconds; WebKit 209 of 209 in 461, 460 and 461 seconds. The check for the changed wording (see the count above) was not part of those runs.

**No third review.** The code changed in this round was not looked at again by an independent reviewer. Only the builder's own tests and the external checks have seen it.

**Still not shown**, unchanged from sections 5 and "Second review": Safari itself; a hand walk through the scenarios by a person (task 4.12, carried as a known gap); real assistive technology; a silently dead stream. Five small points are recorded as known limits in the design's risks, instead of scenarios:
- An open but silent stream while the machine is awake shows `Live` until the server sends a named periodic event.
- Enter in the composer while a create is in flight gives no feedback.
- Closing the composer during a create that then fails loses the optional values (the notice still names the card).
- Losing the connection is announced up to three times.
- The status region keeps only its last 10 entries.

**Added after this section was written, before archiving.** The 210th scenario, "Every card read refused", was written to make an unstated point explicit: a refused read of a board's cards is shown with the server's text and stays only until a later read succeeds. Its check now exists, and the check of "Card read refused with 500" was updated to the reworded scenario. As the verifier reports: both checks passed three times in a row in Chromium and in WebKit, and one more run of the whole suite passed 210 of 210 in each browser (430 and 465 seconds), on the same build with nothing rebuilt in between. Separately, the builder's gate was run once more before archiving (exit status 0, 311 tests), and the output it built was byte for byte the same as the build the external checks had run on, compared by checksum of every file. So every scenario of this change has passed in both browsers on the archived build; what the report lists as not shown still stands.
