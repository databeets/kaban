"""Reading one card, editing it, and the revision rules, through the HTTP API."""

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.helpers import (
    OWNER,
    assert_error,
    build_app,
    make_board,
    make_card,
    move,
    snapshot,
)

CARD_KEYS = {
    "id", "board", "title", "lane", "type", "goal", "impact", "urgency", "source",
    "repo", "change", "depends_on", "ai_budget_usd", "external_ref", "revision",
    "lane_revision", "previous_lane", "created", "updated",
    # add-card-comments: the two comment keys on every card; add-runs: `run`.
    "comment_count", "open_questions", "run",
}  # fmt: skip


def card_url(card: dict[str, Any]) -> str:
    return f"/api/v1/boards/{card['board']}/cards/{card['id']}"


def edit(client: TestClient, card: dict[str, Any], **fields: Any) -> Any:
    """PATCH a card at the revision the caller last saw, unless told otherwise."""
    body = {"revision": card["revision"], **OWNER, **fields}
    return client.patch(card_url(card), json=body)


@pytest.fixture
def alpha(client: TestClient) -> TestClient:
    make_board(client)
    return client


@pytest.fixture
def data_dir(tmp_path: Path) -> Path:
    return tmp_path / "data"


# reading one card


def test_read_returns_the_created_card_with_its_body(alpha: TestClient) -> None:
    created = make_card(alpha, body="Steps:\n1. Look", impact=2)
    response = alpha.get(card_url(created))
    assert response.status_code == 200
    assert set(response.json()) == CARD_KEYS | {"body"}
    assert response.json() == created


def test_read_reflects_a_move(alpha: TestClient) -> None:
    card = make_card(alpha)
    moved = move(alpha, card, "verify").json()
    read = alpha.get(card_url(card)).json()
    assert read["lane"] == "verify"
    assert (read["revision"], read["updated"]) == (moved["revision"], moved["updated"])


def test_read_changes_nothing(alpha: TestClient, data_dir: Path) -> None:
    card = make_card(alpha)
    before = snapshot(data_dir)
    alpha.get(card_url(card))
    assert snapshot(data_dir) == before


def test_read_of_a_missing_card_is_404(alpha: TestClient) -> None:
    assert_error(alpha.get("/api/v1/boards/alpha/cards/task-999999"), 404)


def test_read_through_another_board_is_404(alpha: TestClient) -> None:
    make_board(alpha, "beta")
    other = make_card(alpha, "beta")
    assert_error(alpha.get(f"/api/v1/boards/alpha/cards/{other['id']}"), 404)


def test_read_of_an_unknown_board_is_404(alpha: TestClient) -> None:
    assert_error(alpha.get("/api/v1/boards/nosuch/cards/task-0001"), 404)


def test_list_still_has_no_bodies(alpha: TestClient) -> None:
    make_card(alpha, body="long text")
    [listed] = alpha.get("/api/v1/boards/alpha/cards").json()["cards"]
    assert set(listed) == CARD_KEYS


# editing


def test_edit_title_keeps_the_other_fields(alpha: TestClient) -> None:
    card = make_card(alpha, title="Old", impact=2, body="keep")
    response = edit(alpha, card, title="New", actor="agent:orchestrator")
    assert response.status_code == 200
    edited = response.json()
    assert set(edited) == CARD_KEYS | {"body"}
    assert edited == {
        **card,
        "title": "New",
        "revision": 2,
        "updated": edited["updated"],
    }
    assert edited["lane_revision"] == 1 and edited["body"] == "keep"


def test_edit_every_field_at_once(alpha: TestClient) -> None:
    other = make_card(alpha)
    card = make_card(alpha)
    fields: dict[str, Any] = {
        "title": "T2", "body": "B2", "type": "duty:triage", "goal": "g", "impact": 3,
        "urgency": 1, "source": "s", "repo": "r", "change": "c",
        "depends_on": [other["id"]], "ai_budget_usd": 2.5, "external_ref": "x-1",
    }  # fmt: skip
    edited = edit(alpha, card, **fields).json()
    assert {name: edited[name] for name in fields} == fields
    assert alpha.get(card_url(card)).json() == edited


