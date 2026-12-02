# AGENTS.md

Instructions for AI coding agents working in this repo.

- No code, assets or text from any earlier implementation of Kaban may be used.
- Public repository on `github.com/databeets`. Commit and push only when the owner asks.
- Contract truth lives in the OpenAPI snapshots (`cli/tests/openapi*.snapshot.json`, `web/src/api/` type checks) and the `server/`, `cli/`, `web/`, and `e2e/` test suites. OpenSpec is not required for every change; use it only when explicitly requested for larger changes.
- Keep tests aligned with every behavioral or API change across `server/`, `cli/`, `web/`, and `e2e/`.
- The stack is Python managed with `uv` (plus React/TypeScript/Vite for `web/`). Keep the HTTP API and event shape free of anything Python-specific: a later rewrite in another language must be able to pass the same contract tests.
- Nothing personal or employer-related goes into the repo.
- OpenSpec telemetry stays off. If `openspec config get telemetry.enabled` does not print `false` in your environment, run `openspec` with `OPENSPEC_TELEMETRY=0` set.
