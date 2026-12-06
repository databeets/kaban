"""Playwright browser smoke suite against the real `kaban-server` and `web/dist/`."""

from __future__ import annotations

import re
import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Any

from playwright.sync_api import Browser, Locator, Page, expect

from conftest import ServerHandle

FACTORY_WORKFLOW: dict[str, Any] = {
    "start": "inbox",
    "lanes": [
        {"slug": "backlog", "name": "Backlog", "kind": "queue", "display": "rail"},
        {"slug": "inbox", "name": "Inbox", "kind": "queue"},
        {
            "slug": "propose",
            "name": "Propose",
            "kind": "agent",
            "skill": "openspec-propose",
            "runner": "planner",
        },
        {"slug": "approve", "name": "Approve", "kind": "gate"},
        {
            "slug": "implement",
            "name": "Implement",
            "kind": "agent",
            "skill": "openspec-apply",
            "runner": "sandboxed-builder",
        },
        {"slug": "verify", "name": "Verify", "kind": "gate"},
        {"slug": "needs-input", "name": "Needs input", "kind": "gate"},
        {"slug": "archive", "name": "Archive", "kind": "done", "display": "rail"},
    ],
    "transitions": [
        {"from": "*", "to": "backlog", "by": ["owner"]},
        {"from": "*", "to": "inbox", "by": ["owner"]},
        {"from": "*", "to": "archive", "by": ["owner"]},
        {"from": "inbox", "to": "propose", "by": ["owner"]},
        {"from": "propose", "to": "approve", "by": ["dispatcher"]},
        {"from": "propose", "to": "needs-input", "by": ["dispatcher"]},
        {"from": "approve", "to": "implement", "by": ["owner"]},
        {"from": "approve", "to": "propose", "by": ["owner"]},
        {"from": "implement", "to": "verify", "by": ["dispatcher"]},
        {"from": "implement", "to": "needs-input", "by": ["dispatcher"]},
        {"from": "implement", "to": "approve", "by": ["owner"]},
        {"from": "implement", "to": "propose", "by": ["owner"]},
        {"from": "verify", "to": "implement", "by": ["owner"]},
        {"from": "verify", "to": "propose", "by": ["owner"]},
        {"from": "needs-input", "to": "@previous", "by": ["owner"]},
        {"from": "needs-input", "to": "propose", "by": ["owner"]},
    ],
    "actors": {"owner": ["owner"], "dispatcher": ["dispatcher"]},
    "outcomes": {
        "propose": {
            "done": "approve",
            "needs-input": "needs-input",
            "failed": "needs-input",
        },
        "implement": {
            "done": "verify",
            "needs-input": "needs-input",
            "failed": "needs-input",
        },
    },
}

DEFAULT_COLUMN_LANES = (
    ("inbox", "Inbox"),
    ("propose", "Propose"),
    ("approve", "Approve"),
    ("implement", "Implement"),
    ("verify", "Verify"),
    ("needs-input", "Needs input"),
)


def _open_board(page: Page, server: ServerHandle, board: str = "alpha") -> None:
    page.goto(f"{server.url}/boards/{board}")
    expect(page.locator(".live.live")).to_be_visible()
    expect(page.locator("[data-lane='inbox']")).to_be_visible()


def _drag_card_to_lane(page: Page, card_id: str, lane_slug: str) -> None:
    """Drag a card tile onto a lane using mouse steps (Chromium & WebKit safe)."""
    src = page.locator(f"[data-card-id='{card_id}'] .c-title")
    dst = page.locator(f"[data-lane='{lane_slug}']")
    src.scroll_into_view_if_needed()
    dst.scroll_into_view_if_needed()

    src_box = src.bounding_box()
    dst_box = dst.bounding_box()
    assert src_box is not None, f"card {card_id} has no bounding box"
    assert dst_box is not None, f"lane {lane_slug} has no bounding box"

    viewport = page.viewport_size
    assert viewport is not None

    sx = src_box["x"] + src_box["width"] / 2
    sy = src_box["y"] + min(src_box["height"] / 2, 14)

    left = max(dst_box["x"], 0.0)
    right = min(dst_box["x"] + dst_box["width"], float(viewport["width"]))
    top = max(dst_box["y"], 0.0)
    bottom = min(dst_box["y"] + dst_box["height"], float(viewport["height"]))
    tx = (left + right) / 2
    ty = top + min((bottom - top) / 2, 160.0)

    mouse = page.mouse
    mouse.move(sx, sy)
    mouse.down()
    mouse.move(sx + 6, sy + 6, steps=3)
    mouse.move(sx + 14, sy + 14, steps=3)
    mouse.move(tx, ty, steps=15)
    page.wait_for_timeout(120)
    mouse.move(tx + 3, ty + 3, steps=3)
    page.wait_for_timeout(80)
    mouse.up()


def _card_in_lane(page: Page, lane_slug: str, card_id: str) -> Locator:
    return page.locator(f"[data-lane='{lane_slug}'] [data-card-id='{card_id}']")