def test_edit_body_is_replaced_not_appended(alpha: TestClient) -> None:
    card = make_card(alpha, body="First draft")
    assert edit(alpha, card, body="Decision: use files.").json()["body"] == (
        "Decision: use files."
    )
    assert alpha.get(card_url(card)).json()["body"] == "Decision: use files."


def test_edit_changes_revision_by_one_and_not_the_lane_or_identity(
    alpha: TestClient,
) -> None:
    card = move(alpha, make_card(alpha), "implement").json()
    card = {**card, "body": ""}
    edited = edit(alpha, card, goal="g1").json()
    for name in ("id", "board", "lane", "lane_revision", "created"):
        assert edited[name] == card[name]
    assert (edited["revision"], edited["lane_revision"]) == (3, 2)
    assert edited["updated"] >= card["updated"]


def test_lane_revision_follows_moves_not_edits(alpha: TestClient) -> None:
    card = make_card(alpha)
    moved = move(alpha, card, "needs-input").json()
    edit(alpha, moved, body="a question")
    read = alpha.get(card_url(card)).json()
    assert (read["revision"], read["lane_revision"]) == (3, 2)


def test_edit_file_matches_the_response(alpha: TestClient, data_dir: Path) -> None:
    card = make_card(alpha)
    edited = edit(alpha, card, title="New", body="Done.").json()
    text = (data_dir / "boards/alpha/cards" / f"{card['id']}.md").read_text()
    assert "title: New\n" in text and "revision: 2\n" in text
    assert f"updated: '{edited['updated']}'" in text
    assert text.split("---\n")[2].strip() == "Done."


def test_edit_that_changes_nothing_is_a_200_with_no_write(
    alpha: TestClient, data_dir: Path
) -> None:
    card = make_card(alpha, title="Same", impact=2)
    edit(alpha, card, body="b")  # move to revision 2 so we are not at the start
    card = alpha.get(card_url(card)).json()
    before = snapshot(data_dir)
    response = edit(alpha, card, title="Same", impact=2, body="b")
    assert response.status_code == 200 and response.json() == card
    assert snapshot(data_dir) == before


def test_two_clients_on_the_same_revision(alpha: TestClient) -> None:
    card = make_card(alpha)
    assert edit(alpha, card, title="A").status_code == 200
    response = edit(alpha, card, title="B")
    assert response.status_code == 409
    assert alpha.get(card_url(card)).json()["title"] == "A"


# null clears


def test_null_clears_an_optional_field(alpha: TestClient, data_dir: Path) -> None:
    card = make_card(alpha, impact=2, depends_on=[make_card(alpha)["id"]])
    cleared = edit(alpha, card, impact=None, depends_on=None, body=None).json()
    assert cleared["impact"] is None and cleared["depends_on"] == []
    assert cleared["body"] == ""
    text = (data_dir / "boards/alpha/cards" / f"{card['id']}.md").read_text()
    assert "impact" not in text and "depends_on" not in text


@pytest.mark.parametrize("name", ["title", "revision", "actor"])
def test_null_in_a_required_field_is_400(alpha: TestClient, name: str) -> None:
    card = make_card(alpha)
    body = {"revision": 1, "actor": "owner", "title": "X", name: None}
    assert_error(alpha.patch(card_url(card), json=body), 400)


# refusals without effect


