"""`previous_lane`: the lane a card was in before its current one."""

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from kaban.models import Card, InvalidValue, card_json
from tests.helpers import (
    OWNER,
    assert_error,
    build_app,
    make_board,
    make_card,
    move,
    snapshot,
)

STAMP = "2026-11-27T18:02:11Z"


def a_card(**fields: Any) -> Card:
    plain: dict[str, Any] = {
        "id": "task-0001",
        "board": "alpha",
        "title": "T",
        "lane": "inbox",
        "revision": 2,
        "created": STAMP,
        "updated": STAMP,
        "lane_revision": 2,
    }
    return Card(**{**plain, **fields})


# The domain


def test_a_lane_of_any_board_is_accepted_by_the_domain() -> None:
    card = a_card(lane="drafted", previous_lane="awaiting-decision")
    assert (card.lane, card.previous_lane) == ("drafted", "awaiting-decision")


@pytest.mark.parametrize("lane", ["Propose", "needs_input", "d", "updated", "", "a-"])
def test_lanes_must_have_the_slug_form(lane: str) -> None:
    with pytest.raises(InvalidValue, match="^lane"):
        a_card(lane=lane)
    with pytest.raises(InvalidValue, match="^previous_lane"):
        a_card(previous_lane=lane)


def test_card_json_has_previous_lane_after_lane_revision() -> None:
    keys = list(
        card_json(a_card(previous_lane="inbox", lane="propose"), with_body=True)
    )
    assert keys[keys.index("lane_revision") + 1] == "previous_lane"
    assert card_json(a_card(), with_body=False)["previous_lane"] is None


# Over HTTP


def test_new_card_has_no_previous_lane(client: TestClient) -> None:
    make_board(client)
    assert make_card(client)["previous_lane"] is None


def test_a_move_records_the_lane_left(client: TestClient) -> None:
    make_board(client)
    card = make_card(client)
    first = move(client, card, "propose").json()
    assert first["previous_lane"] == "inbox"
    second = move(client, card, "needs-input").json()
    assert second["previous_lane"] == "propose"
    read = client.get(f"/api/v1/boards/alpha/cards/{card['id']}").json()
    assert read["previous_lane"] == "propose"


def test_same_lane_move_keeps_previous_lane(client: TestClient) -> None:
    make_board(client)
    card = make_card(client)
    move(client, card, "propose")
    again = move(client, card, "propose").json()
    assert (again["previous_lane"], again["revision"]) == ("inbox", 2)


def test_an_edit_keeps_the_previous_lane(client: TestClient) -> None:
    make_board(client)
    card = make_card(client)
    assert move(client, card, "verify").json()["revision"] == 2
    edited = client.patch(
        f"/api/v1/boards/alpha/cards/{card['id']}",
        json={"revision": 2, **OWNER, "title": "New"},
    ).json()
    assert edited["previous_lane"] == "inbox"


def test_previous_lane_cannot_be_set_on_create(client: TestClient) -> None:
    make_board(client)
    response = client.post(
        "/api/v1/boards/alpha/cards",
        json={"title": "A", **OWNER, "previous_lane": "verify"},
    )
    assert_error(response, 400)
    assert client.get("/api/v1/boards/alpha/cards").json()["cards"] == []


def test_previous_lane_cannot_be_set_by_an_edit(
    client: TestClient, tmp_path: Path
) -> None:
    make_board(client)
    card = make_card(client)
    before = snapshot(tmp_path)
    response = client.patch(
        f"/api/v1/boards/alpha/cards/{card['id']}",
        json={"revision": 1, **OWNER, "previous_lane": "verify"},
    )
    assert_error(response, 400)
    assert snapshot(tmp_path) == before


def test_move_cannot_set_previous_lane(client: TestClient) -> None:
    make_board(client)
    card = make_card(client)
    response = client.post(
        f"/api/v1/boards/alpha/cards/{card['id']}/move",
        json={"lane": "propose", **OWNER, "previous_lane": "verify"},
    )
    assert_error(response, 400)


def test_previous_lane_survives_restart(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    with TestClient(build_app(data_dir), base_url="http://localhost") as client:
        make_board(client)
        card = make_card(client)
        move(client, card, "propose")
        move(client, card, "verify")
    with TestClient(build_app(data_dir), base_url="http://localhost") as client:
        read = client.get(f"/api/v1/boards/alpha/cards/{card['id']}").json()
        listed = client.get("/api/v1/boards/alpha/cards").json()["cards"]
    assert (read["lane"], read["revision"], read["previous_lane"]) == (
        "verify",
        3,
        "propose",
    )
    assert listed[0]["previous_lane"] == "propose"