def test_board_load_and_shell(kaban_server: ServerHandle, page: Page) -> None:
    """Opening `/` lands on the seeded board with default lanes and cards visible."""
    kaban_server.create_board("alpha", name="Alpha project")
    card_id: str = kaban_server.create_card("alpha", "Seeded welcome task")["id"]

    page.goto(kaban_server.url)
    expect(page).to_have_url(f"{kaban_server.url}/boards/alpha")
    expect(page.locator(".live.live")).to_be_visible()

    backlog_lane = page.locator("[data-lane='backlog']")
    expect(backlog_lane).to_be_visible()
    expect(backlog_lane).to_have_attribute("data-rail-side", "start")
    open_backlog = backlog_lane.get_by_role("button", name=re.compile(r"^Open Backlog"))
    expect(open_backlog).to_be_visible()
    expect(open_backlog).to_have_attribute("aria-expanded", "false")

    for slug, heading in DEFAULT_COLUMN_LANES:
        lane = page.locator(f"[data-lane='{slug}']")
        expect(lane).to_be_visible()
        expect(lane.get_by_role("heading", name=heading, exact=True)).to_be_visible()

    archive_lane = page.locator("[data-lane='archive']")
    expect(archive_lane).to_be_visible()
    expect(archive_lane).to_have_attribute("data-rail-side", "end")
    open_archive = archive_lane.get_by_role("button", name=re.compile(r"^Open Archive"))
    expect(open_archive).to_be_visible()
    expect(open_archive).to_have_attribute("aria-expanded", "false")

    card_tile = _card_in_lane(page, "inbox", card_id)
    expect(card_tile).to_be_visible()
    expect(card_tile).to_contain_text("Seeded welcome task")


def test_card_create_via_composer(kaban_server: ServerHandle, page: Page) -> None:
    """Creating a card via `New card` + Enter adds it to Inbox and hides composer."""
    kaban_server.create_board("alpha", name="Alpha project")
    _open_board(page, kaban_server)

    page.get_by_role("button", name="New card", exact=True).click()
    composer = page.get_by_role("form", name="New card")
    expect(composer).to_be_visible()

    title_input = composer.get_by_label("Title")
    expect(title_input).to_be_focused()
    title_input.fill("Ship E2E smoke suite")
    title_input.press("Enter")

    expect(composer).to_be_hidden()

    inbox = page.locator("[data-lane='inbox']")
    created_tile = inbox.locator(".card", has_text="Ship E2E smoke suite")
    expect(created_tile).to_be_visible()
    expect(created_tile).to_be_focused()

    persisted = kaban_server.list_cards("alpha", lane="inbox")
    assert any(card["title"] == "Ship E2E smoke suite" for card in persisted)

    page.get_by_role("button", name="New card", exact=True).click()
    expect(composer).to_be_visible()
    expect(composer.get_by_label("Title")).to_have_value("")
    expect(composer.get_by_label("Title")).to_be_focused()


def test_card_move_and_gate_confirmation(
    kaban_server: ServerHandle, page: Page
) -> None:
    """Inbox->Propose commits immediately; moving out of Approve asks confirmation."""
    kaban_server.create_board("alpha", name="Alpha project")
    c_inbox: str = kaban_server.create_card("alpha", "Draft proposal")["id"]
    c_gate: str = kaban_server.create_card("alpha", "Ready for approval")["id"]
    kaban_server.move_card("alpha", c_gate, "approve")

    _open_board(page, kaban_server)

    # Regular move: Inbox -> Propose
    _drag_card_to_lane(page, c_inbox, "propose")
    moved_card = _card_in_lane(page, "propose", c_inbox)
    expect(moved_card).to_be_visible()
    expect(moved_card).not_to_have_attribute("data-moving", "true")
    assert kaban_server.get_card("alpha", c_inbox)["lane"] == "propose"

    # Gate move: Approve -> Implement asks confirmation before sending the move
    _drag_card_to_lane(page, c_gate, "implement")
    confirm_dialog = page.get_by_role("dialog", name=f"Approve {c_gate}")
    expect(confirm_dialog).to_be_visible()
    assert kaban_server.get_card("alpha", c_gate)["lane"] == "approve"

    confirm_dialog.get_by_role("button", name="Approve", exact=True).click()
    expect(confirm_dialog).to_be_hidden()

    approved_card = _card_in_lane(page, "implement", c_gate)
    expect(approved_card).to_be_visible()
    expect(approved_card).not_to_have_attribute("data-moving", "true")
    assert kaban_server.get_card("alpha", c_gate)["lane"] == "implement"


