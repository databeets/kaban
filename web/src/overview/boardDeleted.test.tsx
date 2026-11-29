import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test } from "vitest";
import type { Card } from "../api/types";
import { STREAM_KINDS } from "../live/stream";
import { makeCard } from "../test/factory";
import { FakeServer, board, renderApp, settle } from "../test/harness";
import { documentReview, factory } from "../workflow/fixtures";
import { withoutBoards } from "./model";

// The overview beside board deletes (add-board-delete merged with add-web-overview).

const A = "task-0001";
const F = "task-0004";
const G = "task-0006";

function servers(cards: Card[] = []) {
  const server = new FakeServer(
    [board("build", "Build things"), board("docs", "Document reviews")],
    cards,
  );
  server.workflows["build"] = factory;
  server.workflows["docs"] = documentReview;
  return server;
}
const onBuild = (id: string, lane: string, extra: Partial<Card> = {}) =>
  makeCard({ id, board: "build", lane, previous_lane: "propose", ...extra });
const onDocs = (id: string, lane: string, extra: Partial<Card> = {}) =>
  makeCard({ id, board: "docs", lane, previous_lane: "open-for-comment", ...extra });

const region = (name: string) => screen.getByRole("region", { name });
const heading = (name: string) => within(region(name)).getByRole("heading", { level: 2 });
const entries = (group: string) =>
  within(region(group))
    .queryAllByRole("listitem")
    .map((item) => item.getAttribute("aria-label")?.split(" ")[0]);
const status = () => screen.getByRole("status").textContent ?? "";
const later = (check: () => void) => waitFor(check, { timeout: 3000 });
const nav = () => screen.getByRole("navigation", { name: "Boards" });
const tabs = () =>
  within(nav())
    .queryAllByRole("button")
    .map((button) => /\(([a-z0-9]+)\)/.exec(button.getAttribute("aria-label") ?? "")?.[1])
    .filter((key): key is string => key !== undefined);

async function open(server: FakeServer, path = "/overview") {
  const page = await renderApp(server, { path });
  await settle(8);
  return page;
}

describe("1. board.deleted is a stream kind like the others", () => {
  test("it is on STREAM_KINDS", () => {
    expect(STREAM_KINDS).toContain("board.deleted");
    expect(STREAM_KINDS).not.toContain("stream.ping");
  });

  test("the overview shows none of the board's entries, and reads again", async () => {
    const server = servers([onBuild(A, "approve"), onDocs(F, "awaiting-decision")]);
    const page = await open(server);
    expect(entries("Waiting on me").sort()).toEqual([A, F]);
    const reads = server.count("getOverview");
    await page.deliver(server.deleteElsewhere("build"));
    // At once, from the event alone: no entry of the board is shown or offered meanwhile.
    expect(entries("Waiting on me")).toEqual([F]);
    expect(screen.queryByRole("button", { name: new RegExp(`^Move ${A} to `) })).toBeNull();
    expect(heading("Waiting on me").textContent).toContain("1");
    // And the reader reads again for it, within its spacing.
    await later(() => {
      expect(server.count("getOverview")).toBeGreaterThan(reads);
    });
    expect(entries("Waiting on me")).toEqual([F]);
  });

  test("a decision pressed before the page learns of the delete: a notice, and the entry goes", async () => {
    const server = servers([onBuild(A, "approve"), onDocs(F, "awaiting-decision")]);
    await open(server);
    // Deleted through the API; the event has not arrived yet.
    server.deleteElsewhere("build");
    const user = userEvent.setup();
    const buttons = screen.getAllByRole("button", { name: new RegExp(`^Move ${A} to `) });
    await user.click(buttons[0] as HTMLElement);
    const confirm = screen.queryByRole("dialog");
    if (confirm !== null) {
      const yes = within(confirm)
        .getAllByRole("button")
        .find((button) => button.textContent !== "Cancel");
      await user.click(yes as HTMLElement);
    }
    await later(() => {
      expect(status() + document.body.textContent).toContain(`${A} was not moved`);
    });
    await later(() => {
      expect(entries("Waiting on me")).toEqual([F]);
    });
  });

  test("the answer filter takes out the entries and lowers the counts", () => {
    const entry = (card: Card) => ({
      card,
      board_name: card.board,
      lane_name: card.lane,
      lane_entered: "2026-01-01T00:00:00Z",
      reasons: [],
    });
    const answer = {
      at: "2026-01-01T00:00:00Z",
      last_event: null,
      groups: [
        {
          group: "waiting-on-me" as const,
          count: 5,
          entries: [entry(onBuild(A, "approve")), entry(onDocs(F, "awaiting-decision"))],
        },
      ],
    };
    const after = withoutBoards(answer, new Set(["build"]));
    expect(after?.groups[0]?.entries.map((item) => item.card.id)).toEqual([F]);
    expect(after?.groups[0]?.count).toBe(4);
    expect(withoutBoards(answer, new Set())).toBe(answer);
  });
});

