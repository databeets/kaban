import { act, fireEvent, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test, vi } from "vitest";
import { makeCard } from "../test/factory";
import { FakeServer, board, renderApp, settle } from "../test/harness";

const lanesShown = () => screen.queryAllByRole("group", { name: "Inbox" }).length > 0;

describe("the server cannot be reached at start", () => {
  test("shows the message and Retry, and no lane", async () => {
    const server = new FakeServer([board("alpha")]);
    server.failNext("listBoards", { ok: false, kind: "unreachable" });
    await renderApp(server, { connect: false });
    expect(screen.getByText(/Cannot reach the Kaban server/)).toBeTruthy();
    expect(screen.getByRole("button", { name: "Retry" })).toBeTruthy();
    expect(lanesShown()).toBe(false);
  });

  test("Retry shows the board once the server is back", async () => {
    const server = new FakeServer([board("alpha")]);
    server.failNext("listBoards", { ok: false, kind: "unreachable" });
    await renderApp(server, { connect: false });
    await userEvent.click(screen.getByRole("button", { name: "Retry" }));
    await settle(8);
    expect(await screen.findByRole("group", { name: "Inbox" })).toBeTruthy();
    expect(window.location.pathname).toBe("/boards/alpha");
  });
});

describe("the server refuses the address", () => {
  test("a 421 on the board list tells the user which address to open", async () => {
    const server = new FakeServer([board("alpha")]);
    server.failNext("listBoards", {
      ok: false,
      kind: "address",
      status: 421,
      error: "host not allowed",
    });
    await renderApp(server, { connect: false });
    const port = window.location.port;
    expect(screen.getByText(new RegExp(`http://127\\.0\\.0\\.1:${port}`))).toBeTruthy();
    expect(screen.getByText(new RegExp(`http://localhost:${port}`))).toBeTruthy();
    expect(lanesShown()).toBe(false);
  });
});

describe("the default board", () => {
  const server = () => new FakeServer([board("beta"), board("alpha")]);

  test("a first visit opens the first board by key, without a history entry", async () => {
    const lengthBefore = window.history.length;
    await renderApp(server());
    expect(window.location.pathname).toBe("/boards/alpha");
    expect(window.history.length).toBe(lengthBefore);
    expect(await screen.findByRole("group", { name: "Inbox" })).toBeTruthy();
  });

  test("the board last shown in this browser is remembered", async () => {
    window.localStorage.setItem("kaban.recentBoards", JSON.stringify(["beta"]));
    await renderApp(server());
    expect(window.location.pathname).toBe("/boards/beta");
  });

  test("a remembered board that no longer exists is skipped", async () => {
    window.localStorage.setItem("kaban.recentBoards", JSON.stringify(["gone"]));
    await renderApp(server());
    expect(window.location.pathname).toBe("/boards/alpha");
  });

  test("/index.html is treated like /", async () => {
    await renderApp(server(), { path: "/index.html" });
    expect(window.location.pathname).toBe("/boards/alpha");
  });
});

describe("the board in the address", () => {
  test("opening /boards/beta shows beta with its name, and reads its cards", async () => {
    const server = new FakeServer(
      [board("alpha", "Alpha project"), board("beta", "Beta work")],
      [makeCard({ id: "task-0001", board: "beta", title: "Beta card" })],
    );
    await renderApp(server, { path: "/boards/beta" });
    expect(await screen.findByText("Beta card")).toBeTruthy();
    expect(screen.getByRole("main", { name: "Beta work board" })).toBeTruthy();
    expect(server.callsOf("listCards").some((call) => call.board === "beta")).toBe(true);
    expect(window.location.pathname).toBe("/boards/beta");
  });

  test("going back and forward shows the board the address names", async () => {
    const server = new FakeServer([board("alpha"), board("beta")]);
    await renderApp(server, { path: "/boards/alpha" });
    await userEvent.click(screen.getByRole("button", { name: /beta/ }));
    await settle();
    expect(window.location.pathname).toBe("/boards/beta");
    act(() => {
      window.history.replaceState(null, "", "/boards/alpha");
      fireEvent.popState(window);
    });
    await settle();
    expect(screen.getByRole("main", { name: "alpha board" })).toBeTruthy();
  });
});

describe("an unknown board", () => {
  test("says so, keeps the top bar and shows no lane", async () => {
    const server = new FakeServer([board("alpha")]);
    await renderApp(server, { path: "/boards/nosuch" });
    expect(screen.getByText("Board nosuch not found")).toBeTruthy();
    const nav = screen.getByRole("navigation", { name: "Boards" });
    expect(within(nav).getByRole("button", { name: /alpha/ })).toBeTruthy();
    expect(within(nav).getByRole("button", { name: "More" })).toBeTruthy();
    expect(lanesShown()).toBe(false);
  });
});

describe("no boards yet", () => {
  test("shows the create form, no board in the top bar and no lane", async () => {
    await renderApp(new FakeServer([]));
    expect(screen.getByText("No boards yet")).toBeTruthy();
    expect(screen.getByLabelText("Key")).toBeTruthy();
    expect(screen.getByLabelText("Name")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "More" })).toBeNull();
    expect(lanesShown()).toBe(false);
  });
});

describe("storage that throws", () => {
  test("the app still opens the first board", async () => {
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new Error("denied");
    });
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new Error("denied");
    });
    await renderApp(new FakeServer([board("alpha")]));
    expect(await screen.findByRole("group", { name: "Inbox" })).toBeTruthy();
    expect(window.location.pathname).toBe("/boards/alpha");
  });
});
