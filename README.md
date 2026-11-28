# Kaban

Kaban is a kanban board that acts as the system of record for a personal "AI factory". Cards move through lanes (Inbox, Propose, Approve, Implement, Verify, Needs input, Archive), and moving a card triggers AI agent work.

Status: design stage, nothing built yet (as of 2026-11-27).

Stack: Python managed with `uv` (for now).

## Version 1 scope

- Backend only.
- Cards stored as Markdown files with YAML frontmatter.
- An HTTP API over those cards.
- A stream of `card.moved` events, available live and by polling.
- Seven lanes: Inbox, Propose, Approve, Implement, Verify, Needs input, Archive.

## Planned layout

- `server/`: the backend (first).
- `web/`: the web frontend (later, same repo).
- The macOS app will live in its own repo.

## Setup

- Install the OpenSpec CLI, for example with Homebrew: `brew install openspec`.
- Turn off its usage telemetry before first use: `openspec config set telemetry.enabled false`. In containers and other non-interactive runs, set `OPENSPEC_TELEMETRY=0` instead.

## How work is done here

- Requirements live as OpenSpec changes in `openspec/`.
- Checks are written from the scenarios before the implementation.

## Licence

Not chosen yet. Not released.
