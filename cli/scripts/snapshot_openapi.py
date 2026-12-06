"""Save a running Kaban server's OpenAPI document for the contract tests.

Run it whenever the server's API changes, from `cli/`, with a server running:

    uv run python scripts/snapshot_openapi.py [http://127.0.0.1:4180 [file name]]

The file name, in `tests/`, defaults to `openapi.snapshot.json`; the contract tests
also read `openapi.identity.snapshot.json`, saved from a server with identity on.

The address defaults to `KABAN_URL`, else `KABAN_PORT`, else port 4180. Only the
standard library is used, like the client.
"""

import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

TESTS = Path(__file__).parent.parent / "tests"
DEFAULT_NAME = "openapi.snapshot.json"


def default_address() -> str:
    port = os.environ.get("KABAN_PORT") or "4180"
    return os.environ.get("KABAN_URL") or f"http://127.0.0.1:{port}"


def main() -> int:
    address = (sys.argv[1] if len(sys.argv) > 1 else default_address()).rstrip("/")
    name = sys.argv[2] if len(sys.argv) > 2 else DEFAULT_NAME
    if Path(name).name != name or not name.endswith(".json"):
        print(f"snapshot_openapi: not a snapshot file name: {name}", file=sys.stderr)
        return 2
    snapshot = TESTS / name
    url = f"{address}/api/openapi.json"
    # No proxies: the server is on this machine (the client ignores them too).
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(url, timeout=10) as response:
            document = json.load(response)
    except (OSError, ValueError) as error:
        print(f"snapshot_openapi: cannot read {url}: {error}", file=sys.stderr)
        return 1
    if not isinstance(document, dict) or "paths" not in document:
        print(f"snapshot_openapi: {url} is not an OpenAPI document", file=sys.stderr)
        return 1
    snapshot.write_text(
        json.dumps(document, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(f"saved {snapshot.name} from {url}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