def test_card_panel_open_edit_and_save(kaban_server: ServerHandle, page: Page) -> None:
    """Opening a card updates URL, saves edits to rev 2, and updates the board tile."""
    kaban_server.create_board("alpha", name="Alpha project")
    card_id: str = kaban_server.create_card("alpha", "Original title")["id"]

    _open_board(page, kaban_server)
    page.locator(f"[data-card-id='{card_id}'] .c-title").click()

    expect(page).to_have_url(f"{kaban_server.url}/boards/alpha/cards/{card_id}")
    panel = page.locator(f"[data-card-panel='{card_id}']")
    expect(panel).to_be_visible()

    title_input = panel.get_by_label("Title")
    expect(title_input).to_have_value("Original title")
    title_input.fill("Refined title")
    panel.get_by_label("Goal").fill("reliability")

    panel.get_by_role("button", name="Save", exact=True).click()
    expect(panel.get_by_text("Saved.", exact=True)).to_be_visible()
    expect(panel.locator(".pn-ro dt:has-text('Revision') + dd")).to_have_text("2")

    panel.get_by_role("button", name="Close", exact=True).click()
    expect(panel).to_be_hidden()

    tile = page.locator(f"[data-card-id='{card_id}']")
    expect(tile).to_contain_text("Refined title")
    expect(tile).to_contain_text("reliability")

    saved = kaban_server.get_card("alpha", card_id)
    assert saved["revision"] == 2
    assert saved["title"] == "Refined title"
    assert saved["goal"] == "reliability"


def test_card_panel_comments(kaban_server: ServerHandle, page: Page) -> None:
    """Adding a comment in the card panel shows it live and survives a reload."""
    kaban_server.create_board("alpha", name="Alpha project")
    card_id: str = kaban_server.create_card("alpha", "Discuss architecture")["id"]

    _open_board(page, kaban_server)
    page.locator(f"[data-card-id='{card_id}'] .c-title").click()

    panel = page.locator(f"[data-card-panel='{card_id}']")
    expect(panel).to_be_visible()

    comment_box = panel.get_by_label("New comment")
    comment_box.fill("Looks solid and well-scoped.")
    panel.get_by_role("button", name="Add comment", exact=True).click()

    comments_list = panel.get_by_role("list", name=f"Comments on {card_id}")
    expect(comments_list).to_contain_text("Looks solid and well-scoped.")

    page.reload()
    expect(page).to_have_url(f"{kaban_server.url}/boards/alpha/cards/{card_id}")
    expect(panel.get_by_role("list", name=f"Comments on {card_id}")).to_contain_text(
        "Looks solid and well-scoped."
    )


def test_non_modal_card_panel_toggle_switch_and_keyboard(
    kaban_server: ServerHandle,
    page: Page,
) -> None:
    """Click opens, re-click hides, other card switches, dirty asks, Esc closes."""
    kaban_server.create_board("alpha", name="Alpha project")
    card_a: str = kaban_server.create_card("alpha", "First panel card")["id"]
    card_b: str = kaban_server.create_card("alpha", "Second panel card")["id"]

    _open_board(page, kaban_server)

    tile_a = page.locator(f"[data-card-id='{card_a}']")
    tile_b = page.locator(f"[data-card-id='{card_b}']")

    # Click A -> panel A opens non-modally, heading focused, tile A marked open
    tile_a.locator(".c-title").click()
    panel_a = page.locator(f"[data-card-panel='{card_a}']")
    expect(panel_a).to_be_visible()
    expect(panel_a).not_to_have_attribute("aria-modal", "true")
    expect(panel_a.locator("[data-panel-heading]")).to_be_focused()
    expect(page.locator(".app[inert]")).to_have_count(0)
    expect(page.locator(".app.has-panel")).to_have_count(1)
    expect(tile_a).to_have_attribute("data-open", "true")
    expect(tile_b).not_to_have_attribute("data-open", "true")
    expect(page).to_have_url(f"{kaban_server.url}/boards/alpha/cards/{card_a}")

    # Click B -> panel A disappears and panel B opens directly
    tile_b.locator(".c-title").click()
    panel_b = page.locator(f"[data-card-panel='{card_b}']")
    expect(panel_a).to_have_count(0)
    expect(panel_b).to_be_visible()
    expect(panel_b.locator("[data-panel-heading]")).to_be_focused()
    expect(tile_a).not_to_have_attribute("data-open", "true")
    expect(tile_b).to_have_attribute("data-open", "true")
    expect(page).to_have_url(f"{kaban_server.url}/boards/alpha/cards/{card_b}")

    # Click B again -> panel hides, URL returns to board, focus returns to tile B
    tile_b.locator(".c-title").click()
    expect(panel_b).to_have_count(0)
    expect(page.locator(".app.has-panel")).to_have_count(0)
    expect(tile_b).not_to_have_attribute("data-open", "true")
    expect(page).to_have_url(f"{kaban_server.url}/boards/alpha")
    expect(tile_b).to_be_focused()

    # Dirty-switch confirmation: edit A, click B, Keep editing, then click B + Discard
    tile_a.locator(".c-title").click()
    expect(panel_a).to_be_visible()
    panel_a.get_by_label("Goal").fill("unsaved-draft")
    tile_b.locator(".c-title").click()

    ask = panel_a.get_by_role("alertdialog")
    expect(ask).to_be_visible()
    expect(ask).to_contain_text("unsaved changes")
    expect(ask).to_contain_text(card_b)

    ask.get_by_role("button", name="Keep editing", exact=True).click()
    expect(ask).to_have_count(0)
    expect(panel_a).to_be_visible()
    expect(panel_a.get_by_label("Goal")).to_have_value("unsaved-draft")

    tile_b.locator(".c-title").click()
    panel_a.get_by_role("button", name="Discard", exact=True).click()
    expect(panel_a).to_have_count(0)
    expect(panel_b).to_be_visible()
    expect(page).to_have_url(f"{kaban_server.url}/boards/alpha/cards/{card_b}")

    # Escape closes panel B and restores focus to tile B
    page.keyboard.press("Escape")
    expect(panel_b).to_have_count(0)
    expect(page).to_have_url(f"{kaban_server.url}/boards/alpha")
    expect(tile_b).to_be_focused()

    # Narrow viewport (600x700): opening a panel causes no page-level horizontal scroll
    page.set_viewport_size({"width": 600, "height": 700})
    tile_a.locator(".c-title").click()
    expect(panel_a).to_be_visible()
    has_horizontal_overflow = page.evaluate(
        "() => document.documentElement.scrollWidth > window.innerWidth"
    )
    assert has_horizontal_overflow is False


