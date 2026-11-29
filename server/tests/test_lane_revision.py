"""`lane_revision`: the revision at which a card entered its current lane."""

import pytest
from fastapi.testclient import TestClient

from kaban.models import Card, InvalidValue
from tests.helpers import make_board, make_card, move

STAMP = "2026-11-27T18:02:11Z"


def card_with(revision: int, lane_revision: int) -> Card:
    return Card(
        id="task-0001",
        board="alpha",
        title="T",
        lane="inbox",
        revision=revision,
        created=STAMP,
        updated=STAMP,
        lane_revision=lane_revision,
    )


@pytest.mark.parametrize("lane_revision", [0, -1, 4, True, 1.0, "1"])
def test_domain_refuses_a_bad_lane_revision(lane_revision: object) -> None:
    with pytest.raises(InvalidValue):
        card_with(3, lane_revision)  # type: ignore[arg-type]


@pytest.mark.parametrize("lane_revision", [1, 3])
def test_domain_accepts_one_up_to_the_revision(lane_revision: int) -> None:
    assert card_with(3, lane_revision).lane_revision == lane_revision


def test_create_and_move_set_it(client: TestClient) -> None:
    make_board(client)
    card = make_card(client)
    assert (card["revision"], card["lane_revision"]) == (1, 1)
    moved = move(client, card, "needs-input").json()
    assert (moved["revision"], moved["lane_revision"]) == (2, 2)
    # A move to the lane the card is in changes nothing.
    again = move(client, card, "needs-input").json()
    assert (again["revision"], again["lane_revision"]) == (2, 2)
    later = move(client, card, "propose").json()
    assert (later["revision"], later["lane_revision"]) == (3, 3)


def test_list_carries_lane_revision(client: TestClient) -> None:
    make_board(client)
    move(client, make_card(client), "propose")
    [listed] = client.get("/api/v1/boards/alpha/cards").json()["cards"]
    assert (listed["revision"], listed["lane_revision"]) == (2, 2)
