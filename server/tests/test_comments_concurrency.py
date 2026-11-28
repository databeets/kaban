"""Simultaneous comments against the real running server (review round 1)."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx

from tests.process_helpers import base_env, running_server

OWNER = {"actor": "owner"}


def post_status(url: str, body: dict[str, str]) -> int:
    return httpx.post(url, json=body, timeout=10).status_code


def test_simultaneous_answers_and_adds(tmp_path: Path) -> None:
    data = tmp_path / "data"
    with running_server(tmp_path, base_env(KABAN_DATA_DIR=data)) as server:
        api = f"{server.url}/api/v1/boards"
        httpx.post(api, json={"key": "alpha", "name": "Alpha", **OWNER})
        with ThreadPoolExecutor(max_workers=20) as pool:
            # Five answers at once to one question, ten rounds: exactly one succeeds.
            for _ in range(10):
                card = httpx.post(
                    f"{api}/alpha/cards", json={"title": "A", **OWNER}
                ).json()
                url = f"{api}/alpha/cards/{card['id']}/comments"
                asked = httpx.post(url, json={"kind": "question", "text": "?", **OWNER})
                assert asked.status_code == 201
                answer = {"kind": "answer", "answers": "c1", "text": "y", **OWNER}
                statuses = sorted(
                    pool.map(
                        post_status,
                        [url] * 5,
                        [answer] * 5,
                    )
                )
                assert statuses == [201, 409, 409, 409, 409]
                listed = httpx.get(url).json()["comments"]
                assert [c["id"] for c in listed] == ["c1", "c2"]
            # Twenty adds at once to one card: ids c1 to c20 with no gap and no repeat.
            card = httpx.post(f"{api}/alpha/cards", json={"title": "B", **OWNER}).json()
            url = f"{api}/alpha/cards/{card['id']}/comments"
            answers = list(
                pool.map(
                    lambda n: httpx.post(
                        url, json={"text": f"n{n}", **OWNER}, timeout=10
                    ),
                    range(20),
                )
            )
        assert all(answer.status_code == 201 for answer in answers)
        ids = sorted(int(answer.json()["id"][1:]) for answer in answers)
        assert ids == list(range(1, 21))
        listed = httpx.get(url).json()["comments"]
        assert [c["id"] for c in listed] == [f"c{n}" for n in range(1, 21)]
        card_read = httpx.get(f"{api}/alpha/cards/{card['id']}").json()
        assert card_read["comment_count"] == 20
