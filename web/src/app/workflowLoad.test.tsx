import { act, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test } from "vitest";
import { makeCard } from "../test/factory";
import { FakeServer, board, renderApp, settle } from "../test/harness";
import { documentReview, factory } from "../workflow/fixtures";

const lanes = () =>
  [...document.querySelectorAll("[data-lane]")].map((lane) => lane.getAttribute("data-lane"));
const has = (name: string) => screen.queryByRole("group", { name }) !== null;

function docsServer(extra: string[] = []) {
  const server = new FakeServer([board("docs"), ...extra.map((key) => board(key))]);
  server.workflows["docs"] = documentReview;
  return server;
}

describe("reading each board's workflow", () => {
  test("the shown board's workflow is read and its lanes drawn", async () => {
    const server = docsServer();
    await renderApp(server, { path: "/boards/docs" });
    expect(server.callsOf("getWorkflow").map((call) => call.board)).toContain("docs");
    expect(has("Drafted")).toBe(true);
    expect(has("Inbox")).toBe(false);
  });

  test("with the stream never opening, the shown board is still read and drawn", async () => {
    const server = docsServer();
    await renderApp(server, { path: "/boards/docs", connect: false });
    expect(has("Drafted")).toBe(true);
  });

  test("nothing is drawn before the workflow arrives, though the cards have", async () => {
    const server = docsServer();
    const held = server.holdNext("getWorkflow");
    await renderApp(server, { path: "/boards/docs", connect: false });
    expect(server.count("listCards")).toBeGreaterThan(0);
    expect(screen.getByText(/Loading/)).toBeTruthy();
    expect(lanes()).toEqual([]);
    act(() => {
      held.release();
    });
    await settle(8);
    expect(has("Drafted")).toBe(true);
    expect(screen.queryByText(/Loading/)).toBeNull();
  });

  test("every board's workflow is read, at most four boards in flight, and again after a reopen", async () => {
    const server = new FakeServer(["b1", "b2", "b3", "b4", "b5", "b6"].map((key) => board(key)));
    const holds = Array.from({ length: 4 }, () => server.holdNext("getWorkflow"));
    const page = await renderApp(server, { path: "/boards/b1", connect: false });
    await page.connect();
    expect(server.count("getWorkflow")).toBeLessThanOrEqual(4);
    expect(server.count("getWorkflow")).toBeGreaterThan(0);
    act(() => {
      for (const held of holds) held.release();
    });
    await settle(12);
    const keys = new Set(server.callsOf("getWorkflow").map((call) => call.board));
    expect([...keys].sort()).toEqual(["b1", "b2", "b3", "b4", "b5", "b6"]);
    const before = server.count("getWorkflow");
    act(() => {
      page.source().open();
    });
    await settle(40);
    const after = server.callsOf("getWorkflow").slice(before);
    expect(new Set(after.map((call) => call.board)).size).toBe(6);
  });

  test("a replaced workflow event reads that board's workflow, and only that board's", async () => {
    const server = new FakeServer([board("alpha"), board("beta")]);
    const page = await renderApp(server, { path: "/boards/alpha" });
    const before = server.callsOf("getWorkflow").length;
    await page.deliver(server.replaceWorkflow("beta", documentReview));
    const added = server.callsOf("getWorkflow").slice(before);
    expect(added.map((call) => call.board)).toEqual(["beta"]);
  });

  test("a board that More finds new has its workflow read", async () => {
    const server = new FakeServer([board("alpha")]);
    await renderApp(server, { path: "/boards/alpha" });
    server.boards.push(board("fresh"));
    await userEvent.click(screen.getByRole("button", { name: "More" }));
    await settle(10);
    expect(server.callsOf("getWorkflow").map((call) => call.board)).toContain("fresh");
  });
});