describe("2. the overview page and the page's own delete", () => {
  test("the overview's top bar has Overview, the boards and More without Delete this board", async () => {
    await open(servers([onBuild(A, "approve")]));
    expect(screen.getByRole("link", { name: "Overview" }).getAttribute("aria-current")).toBe(
      "page",
    );
    expect(tabs().sort()).toEqual(["build", "docs"]);
    await userEvent.click(screen.getByRole("button", { name: "More" }));
    expect(screen.queryByRole("menuitem", { name: "Delete this board" })).toBeNull();
    expect(screen.getByRole("menuitem", { name: /New board/ })).toBeTruthy();
    const named = [...document.querySelectorAll("button, a")].filter((element) =>
      (element.getAttribute("aria-label") ?? element.textContent ?? "").includes("Delete"),
    );
    expect(named).toEqual([]);
  });

  test("on a board page More offers it, and after the delete the overview drops the board", async () => {
    const server = servers([onBuild(A, "approve"), onDocs(F, "awaiting-decision")]);
    await open(server, "/boards/build");
    await userEvent.click(screen.getByRole("button", { name: "More" }));
    await userEvent.click(screen.getByRole("menuitem", { name: "Delete this board" }));
    await userEvent.type(screen.getByRole("textbox", { name: "Type build to confirm" }), "build");
    await userEvent.click(screen.getByRole("button", { name: "Delete board" }));
    await settle(8);
    expect(window.location.pathname).toBe("/boards/docs");
    await userEvent.click(screen.getByRole("link", { name: "Overview" }));
    await settle(8);
    expect(entries("Waiting on me")).toEqual([F]);
  });
});

describe("3. the board deleted while the panel is open over the overview", () => {
  test("the panel closes unsent, the address returns, the status says so, focus moves on", async () => {
    const server = servers([
      onDocs(F, "awaiting-decision", { updated: "2026-01-01T00:00:00Z" }),
      onBuild(A, "approve", { updated: "2026-01-02T00:00:00Z" }),
      onDocs(G, "awaiting-decision", { updated: "2026-01-03T00:00:00Z" }),
    ]);
    const page = await open(server, `/overview/boards/build/cards/${A}`);
    const before = entries("Waiting on me");
    expect(before).toContain(A);
    const panel = screen.getByRole("dialog");
    const user = userEvent.setup();
    const goal = within(panel).getByLabelText("Goal");
    await user.clear(goal);
    await user.type(goal, "unsaved");
    await page.deliver(server.deleteElsewhere("build"));
    await settle(8);
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(server.count("editCard")).toBe(0);
    expect(window.location.pathname).toBe("/overview");
    expect(status()).toContain("Board build was deleted.");
    expect(entries("Waiting on me")).not.toContain(A);
    // The next entry of the group after the card's, else the previous one.
    const at = before.indexOf(A);
    const expected = before[at + 1] ?? before[at - 1];
    expect(document.activeElement?.getAttribute("aria-label")?.split(" ")[0]).toBe(expected);
  });

  test("with the card alone in its group, focus goes to the group's heading", async () => {
    const server = servers([onBuild(A, "approve")]);
    const page = await open(server, `/overview/boards/build/cards/${A}`);
    await page.deliver(server.deleteElsewhere("build"));
    await settle(8);
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(document.activeElement).toBe(heading("Waiting on me"));
  });

  test("a late card read of the panel's board does not bring it back", async () => {
    const server = servers([onBuild(A, "approve")]);
    const real = server.client.listCards;
    let release: () => void = () => undefined;
    server.client.listCards = (key) => {
      if (key !== "build") return real(key);
      const answer = real(key);
      return new Promise((resolve) => {
        release = () => {
          resolve(answer);
        };
      });
    };
    const page = await open(server, `/overview/boards/build/cards/${A}`);
    await page.deliver(server.deleteElsewhere("build"));
    await act(async () => {
      release();
      await Promise.resolve();
    });
    await settle(8);
    expect(window.location.pathname).toBe("/overview");
    expect(tabs()).toEqual(["docs"]);
    expect(screen.queryByRole("dialog")).toBeNull();
  });
});

describe("5. on /overview the page stays there after a delete", () => {
  test("the recent boards drop the key, and the page does not move to a default board", async () => {
    window.localStorage.setItem("kaban.recentBoards", JSON.stringify(["build", "docs"]));
    const server = servers([onBuild(A, "approve")]);
    const page = await open(server);
    await page.deliver(server.deleteElsewhere("build"));
    await settle(8);
    expect(window.location.pathname).toBe("/overview");
    expect(screen.getByRole("heading", { level: 1, name: "Overview" })).toBeTruthy();
    expect(JSON.parse(window.localStorage.getItem("kaban.recentBoards") ?? "[]")).toEqual(["docs"]);
    expect(tabs()).toEqual(["docs"]);
  });
});