@pytest.mark.parametrize(
    "fields",
    [
        {"actor": "owner"},  # no revision
        {"revision": 1},  # no actor
        {"revision": 1, "actor": "owner"},  # nothing to change
        {"revision": 1, "actor": " ", "title": "X"},
        {"revision": 1, "actor": "", "title": "X"},
        {"revision": 0, "actor": "o", "title": "X"},
        {"revision": -1, "actor": "o", "title": "X"},
        {"revision": "1", "actor": "o", "title": "X"},
        {"revision": 1.0, "actor": "o", "title": "X"},
        {"revision": True, "actor": "o", "title": "X"},
        {"revision": None, "actor": "o", "title": "X"},
        {"revision": 1, "actor": "o", "lane": "verify"},
        {"revision": 1, "actor": "o", "lane_revision": 1},
        {"revision": 1, "actor": "o", "id": "task-0002"},
        {"revision": 1, "actor": "o", "board": "beta"},
        {"revision": 1, "actor": "o", "created": "2020-01-01T00:00:00Z"},
        {"revision": 1, "actor": "o", "updated": "2020-01-01T00:00:00Z"},
        {"revision": 1, "actor": "o", "colour": "red"},
        {"revision": 1, "actor": "o", "title": "A\nB"},
        {"revision": 1, "actor": "o", "title": 5},
        {"revision": 1, "actor": "o", "impact": 4},
        {"revision": 1, "actor": "o", "impact": True},
        {"revision": 1, "actor": "o", "type": "bug"},
        {"revision": 1, "actor": "o", "ai_budget_usd": -1},
        {"revision": 1, "actor": "o", "depends_on": ["task-0099"]},
        {"revision": 1, "actor": "o", "depends_on": "task-0001"},
    ],
)
def test_invalid_edit_is_400_and_changes_nothing(
    alpha: TestClient, data_dir: Path, fields: dict[str, Any]
) -> None:
    card = make_card(alpha)
    before = snapshot(data_dir)
    assert_error(alpha.patch(card_url(card), json=fields), 400)
    assert snapshot(data_dir) == before


@pytest.mark.parametrize(
    "body", ["[]", '"x"', "null", "{", "", '{"revision": 1, "revision": 1}']
)
def test_edit_body_that_is_not_an_object_is_400(alpha: TestClient, body: str) -> None:
    card = make_card(alpha)
    response = alpha.patch(
        card_url(card), content=body, headers={"Content-Type": "application/json"}
    )
    assert_error(response, 400)


def test_invalid_body_is_400_before_a_stale_revision(alpha: TestClient) -> None:
    card = make_card(alpha)
    move(alpha, card, "propose")  # now at revision 2
    response = alpha.patch(
        card_url(card), json={"revision": 1, "actor": "owner", "impact": 4}
    )
    assert_error(response, 400)


def test_edit_of_a_missing_card_is_404_before_the_body_is_read(
    alpha: TestClient,
) -> None:
    url = "/api/v1/boards/alpha/cards/task-999999"
    assert_error(
        alpha.patch(url, json={"revision": 1, "actor": "o", "title": "X"}), 404
    )
    assert_error(alpha.patch(url, json={"title": None}), 404)


def test_edit_through_another_board_is_404(alpha: TestClient, data_dir: Path) -> None:
    make_board(alpha, "beta")
    other = make_card(alpha, "beta")
    before = snapshot(data_dir)
    response = alpha.patch(
        f"/api/v1/boards/alpha/cards/{other['id']}",
        json={"revision": 1, "actor": "owner", "title": "X"},
    )
    assert_error(response, 404)
    assert snapshot(data_dir) == before


# stale revisions


def test_stale_edit_is_409_with_the_current_card(
    alpha: TestClient, data_dir: Path
) -> None:
    card = make_card(alpha)
    move(alpha, card, "propose")
    before = snapshot(data_dir)
    response = edit(alpha, card, title="Late")  # based on revision 1
    assert response.status_code == 409
    body = response.json()
    assert set(body) == {"error", "card"} and body["error"]
    assert body["card"] == alpha.get(card_url(card)).json()
    assert body["card"]["revision"] == 2 and "body" in body["card"]
    assert snapshot(data_dir) == before


def test_revision_from_the_future_is_409(alpha: TestClient, data_dir: Path) -> None:
    card = make_card(alpha)
    before = snapshot(data_dir)
    response = edit(alpha, card, revision=9, title="X")
    assert response.status_code == 409
    assert response.json()["card"]["revision"] == 1
    assert snapshot(data_dir) == before


