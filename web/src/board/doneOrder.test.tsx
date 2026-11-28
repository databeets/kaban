import { act, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import { drag } from "../test/drag";
import { iso, makeCard } from "../test/factory";
import { FakeServer, board, laneCount, renderApp, settle } from "../test/harness";
import type { Card } from "../api/types";
import { documentReview, factory } from "../workflow/fixtures";
import type { Workflow } from "../workflow/types";
import { parseWorkflow } from "../workflow/parse";

const HOUR = 3600 * 1000;
const lane = (name: string) => screen.getByRole("group", { name });
const idsIn = (name: string) =>
  within(lane(name))
    .queryAllByRole("listitem")
    .map((element) => element.getAttribute("aria-label")?.slice(0, 9));
const tile = (id: string) => screen.getByRole("listitem", { name: new RegExp(`^${id}`) });
const openRail = (name: string) => screen.getByRole("button", { name: new RegExp(`Open ${name}`) });

/** Moves the page's clock on, as the seconds between steps of a person or an agent would. */
function later(ms = 1500) {
  vi.setSystemTime(Date.now() + ms);
}

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
});
afterEach(() => {
  vi.useRealTimers();
});

async function open(cards: Card[], options: { workflow?: Workflow; boardKey?: string } = {}) {
  const key = options.boardKey ?? "alpha";
  const server = new FakeServer([board(key)], cards);
  if (options.workflow !== undefined) server.workflows[key] = options.workflow;
  const page = await renderApp(server, { path: `/boards/${key}` });
  return { server, page, user: userEvent.setup() };
}

describe("the order of a done lane when it opens", () => {
  test("the Archive rail lists the last archived card first", async () => {
    const { user } = await open([
      makeCard({ id: "task-0001", lane: "archive", updated: iso(10 * 1000) }),
      makeCard({ id: "task-0002", lane: "archive", updated: iso(30 * 1000) }),
      makeCard({ id: "task-0003", lane: "archive", updated: iso(20 * 1000) }),
    ]);
    await user.click(openRail("Archive"));
    expect(idsIn("Archive")).toEqual(["task-0001", "task-0003", "task-0002"]);
  });

  test("equal times are listed by the highest card number first", async () => {
    const { user } = await open([
      makeCard({ id: "task-0001", lane: "archive", updated: iso(HOUR) }),
      makeCard({ id: "task-0002", lane: "archive", updated: iso(HOUR) }),
    ]);
    await user.click(openRail("Archive"));
    expect(idsIn("Archive")).toEqual(["task-0002", "task-0001"]);
  });

  test("the Decided rail of document-review lists the last decided card first", async () => {
    const { user } = await open(
      [
        makeCard({ id: "task-0001", board: "docs", lane: "decided", updated: iso(10 * 1000) }),
        makeCard({ id: "task-0002", board: "docs", lane: "decided", updated: iso(30 * 1000) }),
        makeCard({ id: "task-0003", board: "docs", lane: "decided", updated: iso(20 * 1000) }),
      ],
      { workflow: documentReview, boardKey: "docs" },
    );
    await user.click(openRail("Decided"));
    expect(idsIn("Decided")).toEqual(["task-0001", "task-0003", "task-0002"]);
  });

  test("a done lane shown as a column lists the last card first", async () => {
    const columns = parseWorkflow({
      start: "todo",
      lanes: [
        {
          slug: "todo",
          name: "To do",
          kind: "queue",
          display: "column",
          skill: null,
          runner: null,
        },
        { slug: "done", name: "Done", kind: "done", display: "column", skill: null, runner: null },
      ],
      transitions: [{ from: "*", to: "*", by: ["owner"] }],
      actors: { owner: [], dispatcher: [] },
    });
    await open(
      [
        makeCard({ id: "task-0001", board: "cols", lane: "done", updated: iso(10 * 1000) }),
        makeCard({ id: "task-0002", board: "cols", lane: "done", updated: iso(30 * 1000) }),
        makeCard({ id: "task-0003", board: "cols", lane: "done", updated: iso(20 * 1000) }),
      ],
      { ...(columns === null ? {} : { workflow: columns }), boardKey: "cols" },
    );
    expect(idsIn("Done")).toEqual(["task-0001", "task-0003", "task-0002"]);
  });

  test("shown older cards follow the recent one, newest first", async () => {
    const { user } = await open([
      makeCard({ id: "task-0001", lane: "archive", updated: iso(8 * 24 * HOUR) }),
      makeCard({ id: "task-0002", lane: "archive", updated: iso(9 * 24 * HOUR) }),
      makeCard({ id: "task-0003", lane: "archive", updated: iso(HOUR) }),
    ]);
    await user.click(openRail("Archive"));
    await user.click(screen.getByRole("button", { name: "Show 2 older than a week" }));
    expect(idsIn("Archive")).toEqual(["task-0003", "task-0001", "task-0002"]);
  });
});