def test_live_sse_updates(kaban_server: ServerHandle, page: Page) -> None:
    """External API card creates and moves appear live without reloading the page."""
    kaban_server.create_board("alpha", name="Alpha project")
    _open_board(page, kaban_server)

    created = kaban_server.create_card("alpha", "Live SSE card")
    card_id: str = created["id"]

    inbox_card = _card_in_lane(page, "inbox", card_id)
    expect(inbox_card).to_be_visible()
    expect(inbox_card).to_contain_text("Live SSE card")

    kaban_server.move_card("alpha", card_id, "propose")
    expect(_card_in_lane(page, "propose", card_id)).to_be_visible()
    expect(inbox_card).to_have_count(0)


def test_overview_page_and_gate_move(kaban_server: ServerHandle, page: Page) -> None:
    """`/overview` lists gate cards under `Waiting on me` and confirms gate moves."""
    kaban_server.create_board("alpha", name="Alpha project")
    card_id: str = kaban_server.create_card("alpha", "Approve from overview")["id"]
    kaban_server.move_card("alpha", card_id, "approve")

    _open_board(page, kaban_server)

    overview_link = page.get_by_role("link", name="Overview", exact=True)
    overview_link.click()

    expect(page).to_have_url(f"{kaban_server.url}/overview")
    expect(page.get_by_role("heading", name="Overview", level=1)).to_be_visible()
    expect(overview_link).to_have_attribute("aria-current", "page")

    waiting = page.get_by_role("region", name="Waiting on me")
    entry = waiting.locator(f"[data-entry='alpha/{card_id}']")
    expect(entry).to_be_visible()
    expect(entry).to_contain_text("Approve from overview")

    entry.get_by_role("button", name=f"Move {card_id} to Implement", exact=True).click()
    confirm_dialog = page.get_by_role("dialog", name=f"Approve {card_id}")
    expect(confirm_dialog).to_be_visible()
    confirm_dialog.get_by_role("button", name="Approve", exact=True).click()

    expect(confirm_dialog).to_be_hidden()
    expect(entry).to_have_count(0)
    assert kaban_server.get_card("alpha", card_id)["lane"] == "implement"


def test_backlog_rail_collapse_expand_and_moves(
    kaban_server: ServerHandle, page: Page
) -> None:
    """Left Backlog rail accepts drops while closed, toggles, and fits mobile."""
    kaban_server.create_board("alpha", name="Alpha project")
    card_id: str = kaban_server.create_card("alpha", "Park me for later")["id"]

    _open_board(page, kaban_server)

    backlog_lane = page.locator("[data-lane='backlog']")
    expect(backlog_lane.get_by_role("button", name="Open Backlog, 0")).to_be_visible()

    # Drag Inbox -> collapsed Backlog rail without expanding it
    _drag_card_to_lane(page, card_id, "backlog")
    expect(backlog_lane.get_by_role("button", name="Open Backlog, 1")).to_be_visible()
    expect(_card_in_lane(page, "inbox", card_id)).to_have_count(0)
    assert kaban_server.get_card("alpha", card_id)["lane"] == "backlog"

    # Expand Backlog rail and verify the card is shown
    backlog_lane.get_by_role("button", name="Open Backlog, 1").click()
    close_btn = backlog_lane.get_by_role("button", name="Close Backlog")
    expect(close_btn).to_be_visible()
    expect(close_btn).to_have_attribute("aria-expanded", "true")
    expect(_card_in_lane(page, "backlog", card_id)).to_be_visible()

    # Drag card back out of Backlog -> Inbox
    _drag_card_to_lane(page, card_id, "inbox")
    expect(_card_in_lane(page, "inbox", card_id)).to_be_visible()
    assert kaban_server.get_card("alpha", card_id)["lane"] == "inbox"

    # Collapse Backlog rail again
    close_btn.click()
    expect(backlog_lane.get_by_role("button", name="Open Backlog, 0")).to_be_visible()

    # Mobile viewport: expanding Backlog fits inside the narrow viewport cleanly
    page.set_viewport_size({"width": 375, "height": 812})
    backlog_lane.get_by_role("button", name="Open Backlog, 0").click()
    box = backlog_lane.bounding_box()
    assert box is not None and box["width"] <= 375 - 48
    backlog_lane.get_by_role("button", name="Close Backlog").click()
    collapsed_box = backlog_lane.bounding_box()
    assert collapsed_box is not None and 40 <= collapsed_box["width"] <= 48