def test_a_refused_edit_leaves_the_card_editable(alpha: TestClient) -> None:
    card = make_card(alpha)
    assert edit(alpha, card, revision=5, title="X").status_code == 409
    assert edit(alpha, card, title="X").status_code == 200


# dependencies


def test_dependency_replaced(alpha: TestClient) -> None:
    a, b = make_card(alpha), make_card(alpha)
    c = make_card(alpha, depends_on=[a["id"]])
    assert edit(alpha, c, depends_on=[b["id"]]).json()["depends_on"] == [b["id"]]


def test_self_dependency_is_400(alpha: TestClient, data_dir: Path) -> None:
    card = make_card(alpha)
    before = snapshot(data_dir)
    assert_error(edit(alpha, card, depends_on=[card["id"]]), 400)
    assert snapshot(data_dir) == before


def test_cycle_is_400(alpha: TestClient, data_dir: Path) -> None:
    a = make_card(alpha)
    b = make_card(alpha, depends_on=[a["id"]])
    before = snapshot(data_dir)
    assert_error(edit(alpha, a, depends_on=[b["id"]]), 400)
    assert snapshot(data_dir) == before


def test_three_card_cycle_is_400(alpha: TestClient) -> None:
    a = make_card(alpha)
    b = make_card(alpha, depends_on=[a["id"]])
    c = make_card(alpha, depends_on=[b["id"]])
    assert_error(edit(alpha, a, depends_on=[c["id"]]), 400)


def test_a_dependency_chain_that_is_not_a_cycle_is_fine(alpha: TestClient) -> None:
    a = make_card(alpha)
    b = make_card(alpha, depends_on=[a["id"]])
    c = make_card(alpha)
    assert edit(alpha, c, depends_on=[b["id"], a["id"]]).status_code == 200


def test_dependency_on_another_board_is_400(alpha: TestClient) -> None:
    make_board(alpha, "beta")
    foreign = make_card(alpha, "beta")
    card = make_card(alpha)
    assert_error(edit(alpha, card, depends_on=[foreign["id"]]), 400)


def test_repeated_dependency_is_400(alpha: TestClient) -> None:
    a, card = make_card(alpha), make_card(alpha)
    assert_error(edit(alpha, card, depends_on=[a["id"], a["id"]]), 400)


# a revision on a move


def test_move_with_an_old_revision_is_409(alpha: TestClient, data_dir: Path) -> None:
    card = make_card(alpha)
    card = move(alpha, card, "approve").json()  # revision 2
    before = snapshot(data_dir)
    response = alpha.post(
        f"{card_url(card)}/move", json={"lane": "implement", "revision": 1, **OWNER}
    )
    assert response.status_code == 409
    assert response.json()["card"]["lane"] == "approve"
    assert response.json()["card"]["revision"] == 2
    assert snapshot(data_dir) == before


def test_move_with_the_current_revision_works(alpha: TestClient) -> None:
    card = move(alpha, make_card(alpha), "approve").json()
    response = alpha.post(
        f"{card_url(card)}/move", json={"lane": "implement", "revision": 2, **OWNER}
    )
    assert response.status_code == 200
    assert (response.json()["lane"], response.json()["revision"]) == ("implement", 3)
    assert "body" not in response.json()


@pytest.mark.parametrize("revision", ["1", 0, -1, 1.5, True, None])
def test_move_with_a_bad_revision_is_400(
    alpha: TestClient, data_dir: Path, revision: Any
) -> None:
    card = make_card(alpha)
    before = snapshot(data_dir)
    response = alpha.post(
        f"{card_url(card)}/move",
        json={"lane": "propose", "revision": revision, **OWNER},
    )
    assert_error(response, 400)
    assert snapshot(data_dir) == before


def test_a_stale_move_to_the_same_lane_is_still_409(alpha: TestClient) -> None:
    card = make_card(alpha)
    response = alpha.post(
        f"{card_url(card)}/move", json={"lane": "inbox", "revision": 7, **OWNER}
    )
    assert response.status_code == 409


