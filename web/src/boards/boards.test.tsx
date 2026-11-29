import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test } from "vitest";
import { makeCard } from "../test/factory";
import { FakeServer, board, laneCount, renderApp, settle } from "../test/harness";

const nav = () => screen.getByRole("navigation", { name: "Boards" });
/** The board buttons in the top bar, by their keys, in the order shown. */
const tabs = () =>
  within(nav())
    .getAllByRole("button")
    .map((button) => /\(([a-z0-9]+)\)/.exec(button.getAttribute("aria-label") ?? "")?.[1])
    .filter((key): key is string => key !== undefined);

const four = () => new FakeServer([board("alpha"), board("beta"), board("gamma"), board("delta")]);

describe("boards in the top bar", () => {
  test("the current and the most recent boards, in key order, with the current marked", async () => {
    window.localStorage.setItem("kaban.recentBoards", JSON.stringify(["delta", "alpha", "gamma"]));
    await renderApp(four(), { path: "/boards/delta" });
    expect(tabs()).toEqual(["alpha", "delta", "gamma"]);
    const current = within(nav()).getByRole("button", { current: "page" });
    expect(current.getAttribute("aria-label")).toContain("(delta)");
  });

  test("a fresh browser fills up by key", async () => {
    const server = new FakeServer([board("delta"), board("beta"), board("alpha"), board("gamma")]);
    await renderApp(server, { path: "/boards/gamma" });
    expect(tabs()).toEqual(["alpha", "beta", "gamma"]);
  });

  test("switching takes one click and shows that board's cards only", async () => {
    const server = new FakeServer(
      [board("alpha"), board("beta")],
      [
        makeCard({ id: "task-0001", board: "alpha", title: "Alpha card" }),
        makeCard({ id: "task-0002", board: "beta", title: "Beta card" }),
      ],
    );
    await renderApp(server, { path: "/boards/alpha" });
    expect(await screen.findByText("Alpha card")).toBeTruthy();
    await userEvent.click(within(nav()).getByRole("button", { name: /\(beta\)/ }));
    expect(await screen.findByText("Beta card")).toBeTruthy();
    expect(screen.queryByText("Alpha card")).toBeNull();
    expect(window.location.pathname).toBe("/boards/beta");
  });

  test("one board alone, with More", async () => {
    await renderApp(new FakeServer([board("alpha")]), { path: "/boards/alpha" });
    expect(tabs()).toEqual(["alpha"]);
    expect(within(nav()).getByRole("button", { name: "More" })).toBeTruthy();
  });
});

describe("More", () => {
  test("lists every board in key order with name and key, then New board", async () => {
    const server = new FakeServer([
      board("beta", "Beta work"),
      board("alpha", "Alpha project"),
      board("gamma"),
      board("delta"),
    ]);
    await renderApp(server, { path: "/boards/gamma" });
    await userEvent.click(screen.getByRole("button", { name: "More" }));
    const items = screen.getAllByRole("menuitem");
    expect(items.map((item) => item.textContent)).toEqual([
      expect.stringContaining("Alpha project"),
      expect.stringContaining("Beta work"),
      expect.stringContaining("delta"),
      expect.stringContaining("gamma"),
      expect.stringContaining("New board"),
      // While a board is shown, `Delete this board` ends the menu (add-board-delete).
      "Delete this board",
    ]);
    expect(items[0]?.textContent).toContain("alpha");
    expect(items[1]?.textContent).toContain("beta");
  });

  test("choosing a board there puts it in the top bar in place of the least recent", async () => {
    window.localStorage.setItem("kaban.recentBoards", JSON.stringify(["gamma", "beta", "alpha"]));
    await renderApp(four(), { path: "/boards/gamma" });
    expect(tabs()).toEqual(["beta", "gamma", "alpha"].sort());
    await userEvent.click(screen.getByRole("button", { name: "More" }));
    await userEvent.click(screen.getByRole("menuitem", { name: /\(delta\)/ }));
    await settle();
    expect(window.location.pathname).toBe("/boards/delta");
    expect(tabs()).toEqual(["beta", "delta", "gamma"]);
    expect(
      within(nav()).getByRole("button", { current: "page" }).getAttribute("aria-label"),
    ).toContain("(delta)");
  });

  test("a board created elsewhere appears when More is opened", async () => {
    const server = new FakeServer([board("alpha")]);
    await renderApp(server, { path: "/boards/alpha" });
    server.boards.push(board("zeta"));
    await userEvent.click(screen.getByRole("button", { name: "More" }));
    expect(await screen.findByRole("menuitem", { name: /\(zeta\)/ })).toBeTruthy();
  });

  test("a board that vanished from the list is dropped and its place filled", async () => {
    const server = four();
    window.localStorage.setItem("kaban.recentBoards", JSON.stringify(["alpha", "beta", "gamma"]));
    await renderApp(server, { path: "/boards/alpha" });
    expect(tabs()).toEqual(["alpha", "beta", "gamma"]);
    server.boards = server.boards.filter((candidate) => candidate.key !== "beta");
    await userEvent.click(screen.getByRole("button", { name: "More" }));
    await settle();
    expect(screen.queryByRole("menuitem", { name: /\(beta\)/ })).toBeNull();
    expect(tabs()).toEqual(["alpha", "delta", "gamma"]);
  });
});

