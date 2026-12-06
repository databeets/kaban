import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test } from "vitest";
import { makeCard } from "../test/factory";
import { FakeServer, board, renderApp, settle } from "../test/harness";

const nav = () => screen.getByRole("navigation", { name: "Boards" });

describe("Board renamed live via SSE", () => {
  test("updates the current board tab, main label, and More menu immediately without refresh", async () => {
    const server = new FakeServer(
      [board("amy", "Amy"), board("beta", "Beta")],
      [makeCard({ id: "task-0001", board: "amy", title: "Keep open card" })],
    );
    const page = await renderApp(server, { path: "/boards/amy/cards/task-0001" });
    await settle(8);
    expect(within(nav()).getByRole("button", { name: "Amy (amy)" })).toBeTruthy();
    const user = userEvent.setup();
    const goal = within(screen.getByRole("dialog")).getByLabelText("Goal");
    await user.type(goal, "unsaved draft");

    await page.deliver(server.renameElsewhere("amy", "👩‍💻 amy"));
    await settle(6);

    expect(within(nav()).getByRole("button", { name: "👩‍💻 amy (amy)" })).toBeTruthy();
    expect(screen.getByRole("main", { name: "👩‍💻 amy board" })).toBeTruthy();
    expect(within(screen.getByRole("dialog")).getByLabelText<HTMLInputElement>("Goal").value).toBe(
      "unsaved draft",
    );
    expect(window.location.pathname).toBe("/boards/amy/cards/task-0001");

    await user.click(screen.getByRole("button", { name: "More" }));
    expect(screen.getByRole("menuitem", { name: "👩‍💻 amy (amy)" })).toBeTruthy();
  });

  test("updates another board tab and preserves its waiting badge", async () => {
    window.localStorage.setItem("kaban.recentBoards", JSON.stringify(["amy", "beta"]));
    const server = new FakeServer(
      [board("amy", "Amy"), board("beta", "Beta")],
      [makeCard({ id: "task-0001", board: "beta", lane: "approve" })],
    );
    const page = await renderApp(server, { path: "/boards/amy" });
    await screen.findByRole("button", { name: "Beta (beta), 1 waiting" });

    await page.deliver(server.renameElsewhere("beta", "👩‍💻 beta"));
    await settle(6);

    expect(within(nav()).getByRole("button", { name: "👩‍💻 beta (beta), 1 waiting" })).toBeTruthy();
  });

  test("overview refreshes and shows the new board name", async () => {
    const server = new FakeServer(
      [board("amy", "Amy")],
      [makeCard({ id: "task-0001", board: "amy", lane: "approve", previous_lane: "propose" })],
    );
    const page = await renderApp(server, { path: "/overview" });
    await settle(8);
    const waiting = screen.getByRole("region", { name: "Waiting on me" });
    expect(within(waiting).getAllByText("Amy").length).toBeGreaterThan(0);

    await page.deliver(server.renameElsewhere("amy", "👩‍💻 amy"));
    await waitFor(
      () => {
        expect(within(waiting).getAllByText("👩‍💻 amy").length).toBeGreaterThan(0);
      },
      { timeout: 3000 },
    );
    expect(within(waiting).queryAllByText("Amy")).toHaveLength(0);
    expect(within(nav()).getByRole("button", { name: "👩‍💻 amy (amy), 1 waiting" })).toBeTruthy();
  });
});