def test_search_and_filter_bar(kaban_server: ServerHandle, page: Page) -> None:
    """`/` focuses search, typing filters cards and shows count, Clear resets all."""
    kaban_server.create_board("alpha", name="Alpha project")
    c_backend: str = kaban_server.create_card(
        "alpha", "Fix memory leak", repo="backend"
    )["id"]
    c_frontend: str = kaban_server.create_card(
        "alpha", "Update button styles", repo="frontend"
    )["id"]

    _open_board(page, kaban_server)
    expect(_card_in_lane(page, "inbox", c_backend)).to_be_visible()
    expect(_card_in_lane(page, "inbox", c_frontend)).to_be_visible()

    search_input = page.get_by_placeholder("Search cards…")
    page.keyboard.press("/")
    expect(search_input).to_be_focused()

    search_input.fill("memory")
    expect(_card_in_lane(page, "inbox", c_backend)).to_be_visible()
    expect(_card_in_lane(page, "inbox", c_frontend)).to_have_count(0)
    expect(page.locator(".fb-count")).to_have_text("Showing 1 of 2")

    page.get_by_role("button", name="Clear filters", exact=True).click()
    expect(_card_in_lane(page, "inbox", c_backend)).to_be_visible()
    expect(_card_in_lane(page, "inbox", c_frontend)).to_be_visible()
    expect(page.locator(".fb-count")).to_have_count(0)

    page.get_by_label("Filter by repo").select_option("frontend")
    expect(_card_in_lane(page, "inbox", c_frontend)).to_be_visible()
    expect(_card_in_lane(page, "inbox", c_backend)).to_have_count(0)
    expect(page.locator(".fb-count")).to_have_text("Showing 1 of 2")

    page.get_by_role("button", name="Clear filters", exact=True).click()
    expect(_card_in_lane(page, "inbox", c_backend)).to_be_visible()
    expect(_card_in_lane(page, "inbox", c_frontend)).to_be_visible()


def test_workflow_viewer_modal(kaban_server: ServerHandle, page: Page) -> None:
    """Clicking `View workflow` opens modal with lanes/transitions; Esc closes it."""
    kaban_server.create_board("alpha", name="Alpha project")
    _open_board(page, kaban_server)

    workflow_btn = page.get_by_role("button", name="View workflow", exact=True)
    workflow_btn.click()

    dialog = page.get_by_role("dialog", name="Workflow · Alpha project")
    expect(dialog).to_be_visible()
    expect(dialog).to_have_attribute("aria-modal", "true")
    expect(page.locator(".app[inert]")).to_have_count(1)

    lanes_table = dialog.locator(".wf-table")
    expect(lanes_table).to_contain_text("Backlog")
    expect(lanes_table).to_contain_text("Inbox")
    expect(lanes_table).to_contain_text("Archive")

    expect(dialog.get_by_role("heading", name="Allowed transitions")).to_be_visible()
    expect(dialog.locator(".wf-tr").first).to_be_visible()

    page.keyboard.press("Escape")
    expect(dialog).to_be_hidden()
    expect(page.locator(".app[inert]")).to_have_count(0)
    expect(workflow_btn).to_be_focused()


def test_open_run_live_elapsed_timer(kaban_server: ServerHandle, page: Page) -> None:
    """An open run on a factory board displays `Claimed · <n>s` and ticks live."""
    kaban_server.create_board("factory", name="Factory", workflow=FACTORY_WORKFLOW)
    card_id: str = kaban_server.create_card("factory", "Implement elapsed counter")[
        "id"
    ]
    kaban_server.move_card("factory", card_id, "propose", actor="owner")
    kaban_server.move_card("factory", card_id, "approve", actor="dispatcher")
    moved = kaban_server.move_card("factory", card_id, "implement", actor="owner")
    kaban_server.claim_run(
        "factory", card_id, lane_revision=moved["lane_revision"], actor="dispatcher"
    )

    _open_board(page, kaban_server, board="factory")
    page.locator(f"[data-card-id='{card_id}'] .c-title").click()

    panel = page.locator(f"[data-card-panel='{card_id}']")
    expect(panel).to_be_visible()

    runs_list = panel.get_by_role("list", name=f"Runs on {card_id}")
    expect(runs_list).to_be_visible()
    pill = runs_list.locator(".rn-pill").first
    expect(pill).to_contain_text("Claimed")
    expect(pill).to_contain_text("·")

    elapsed = runs_list.locator("[data-run-elapsed]").first
    expect(elapsed).to_have_text(re.compile(r"^\d+s$"))
    first_reading = elapsed.inner_text()
    expect(elapsed).not_to_have_text(first_reading, timeout=4_000)