# hand edits


def card_file(data_dir: Path, card: dict[str, Any]) -> Path:
    return data_dir / "boards/alpha/cards" / f"{card['id']}.md"


def test_edit_after_a_hand_edit_is_409_and_keeps_the_hand_edit(
    alpha: TestClient, data_dir: Path
) -> None:
    card = make_card(alpha, body="original")
    path = card_file(data_dir, card)
    path.write_text(path.read_text().replace("original", "by hand"))
    before = snapshot(data_dir)
    response = edit(alpha, card, title="X")
    assert_error(response, 409)
    assert "card" not in response.json()
    assert snapshot(data_dir) == before
    # Reads keep answering the server's copy.
    assert alpha.get(card_url(card)).json()["body"] == "original"


def test_a_no_op_edit_of_a_hand_edited_card_is_refused_too(
    alpha: TestClient, data_dir: Path
) -> None:
    card = make_card(alpha, title="Same")
    path = card_file(data_dir, card)
    path.write_text(path.read_text() + "\nmore\n")
    assert_error(edit(alpha, card, title="Same"), 409)


def test_move_after_a_hand_edit_is_409(alpha: TestClient, data_dir: Path) -> None:
    card = make_card(alpha, title="Old title")
    path = card_file(data_dir, card)
    path.write_text(path.read_text().replace("Old title", "Hand title"))
    before = snapshot(data_dir)
    assert_error(move(alpha, card, "propose"), 409)
    assert snapshot(data_dir) == before


def test_same_lane_move_after_a_hand_edit_is_409(
    alpha: TestClient, data_dir: Path
) -> None:
    card = make_card(alpha, title="Old title")
    path = card_file(data_dir, card)
    path.write_text(path.read_text().replace("Old title", "Hand title"))
    before = snapshot(data_dir)
    assert_error(move(alpha, card, "inbox"), 409)
    assert snapshot(data_dir) == before


def test_a_deleted_card_file_refuses_writes(alpha: TestClient, data_dir: Path) -> None:
    card = make_card(alpha)
    card_file(data_dir, card).unlink()
    assert_error(edit(alpha, card, title="X"), 409)
    assert not card_file(data_dir, card).exists()


def test_other_cards_are_not_affected_by_a_hand_edit(
    alpha: TestClient, data_dir: Path
) -> None:
    hand, other = make_card(alpha), make_card(alpha)
    card_file(data_dir, hand).write_text("changed")
    assert edit(alpha, other, title="X").status_code == 200


def test_a_restart_picks_the_hand_edit_up_and_allows_writes(
    alpha: TestClient, data_dir: Path
) -> None:
    card = make_card(alpha, body="original")
    path = card_file(data_dir, card)
    path.write_text(path.read_text().replace("original", "by hand"))
    assert_error(edit(alpha, card, title="X"), 409)
    with TestClient(build_app(data_dir), base_url="http://localhost") as fresh:
        loaded = fresh.get(card_url(card)).json()
        assert loaded["body"] == "by hand"
        assert edit(fresh, loaded, title="X").status_code == 200


def test_every_server_write_keeps_the_next_one_allowed(alpha: TestClient) -> None:
    card = make_card(alpha)
    for number in range(2, 6):
        card = {**card, **edit(alpha, card, title=f"T{number}").json()}
        assert card["revision"] == number


# request safety for PATCH


def test_patch_with_a_foreign_origin_is_403(alpha: TestClient, data_dir: Path) -> None:
    card = make_card(alpha)
    before = snapshot(data_dir)
    response = alpha.patch(
        card_url(card),
        json={"revision": 1, **OWNER, "title": "X"},
        headers={"Origin": "https://evil.example"},
    )
    assert_error(response, 403)
    assert snapshot(data_dir) == before


def test_patch_with_a_loopback_origin_is_accepted(alpha: TestClient) -> None:
    card = make_card(alpha)
    response = alpha.patch(
        card_url(card),
        json={"revision": 1, **OWNER, "title": "X"},
        headers={"Origin": "http://localhost:5173"},
    )
    assert response.status_code == 200