describe("the waiting badge", () => {
  const betaCards = () => [
    makeCard({ id: "task-0001", board: "beta", lane: "approve" }),
    makeCard({ id: "task-0002", board: "beta", lane: "verify" }),
    makeCard({ id: "task-0003", board: "beta", lane: "needs-input" }),
    makeCard({ id: "task-0004", board: "beta", lane: "inbox" }),
  ];

  test("counts the cards in the three waiting lanes, also in the accessible name", async () => {
    const server = new FakeServer([board("alpha"), board("beta")], betaCards());
    await renderApp(server, { path: "/boards/alpha" });
    const tab = await screen.findByRole("button", { name: /\(beta\), 3 waiting/ });
    expect(within(tab).getByText("3")).toBeTruthy();
  });

  test("no badge at zero, and none on the current board", async () => {
    const server = new FakeServer(
      [board("alpha"), board("gamma")],
      [
        makeCard({ id: "task-0001", board: "gamma", lane: "inbox" }),
        makeCard({ id: "task-0002", board: "gamma", lane: "implement" }),
        makeCard({ id: "task-0003", board: "alpha", lane: "approve" }),
      ],
    );
    await renderApp(server, { path: "/boards/alpha" });
    await userEvent.click(screen.getByRole("button", { name: "More" }));
    const items = screen.getAllByRole("menuitem");
    const gamma = items.find((item) => item.textContent?.includes("gamma"));
    const alpha = items.find((item) => item.textContent?.includes("alpha"));
    expect(gamma?.querySelector(".onyou")).toBeNull();
    expect(alpha?.querySelector(".onyou")).toBeNull();
  });

  test("a board not in the top bar shows its count in More", async () => {
    const server = new FakeServer(
      [board("alpha"), board("beta"), board("gamma"), board("delta")],
      [
        makeCard({ id: "task-0001", board: "delta", lane: "needs-input" }),
        makeCard({ id: "task-0002", board: "delta", lane: "needs-input" }),
      ],
    );
    window.localStorage.setItem("kaban.recentBoards", JSON.stringify(["alpha", "beta", "gamma"]));
    await renderApp(server, { path: "/boards/alpha" });
    await userEvent.click(screen.getByRole("button", { name: "More" }));
    const delta = await screen.findByRole("menuitem", { name: /\(delta\), 2 waiting/ });
    expect(within(delta).getByText("2")).toBeTruthy();
  });

  test("follows moves and creates on another board through the stream", async () => {
    const server = new FakeServer(
      [board("alpha"), board("beta")],
      [
        makeCard({ id: "task-0001", board: "beta", lane: "propose" }),
        makeCard({ id: "task-0002", board: "beta", lane: "verify" }),
        makeCard({ id: "task-0003", board: "beta", lane: "needs-input" }),
      ],
    );
    const page = await renderApp(server, { path: "/boards/alpha" });
    await screen.findByRole("button", { name: /\(beta\), 2 waiting/ });
    await page.deliver(server.moveElsewhere("task-0001", "approve"));
    await screen.findByRole("button", { name: /\(beta\), 3 waiting/ });
    await page.deliver(server.moveElsewhere("task-0002", "archive"));
    await screen.findByRole("button", { name: /\(beta\), 2 waiting/ });
    const created = makeCard({ id: "task-0009", board: "beta", lane: "inbox" });
    await page.deliver(server.createElsewhere(created));
    expect(screen.getByRole("button", { name: /\(beta\), 2 waiting/ })).toBeTruthy();
    await page.deliver(server.moveElsewhere("task-0009", "verify"));
    await screen.findByRole("button", { name: /\(beta\), 3 waiting/ });
  });

  test("is caught up by the re-read after a reconnect", async () => {
    const server = new FakeServer(
      [board("alpha"), board("beta")],
      [makeCard({ id: "task-0001", board: "beta", lane: "propose" })],
    );
    const page = await renderApp(server, { path: "/boards/alpha" });
    expect(screen.getByRole("button", { name: /\(beta\)$/ })).toBeTruthy();
    act(() => {
      page.source().fail();
    });
    await settle();
    server.moveElsewhere("task-0001", "approve");
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 1100));
    });
    await page.connect();
    await screen.findByRole("button", { name: /\(beta\), 1 waiting/ });
  });

  test("a card on a board the page does not know sends it to re-read the board list", async () => {
    const server = new FakeServer([board("alpha")]);
    const page = await renderApp(server, { path: "/boards/alpha" });
    server.boards.push(board("zeta"));
    server.cards.push(makeCard({ id: "task-0005", board: "zeta", lane: "approve" }));
    const listsBefore = server.count("listBoards");
    await page.deliver({
      id: "e",
      at: "2026-02-01T00:00:00Z",
      source: "board",
      kind: "card.moved",
      board: "zeta",
      card: "task-0005",
      lane: "approve",
      from: "inbox",
      revision: 2,
      key: "k",
      actor: "x",
    });
    await waitFor(() => {
      expect(server.count("listBoards")).toBeGreaterThan(listsBefore);
    });
    await screen.findByRole("button", { name: /\(zeta\), 1 waiting/ }).catch(() => undefined);
    expect(server.callsOf("listCards").some((call) => call.board === "zeta")).toBe(true);
  });
});