def test_live_card_eta_sse_updates(kaban_server: ServerHandle, page: Page) -> None:
    """Setting, marking stuck, and clearing a card's ETA updates its tile live over SSE."""
    kaban_server.create_board("alpha", name="Alpha project")
    card_id: str = kaban_server.create_card("alpha", "Track live ETA")["id"]
    kaban_server.move_card("alpha", card_id, "propose")

    _open_board(page, kaban_server)
    card_tile = _card_in_lane(page, "propose", card_id)
    expect(card_tile).to_be_visible()
    expect(card_tile.locator("[data-eta-status]")).to_have_count(0)

    eta_iso = (
        (datetime.now(timezone.utc) + timedelta(minutes=10))
        .replace(microsecond=0)
        .strftime("%Y-%m-%dT%H:%M:%SZ")
    )
    kaban_server.set_eta(
        "alpha",
        card_id,
        eta=eta_iso,
        eta_status="on-track",
        eta_note="Step 140 · running tests",
    )

    on_track_badge = card_tile.locator("[data-eta-status='on-track']")
    expect(on_track_badge).to_be_visible()
    expect(on_track_badge).to_have_text(re.compile(r"^ETA ~\d+m$"))

    kaban_server.set_eta(
        "alpha",
        card_id,
        eta=eta_iso,
        eta_status="stuck",
        eta_note="No activity for 6m",
    )
    stuck_badge = card_tile.locator("[data-eta-status='stuck']")
    expect(stuck_badge).to_be_visible()
    expect(stuck_badge).to_have_text("Stuck")

    kaban_server.set_eta("alpha", card_id, eta=None, eta_status=None, eta_note=None)
    expect(card_tile.locator("[data-eta-status]")).to_have_count(0)


def test_factory_backwards_move_and_disallowed_explainer(
    kaban_server: ServerHandle, page: Page
) -> None:
    """Owner moves anywhere on factory; non-owner disallowed drop opens explainer."""
    kaban_server.create_board("factory", name="Factory", workflow=FACTORY_WORKFLOW)
    c_needs: str = kaban_server.create_card("factory", "Park from needs input")["id"]
    kaban_server.move_card("factory", c_needs, "propose", actor="owner")
    kaban_server.move_card("factory", c_needs, "needs-input", actor="dispatcher")

    c_prop: str = kaban_server.create_card("factory", "Owner direct forward")["id"]
    kaban_server.move_card("factory", c_prop, "propose", actor="owner")

    _open_board(page, kaban_server, board="factory")

    # Legit backwards move: Needs input -> collapsed Backlog rail
    _drag_card_to_lane(page, c_needs, "backlog")
    expect(_card_in_lane(page, "needs-input", c_needs)).to_have_count(0)
    backlog_open = page.locator("[data-lane='backlog']").get_by_role(
        "button", name="Open Backlog, 1"
    )
    expect(backlog_open).to_be_visible()
    assert kaban_server.get_card("factory", c_needs)["lane"] == "backlog"

    # Step 2: Owner may make any move directly, including Propose -> Approve
    _drag_card_to_lane(page, c_prop, "approve")
    expect(_card_in_lane(page, "approve", c_prop)).to_be_visible()
    assert kaban_server.get_card("factory", c_prop)["lane"] == "approve"

    # When the web actor ("owner") is not listed in actors.owner, restricted drops
    # still open MoveExplainer and let the user pick a valid target.
    restricted = {
        **FACTORY_WORKFLOW,
        "actors": {"owner": ["desk"], "dispatcher": ["dispatcher"]},
        "transitions": [
            *FACTORY_WORKFLOW["transitions"],
            {"from": "propose", "to": "inbox", "by": ["agent"]},
        ],
    }
    kaban_server.create_board("restricted", name="Restricted", workflow=restricted)
    c_rest: str = kaban_server.create_card("restricted", "Blocked drop")["id"]
    kaban_server.move_card("restricted", c_rest, "propose", actor="desk")

    _open_board(page, kaban_server, board="restricted")
    _drag_card_to_lane(page, c_rest, "approve")
    explainer = page.get_by_role("dialog", name=f"Cannot move {c_rest} to Approve")
    expect(explainer).to_be_visible()
    expect(explainer).to_contain_text(
        "Only owner or dispatcher can move cards from Propose to Approve"
    )
    assert kaban_server.get_card("restricted", c_rest)["lane"] == "propose"

    explainer.get_by_role("button", name="Inbox", exact=True).click()
    expect(explainer).to_be_hidden()
    expect(_card_in_lane(page, "inbox", c_rest)).to_be_visible()
    assert kaban_server.get_card("restricted", c_rest)["lane"] == "inbox"


