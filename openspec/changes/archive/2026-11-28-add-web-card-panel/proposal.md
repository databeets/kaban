# Proposal

## Why

The board holds cards that wait on the owner's decision, but the web board shows only each card's face: he can neither read a card's text there nor write his decision onto it. The server side, `add-card-read-and-edit`, now gives every client a way to read one card with its body and to edit it safely when others edit at the same time. This change uses it to give the web board a card panel.

The change is done when, in a browser pointed at the app and a running Kaban server, the owner can:

- open any card from the board, with the mouse or the keyboard;
- read all of it, including its text;
- change its fields and its text, and save;
- see that no edit of his is ever silently lost, and that no save of his silently overwrites someone else's.

The same page is shown inside a window of the Kaban Mac app, so the panel must work with keyboard and mouse, in a narrow window, and without browser dialogs.

## What Changes

- **A card panel.** A click on a card, or Enter while the card has keyboard focus, opens a panel over the board, as a modal dialog.
  - It shows the card's read-only values (`Id`, `Lane`, `Revision`, `Created`, `Updated`) and every field the server lets a client edit, with its text.
  - The text is shown and edited as plain text, line breaks kept. Markdown is not rendered.
  - `Close` or Escape closes it, and focus returns to the card.
- **The open card is in the address:** `/boards/<key>/cards/<id>`. Reloading or opening that address shows the same card, and the browser's back button closes the panel.
- **Editing and saving.**
  - The fields are those of the add-card form, plus `Change`, `AI budget`, `External reference` and `Text`, with the same checks before sending and a message at the field.
  - Nothing is saved until the owner asks. `Save` sends one `PATCH` naming only the changed fields, based on the revision the panel last read.
  - The tile on the board follows the saved values at once.
- **No lost or silent overwrites.**
  - When the server answers that the card changed meanwhile (409 with the current card), the panel keeps what the owner typed and takes the current card's values for the fields he did not touch.
  - For each field changed on both sides, it shows the current value beside his, with `Use current <field>`. He can then save again on top of the current card.
  - When the card changes elsewhere while the panel is open, a panel without unsaved changes shows the new state; one with unsaved changes says so and keeps the draft.
  - Closing with unsaved changes asks first, inside the page.
- **Failures and limits.**
  - The panel handles a card that is gone, a server it cannot reach, a refused save and a card file changed by hand. In each case it says what happened and keeps what was typed.
  - While the live connection is down, the fields stay editable, but saving and moving wait until the connection is back.
  - An edit larger than the server's 1 MB limit is not sent.
- **Moving from the panel.** The panel offers the board's move control with the same gate confirmation, and its moves carry the revision the panel shows.
- **Edits made elsewhere reach the board.** The app now listens to `card.updated` events: an edited card's tile shows its new title and fields within two seconds, marked `updated`.
- **Keyboard on the board:** Enter on a focused card now opens its panel; the move control and Shift with an arrow key still move it. `N` does not open the composer while a panel is open.

### What is left to later changes

| Not in this change | Left to |
| --- | --- |
| Comments and questions on a card, and answering an agent from the panel | The comments and questions change (with the way back from Needs input) |
| Rendering the text as Markdown | A change of its own, since it renders untrusted text |
| Runs and agent activity on a card | The dispatcher's changes |
| Boards with their own lanes | The per-board lanes change; the panel uses today's seven lanes |
| Deleting a card | A later change; the API has no delete |
| Keeping a draft across a reload or a closed window | Later, if needed (see Remaining assumptions) |

## Capabilities

### New Capabilities

- `web-card-panel`: opening a card from the board, the panel and its address, what it shows, editing and checking its fields, saving, stale saves and comparing with the current card, changes from elsewhere, failures, moving from the panel, and its keyboard, focus and narrow-window behaviour.

### Modified Capabilities

- `web-app-shell`:
  - "Writes are JSON" now also covers PATCH, which sends `null` to clear a field.
  - "Works under the content security policy" extends the whole-flow scenario to the panel.
  - "Status announcements" adds saved edits.
  - "Page not found" accepts the card address.
- `web-boards`: "Board in the address" also accepts the card address.
- `web-board-view`: "Card description for assistive technology" says that Enter opens the card.
- `web-card-create`: "Open the composer": `N` does nothing while a card panel is open.
- `web-live-updates`: adds "Edits made elsewhere" (`card.updated` updates the tile and marks it).

## Impact

- **Code:** `web/` only. Expected changes:
  - a new panel module;
  - a card route in the router;
  - new client calls and types;
  - the stream listens to `card.updated`;
  - the board opens the panel, follows edits and keeps the background inert while the panel is open.
  - Nothing in `server/` changes.
- **API used:**
  - `GET` and `PATCH /api/v1/boards/<board>/cards/<id>`, both from `add-card-read-and-edit`, which must be built and archived first;
  - `revision` in the move body;
  - the `card.updated` event.
  - The card list is still read without bodies.
  - The API snapshot used by the contract test is refreshed from a server with that change.
- **Dependencies:** none added.
- **Writes** keep `"actor": "owner"`, as for creates and moves.
- **Black-box checks:** the verifier writes new ones from this change. An existing check that pressed Enter on a card to open its move menu would now open the panel (see Remaining assumptions, 4).