@pytest.mark.parametrize(
    "content_type", [None, "text/plain", "application/x-www-form-urlencoded",
                     "multipart/form-data; boundary=x", "application/merge-patch+json"]
)  # fmt: skip
def test_patch_that_is_not_json_is_415(
    alpha: TestClient, data_dir: Path, content_type: str | None
) -> None:
    card = make_card(alpha)
    before = snapshot(data_dir)
    headers = {} if content_type is None else {"Content-Type": content_type}
    response = alpha.patch(
        card_url(card),
        content='{"revision": 1, "actor": "owner", "title": "X"}',
        headers=headers,
    )
    assert_error(response, 415)
    assert snapshot(data_dir) == before


def test_patch_with_json_and_a_charset_is_accepted(alpha: TestClient) -> None:
    card = make_card(alpha)
    response = alpha.patch(
        card_url(card),
        content='{"revision": 1, "actor": "owner", "title": "X"}',
        headers={"Content-Type": "Application/JSON; charset=utf-8"},
    )
    assert response.status_code == 200


def test_patch_over_the_size_limit_is_413(alpha: TestClient) -> None:
    card = make_card(alpha)
    response = alpha.patch(
        card_url(card),
        content=b'{"body": "' + b"x" * 1_048_577 + b'"}',
        headers={"Content-Type": "application/json"},
    )
    assert_error(response, 413)


def test_patch_with_a_foreign_host_is_421(alpha: TestClient) -> None:
    card = make_card(alpha)
    response = alpha.patch(card_url(card), json={}, headers={"Host": "evil.example"})
    assert_error(response, 421)


def test_the_origin_is_checked_before_the_content_type_on_patch(
    alpha: TestClient,
) -> None:
    card = make_card(alpha)
    response = alpha.patch(
        card_url(card),
        content="x",
        headers={"Origin": "https://evil.example", "Content-Type": "text/plain"},
    )
    assert response.status_code == 403


def test_unknown_card_is_404_before_an_invalid_edit(alpha: TestClient) -> None:
    response = alpha.patch(
        "/api/v1/boards/alpha/cards/task-999999", json={"title": None}
    )
    assert_error(response, 404)


def test_get_ignores_the_origin(alpha: TestClient) -> None:
    card = make_card(alpha)
    response = alpha.get(card_url(card), headers={"Origin": "https://evil.example"})
    assert response.status_code == 200


# the OpenAPI description


def test_openapi_describes_the_new_routes(alpha: TestClient) -> None:
    paths = alpha.get("/api/openapi.json").json()["paths"]
    item = paths["/api/v1/boards/{board}/cards/{card_id}"]
    assert set(item) == {"get", "patch"}
    schema = item["patch"]["requestBody"]["content"]["application/json"]["schema"]
    assert {"revision", "actor", "title", "body", "depends_on"} <= set(
        schema["properties"]
    )
    assert set(schema["required"]) == {"revision", "actor"}
    stale = item["patch"]["responses"]["409"]["content"]["application/json"]["schema"]
    assert stale["$ref"].endswith("StaleBody")
    move_item = paths["/api/v1/boards/{board}/cards/{card_id}/move"]["post"]
    assert (
        "revision"
        in move_item["requestBody"]["content"]["application/json"]["schema"][
            "properties"
        ]
    )
    assert "409" in move_item["responses"]


def test_the_documented_409_fits_both_real_answers(
    alpha: TestClient, data_dir: Path
) -> None:
    schemas = alpha.get("/api/openapi.json").json()["components"]["schemas"]
    documented = schemas["StaleBody"]
    allowed, required = set(documented["properties"]), set(documented["required"])
    assert required == {"error"} and "card" in allowed

    stale_card = make_card(alpha)
    stale = edit(alpha, stale_card, revision=5, title="X").json()
    hand_card = make_card(alpha, title="Old title")
    path = card_file(data_dir, hand_card)
    path.write_text(path.read_text().replace("Old title", "Hand title"))
    hand = edit(alpha, hand_card, title="X").json()

    assert set(stale) == {"error", "card"} and set(hand) == {"error"}
    for answer in (stale, hand):
        assert required <= set(answer) <= allowed


