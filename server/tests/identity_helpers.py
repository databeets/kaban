"""An app with identity on, and tokens made up at run time."""

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient

from kaban.api import create_app
from kaban.board_service import BoardService
from kaban.events import AnyEvent, EventHub, EventIdGenerator, Subscription
from kaban.markdown_store import MarkdownStore
from kaban.tokens import (
    Entry,
    new_id,
    new_token,
    read_tokens_file,
    token_hash,
    write_tokens_file,
)

CREATED = "2026-01-02T03:04:05Z"


def unknown_token() -> str:
    """A token of the right form that no tokens file holds."""
    return new_token()


def near_miss(token: str) -> str:
    """The token with its last character replaced by another hex digit."""
    return token[:-1] + ("0" if token[-1] != "0" else "1")


def add_token(tokens_file: Path, actor: str) -> tuple[str, str]:
    """Add a token for `actor` to the file; return the token and its entry id."""
    entries = read_tokens_file(tokens_file) if tokens_file.exists() else []
    token = new_token()
    entry = Entry(
        id=new_id(e.id for e in entries),
        actor=actor,
        created=CREATED,
        sha256=token_hash(token),
    )
    write_tokens_file(tokens_file, [*entries, entry])
    return token, entry.id


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


@dataclass
class Identity:
    """A running app with identity on, the owner's and the dispatcher's tokens."""

    client: TestClient
    app: FastAPI
    hub: EventHub
    data_dir: Path
    tokens_file: Path
    owner: str
    dispatcher: str

    @property
    def o(self) -> dict[str, str]:
        return bearer(self.owner)

    @property
    def d(self) -> dict[str, str]:
        return bearer(self.dispatcher)

    def subscribe(self) -> Subscription:
        return self.hub.subscribe(None)

    def cards(self, board: str = "alpha") -> list[dict[str, Any]]:
        response = self.client.get(f"/api/v1/boards/{board}/cards")
        assert response.status_code == 200
        cards: list[dict[str, Any]] = response.json()["cards"]
        return cards

    def card(self, title: str = "A card", board: str = "alpha") -> dict[str, Any]:
        response = self.client.post(
            f"/api/v1/boards/{board}/cards", json={"title": title}, headers=self.o
        )
        assert response.status_code == 201, response.text
        card: dict[str, Any] = response.json()
        return card


def drain(subscription: Subscription) -> list[AnyEvent]:
    """Every event the subscriber has received so far."""
    events: list[AnyEvent] = []
    while not subscription.queue.empty():
        events.append(subscription.queue.get_nowait())
    return events


def build_identity_app(
    data_dir: Path, tokens_file: Path, web_dir: Path | None = None
) -> tuple[FastAPI, EventHub]:
    hub = EventHub()
    service = BoardService(MarkdownStore(data_dir), hub, EventIdGenerator())
    return create_app(service, hub, web_dir=web_dir, tokens_file=tokens_file), hub


@contextmanager
def identity_app(tmp_path: Path) -> Iterator[Identity]:
    """Identity on, tokens for `owner` and `dispatcher`, and board `alpha`."""
    folder = tmp_path / "keys"
    folder.mkdir()
    tokens_file = folder / "tokens.json"
    owner, _ = add_token(tokens_file, "owner")
    dispatcher, _ = add_token(tokens_file, "dispatcher")
    data_dir = tmp_path / "data"
    app, hub = build_identity_app(data_dir, tokens_file)
    with TestClient(app, base_url="http://localhost") as client:
        response = client.post(
            "/api/v1/boards",
            json={"key": "alpha", "name": "Alpha"},
            headers=bearer(owner),
        )
        assert response.status_code == 201, response.text
        yield Identity(client, app, hub, data_dir, tokens_file, owner, dispatcher)
