"""Save a running Kaban server's OpenAPI document for the contract tests.

Run it whenever the server's API changes, from `cli/`, with a server running:

    uv run python scripts/snapshot_openapi.py [http://127.0.0.1:4100]

The address defaults to `KABAN_URL`, else `KABAN_PORT`, else port 4100. Only the
standard library is used, like the client.
"""

import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

SNAPSHOT = Path(__file__).parent.parent / "tests" / "openapi.snapshot.json"


def default_address() -> str:
    port = os.environ.get("KABAN_PORT") or "4100"
    return os.environ.get("KABAN_URL") or f"http://127.0.0.1:{port}"


def main() -> int:
    address = (sys.argv[1] if len(sys.argv) > 1 else default_address()).rstrip("/")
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
    SNAPSHOT.write_text(
        json.dumps(document, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(f"saved {SNAPSHOT.name} from {url}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