# a create never overwrites a file that exists


def hand_made(data_dir: Path, board: str, number: int) -> Path:
    folder = data_dir / "boards" / board / "cards"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"task-{number:04d}.md"
    path.write_text("made by hand, not a valid card\n")
    return path


def test_create_skips_a_hand_made_file(alpha: TestClient, data_dir: Path) -> None:
    first = make_card(alpha)
    path = hand_made(data_dir, "alpha", 2)
    before = path.read_bytes()
    created = make_card(alpha)
    assert (first["id"], created["id"]) == ("task-0001", "task-0003")
    assert path.read_bytes() == before
    assert card_file(data_dir, created).exists()


def test_create_skips_two_hand_made_files_in_a_row(
    alpha: TestClient, data_dir: Path
) -> None:
    paths = [hand_made(data_dir, "alpha", n) for n in (1, 2)]
    assert make_card(alpha)["id"] == "task-0003"
    assert all(p.read_text().startswith("made by hand") for p in paths)


def test_create_skips_a_hand_made_file_on_another_board(
    alpha: TestClient, data_dir: Path
) -> None:
    make_board(alpha, "beta")
    path = hand_made(data_dir, "beta", 1)
    assert make_card(alpha)["id"] == "task-0002"
    assert path.read_text().startswith("made by hand")


def test_a_skipped_number_is_not_used_later(alpha: TestClient, data_dir: Path) -> None:
    make_card(alpha)
    path = hand_made(data_dir, "alpha", 2)
    assert make_card(alpha)["id"] == "task-0003"
    path.unlink()
    assert make_card(alpha)["id"] == "task-0004"


def test_ordinary_creates_are_consecutive(alpha: TestClient) -> None:
    ids = [make_card(alpha)["id"] for _ in range(3)]
    assert ids == ["task-0001", "task-0002", "task-0003"]


def test_a_refused_create_does_not_use_up_a_number(alpha: TestClient) -> None:
    response = alpha.post("/api/v1/boards/alpha/cards", json={"title": "A\nB", **OWNER})
    assert response.status_code == 400
    assert make_card(alpha)["id"] == "task-0001"


def test_a_file_that_appears_between_the_check_and_the_write_is_skipped(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from kaban.markdown_store import MarkdownStore

    data = tmp_path / "data"
    with TestClient(build_app(data), base_url="http://localhost") as client:
        make_board(client)
        original = MarkdownStore.next_card_id

        def late_arrival(self: MarkdownStore) -> str:
            card_id = original(self)
            if card_id == "task-0001":  # appears after the check, before the write
                hand_made(data, "alpha", 1)
            return card_id

        monkeypatch.setattr(MarkdownStore, "next_card_id", late_arrival)
        created = make_card(client)
        assert created["id"] == "task-0002"
        assert card_file(data, {"id": "task-0001"}).read_text().startswith("made")


def test_the_refusal_message_is_honest_about_restarting(
    alpha: TestClient, data_dir: Path
) -> None:
    card = make_card(alpha, title="Old title")
    path = card_file(data_dir, card)
    path.write_text(path.read_text().replace("Old title", "Hand title"))
    message = edit(alpha, card, title="X").json()["error"]
    assert "will not overwrite" in message and "valid card file" in message


def test_a_directory_in_place_of_the_card_file_is_409_and_stays(
    alpha: TestClient, data_dir: Path
) -> None:
    card = make_card(alpha)
    path = card_file(data_dir, card)
    path.unlink()
    path.mkdir()
    assert_error(move(alpha, card, "propose"), 409)
    assert_error(edit(alpha, card, title="X"), 409)
    assert path.is_dir() and list(path.iterdir()) == []
