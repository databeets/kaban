# OpenSpec (Retired Markdown-Era Archive)

The early Markdown-storage OpenSpec specification and change archive (~37k lines previously under `openspec/specs/` and `openspec/changes/`) was retired after Kaban migrated from Markdown card files to the single-writer SQLite WAL store (`server/src/kaban/sqlite_store.py`).

Many of those early specs contradicted the current SQLite-backed implementation (for example, describing Markdown card files and directory-move board deletion). Keeping contradictory specs creates drift, so they were removed.

## Authoritative Contract

The authoritative API, schema, and behavioral contract is now enforced directly by:

- **OpenAPI snapshots & client type checks**: `cli/tests/openapi.snapshot.json`, `cli/tests/openapi.identity.snapshot.json`, and `web/src/api/` type checks
- **Test suites**: `server/tests/`, `cli/tests/`, `web/src/**/*.test.*`, and `e2e/`

`openspec/config.yaml` remains in place in case OpenSpec is explicitly requested for a larger future change.
