"""Shorthands for the run scenarios: a card in `propose`, claims and reports."""

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from kaban.events import AnyEvent, EventHub, Subscription
from tests.helpers import OWNER, build_app_and_hub

DISPATCHER = {"actor": "dispatcher"}
TIMESTAMP = r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$"
SUMMARY_KEYS = {"id", "state", "runner", "claimed_by", "claimed", "started", "ended"}
RUN_KEYS = [
    "id", "board", "card", "lane", "lane_revision", "state", "skill", "runner",
    "claimed_by", "reporter", "claimed", "started", "ended", "end_reason",
    "ended_by", "cost_usd", "question", "note",
]  # fmt: skip


@dataclass
class Board:
    """A TestClient on a fresh data directory, the hub, and the run shorthands."""

    client: TestClient
    hub: EventHub
    data_dir: Path

    def board(self, key: str = "alpha", workflow: Any = None) -> None:
        body: dict[str, Any] = {"key": key, "name": key.title(), **OWNER}
        if workflow is not None:
            body["workflow"] = workflow
        response = self.client.post("/api/v1/boards", json=body)
        assert response.status_code == 201, response.text

    def card(self, board: str = "alpha", **fields: Any) -> str:
        response = self.client.post(
            f"/api/v1/boards/{board}/cards", json={"title": "A card", **OWNER, **fields}
        )
        assert response.status_code == 201, response.text
        card_id: str = response.json()["id"]
        return card_id

    def move(self, card: str, lane: str, board: str = "alpha", **body: Any) -> Any:
        return self.client.post(
            f"/api/v1/boards/{board}/cards/{card}/move",
            json={"lane": lane, **OWNER, **body},
        )

    def moved(self, card: str, lane: str, board: str = "alpha", **body: Any) -> Any:
        response = self.move(card, lane, board, **body)
        assert response.status_code == 200, response.text
        return response.json()

    def in_propose(self, board: str = "alpha", **fields: Any) -> str:
        """A card created by `owner` and moved to `propose`: lane_revision 2."""
        card = self.card(board, **fields)
        self.moved(card, "propose", board)
        return card

    def claim(
        self, card: str, lane_revision: int = 2, board: str = "alpha", **body: Any
    ) -> Any:
        return self.client.post(
            f"/api/v1/boards/{board}/cards/{card}/runs",
            json={**DISPATCHER, "lane_revision": lane_revision, **body},
        )

    def claimed(self, card: str, lane_revision: int = 2, **body: Any) -> Any:
        response = self.claim(card, lane_revision, **body)
        assert response.status_code == 201, response.text
        return response.json()

    def report(
        self, card: str, run: str, state: str, board: str = "alpha", **body: Any
    ) -> Any:
        return self.client.post(
            f"/api/v1/boards/{board}/cards/{card}/runs/{run}/report",
            json={**DISPATCHER, "state": state, **body},
        )

    def reported(self, card: str, run: str, state: str, **body: Any) -> Any:
        response = self.report(card, run, state, **body)
        assert response.status_code == 200, response.text
        return response.json()

    def runs(self, card: str, board: str = "alpha") -> list[dict[str, Any]]:
        response = self.client.get(f"/api/v1/boards/{board}/cards/{card}/runs")
        assert response.status_code == 200, response.text
        runs: list[dict[str, Any]] = response.json()["runs"]
        return runs

    def run(self, card: str, run: str = "r1", board: str = "alpha") -> Any:
        response = self.client.get(f"/api/v1/boards/{board}/cards/{card}/runs/{run}")
        assert response.status_code == 200, response.text
        return response.json()

    def read(self, card: str, board: str = "alpha") -> Any:
        response = self.client.get(f"/api/v1/boards/{board}/cards/{card}")
        assert response.status_code == 200, response.text
        return response.json()

    def card_file(self, card: str, board: str = "alpha") -> Path:
        return self.data_dir / "boards" / board / "cards" / f"{card}.md"

    def runs_file(self, card: str, board: str = "alpha") -> Path:
        return self.data_dir / "boards" / board / "cards" / f"{card}.runs.jsonl"

    def listen(self) -> Subscription:
        return self.hub.subscribe()


def new_board(data_dir: Path) -> tuple[TestClient, EventHub]:
    app, hub = build_app_and_hub(data_dir)
    return TestClient(app, base_url="http://localhost"), hub


def events(subscription: Subscription) -> list[AnyEvent]:
    found: list[AnyEvent] = []
    while not subscription.queue.empty():
        found.append(subscription.queue.get_nowait())
    return found