def test_board_delete_flow_and_live_removal(
    kaban_server: ServerHandle, page: Page, browser: Browser
) -> None:
    """Owner deletes a board via More -> dialog; SSE updates other tab; SQLite keeps rows."""
    kaban_server.create_board("alpha", name="Alpha project")
    kaban_server.create_board("beta", name="Beta work")
    kaban_server.create_card("alpha", "Active work")

    _open_board(page, kaban_server, board="alpha")

    # Open a second tab watching the same board to confirm live SSE removal.
    other_context = browser.new_context(viewport={"width": 1280, "height": 800})
    other_page = other_context.new_page()
    try:
        _open_board(other_page, kaban_server, board="alpha")

        page.get_by_role("button", name="More", exact=True).click()
        page.get_by_role("menuitem", name="Delete this board", exact=True).click()

        dialog = page.get_by_role("dialog", name="Delete board Alpha project")
        expect(dialog).to_be_visible()
        expect(dialog).to_contain_text("Its 1 card goes with it.")
        expect(dialog).to_contain_text(
            "Nothing is erased: its data is kept in the database."
        )

        confirm_input = dialog.get_by_label("Type alpha to confirm")
        delete_btn = dialog.get_by_role("button", name="Delete board", exact=True)
        expect(confirm_input).to_be_focused()
        expect(delete_btn).to_be_disabled()

        confirm_input.fill("Alpha")
        expect(delete_btn).to_be_disabled()

        confirm_input.fill("alpha")
        expect(delete_btn).to_be_enabled()
        delete_btn.click()

        expect(dialog).to_be_hidden()
        expect(page).to_have_url(f"{kaban_server.url}/boards/beta")
        expect(page.locator(".btabs")).not_to_contain_text("Alpha project")

        # Second tab transitions to "Board alpha not found" via board.deleted SSE event.
        expect(
            other_page.get_by_role("heading", name="Board alpha not found")
        ).to_be_visible()
    finally:
        other_context.close()

    # Soft-deleted rows remain intact in SQLite (nothing erased).
    with sqlite3.connect(kaban_server.data_dir / "kaban.db") as conn:
        row = conn.execute(
            "SELECT deleted_at FROM boards WHERE key = 'alpha'"
        ).fetchone()
        assert row is not None and row[0] is not None
        assert (
            conn.execute(
                "SELECT COUNT(*) FROM cards WHERE board_key = 'alpha'"
            ).fetchone()[0]
            == 1
        )


def test_board_delete_refused_while_run_open(
    kaban_server: ServerHandle, browser: Browser
) -> None:
    """An open run blocks board delete with 409 naming the card; ending it unblocks."""
    kaban_server.create_board("alpha", name="Alpha project")
    kaban_server.create_board("beta", name="Beta work")
    card = kaban_server.create_card("alpha", "Busy work")
    card_id: str = card["id"]
    moved = kaban_server.move_card("alpha", card_id, "propose")
    run = kaban_server.claim_run("alpha", card_id, lane_revision=moved["lane_revision"])

    # Dedicated context because Chromium logs a console error on the expected HTTP 409.
    context = browser.new_context(viewport={"width": 1280, "height": 800})
    context.set_default_timeout(10_000)
    page_obj = context.new_page()
    page_errors: list[str] = []
    page_obj.on("pageerror", lambda exc: page_errors.append(str(exc)))
    try:
        _open_board(page_obj, kaban_server, board="alpha")
        page_obj.get_by_role("button", name="More", exact=True).click()
        page_obj.get_by_role("menuitem", name="Delete this board", exact=True).click()

        dialog = page_obj.get_by_role("dialog", name="Delete board Alpha project")
        dialog.get_by_label("Type alpha to confirm").fill("alpha")
        delete_btn = dialog.get_by_role("button", name="Delete board", exact=True)
        delete_btn.click()

        expect(dialog.get_by_role("alert")).to_contain_text(card_id)
        expect(dialog).to_be_visible()

        kaban_server.report_run("alpha", card_id, run["id"], "failed", actor="owner")
        delete_btn.click()
        expect(dialog).to_be_hidden()
        expect(page_obj).to_have_url(f"{kaban_server.url}/boards/beta")
    finally:
        context.close()
    assert not page_errors, f"Unexpected page errors: {page_errors}"


