import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test } from "vitest";
import { makeCard } from "../test/factory";
import { FakeServer, board, renderApp, settle } from "../test/harness";

const A = "task-0001";
const tile = () => screen.getByRole("listitem", { name: new RegExp(`^${A}`) });

describe("the panel by keyboard alone", () => {
  test("open with Enter, edit a field, save with Enter on Save, close with Escape", async () => {
    const server = new FakeServer([board("alpha")], [makeCard({ id: A, revision: 1 })]);
    await renderApp(server, { path: "/boards/alpha" });
    const user = userEvent.setup();
    tile().focus();
    await user.keyboard("{Enter}");
    await settle(8);
    const dialog = screen.getByRole("dialog");
    // From the heading: Close, then the fields in order.
    const goal = within(dialog).getByLabelText("Goal");
    for (let step = 0; step < 10 && document.activeElement !== goal; step += 1) {
      await user.tab();
    }
    expect(document.activeElement).toBe(goal);
    await user.keyboard("g2");
    const save = within(dialog).getByRole("button", { name: "Save" });
    for (let step = 0; step < 20 && document.activeElement !== save; step += 1) {
      await user.tab();
    }
    expect(document.activeElement).toBe(save);
    await user.keyboard("{Enter}");
    await settle(8);
    expect(server.callsOf("editCard").map((call) => call.body)).toEqual([
      { revision: 1, goal: "g2" },
    ]);
    await user.keyboard("{Escape}");
    await waitFor(() => {
      expect(screen.queryByRole("dialog")).toBeNull();
    });
    await waitFor(() => {
      expect(document.activeElement).toBe(tile());
    });
  });

  test("every control of the panel can be reached with Tab", async () => {
    const server = new FakeServer(
      [board("alpha")],
      [makeCard({ id: A, depends_on: [], type: "duty:triage" })],
    );
    await renderApp(server, { path: `/boards/alpha/cards/${A}` });
    await settle(8);
    const user = userEvent.setup();
    const dialog = screen.getByRole("dialog");
    const reached = new Set<Element | null>();
    for (let step = 0; step < 40; step += 1) {
      await user.tab();
      reached.add(document.activeElement);
    }
    const expected = [...dialog.querySelectorAll("input, select, textarea, button:not(:disabled)")];
    expect(expected.length).toBeGreaterThan(10);
    for (const control of expected) expect(reached.has(control), control.outerHTML).toBe(true);
  });
});

describe("Tab is not trapped inside the non-modal panel", () => {
  test("no Tab-trap guards exist and Shift+Tab from Close reaches the board", async () => {
    const server = new FakeServer([board("alpha")], [makeCard({ id: A })]);
    await renderApp(server, { path: `/boards/alpha/cards/${A}` });
    await settle(8);
    const user = userEvent.setup();
    const dialog = screen.getByRole("dialog");
    expect(dialog.querySelectorAll(".pn-trap")).toHaveLength(0);
    await user.type(within(dialog).getByLabelText("Goal"), "g2");
    const close = within(dialog).getByRole("button", { name: "Close" });
    const save = within(dialog).getByRole("button", { name: "Save" });
    close.focus();
    await user.tab({ shift: true });
    // Focus leaves the panel into the non-inert board instead of wrapping to Save.
    expect(dialog.contains(document.activeElement)).toBe(false);
    expect(document.querySelector(".app")?.contains(document.activeElement)).toBe(true);

    save.focus();
    await user.tab();
    expect(document.activeElement).not.toBe(close);
  });

  test("the notices' controls remain reachable with Tab while a panel is open", async () => {
    const server = new FakeServer([board("alpha")], [makeCard({ id: A })]);
    await renderApp(server, { path: `/boards/alpha/cards/${A}` });
    await settle(8);
    const user = userEvent.setup();
    const dialog = screen.getByRole("dialog");
    server.failNext("moveCard", { ok: false, kind: "refused", status: 400, error: "nope" });
    await user.click(within(dialog).getByRole("button", { name: `Move ${A}` }));
    await user.click(within(dialog).getByRole("menuitem", { name: "Propose" }));
    await settle(8);
    const noticeClose = screen.getByRole("button", { name: "Close notice" });
    expect(noticeClose.closest("[inert]")).toBeNull();
    noticeClose.focus();
    expect(document.activeElement).toBe(noticeClose);
  });
});

describe("the card's description on the board", () => {
  test("says Enter opens when closed and Panel open / Enter closes when open", async () => {
    const server = new FakeServer([board("alpha")], [makeCard({ id: A })]);
    await renderApp(server, { path: "/boards/alpha" });
    const user = userEvent.setup();
    const description = () =>
      document.getElementById(tile().getAttribute("aria-describedby") ?? "");
    expect(description()?.textContent).toContain("Enter opens the card");
    expect(description()?.textContent).toContain("Shift");
    expect(description()?.textContent).not.toContain("move menu");

    tile().focus();
    await user.keyboard("{Enter}");
    await settle(8);
    expect(description()?.textContent).toContain("Panel open. Enter closes the card.");
  });
});
