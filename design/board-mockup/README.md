# Board mock-up

A static, clickable mock-up of the Kaban web board, the approved visual reference for the web app as of 2026-11-27 (its fourth revision). It shows the intended look and feel: Trello-like lanes with cards dragged between them, laid out densely for one person.

The behaviour of the app is defined by the OpenSpec change `add-web-board` (`../../openspec/changes/add-web-board/`), not by this mock-up. Where the two disagree, the specs win. The mock-up is not part of the build.

## How to open it

Open `index.html` in a browser. It is one self-contained file and needs no network and no server. All data is invented sample data held in the page.

Things to try: switch boards with the board tabs or **More** (including the empty `sandbox` board and **New board**), drag cards between lanes and onto the Archive rail, drag a card out of Approve or Verify to see the confirmation, open Archive and show the older cards, press `N` or **New card**, switch **Compact / Comfortable** and **Auto / Light / Dark**, and narrow the window to see the lane navigator.

The dashed **Mock-up controls** box in the bottom right corner simulates the server (a live change, a blocking card reaching Archive, a dropped connection, going offline). It is not part of the app.

URL options used for the screenshots: `?theme=dark&density=comfortable&demo=tour|drag|detail|offline|unblock|confirm|archive|more|nav|empty`, plus `boards=1` for a single board.

## What is a requirement, what is visual, what is later

The proposal of `add-web-board` sorts every behaviour shown here into one of three groups, in the table "The mock-up's behaviours, sorted" in [proposal.md](../../openspec/changes/add-web-board/proposal.md):

- **Requirements:** specified in that change's specs and checked from outside.
- **Visual design:** follow this mock-up, but are not specified or checked as behaviour (colours, tags, goal colours, drag lift, empty-lane texts, explanatory copy in the gate confirmation, and similar).
- **Later:** shown here but not built in the first slice (the live-change toast with Show, Undo, the per-lane `+`, the card detail panel, card totals per board in More). The waiting badges on the board tabs and in More are a requirement.

## Palette update (2026-11-28)

The owner accepted the colours the built app uses as the reference. The colour values in `index.html` now match `web/src/styles/tokens.css` in both themes: in the light set `--ink3` is `#555e6b`, `--ok` is `#167a3d` and `--bad` is `#b5312a`, darkened so that text meets WCAG AA contrast; `--g6` to `--g8` were added to both sets for the app's eight goal colours; the count in the "Needs input" header is no longer drawn at 80% opacity and archived cards at 90% instead of 82%. Layout and content are unchanged. The screenshots below were taken before this update and show the earlier values.

## Screenshots

At 1x, from the final revision.

| File | Shows |
| --- | --- |
| [compact-light-1440.png](compact-light-1440.png) | The board, Compact density, light theme, 1440 px wide |
| [compact-dark-1440.png](compact-dark-1440.png) | The same in the dark theme |
| [comfortable-light-1440.png](comfortable-light-1440.png) | Comfortable density, light theme |
| [navigator-compact-light-900.png](navigator-compact-light-900.png) | 900 px wide, with the lane navigator ("Jump to") |
| [implement-blocked-light.png](implement-blocked-light.png), [implement-blocked-dark.png](implement-blocked-dark.png) | The Implement lane with its Blocked section, just after a card became unblocked |
| [gate-confirmation-compact-light-1440.png](gate-confirmation-compact-light-1440.png) | The confirmation when a card leaves Approve |
| [archive-open-compact-light-1440.png](archive-open-compact-light-1440.png) | Archive opened, with older cards hidden behind the toggle |
| [more-menu-compact-light-1440.png](more-menu-compact-light-1440.png) | The board tabs and the More menu |
| [offline-compact-dark-900.png](offline-compact-dark-900.png) | Offline: banner, and moving and adding disabled |
| [empty-board-compact-dark-1440.png](empty-board-compact-dark-1440.png) | An empty board |
