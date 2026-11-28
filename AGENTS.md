# AGENTS.md

Instructions for AI coding agents working in this repo.

- No code, assets or text from any earlier implementation of Kaban may be used.
- This repo is local only. Never add a remote, push, or create a GitHub repo. Commit only when the owner asks.
- Specs first: an OpenSpec change with scenarios is approved before any code is written.
- Checks are written from the scenarios before the implementation. Whoever implements does not edit the checks.
- The stack is Python managed with `uv`. Keep the HTTP API, the event shape and the card file format free of anything Python-specific: a later rewrite in another language must be able to pass the same checks.
- Nothing personal or employer-related goes into the repo.
- OpenSpec telemetry stays off. If `openspec config get telemetry.enabled` does not print `false` in your environment, run `openspec` with `OPENSPEC_TELEMETRY=0` set.
