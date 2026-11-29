# Kaban E2E Smoke Suite

Lean end-to-end checks exercising the real `kaban-server`, `kaban mcp` CLI, and built `web/dist/` app.

## Prerequisites

- `server/` synced (`cd ../server && uv sync`)
- `cli/` synced (`cd ../cli && uv sync`)
- `web/` built (`cd ../web && npm run build`)
- Playwright browser installed (`uv run playwright install chromium`)

## Running

```bash
cd e2e
uv sync
uv run pytest
```

Options:

- WebKit instead of Chromium: `uv run pytest --browser webkit` (or `KABAN_E2E_BROWSER=webkit`)
- MCP SDK checks only: `uv run pytest test_mcp_sdk_e2e.py`
- Browser smoke checks only: `uv run pytest test_web_smoke.py`
