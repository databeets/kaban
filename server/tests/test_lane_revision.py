"""`lane_revision`: the revision at which a card entered its current lane."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from kaban.frontmatter import card_from_text, card_to_text
from kaban.models import Card, InvalidValue
from tests.helpers import build_app, make_board, make_card, move, snapshot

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


def test_file_has_lane_revision_right_after_revision() -> None:
    text = card_to_text(card_with(3, 2))
    lines = text.split("\n")
    assert lines[lines.index("revision: 3") + 1] == "lane_revision: 2"
    assert card_from_text(text) == card_with(3, 2)


def test_file_without_lane_revision_reads_as_the_revision() -> None:
    text = card_to_text(card_with(3, 2)).replace("lane_revision: 2\n", "")
    assert card_from_text(text).lane_revision == 3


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


def test_old_file_is_read_as_lane_revision_equal_to_revision_and_left_alone(
    tmp_path: Path,
) -> None:
    data = tmp_path / "data"
    with TestClient(build_app(data), base_url="http://localhost") as client:
        make_board(client)
        card = make_card(client)
        move(client, card, "propose")
        move(client, card, "verify")  # revision 3
    path = data / "boards/alpha/cards/task-0001.md"
    path.write_text(path.read_text().replace("lane_revision: 3\n", ""))
    before = snapshot(data)
    assert b"lane_revision" not in before["boards/alpha/cards/task-0001.md"]

    with TestClient(build_app(data), base_url="http://localhost") as client:
        read = client.get("/api/v1/boards/alpha/cards").json()["cards"][0]
        assert (read["revision"], read["lane_revision"]) == (3, 3)
        assert snapshot(data) == before
