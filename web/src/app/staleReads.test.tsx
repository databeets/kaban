import { act, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test } from "vitest";
import { makeCard } from "../test/factory";
import { FakeServer, board, renderApp, settle } from "../test/harness";

// The review of add-board-delete: an answer to a read started before the page learned of a
// board's deletion does not bring the board or its cards back; and where the focus goes.

const nav = () => screen.getByRole("navigation", { name: "Boards" });
const tabs = () =>
  within(nav())
    .queryAllByRole("button")
    .map((button) => /\(([a-z0-9]+)\)/.exec(button.getAttribute("aria-label") ?? "")?.[1])
    .filter((key): key is string => key !== undefined);

describe("a late board list answer", () => {
  test("started before the delete: the board stays away", async () => {
    const server = new FakeServer([board("alpha"), board("beta")]);
    const page = await renderApp(server, { path: "/boards/alpha" });
    const held = server.holdNext("listBoards");
    await userEvent.click(screen.getByRole("button", { name: "More" }));
    await page.deliver(server.deleteElsewhere("beta"));
    await act(async () => {
      held.release({ ok: true, value: [board("alpha"), board("beta")] });
      await Promise.resolve();
    });
    await settle(8);
    expect(screen.queryByRole("menuitem", { name: /\(beta\)/ })).toBeNull();
    expect(tabs()).toEqual(["alpha"]);
  });

  test("started after the delete: a board made again with the key is listed", async () => {
    const server = new FakeServer([board("alpha"), board("beta")]);
    const page = await renderApp(server, { path: "/boards/alpha" });
    await page.deliver(server.deleteElsewhere("beta"));
    server.boards.push(board("beta", "Beta again"));
    await userEvent.click(screen.getByRole("button", { name: "More" }));
    await settle(8);
    expect(screen.getByRole("menuitem", { name: /Beta again/ })).toBeTruthy();
  });
});

describe("a late card list answer", () => {
  test("started before the delete: the old cards do not count for a new board", async () => {
    const server = new FakeServer(
      [board("alpha"), board("beta")],
      [makeCard({ id: "task-0001", board: "beta", lane: "approve" })],
    );
    const page = await renderApp(server, { path: "/boards/alpha" });
    await screen.findByRole("button", { name: /\(beta\), 1 waiting/ });
    // A reconnect re-reads every other board's cards; beta's read is held.
    act(() => {
      page.source().fail();
    });
    await settle();
    // Hold beta's next card read, whatever is read before it.
    const real = server.client.listCards;
    let release: () => void = () => undefined;
    let heldBeta = false;
    server.client.listCards = (key) => {
      if (key !== "beta" || heldBeta) return real(key);
      heldBeta = true;
      const answer = real(key);
      return new Promise((resolve) => {
        release = () => {
          resolve(answer);
        };
      });
    };
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 1100));
    });
    await page.connect();
    expect(heldBeta).toBe(true);
    await page.deliver(server.deleteElsewhere("beta"));
    await act(async () => {
      release();
      await Promise.resolve();
    });
    await settle(8);
    // beta is made again with two cards waiting and listed: it counts its own two cards, not
    // the old board's one, and its workflow is read.
    server.boards.push(board("beta", "Beta again"));
    server.cards.push(
      makeCard({ id: "task-0007", board: "beta", lane: "approve" }),
      makeCard({ id: "task-0008", board: "beta", lane: "verify" }),
    );
    await userEvent.click(screen.getByRole("button", { name: "More" }));
    await settle(8);
    const item = await screen.findByRole("menuitem", { name: /Beta again/ });
    expect(item.getAttribute("aria-label")).toContain("2 waiting");
  });

  test("started after the delete: the new board's cards count", async () => {
    const server = new FakeServer([board("alpha"), board("beta")]);
    const page = await renderApp(server, { path: "/boards/alpha" });
    await page.deliver(server.deleteElsewhere("beta"));
    server.boards.push(board("beta", "Beta again"));
    server.cards.push(makeCard({ id: "task-0005", board: "beta", lane: "approve" }));
    await userEvent.click(screen.getByRole("button", { name: "More" }));
    await settle(8);
    const item = await screen.findByRole("menuitem", { name: /Beta again/ });
    expect(item.getAttribute("aria-label")).toContain("1 waiting");
  });
});

describe("the focus after a delete", () => {
  const more = () => screen.getByRole("button", { name: "More" });

  test("after the page's own delete it is on More", async () => {
    const server = new FakeServer([board("alpha"), board("beta")]);
    await renderApp(server, { path: "/boards/beta" });
    await userEvent.click(more());
    await userEvent.click(screen.getByRole("menuitem", { name: "Delete this board" }));
    await userEvent.type(screen.getByRole("textbox", { name: "Type beta to confirm" }), "beta");
    await userEvent.click(screen.getByRole("button", { name: "Delete board" }));
    await settle(8);
    expect(window.location.pathname).toBe("/boards/alpha");
    expect(document.activeElement).toBe(more());
  });

  test("the shown board deleted elsewhere with the delete dialog open", async () => {
    const server = new FakeServer([board("alpha"), board("beta")]);
    const page = await renderApp(server, { path: "/boards/alpha" });
    await userEvent.click(more());
    await userEvent.click(screen.getByRole("menuitem", { name: "Delete this board" }));
    expect(document.activeElement?.tagName).toBe("INPUT");
    await page.deliver(server.deleteElsewhere("alpha"));
    await settle(4);
    expect(screen.getByText("Board alpha not found")).toBeTruthy();
    expect(document.activeElement).toBe(more());
  });

  test("the shown board deleted elsewhere with the card panel open", async () => {
    const server = new FakeServer(
      [board("alpha"), board("beta")],
      [makeCard({ id: "task-0001", board: "alpha" })],
    );
    const page = await renderApp(server, { path: "/boards/alpha/cards/task-0001" });
    await settle(8);
    expect(screen.getByRole("dialog")).toBeTruthy();
    await page.deliver(server.deleteElsewhere("alpha"));
    await settle(4);
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(document.activeElement).toBe(more());
  });

  test("the last board deleted elsewhere: No boards yet, focus on Key", async () => {
    const server = new FakeServer(
      [board("alpha")],
      [makeCard({ id: "task-0001", board: "alpha" })],
    );
    const page = await renderApp(server, { path: "/boards/alpha/cards/task-0001" });
    await settle(8);
    await page.deliver(server.deleteElsewhere("alpha"));
    await settle(4);
    expect(screen.getByText("No boards yet")).toBeTruthy();
    expect(document.activeElement).toBe(screen.getByRole("textbox", { name: "Key" }));
  });

  test("the page's own delete of the last board: focus on Key", async () => {
    const server = new FakeServer([board("beta")]);
    await renderApp(server, { path: "/boards/beta" });
    await userEvent.click(more());
    await userEvent.click(screen.getByRole("menuitem", { name: "Delete this board" }));
    await userEvent.type(screen.getByRole("textbox", { name: "Type beta to confirm" }), "beta");
    await userEvent.click(screen.getByRole("button", { name: "Delete board" }));
    await settle(8);
    expect(document.activeElement).toBe(screen.getByRole("textbox", { name: "Key" }));
  });
});