describe("creating a board", () => {
  test("the first board on an empty server", async () => {
    const server = new FakeServer([]);
    await renderApp(server);
    await userEvent.type(screen.getByLabelText("Key"), "factory");
    await userEvent.type(screen.getByLabelText("Name"), "Factory");
    await userEvent.click(screen.getByRole("button", { name: "Create board" }));
    await settle(8);
    expect(server.callsOf("createBoard")).toEqual([
      { kind: "createBoard", key: "factory", name: "Factory" },
    ]);
    expect(window.location.pathname).toBe("/boards/factory");
    expect(await screen.findByRole("group", { name: "Inbox" })).toBeTruthy();
    for (const lane of ["Inbox", "Propose", "Approve", "Implement", "Verify", "Needs input"]) {
      expect(laneCount(lane)).toBe("0");
    }
    expect(laneCount("Archive")).toBe("0/0");
  });

  test("another board from More", async () => {
    const server = new FakeServer([board("alpha")]);
    await renderApp(server, { path: "/boards/alpha" });
    await userEvent.click(screen.getByRole("button", { name: "More" }));
    await userEvent.click(screen.getByRole("menuitem", { name: "New board" }));
    await userEvent.type(screen.getByLabelText("Key"), "beta");
    await userEvent.type(screen.getByLabelText("Name"), "Beta work");
    await userEvent.click(screen.getByRole("button", { name: "Create board" }));
    await settle(8);
    expect(window.location.pathname).toBe("/boards/beta");
    expect(tabs()).toContain("beta");
    expect(
      within(nav()).getByRole("button", { current: "page" }).getAttribute("aria-label"),
    ).toContain("(beta)");
  });

  test("a key with capitals and a hyphen is not sent", async () => {
    const server = new FakeServer([]);
    await renderApp(server);
    await userEvent.type(screen.getByLabelText("Key"), "Alpha-1");
    await userEvent.type(screen.getByLabelText("Name"), "A");
    await userEvent.click(screen.getByRole("button", { name: "Create board" }));
    expect(screen.getByLabelText("Key").getAttribute("aria-describedby")).toBeTruthy();
    expect(server.count("createBoard")).toBe(0);
  });

  test("a blank name is not sent", async () => {
    const server = new FakeServer([]);
    await renderApp(server);
    await userEvent.type(screen.getByLabelText("Key"), "alpha");
    await userEvent.type(screen.getByLabelText("Name"), "   ");
    await userEvent.click(screen.getByRole("button", { name: "Create board" }));
    expect(screen.getByLabelText("Name").getAttribute("aria-describedby")).toBeTruthy();
    expect(server.count("createBoard")).toBe(0);
  });

  test("a tab pasted into the name is not sent", async () => {
    const server = new FakeServer([]);
    await renderApp(server);
    await userEvent.type(screen.getByLabelText("Key"), "alpha");
    await userEvent.click(screen.getByLabelText("Name"));
    await userEvent.paste("Alpha\tproject");
    await userEvent.click(screen.getByRole("button", { name: "Create board" }));
    expect(screen.getByLabelText("Name").getAttribute("aria-describedby")).toBeTruthy();
    expect(server.count("createBoard")).toBe(0);
  });

  test("the name is trimmed", async () => {
    const server = new FakeServer([]);
    await renderApp(server);
    await userEvent.type(screen.getByLabelText("Key"), "gamma");
    await userEvent.type(screen.getByLabelText("Name"), "  Gamma  ");
    await userEvent.click(screen.getByRole("button", { name: "Create board" }));
    await settle(8);
    expect(server.callsOf("createBoard")[0]?.name).toBe("Gamma");
  });

  test("a refused create keeps the values and shows the API's text", async () => {
    const server = new FakeServer([board("alpha")]);
    await renderApp(server, { path: "/boards/alpha" });
    server.failNext("createBoard", {
      ok: false,
      kind: "refused",
      status: 409,
      error: "board exists",
    });
    await userEvent.click(screen.getByRole("button", { name: "More" }));
    await userEvent.click(screen.getByRole("menuitem", { name: "New board" }));
    await userEvent.type(screen.getByLabelText("Key"), "alpha");
    await userEvent.type(screen.getByLabelText("Name"), "Other");
    await userEvent.click(screen.getByRole("button", { name: "Create board" }));
    await settle(4);
    expect(screen.getByLabelText<HTMLInputElement>("Key").value).toBe("alpha");
    expect(screen.getByLabelText<HTMLInputElement>("Name").value).toBe("Other");
    expect(screen.getByText("board exists")).toBeTruthy();
    expect(window.location.pathname).toBe("/boards/alpha");
  });
});