## Decided by the orchestrator for the owner (2026-11-28)

The owner suspended per-change approval for this project and reviews at the end. These were decided in his place:

1. A card opens from the board with a click on it, or with Enter when it has keyboard focus. It shows in a panel over the board, as a dialog, with every field of the card and its text.
2. The text is shown and edited as plain text, with line breaks kept, and is not rendered as Markdown in this change.
3. Editing covers the card's own fields the server lets a client edit (title, text, type, goal, impact, urgency, source, repo, change, dependencies, budget and external reference), with the add-card form's rules. The lane changes by a move, offered with the board's control and gate confirmation.
4. Saving sends one edit based on the revision the panel last read. There is no autosave.
5. On a stale-revision refusal, the panel keeps the draft, shows what the card is now, and lets the owner compare, carry on and save again on top of the current card. Nothing typed is lost without his choice.
6. When the card changes elsewhere while the panel is open, a panel without unsaved changes shows the new state. With unsaved changes, it says so and keeps the draft.
7. Closing with unsaved changes asks first. Escape and a close control close the panel, and focus returns to the card.
8. The open card is part of the page's address: a reload or opening the address again shows the same card, and back closes it.
9. Edits and moves send the actor the app already sends, `"owner"`.

## Remaining assumptions

Decided by the planner while writing the specs, each with its reason. Correct any at review.

1. **The address is `/boards/<key>/cards/<id>`.** It extends the existing `/boards/<key>`, and the server already answers it with the app.
2. **One form, always editable.** There is no separate read view or edit mode: opening a card shows its values in fields. A mode switch would add a step for no protection, since nothing is saved until `Save`.
3. **Field labels.** The add-card form's labels are kept. The new fields are labelled `Text` (the body), `Change`, `AI budget` (US dollars) and `External reference`. The read-only values are `Id`, `Lane`, `Revision`, `Created` and `Updated`. These are plain names in the add-card form's manner.
4. **Enter on a card opens the panel instead of the move menu.** This follows the orchestrator's decision 1, and the move control is still one Tab away. As built, Enter on a card opened its move menu. No spec said so, but the card's description did, and an existing check may rely on it. **Risky; see the report.**
5. **The panel is modal.** While it is open, the top bar and the board are out of reach (no Tab, no clicks, no drag, no `N`). The Notices and status regions stay available. This gives one clear focus scope for the keyboard and for screen readers, and it avoids edits and moves competing for one card.
6. **Focus.** On opening, focus goes to the panel's heading, not to a field, so that reading never changes a field by accident. On closing, focus returns to the card, or to `New card` when the card is not shown (for example, inside the closed Archive rail).
7. **What a save sends.** Only the fields that differ from the card last read: single-line text trimmed, `Text` as typed, a cleared optional field as `null`, `depends_on` as the whole list (`[]` when emptied). Sending only changes keeps stale saves narrow.
8. **Line endings.** A card text with Windows line breaks counts as unchanged when only the browser's own line-break handling differs. Once the owner edits the text, it is saved with plain line breaks. Without this, opening and saving any field would rewrite such a text.
9. **The size limit.** An edit larger than 1,048,576 bytes is not sent, and a message shows at `Text`. This is the server's limit, checked before sending, as the add-card form checks characters.
10. **Fields are read-only while a save waits**, at most 10 seconds. The draft is then exactly what was sent, which makes the answer easy to apply.
11. **Stale saves are merged per field.**
    - Fields only the owner changed keep his value.
    - Fields only someone else changed take the current value.
    - Fields both changed show the current value beside his, with `Use current <field>`.
    - There is no automatic merge inside the text: the owner sees both texts and chooses.
12. **A change elsewhere seen while the owner edits only says so.** The draft is not rebased then. The next save gets the stale refusal and the comparison of assumption 11, so there is one merge path, not two.
13. **Moves from the panel send `revision`.** A gate decision is then refused if the card changed after he read it, which is what the server's optional revision is for. Moves from the board stay as they are.
14. **Offline.** The panel opens and reads cards while the connection is down, if the server answers. Fields stay editable and `Save` and the move control are disabled, as the composer keeps text while `Add card` is disabled.
15. **A reload or closing the window does not ask.** Browser dialogs are ruled out (`web-app-shell`, "No blocking dialogs"), and keeping drafts in storage is a later change. A reload with unsaved changes loses them. **Risky; see the report.**
16. **Card not found.** An id in the address that the board does not have, or that is not a card id, shows `Card <id> not found` in the panel. An unknown board shows the existing `Board <key> not found`.
17. **The dependency picker leaves out cycles.** Besides the card itself and cards already picked, it does not offer cards that depend on this one, directly or through others, since the server would refuse them.
18. **Narrow windows.** The panel works from 600 pixels wide. That is below the board's 900-pixel layout, and leaves room for a small Mac app window.
19. **Edits elsewhere reach the tile by reading that one card.** The event names fields but not values, so the board reads the card instead of the whole list. The card is marked `updated` like a move from elsewhere.
20. **Saving is announced** in the page's status region (`<id> saved`), like moves and new cards.
21. **Keyboard shortcuts.** Enter in a single-line field saves, as Enter adds a card in the composer. Command or Control with Enter saves from any field, including `Text`, where Enter alone starts a new line.