describe("a card whose time cannot be read", () => {
  test("is shown last in the lane and the count matches the list", async () => {
    const { user } = await open([
      makeCard({ id: "task-0001", lane: "archive", updated: "not a time" }),
      makeCard({ id: "task-0002", lane: "archive", updated: iso(HOUR) }),
    ]);
    await user.click(openRail("Archive"));
    expect(idsIn("Archive")).toEqual(["task-0002", "task-0001"]);
    expect(laneCount("Archive")).toBe("2/2");
  });
});

describe("a drop onto the open Archive", () => {
  test("is listed first while the move waits and after its answer", async () => {
    const { server, user } = await open([
      makeCard({ id: "task-0001", lane: "archive", updated: iso(1000) }),
      makeCard({ id: "task-0002", lane: "needs-input" }),
    ]);
    await user.click(openRail("Archive"));
    const held = server.holdNext("moveCard");
    drag(tile("task-0002"), lane("Archive"));
    await settle();
    expect(idsIn("Archive")).toEqual(["task-0002", "task-0001"]);
    later();
    act(() => {
      held.release();
    });
    await settle();
    expect(idsIn("Archive")).toEqual(["task-0002", "task-0001"]);
  });
});

describe("the order follows changes without a list read", () => {
  const archived = () => [
    makeCard({ id: "task-0001", lane: "archive", updated: iso(5 * 1000) }),
    makeCard({ id: "task-0002", lane: "inbox" }),
    makeCard({ id: "task-0003", lane: "archive", updated: iso(1000) }),
  ];

  test("a card moved in from elsewhere comes first", async () => {
    const { server, page, user } = await open(archived());
    await user.click(openRail("Archive"));
    expect(idsIn("Archive")).toEqual(["task-0003", "task-0001"]);
    const reads = server.count("listCards");
    later();
    await page.deliver(server.moveElsewhere("task-0002", "archive"));
    expect(idsIn("Archive")).toEqual(["task-0002", "task-0003", "task-0001"]);
    expect(server.count("listCards")).toBe(reads);
  });

  test("a card edited elsewhere comes first, after the event and the card read", async () => {
    const { server, page, user } = await open(archived());
    await user.click(openRail("Archive"));
    const reads = server.count("listCards");
    later();
    await page.deliver(server.editElsewhere("task-0001", { title: "Edited" }));
    await settle(8);
    expect(server.count("getCard")).toBeGreaterThan(0);
    expect(idsIn("Archive")).toEqual(["task-0001", "task-0003"]);
    expect(server.count("listCards")).toBe(reads);
  });

  test("a card edited in the panel comes first after its save", async () => {
    const { server, user } = await open(archived());
    await user.click(openRail("Archive"));
    const reads = server.count("listCards");
    later();
    await user.click(tile("task-0001"));
    await settle(8);
    const dialog = screen.getByRole("dialog");
    const title = within(dialog).getByLabelText("Title");
    await user.clear(title);
    await user.type(title, "Edited");
    await user.click(within(dialog).getByRole("button", { name: "Save" }));
    await settle(8);
    await user.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Close" }));
    await settle(8);
    expect(idsIn("Archive")).toEqual(["task-0001", "task-0003"]);
    expect(server.count("listCards")).toBe(reads);
  });
});

describe("lanes of other kinds keep card number order", () => {
  test("an edit of a card in Propose leaves the lane in number order", async () => {
    const { server, page } = await open([
      makeCard({ id: "task-0001", lane: "propose", updated: iso(5 * 1000) }),
      makeCard({ id: "task-0002", lane: "propose", updated: iso(4 * 1000) }),
      makeCard({ id: "task-0003", lane: "propose", updated: iso(3 * 1000) }),
    ]);
    later();
    await page.deliver(server.editElsewhere("task-0001", { title: "Edited" }));
    await settle(8);
    expect(within(lane("Propose")).getByText("Edited")).toBeTruthy();
    expect(idsIn("Propose")).toEqual(["task-0001", "task-0002", "task-0003"]);
  });

  test("the open Backlog rail of the factory board lists by card number", async () => {
    const { user } = await open(
      [
        makeCard({ id: "task-0001", board: "build", lane: "backlog", updated: iso(10 * 1000) }),
        makeCard({ id: "task-0002", board: "build", lane: "backlog", updated: iso(20 * 1000) }),
      ],
      { workflow: factory, boardKey: "build" },
    );
    await user.click(openRail("Backlog"));
    expect(idsIn("Backlog")).toEqual(["task-0001", "task-0002"]);
  });
});

