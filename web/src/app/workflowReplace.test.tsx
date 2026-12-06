import { act, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import { iso, makeCard } from "../test/factory";
import { FakeServer, board, renderApp, settle } from "../test/harness";
import { defaultWorkflow, documentReview, factory, variant } from "../workflow/fixtures";
import type { Workflow } from "../workflow/types";

const lane = (name: string) => screen.getByRole("group", { name });
const has = (name: string) => screen.queryByRole("group", { name }) !== null;
const order = () =>
  [...document.querySelectorAll("[data-lane]")].map((element) =>
    element.getAttribute("aria-label"),
  );
const idsIn = (name: string) =>
  within(lane(name))
    .queryAllByRole("listitem")
    .map((element) => element.getAttribute("aria-label")?.slice(0, 9));
const A = "task-0001";

const renamed = (workflow: Workflow, slug: string, name: string) =>
  variant(workflow, (copy) => {
    const found = copy.lanes.find((candidate) => candidate.slug === slug);
    if (found !== undefined) found.name = name;
  });

async function open(
  key: string,
  workflow: Workflow | null,
  cards: ReturnType<typeof makeCard>[],
  path = `/boards/${key}`,
) {
  const server = new FakeServer([board(key), board("other")], cards);
  if (workflow !== null) server.workflows[key] = workflow;
  const page = await renderApp(server, { path });
  return { server, page, user: userEvent.setup() };
}

describe("a workflow replaced while the board is shown", () => {
  test("a default board adopts the factory example, its card stays, its moves follow", async () => {
    const { server, page } = await open("alpha", null, [makeCard({ id: A, lane: "inbox" })]);
    expect(has("Backlog")).toBe(true);
    await page.deliver(server.replaceWorkflow("alpha", factory));
    expect(order()[0]).toBe("Backlog");
    expect(order()[1]).toBe("Inbox");
    expect(screen.getByRole("button", { name: "Open Backlog, 0" })).toBeTruthy();
    expect(idsIn("Inbox")).toEqual([A]);
    await userEvent.click(screen.getByRole("button", { name: `Move ${A}` }));
    expect(
      within(screen.getByRole("menu"))
        .getAllByRole("menuitem")
        .map((item) => item.textContent),
    ).toEqual([
      "Backlog",
      "Propose",
      "Approve",
      "Implement",
      "Verify",
      "Land",
      "Needs input",
      "Archive",
    ]);
  });

  test("a lane renamed shows under its new name only", async () => {
    const { server, page } = await open("docs", documentReview, []);
    await page.deliver(
      server.replaceWorkflow("docs", renamed(documentReview, "revising", "Rewriting")),
    );
    expect(has("Rewriting")).toBe(true);
    expect(has("Revising")).toBe(false);
  });

  test("a lane that is gone from the workflow leaves the board with its cards out of the counts", async () => {
    const { server, page } = await open("docs", documentReview, [
      makeCard({ id: A, board: "docs", lane: "drafted" }),
    ]);
    const without = variant(documentReview, (copy) => {
      copy.lanes = copy.lanes.filter((candidate) => candidate.slug !== "revising");
      copy.transitions = copy.transitions.filter(
        (transition) => transition.to !== "revising" && transition.from !== "revising",
      );
    });
    await page.deliver(server.replaceWorkflow("docs", without));
    expect(has("Revising")).toBe(false);
    expect(idsIn("Drafted")).toEqual([A]);
  });
});

describe("what a replacement keeps", () => {
  test("an open card panel stays open, with its unsaved change and the lane's new name", async () => {
    const { server, page, user } = await open(
      "docs",
      documentReview,
      [makeCard({ id: A, board: "docs", lane: "drafted", goal: "g1" })],
      `/boards/docs/cards/${A}`,
    );
    await settle(8);
    const dialog = screen.getByRole("dialog", { name: /^task-0001/ });
    const goal = within(dialog).getByLabelText<HTMLInputElement>("Goal");
    await user.clear(goal);
    await user.type(goal, "g2");
    await page.deliver(
      server.replaceWorkflow("docs", renamed(documentReview, "drafted", "First draft")),
    );
    const after = screen.getByRole("dialog", { name: /^task-0001/ });
    expect(within(after).getByText("Lane").nextElementSibling?.textContent).toBe("First draft");
    expect(within(after).getByLabelText<HTMLInputElement>("Goal").value).toBe("g2");
  });

  test("the panel's move control follows the new rules", async () => {
    const { server, page } = await open(
      "docs",
      documentReview,
      [makeCard({ id: A, board: "docs", lane: "drafted" })],
      `/boards/docs/cards/${A}`,
    );
    await settle(8);
    const move = () =>
      within(screen.getByRole("dialog")).getByRole<HTMLButtonElement>("button", {
        name: `Move ${A}`,
      });
    expect(move().disabled).toBe(false);
    const locked = variant(documentReview, (copy) => {
      copy.actors = { owner: ["desk"], dispatcher: ["dispatcher"] };
      copy.transitions = [];
    });
    await page.deliver(server.replaceWorkflow("docs", locked));
    expect(move().disabled).toBe(true);
  });

  test("an open composer keeps its text and moves to the new start lane", async () => {
    const { server, page, user } = await open("docs", documentReview, []);
    await user.click(screen.getByRole("button", { name: /New card/ }));
    await user.type(screen.getByLabelText("Title"), "Half typed");
    const moved = variant(documentReview, (copy) => {
      copy.start = "open-for-comment";
    });
    await page.deliver(server.replaceWorkflow("docs", moved));
    const composer = within(lane("Open for comment")).getByRole("form", { name: "New card" });
    expect(within(composer).getByLabelText<HTMLInputElement>("Title").value).toBe("Half typed");
    expect(within(lane("Drafted")).queryByRole("form")).toBeNull();
  });

  test("an open rail stays open when it is still a rail", async () => {
    const { server, page, user } = await open("build", factory, [
      makeCard({ id: A, board: "build", lane: "backlog" }),
    ]);
    await user.click(screen.getByRole("button", { name: "Open Backlog, 1" }));
    await page.deliver(server.replaceWorkflow("build", renamed(factory, "inbox", "Incoming")));
    expect(has("Incoming")).toBe(true);
    expect(idsIn("Backlog")).toEqual([A]);
    expect(screen.getByRole("button", { name: "Close Backlog" })).toBeTruthy();
  });

  test("a lane that stops being a rail loses its fold, and starts closed when it becomes one again", async () => {
    const { server, page, user } = await open("build", factory, [
      makeCard({ id: A, board: "build", lane: "backlog" }),
    ]);
    await user.click(screen.getByRole("button", { name: "Open Backlog, 1" }));
    const asColumn = variant(factory, (copy) => {
      const found = copy.lanes.find((candidate) => candidate.slug === "backlog");
      if (found !== undefined) found.display = "column";
    });
    await page.deliver(server.replaceWorkflow("build", asColumn));
    expect(screen.queryByRole("button", { name: /Close Backlog/ })).toBeNull();
    expect(idsIn("Backlog")).toEqual([A]);
    await page.deliver(server.replaceWorkflow("build", factory));
    expect(screen.getByRole("button", { name: "Open Backlog, 1" })).toBeTruthy();
  });

  test("a lane that becomes a rail starts closed", async () => {
    const { server, page } = await open("docs", documentReview, [
      makeCard({ id: A, board: "docs", lane: "drafted" }),
    ]);
    const asRail = variant(documentReview, (copy) => {
      const found = copy.lanes.find((candidate) => candidate.slug === "drafted");
      if (found !== undefined) found.display = "rail";
    });
    await page.deliver(server.replaceWorkflow("docs", asRail));
    expect(screen.getByRole("button", { name: "Open Drafted, 1" })).toBeTruthy();
  });

  test("an open move menu follows the new list and closes when it is empty", async () => {
    const { server, page, user } = await open("docs", documentReview, [
      makeCard({ id: A, board: "docs", lane: "drafted" }),
    ]);
    await user.click(screen.getByRole("button", { name: `Move ${A}` }));
    expect(screen.getAllByRole("menuitem")).toHaveLength(4);
    const none = variant(documentReview, (copy) => {
      copy.actors = { owner: ["desk"], dispatcher: ["dispatcher"] };
      copy.transitions = [];
    });
    await page.deliver(server.replaceWorkflow("docs", none));
    expect(screen.queryByRole("menu")).toBeNull();
    expect(document.activeElement).toBe(
      screen.getByRole("listitem", { name: new RegExp(`^${A}`) }),
    );
  });
});

describe("a confirmation when the workflow changes", () => {
  test("closes without sending, and a notice says the move was not sent", async () => {
    const { server, page, user } = await open("docs", documentReview, [
      makeCard({ id: A, board: "docs", lane: "awaiting-decision", previous_lane: "revising" }),
    ]);
    await user.click(screen.getByRole("button", { name: `Move ${A}` }));
    await user.click(screen.getByRole("menuitem", { name: "Decided" }));
    expect(screen.getByRole("dialog")).toBeTruthy();
    await page.deliver(
      server.replaceWorkflow("docs", renamed(documentReview, "decided", "Closed")),
    );
    expect(screen.queryByRole("dialog")).toBeNull();
    const notice = screen.getByRole("alert").textContent ?? "";
    expect(notice).toContain(A);
    expect(notice).toContain("not sent");
    expect(server.count("moveCard")).toBe(0);
  });

  test("an equal workflow read again leaves it open", async () => {
    const { server, page, user } = await open("docs", documentReview, [
      makeCard({ id: A, board: "docs", lane: "awaiting-decision", previous_lane: "revising" }),
    ]);
    await user.click(screen.getByRole("button", { name: `Move ${A}` }));
    await user.click(screen.getByRole("menuitem", { name: "Decided" }));
    await page.deliver(server.replaceWorkflow("docs", structuredClone(documentReview)));
    expect(screen.getByRole("dialog")).toBeTruthy();
  });
});

describe("while the stream is down", () => {
  test("a workflow replaced meanwhile is read after the stream connects again", async () => {
    const { server, page } = await open("alpha", null, []);
    server.workflows["alpha"] = factory;
    act(() => {
      page.source().open();
    });
    await settle(20);
    expect(order()[0]).toBe("Backlog");
  });
});

describe("the lane navigator", () => {
  class FakeObserver {
    static all: FakeObserver[] = [];
    targets: Element[] = [];
    constructor(readonly callback: IntersectionObserverCallback) {
      FakeObserver.all.push(this);
    }
    observe(target: Element) {
      this.targets.push(target);
    }
    disconnect() {
      this.targets = [];
    }
    unobserve() {
      return undefined;
    }
    takeRecords() {
      return [];
    }
    report(ratio: (lane: string) => number) {
      const entries = this.targets.map(
        (target) =>
          ({
            target,
            intersectionRatio: ratio(target.getAttribute("data-lane") ?? ""),
            isIntersecting: true,
          }) as unknown as IntersectionObserverEntry,
      );
      this.callback(entries, this as unknown as IntersectionObserver);
    }
  }
  const report = (ratio: (lane: string) => number) => {
    act(() => {
      for (const observer of FakeObserver.all) observer.report(ratio);
    });
  };
  const navigator = () => screen.getByRole("navigation", { name: "Jump to lane" });

  beforeEach(() => {
    FakeObserver.all = [];
    vi.stubGlobal("IntersectionObserver", FakeObserver);
  });
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  test("lists every lane of the factory board, Backlog first, and opens a rail it is sent to", async () => {
    await open("build", factory, [makeCard({ id: A, board: "build", lane: "backlog" })]);
    report((slug) => (slug === "archive" ? 0 : 1));
    const entries = within(navigator()).getAllByRole("button");
    expect(entries).toHaveLength(9);
    expect(entries[0]?.getAttribute("aria-label")).toBe("Backlog 1");
    expect(entries[8]?.getAttribute("aria-label")).toBe("Archive 0/0");
    await userEvent.click(entries[0] as HTMLElement);
    expect(idsIn("Backlog")).toEqual([A]);
  });

  test("names the full lane names of a board's own workflow", async () => {
    await open("docs", documentReview, []);
    report((slug) => (slug === "decided" ? 0 : 1));
    expect(
      within(navigator())
        .getAllByRole("button")
        .map((entry) => entry.getAttribute("aria-label")),
    ).toEqual([
      "Drafted 0",
      "Open for comment 0",
      "Revising 0",
      "Awaiting decision 0",
      "Decided 0/0",
    ]);
  });

  test("is shown for the twelve-lane workflow of the spec, with closed rails narrow in their place", async () => {
    const lanes = Array.from({ length: 12 }, (_, at) => {
      const number = String(at + 1).padStart(2, "0");
      return {
        slug: `l${number}`,
        name: `Lane ${String(at + 1)}`,
        kind: at === 11 ? "done" : "queue",
        display: at === 11 || at === 5 ? "rail" : "column",
      } as const;
    });
    const wide: Workflow = {
      start: "l01",
      lanes: [...lanes],
      transitions: [{ from: "*", to: "*", by: ["owner"] }],
      actors: { owner: ["owner"], dispatcher: [] },
    };
    await open("wide", wide, []);
    report((slug) => (slug === "l12" ? 0 : 1));
    expect(within(navigator()).getAllByRole("button")).toHaveLength(12);
    expect(screen.getByRole("button", { name: "Open Lane 6, 0" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Open Lane 12, 0/0" })).toBeTruthy();
    expect(lane("Lane 6").classList.contains("collapsed")).toBe(true);
    expect(lane("Lane 12").classList.contains("collapsed")).toBe(true);
  });
});

describe("the waiting badge by gate lanes", () => {
  const topBar = (key: string) =>
    screen.queryByRole("button", { name: new RegExp(`\\(${key}\\)`) });

  test("counts only the gate lanes of each board's own workflow", async () => {
    const server = new FakeServer(
      [board("alpha"), board("docs"), board("build")],
      [
        makeCard({ id: "task-0001", board: "docs", lane: "drafted" }),
        makeCard({ id: "task-0002", board: "docs", lane: "open-for-comment" }),
        makeCard({ id: "task-0003", board: "docs", lane: "revising" }),
        makeCard({ id: "task-0004", board: "docs", lane: "awaiting-decision" }),
        makeCard({ id: "task-0005", board: "build", lane: "backlog" }),
        makeCard({ id: "task-0006", board: "build", lane: "backlog" }),
        makeCard({ id: "task-0007", board: "build", lane: "inbox" }),
      ],
    );
    server.workflows["docs"] = documentReview;
    server.workflows["build"] = factory;
    await renderApp(server, { path: "/boards/alpha" });
    await screen.findByRole("button", { name: /\(docs\), 1 waiting/ });
    expect(topBar("build")?.getAttribute("aria-label")).not.toContain("waiting");
  });

  test("follows a replaced workflow", async () => {
    const server = new FakeServer(
      [board("alpha"), board("beta")],
      [makeCard({ id: "task-0001", board: "beta", lane: "inbox" })],
    );
    const page = await renderApp(server, { path: "/boards/alpha" });
    expect(topBar("beta")?.getAttribute("aria-label")).not.toContain("waiting");
    const inboxGate = variant(defaultWorkflow, (copy) => {
      const found = copy.lanes.find((candidate) => candidate.slug === "inbox");
      if (found !== undefined) found.kind = "gate";
    });
    await page.deliver(server.replaceWorkflow("beta", inboxGate));
    await screen.findByRole("button", { name: /\(beta\), 1 waiting/ });
  });

  test("shows no badge while the workflow is unknown, and one once it is read", async () => {
    const server = new FakeServer(
      [board("alpha"), board("beta")],
      [makeCard({ id: "task-0001", board: "beta", lane: "approve" })],
    );
    const held = server.holdNext("getWorkflow");
    const second = server.holdNext("getWorkflow");
    const third = server.holdNext("getWorkflow");
    await renderApp(server, { path: "/boards/alpha" });
    expect(topBar("beta")).toBeTruthy();
    expect(topBar("beta")?.getAttribute("aria-label")).not.toContain("waiting");
    act(() => {
      held.release();
      second.release();
      third.release();
    });
    await settle(20);
    await screen.findByRole("button", { name: /\(beta\), 1 waiting/ });
  });
});

describe("old cards in a done rail of a replaced workflow", () => {
  test("keep ageing by the new kind", async () => {
    const { server, page } = await open("docs", documentReview, [
      makeCard({ id: A, board: "docs", lane: "decided", updated: iso(0) }),
    ]);
    expect(screen.getByRole("button", { name: "Open Decided, 1/1" })).toBeTruthy();
    const asQueue = variant(documentReview, (copy) => {
      const found = copy.lanes.find((candidate) => candidate.slug === "decided");
      if (found !== undefined) found.kind = "queue";
    });
    await page.deliver(server.replaceWorkflow("docs", asQueue));
    expect(screen.getByRole("button", { name: "Open Decided, 1" })).toBeTruthy();
  });
});
