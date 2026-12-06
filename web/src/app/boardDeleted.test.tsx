import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test } from "vitest";
import { drag } from "../test/drag";
import { makeCard } from "../test/factory";
import { FakeServer, board, renderApp, settle } from "../test/harness";

// The `web-live-updates` scenarios added by `add-board-delete`: a board deleted elsewhere.

const A = "task-0001";
const nav = () => screen.getByRole("navigation", { name: "Boards" });
const tabs = () =>
  within(nav())
    .queryAllByRole("button")
    .map((button) => /\(([a-z0-9]+)\)/.exec(button.getAttribute("aria-label") ?? "")?.[1])
    .filter((key): key is string => key !== undefined);
const status = () => document.querySelector('[role="status"]')?.textContent ?? "";
const lanes = () => document.querySelectorAll(".lane");

describe("Shown board deleted elsewhere", () => {
  test("the page shows not found, drops it from the top bar and says so", async () => {
    const server = new FakeServer(
      [board("alpha"), board("beta")],
      [makeCard({ id: A, board: "alpha", title: "Alpha card" })],
    );
    const page = await renderApp(server, { path: "/boards/alpha" });
    await screen.findByText("Alpha card");
    expect(lanes().length).toBeGreaterThan(0);
    await page.deliver(server.deleteElsewhere("alpha"));
    expect(screen.getByText("Board alpha not found")).toBeTruthy();
    expect(lanes().length).toBe(0);
    expect(screen.queryByText("Alpha card")).toBeNull();
    expect(tabs()).toEqual(["beta"]);
    expect(status()).toContain("Board alpha was deleted.");
    expect(window.location.pathname).toBe("/boards/alpha");
  });

  test("an open card panel closes without sending its changes", async () => {
    const server = new FakeServer(
      [board("alpha"), board("beta")],
      [makeCard({ id: A, board: "alpha", title: "Alpha card", goal: "g1" })],
    );
    const page = await renderApp(server, { path: `/boards/alpha/cards/${A}` });
    await settle(8);
    const user = userEvent.setup();
    const goal = within(screen.getByRole("dialog")).getByLabelText("Goal");
    await user.clear(goal);
    await user.type(goal, "mine");
    await page.deliver(server.deleteElsewhere("alpha"));
    await settle(8);
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(screen.getByText("Board alpha not found")).toBeTruthy();
    expect(server.count("editCard")).toBe(0);
    expect(window.location.pathname).toBe("/boards/alpha");
  });

  test("a gate confirmation closes without sending the move", async () => {
    const server = new FakeServer(
      [board("alpha"), board("beta")],
      [makeCard({ id: A, board: "alpha", lane: "approve" })],
    );
    const page = await renderApp(server, { path: "/boards/alpha" });
    drag(
      screen.getByRole("listitem", { name: new RegExp(`^${A}`) }),
      screen.getByRole("group", { name: "Implement" }),
    );
    await settle();
    expect(screen.getByRole("dialog")).toBeTruthy();
    await page.deliver(server.deleteElsewhere("alpha"));
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(server.count("moveCard")).toBe(0);
  });

  test("this page's own delete dialog closes without sending", async () => {
    const server = new FakeServer([board("alpha"), board("beta")]);
    const page = await renderApp(server, { path: "/boards/alpha" });
    await userEvent.click(screen.getByRole("button", { name: "More" }));
    await userEvent.click(screen.getByRole("menuitem", { name: "Delete this board" }));
    await userEvent.type(screen.getByRole("textbox", { name: "Type alpha to confirm" }), "alpha");
    await page.deliver(server.deleteElsewhere("alpha"));
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(server.count("deleteBoard")).toBe(0);
    expect(screen.getByText("Board alpha not found")).toBeTruthy();
  });

  test("the last board deleted elsewhere: No boards yet, not not-found", async () => {
    const server = new FakeServer([board("alpha")], [makeCard({ id: A, board: "alpha" })]);
    const page = await renderApp(server, { path: "/boards/alpha" });
    await page.deliver(server.deleteElsewhere("alpha"));
    expect(screen.getByText("No boards yet")).toBeTruthy();
    expect(screen.getByRole("textbox", { name: "Key" })).toBeTruthy();
    expect(screen.queryByText("Board alpha not found")).toBeNull();
    expect(lanes().length).toBe(0);
  });
});

describe("Another board deleted elsewhere", () => {
  test("it leaves the top bar and More, with its waiting count", async () => {
    window.localStorage.setItem(
      "kaban.recentBoards",
      JSON.stringify(["alpha", "beta", "charlie", "echo", "foxtrot", "gamma", "hotel", "india"]),
    );
    const server = new FakeServer(
      [
        board("alpha"),
        board("beta"),
        board("charlie"),
        board("delta"),
        board("echo"),
        board("foxtrot"),
        board("gamma"),
        board("hotel"),
        board("india"),
      ],
      [makeCard({ id: A, board: "beta", lane: "approve" })],
    );
    const page = await renderApp(server, { path: "/boards/alpha" });
    await screen.findByRole("button", { name: /\(beta\), 1 waiting/ });
    expect(tabs()).toEqual([
      "alpha",
      "beta",
      "charlie",
      "echo",
      "foxtrot",
      "gamma",
      "hotel",
      "india",
    ]);
    await page.deliver(server.deleteElsewhere("beta"));
    expect(tabs()).toEqual([
      "alpha",
      "charlie",
      "delta",
      "echo",
      "foxtrot",
      "gamma",
      "hotel",
      "india",
    ]);
    await userEvent.click(screen.getByRole("button", { name: "More" }));
    expect(screen.queryByRole("menuitem", { name: /\(beta\)/ })).toBeNull();
    expect(document.body.textContent).not.toContain("1 waiting");
    expect(status()).not.toContain("was deleted");
    expect(window.localStorage.getItem("kaban.recentBoards")).not.toContain("beta");
  });

  test("an event for a board the page does not know changes nothing", async () => {
    const server = new FakeServer([board("alpha")]);
    const page = await renderApp(server, { path: "/boards/alpha" });
    await page.deliver({ ...server.deleteElsewhere("nosuch") });
    expect(tabs()).toEqual(["alpha"]);
    expect(status()).not.toContain("deleted");
  });
});

describe("A deleted board's key used again", () => {
  test("the new board shows its own name and cards only", async () => {
    const server = new FakeServer(
      [board("alpha"), board("beta")],
      [makeCard({ id: "task-0002", board: "beta", title: "Old card" })],
    );
    const page = await renderApp(server, { path: "/boards/alpha" });
    await settle(8);
    await page.deliver(server.deleteElsewhere("beta"));
    server.boards.push(board("beta", "Beta again"));
    const created = makeCard({ id: "task-0003", board: "beta", title: "Fresh card" });
    await page.deliver(server.createElsewhere(created));
    await userEvent.click(screen.getByRole("button", { name: "More" }));
    await userEvent.click(await screen.findByRole("menuitem", { name: /Beta again/ }));
    await settle(8);
    expect(window.location.pathname).toBe("/boards/beta");
    await waitFor(() => {
      expect(screen.getByText("Fresh card")).toBeTruthy();
    });
    expect(screen.queryByText("Old card")).toBeNull();
  });
});