describe("keyboard focus in a done lane", () => {
  const twoArchived = () => [
    makeCard({ id: "task-0001", lane: "archive", updated: iso(5 * 1000) }),
    makeCard({ id: "task-0002", lane: "archive", updated: iso(1000) }),
  ];

  test("a focused card keeps focus when another card moves above it", async () => {
    const { server, page, user } = await open(twoArchived());
    await user.click(openRail("Archive"));
    const focused = tile("task-0002");
    expect(idsIn("Archive")).toEqual(["task-0002", "task-0001"]);
    act(() => {
      focused.focus();
    });
    expect(document.activeElement).toBe(focused);
    // The re-order must physically move the focused tile's element, or the test shows nothing.
    const moved: Node[] = [];
    const observer = new MutationObserver((records) => {
      for (const record of records) moved.push(...record.removedNodes);
    });
    observer.observe(lane("Archive"), { childList: true, subtree: true });
    later();
    await page.deliver(server.editElsewhere("task-0001", { title: "Edited" }));
    await settle(8);
    observer.disconnect();
    expect(moved).toContain(focused);
    expect(idsIn("Archive")).toEqual(["task-0001", "task-0002"]);
    expect(tile("task-0002")).toBe(focused);
    expect(document.activeElement).toBe(focused);
  });

  test("focus that is in the card panel is left there", async () => {
    const { server, page, user } = await open(twoArchived());
    await user.click(openRail("Archive"));
    await user.click(tile("task-0002"));
    await settle(8);
    const dialog = screen.getByRole("dialog");
    const title = within(dialog).getByLabelText("Title");
    act(() => {
      title.focus();
    });
    later();
    await page.deliver(server.editElsewhere("task-0001", { title: "Edited" }));
    await settle(8);
    expect(idsIn("Archive")).toEqual(["task-0001", "task-0002"]);
    expect(document.activeElement).toBe(title);
  });
});

describe("keyboard order in a done lane", () => {
  /** Presses Tab until a card tile holds focus, and says which one. */
  async function tabToCard(user: ReturnType<typeof userEvent.setup>) {
    for (let step = 0; step < 40; step += 1) {
      await user.tab();
      const active = document.activeElement;
      if (active instanceof HTMLElement && active.hasAttribute("data-card-id")) {
        return active.getAttribute("data-card-id");
      }
    }
    return null;
  }

  test("Tab reaches the cards in the shown order", async () => {
    const { user } = await open([
      makeCard({ id: "task-0001", lane: "archive", updated: iso(10 * 1000) }),
      makeCard({ id: "task-0002", lane: "archive", updated: iso(30 * 1000) }),
      makeCard({ id: "task-0003", lane: "archive", updated: iso(20 * 1000) }),
    ]);
    await user.click(openRail("Archive"));
    expect(idsIn("Archive")).toEqual(["task-0001", "task-0003", "task-0002"]);
    act(() => {
      tile("task-0001").focus();
    });
    expect(await tabToCard(user)).toBe("task-0003");
    expect(await tabToCard(user)).toBe("task-0002");
  });

  test("Tab reaches the shown older cards after the recent ones", async () => {
    const { user } = await open([
      makeCard({ id: "task-0001", lane: "archive", updated: iso(HOUR) }),
      makeCard({ id: "task-0002", lane: "archive", updated: iso(8 * 24 * HOUR) }),
    ]);
    await user.click(openRail("Archive"));
    await user.click(screen.getByRole("button", { name: "Show 1 older than a week" }));
    expect(idsIn("Archive")).toEqual(["task-0001", "task-0002"]);
    act(() => {
      tile("task-0001").focus();
    });
    expect(await tabToCard(user)).toBe("task-0002");
  });

  test("a keyboard move into the open Archive lists the card first and focuses it", async () => {
    const { user } = await open([
      makeCard({ id: "task-0001", lane: "archive", updated: iso(HOUR) }),
      makeCard({ id: "task-0002", lane: "needs-input" }),
    ]);
    await user.click(openRail("Archive"));
    act(() => {
      tile("task-0002").focus();
    });
    await user.keyboard("{Shift>}{ArrowRight}{/Shift}");
    await settle(8);
    expect(idsIn("Archive")).toEqual(["task-0002", "task-0001"]);
    expect(document.activeElement).toBe(tile("task-0002"));
    expect(await tabToCard(user)).toBe("task-0001");
  });
});