def test_project_planning_and_timeline_view(
    kaban_server: ServerHandle, page: Page
) -> None:
    """Schedules parent+child cards, toggles Timeline Gantt, drags, and schedules."""
    today = datetime.now().date()
    d_start = (today - timedelta(days=1)).isoformat()
    d_due = (today + timedelta(days=4)).isoformat()
    d_past = (today - timedelta(days=2)).isoformat()
    d_sched_start = (today + timedelta(days=1)).isoformat()
    d_sched_due = (today + timedelta(days=6)).isoformat()

    kaban_server.create_board("alpha", name="Alpha project")
    epic_id: str = kaban_server.create_card("alpha", "Q4 Platform Epic")["id"]
    kaban_server.move_card("alpha", epic_id, "propose")
    child_id: str = kaban_server.create_card(
        "alpha",
        "Ship schema migration",
        start_date=d_start,
        due_date=d_due,
        parent_id=epic_id,
    )["id"]
    milestone_id: str = kaban_server.create_card(
        "alpha",
        "Cut release branch",
        due_date=d_past,
        parent_id=epic_id,
    )["id"]
    unscheduled_id: str = kaban_server.create_card(
        "alpha",
        "Write rollout guide",
    )["id"]

    _open_board(page, kaban_server)

    # Board tiles display overdue/scheduled pills.
    milestone_tile = _card_in_lane(page, "inbox", milestone_id)
    expect(milestone_tile.locator("[data-date-tone='overdue']")).to_be_visible()
    child_tile = _card_in_lane(page, "inbox", child_id)
    expect(child_tile.locator(".c-date")).to_be_visible()

    # CardPanel displays Subtasks section on parent and allows click-to-open.
    _card_in_lane(page, "propose", epic_id).locator(".c-title").click()
    epic_panel = page.locator(f"[data-card-panel='{epic_id}']")
    expect(epic_panel).to_be_visible()
    subtasks = epic_panel.get_by_role("list", name=f"Subtasks of {epic_id}")
    expect(subtasks).to_contain_text(child_id)
    expect(subtasks).to_contain_text(milestone_id)
    subtasks.get_by_role("button", name=re.compile(child_id)).click()
    expect(page.locator(f"[data-card-panel='{child_id}']")).to_be_visible()
    page.keyboard.press("Escape")

    # Toggle to Timeline view (persists in URL hash & localStorage).
    timeline_btn = page.get_by_role("button", name="Timeline", exact=True)
    timeline_btn.click()
    expect(timeline_btn).to_have_attribute("aria-pressed", "true")
    expect(page.get_by_role("main", name="Alpha project timeline")).to_be_visible()
    expect(page).to_have_url(f"{kaban_server.url}/boards/alpha#timeline")

    # Hierarchical rows, aggregated parent bar, milestone diamond, Today line.
    epic_bar = page.locator(
        f"[data-timeline-bar='{epic_id}'][data-aggregated='true']"
    )
    expect(epic_bar).to_be_visible()
    child_bar = page.locator(f"[data-timeline-bar='{child_id}']")
    expect(child_bar).to_be_visible()
    milestone_bar = page.locator(
        f"[data-timeline-bar='{milestone_id}']"
        "[data-milestone='true'][data-overdue='true']"
    )
    expect(milestone_bar).to_be_visible()
    expect(page.locator("[data-today-line]")).to_be_visible()

    # Drag child bar right by +80px (+2 days in Week zoom) and verify persistence.
    child_bar_btn = child_bar.locator("button.tl-bar-btn")
    bar_box = child_bar_btn.bounding_box()
    assert bar_box is not None
    sx = bar_box["x"] + bar_box["width"] / 2
    sy = bar_box["y"] + bar_box["height"] / 2
    page.mouse.move(sx, sy)
    page.mouse.down()
    page.mouse.move(sx + 80, sy, steps=8)
    page.mouse.up()
    shifted_start = (today + timedelta(days=1)).isoformat()
    shifted_due = (today + timedelta(days=6)).isoformat()
    expect(child_bar).to_have_attribute("title", re.compile(shifted_start))
    expect(child_bar).to_have_attribute("data-revision", "2")
    saved_child = kaban_server.get_card("alpha", child_id)
    assert saved_child["start_date"] == shifted_start
    assert saved_child["due_date"] == shifted_due

    # Unscheduled section lists unscheduled card; Schedule opens CardPanel.
    unscheduled_section = page.get_by_role("region", name="Unscheduled cards")
    unsched_item = unscheduled_section.locator(
        f"[data-unscheduled-card='{unscheduled_id}']"
    )
    expect(unsched_item).to_be_visible()
    unsched_item.get_by_role("button", name="Schedule", exact=True).click()

    unsched_panel = page.locator(f"[data-card-panel='{unscheduled_id}']")
    expect(unsched_panel).to_be_visible()
    unsched_panel.get_by_label("Start date").fill(d_sched_start)
    unsched_panel.get_by_label("Due date").fill(d_sched_due)
    unsched_panel.get_by_role("button", name="Save", exact=True).click()
    expect(unsched_panel.get_by_text("Saved.", exact=True)).to_be_visible()
    unsched_panel.get_by_role("button", name="Close", exact=True).click()

    expect(page.locator(f"[data-timeline-bar='{unscheduled_id}']")).to_be_visible()
    expect(unsched_item).to_have_count(0)

    # Toggle Week / Month zoom and Today jump cleanly, then reload to verify.
    page.get_by_role("button", name="Month", exact=True).click()
    expect(page.get_by_role("button", name="Month", exact=True)).to_have_attribute(
        "aria-pressed", "true"
    )
    page.get_by_role("button", name="Today", exact=True).click()

    page.reload()
    expect(page.get_by_role("main", name="Alpha project timeline")).to_be_visible()
    expect(page.locator(f"[data-timeline-bar='{unscheduled_id}']")).to_be_visible()
    assert kaban_server.get_card("alpha", unscheduled_id)["start_date"] == d_sched_start
    assert kaban_server.get_card("alpha", unscheduled_id)["due_date"] == d_sched_due