describe("a workflow read that fails", () => {
  test("502 shows Could not reach and Retry, and Retry reads again", async () => {
    const server = docsServer();
    server.failNext("getWorkflow", { ok: false, kind: "unreachable" });
    await renderApp(server, { path: "/boards/docs", connect: false });
    expect(screen.getByText(/Could not reach the Kaban server/)).toBeTruthy();
    expect(lanes()).toEqual([]);
    await userEvent.click(screen.getByRole("button", { name: "Retry" }));
    await settle(8);
    expect(has("Drafted")).toBe(true);
    expect(screen.queryByText(/Could not reach/)).toBeNull();
  });

  test("a refusal shows the server's text, not the unreachable text, and Retry recovers", async () => {
    const server = docsServer();
    server.failNext("getWorkflow", {
      ok: false,
      kind: "refused",
      status: 500,
      error: "store failed",
    });
    await renderApp(server, { path: "/boards/docs", connect: false });
    expect(screen.getByText(/store failed/)).toBeTruthy();
    expect(screen.queryByText(/Could not reach the Kaban server/)).toBeNull();
    expect(screen.queryByText(/Cannot reach the Kaban server/)).toBeNull();
    expect(lanes()).toEqual([]);
    await userEvent.click(screen.getByRole("button", { name: "Retry" }));
    await settle(8);
    expect(has("Drafted")).toBe(true);
    expect(screen.queryByText(/store failed/)).toBeNull();
  });

  test("the stream's first connection does not retry, a connection after a loss does", async () => {
    const server = docsServer();
    server.failNext("getWorkflow", {
      ok: false,
      kind: "refused",
      status: 500,
      error: "store failed",
    });
    const page = await renderApp(server, { path: "/boards/docs", connect: false });
    expect(screen.getByText(/store failed/)).toBeTruthy();
    await page.connect();
    expect(screen.getByText(/store failed/)).toBeTruthy();
    expect(lanes()).toEqual([]);
    act(() => {
      page.source().fail();
    });
    // The page opens a new stream after its first retry delay.
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 1100));
    });
    await page.connect();
    expect(has("Drafted")).toBe(true);
  });

  test("a failed read after a good one keeps the board", async () => {
    const server = docsServer();
    const page = await renderApp(server, { path: "/boards/docs" });
    server.failNext("getWorkflow", { ok: false, kind: "unreachable" });
    await page.deliver(server.replaceWorkflow("docs", factory));
    expect(has("Drafted")).toBe(true);
    expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  });
});

describe("a card in a lane the workflow does not have", () => {
  test("is left out of the board and every count, and the workflow is read again", async () => {
    const server = new FakeServer(
      [board("alpha")],
      [
        makeCard({ id: "task-0001", lane: "inbox" }),
        makeCard({ id: "task-0002", lane: "inbox" }),
        makeCard({ id: "task-0003", lane: "drafted" }),
      ],
    );
    await renderApp(server, { path: "/boards/alpha", connect: false });
    expect(screen.queryAllByRole("listitem")).toHaveLength(2);
    expect(screen.queryByText(/task-0003/)).toBeNull();
    expect(server.callsOf("getWorkflow").filter((call) => call.board === "alpha").length).toBe(2);
  });
});

describe("reads that failed", () => {
  test("a failed board list read at the first connection does not make a reconnect count as the first", async () => {
    const server = docsServer();
    server.failNext("getWorkflow", {
      ok: false,
      kind: "refused",
      status: 500,
      error: "store failed",
    });
    const page = await renderApp(server, { path: "/boards/docs", connect: false });
    expect(screen.getByText(/store failed/)).toBeTruthy();
    server.failNext("listBoards", { ok: false, kind: "unreachable" });
    await page.connect();
    expect(has("Drafted")).toBe(false);
    act(() => {
      page.source().fail();
    });
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 1100));
    });
    await page.connect();
    expect(has("Drafted")).toBe(true);
  });

  test("a board shown after its workflow read failed is read again", async () => {
    const server = new FakeServer([board("alpha"), board("beta")]);
    const page = await renderApp(server, { path: "/boards/alpha" });
    server.failNext("getWorkflow", { ok: false, kind: "unreachable" });
    await page.deliver(server.replaceWorkflow("beta", documentReview));
    const before = server.callsOf("getWorkflow").filter((call) => call.board === "beta").length;
    await userEvent.click(screen.getByRole("button", { name: /\(beta\)/ }));
    await settle(10);
    const after = server.callsOf("getWorkflow").filter((call) => call.board === "beta").length;
    expect(after).toBe(before + 1);
    expect(has("Drafted")).toBe(true);
  });

  test("one move to an unknown lane on the shown board reads the workflow once", async () => {
    const server = new FakeServer([board("alpha")], [makeCard({ id: "task-0001" })]);
    const page = await renderApp(server, { path: "/boards/alpha" });
    const before = server.count("getWorkflow");
    await page.deliver(server.moveElsewhere("task-0001", "drafted"));
    await settle(10);
    expect(server.count("getWorkflow") - before).toBe(1);
  });
});
