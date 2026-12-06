import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test } from "vitest";
import type { Card, CardRun, Overview, OverviewEntry } from "../api/types";
import { makeCard } from "../test/factory";
import { FakeServer, board, renderApp, settle } from "../test/harness";
import { documentReview, factory } from "../workflow/fixtures";

const A = "task-0001";
const V = "task-0002";
const E = "task-0003";
const F = "task-0004";
const N = "task-0005";

/** Boards `build` (factory) and `docs` (document review), as the specs' scenarios have them. */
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
const entryIn = (group: string, id: string) =>
  within(region(group)).getByRole("listitem", { name: new RegExp(`^${id} `) });
const queryEntryIn = (group: string, id: string) =>
  within(region(group)).queryByRole("listitem", { name: new RegExp(`^${id} `) });
const moveButtons = (element: HTMLElement, id: string) =>
  within(element)
    .queryAllByRole("button", { name: new RegExp(`^Move ${id} to `) })
    .map((button) => button.getAttribute("aria-label"));
/** Visible text only: an entry's description repeats it for assistive technology. */
const shown = { ignore: ".sr-only, .sr-only *, script, style" };
const times = (element: HTMLElement) =>
  Array.from(element.querySelectorAll("time")).map((time) => time.getAttribute("datetime"));
const status = () => screen.getByRole("status").textContent ?? "";
const later = (check: () => void) => waitFor(check, { timeout: 3000 });

async function open(server: FakeServer, path = "/overview") {
  const page = await renderApp(server, { path });
  await settle(8);
  return page;
}

describe("the page", () => {
  test("shows the heading Overview and no lane, read with one plain GET", async () => {
    await open(servers([onBuild(A, "approve")]));
    expect(screen.getByRole("heading", { level: 1, name: "Overview" })).toBeTruthy();
    expect(document.querySelector("[data-lane]")).toBeNull();
    expect(screen.queryByRole("group", { name: "Inbox" })).toBeNull();
  });

  test("the first read waits for the stream, showing Loading meanwhile", async () => {
    const server = servers();
    const page = await renderApp(server, { path: "/overview", connect: false });
    expect(screen.getByText(/Loading/)).toBeTruthy();
    expect(server.count("getOverview")).toBe(0);
    await page.connect();
    expect(server.count("getOverview")).toBe(1);
    expect(region("Waiting on me")).toBeTruthy();
  });

  test("the five groups in order, with their counts", async () => {
    await open(
      servers([onBuild(A, "approve"), onBuild(V, "verify"), onDocs(E, "open-for-comment")]),
    );
    const names = Array.from(document.querySelectorAll("section.ov-group")).map((element) =>
      element.getAttribute("aria-labelledby"),
    );
    expect(names.map((id) => document.getElementById(id ?? "")?.textContent)).toEqual([
      "Waiting on me",
      "Agents working",
      "Waiting on the outside",
      "Stuck",
      "Recently done",
    ]);
    expect(heading("Waiting on me").textContent).toContain("2");
    expect(heading("Waiting on the outside").textContent).toContain("1");
    for (const name of ["Agents working", "Stuck", "Recently done"]) {
      expect(heading(name).textContent).toContain("0");
      expect(within(region(name)).getByText("Nothing here", shown)).toBeTruthy();
    }
  });

  test("entries in the answer's order, with board, title, lane and Question", async () => {
    const server = servers([
      onBuild(A, "approve", { open_questions: ["c1"], comment_count: 1 }),
      onBuild(V, "verify"),
      onDocs(F, "awaiting-decision", { title: "Storage design review" }),
    ]);
    const computed = server.overview.bind(server);
    server.overview = () => {
      const answer = computed();
      const group = answer.groups[0];
      if (group !== undefined) group.entries.reverse();
      return answer;
    };
    await open(server);
    const items = within(region("Waiting on me")).getAllByRole("listitem");
    expect(items.map((item) => item.getAttribute("aria-label")?.split(" ")[0])).toEqual([F, V, A]);
    const f = entryIn("Waiting on me", F);
    expect(f.getAttribute("aria-label")).toBe(`${F} Storage design review`);
    expect(within(f).getByText("Document reviews", shown)).toBeTruthy();
    expect(within(f).getByText("Awaiting decision", shown)).toBeTruthy();
    expect(within(entryIn("Waiting on me", A)).getByText("Question", shown)).toBeTruthy();
    expect(within(entryIn("Waiting on me", V)).queryByText("Question", shown)).toBeNull();
    expect(times(f)).toContain(server.cards[2]?.updated);
  });

  test("Recently done in the answer's order, not sorted again on the page", async () => {
    const server = servers([
      onDocs(E, "decided", { updated: "2026-01-03T00:00:00Z" }),
      onDocs(F, "decided", { updated: "2026-01-01T00:00:00Z" }),
      onBuild(V, "archive", { updated: "2026-01-02T00:00:00Z" }),
    ]);
    const computed = server.overview.bind(server);
    // An order the page could not derive from the times: the server's is the one shown.
    const order = [F, E, V];
    server.overview = () => {
      const answer = computed();
      const done = answer.groups.find((group) => group.group === "recently-done");
      done?.entries.sort((a, b) => order.indexOf(a.card.id) - order.indexOf(b.card.id));
      return answer;
    };
    await open(server);
    const items = within(region("Recently done")).getAllByRole("listitem");
    expect(items.map((item) => item.getAttribute("aria-label")?.split(" ")[0])).toEqual(order);
  });

  test("server text stays text: a title with markup and direction controls is shown as written", async () => {
    const title = "<img src=x onerror=alert(1)> \u202Eevil";
    await open(servers([onBuild(A, "approve", { title })]));
    const element = entryIn("Waiting on me", A);
    expect(element.querySelector("img")).toBeNull();
    const shown = Array.from(element.querySelectorAll("bdi")).find(
      (bdi) => bdi.textContent === title,
    );
    expect(shown).toBeTruthy();
  });

  test("server names in an entry and its description are isolated for text direction", async () => {
    const name = "\u202EGate";
    const server = new FakeServer(
      [board("rtl", "Build \u202Eevil")],
      [makeCard({ id: A, board: "rtl", lane: "awaiting-decision", previous_lane: "revising" })],
    );
    server.workflows["rtl"] = {
      ...documentReview,
      lanes: documentReview.lanes.map((lane) =>
        lane.slug === "awaiting-decision" ? { ...lane, name } : lane,
      ),
    };
    await open(server);
    const element = entryIn("Waiting on me", A);
    const description = document.getElementById(element.getAttribute("aria-describedby") ?? "");
    for (const place of [element, description]) {
      const holding = Array.from(place?.querySelectorAll("*") ?? []).filter(
        (child) => child.textContent === name || child.textContent === "Build \u202Eevil",
      );
      expect(holding.length).toBeGreaterThanOrEqual(2);
      expect(holding.every((child) => child.tagName === "BDI")).toBe(true);
    }
  });

  test("a cut group shows how many more there are; no boards shows five empty groups", async () => {
    const server = servers([onBuild(A, "approve")]);
    const computed = server.overview.bind(server);
    server.overview = () => {
      const answer = computed();
      if (answer.groups[0] !== undefined) answer.groups[0].count = 102;
      return answer;
    };
    await open(server);
    expect(heading("Waiting on me").textContent).toContain("102");
    expect(within(region("Waiting on me")).getByText("101 more not shown", shown)).toBeTruthy();
  });

  test("with no boards at all, five empty groups and no board in the top bar", async () => {
    await open(new FakeServer([]));
    expect(screen.getByRole("heading", { level: 1, name: "Overview" })).toBeTruthy();
    expect(screen.getAllByText("Nothing here")).toHaveLength(5);
    expect(
      within(screen.getByRole("navigation", { name: "Boards" })).queryAllByRole("button"),
    ).toEqual([]);
  });
});

const run = (overrides: Partial<CardRun>): CardRun => ({
  id: "r1",
  state: "claimed",
  runner: null,
  claimed_by: "dispatcher",
  claimed: "2026-01-01T00:00:00Z",
  started: null,
  ended: null,
  ...overrides,
});

describe("what each group shows", () => {
  test("agents working: the state, the runner or No runner, and since when", async () => {
    await open(
      servers([
        onBuild(A, "propose", {
          run: run({ state: "running", runner: "planner", started: "2026-01-01T00:05:00Z" }),
        }),
        onDocs(E, "revising", { run: run({}) }),
      ]),
    );
    const a = entryIn("Agents working", A);
    expect(within(a).getByText("Running", shown)).toBeTruthy();
    expect(within(a).getByText("planner", shown)).toBeTruthy();
    expect(times(a)).toEqual(["2026-01-01T00:05:00Z"]);
    const e = entryIn("Agents working", E);
    expect(within(e).getByText("Claimed", shown)).toBeTruthy();
    expect(within(e).getByText("No runner", shown)).toBeTruthy();
    expect(times(e)).toEqual(["2026-01-01T00:00:00Z"]);
  });

  test("stuck: the reasons in words, in order, with the run's end time; Stuck elsewhere", async () => {
    const entry = (
      reasons: OverviewEntry["reasons"],
      extra: Partial<Card> = {},
    ): OverviewEntry => ({
      card: onBuild(A, "approve", extra),
      board_name: "Build things",
      lane_name: "Approve",
      lane_entered: "2026-01-01T00:00:00Z",
      reasons,
    });
    const answer: Overview = {
      at: "2026-01-02T00:00:00Z",
      last_event: null,
      groups: [
        { group: "waiting-on-me", count: 1, entries: [entry(["lane-aged"])] },
        { group: "agents-working", count: 0, entries: [] },
        { group: "waiting-outside", count: 0, entries: [] },
        {
          group: "stuck",
          count: 3,
          entries: [
            entry(["lane-aged"]),
            {
              ...entry(["run-aged", "lane-aged"]),
              card: onBuild(V, "propose"),
              lane_name: "Propose",
            },
            {
              ...entry(["outcome-not-moved"], {
                run: run({ state: "done", ended: "2026-01-01T01:00:00Z" }),
              }),
              card: onBuild(N, "propose", {
                run: run({ state: "done", ended: "2026-01-01T01:00:00Z" }),
              }),
            },
          ],
        },
        { group: "recently-done", count: 0, entries: [] },
      ],
    };
    const server = servers();
    server.overview = () => answer;
    await open(server);
    expect(
      within(entryIn("Stuck", A)).getByText(
        (_text, element) =>
          element?.matches(".ov-reason") === true && element.textContent === "In Approve too long",
      ),
    ).toBeTruthy();
    expect(within(entryIn("Waiting on me", A)).getByText("Stuck", shown)).toBeTruthy();
    const reasons = within(entryIn("Stuck", V))
      .getAllByRole("listitem")
      .map((item) => item.textContent);
    expect(reasons).toEqual(["Run open too long", "In Propose too long"]);
    const n = entryIn("Stuck", N);
    expect(within(n).getByText(/Waiting to be moved/, shown)).toBeTruthy();
    expect(within(n).queryByText(/Run failed/, shown)).toBeNull();
    expect(times(n)).toContain("2026-01-01T01:00:00Z");
    expect(times(n)).toContain("2026-01-01T00:00:00Z");
  });

  test("a failed run in Stuck shows Run failed and when it ended", async () => {
    await open(
      servers([
        onDocs(E, "revising", { run: run({ state: "failed", ended: "2026-01-01T02:00:00Z" }) }),
      ]),
    );
    const e = entryIn("Stuck", E);
    expect(within(e).getByText(/Run failed/, shown)).toBeTruthy();
    expect(times(e)).toContain("2026-01-01T02:00:00Z");
  });

  test("a stalled run (eta_status stuck) shows Run stalled with its eta_note and Stuck in Agents working", async () => {
    await open(
      servers([
        onBuild(A, "implement", {
          run: run({ state: "running", runner: "sandboxed-builder" }),
          eta_status: "stuck",
          eta_note: "No activity for 6m",
        }),
        onBuild(V, "land", {
          run: run({ state: "running", runner: "lander" }),
          eta_status: "stuck",
          eta_note: null,
        }),
      ]),
    );
    const a = entryIn("Stuck", A);
    expect(
      within(a).getByText(
        (_text, element) =>
          element?.matches(".ov-reason") === true &&
          element.textContent === "Run stalled · No activity for 6m",
      ),
    ).toBeTruthy();
    expect(within(entryIn("Agents working", A)).getByText("Stuck", shown)).toBeTruthy();
    const v = entryIn("Stuck", V);
    expect(
      within(v).getByText(
        (_text, element) =>
          element?.matches(".ov-reason") === true && element.textContent === "Run stalled",
      ),
    ).toBeTruthy();
  });

  test("recently done: Done and when", async () => {
    const server = servers([onDocs(E, "decided", { updated: "2026-01-01T03:00:00Z" })]);
    await open(server);
    const e = entryIn("Recently done", E);
    expect(within(e).getByText(/Done/, shown)).toBeTruthy();
    expect(times(e)).toEqual(["2026-01-01T03:00:00Z"]);
  });
});

describe("the top bar", () => {
  test("from a board, Overview opens the overview with a history entry; back shows the board", async () => {
    const server = servers([onBuild(A, "approve")]);
    const page = await renderApp(server, { path: "/boards/build" });
    const link = screen.getByRole("link", { name: "Overview" });
    expect(link.getAttribute("aria-current")).toBeNull();
    await userEvent.click(link);
    await settle(8);
    expect(window.location.pathname).toBe("/overview");
    expect(screen.getByRole("heading", { level: 1, name: "Overview" })).toBeTruthy();
    expect(screen.getByRole("link", { name: "Overview" }).getAttribute("aria-current")).toBe(
      "page",
    );
    expect(page.sources).toHaveLength(1);
    act(() => {
      window.history.back();
    });
    await later(() => {
      expect(window.location.pathname).toBe("/boards/build");
    });
    await later(() => {
      expect(screen.getByRole("main", { name: "Build things board" })).toBeTruthy();
    });
    expect(page.sources).toHaveLength(1);
  });

  test("on the overview: recent boards topped up in key order, none current, each with its badge", async () => {
    window.localStorage.setItem("kaban.recentBoards", JSON.stringify(["gamma", "docs"]));
    const server = new FakeServer(
      [
        board("alpha"),
        board("build"),
        board("charlie"),
        board("delta"),
        board("docs"),
        board("echo"),
        board("foxtrot"),
        board("gamma"),
        board("hotel"),
      ],
      [makeCard({ id: A, board: "alpha", lane: "approve" })],
    );
    await open(server);
    const tabs = within(screen.getByRole("navigation", { name: "Boards" }))
      .getAllByRole("button")
      .filter((button) => button.classList.contains("btab"));
    expect(tabs.map((tab) => tab.getAttribute("title"))).toEqual([
      "alpha (alpha)",
      "build (build)",
      "charlie (charlie)",
      "delta (delta)",
      "docs (docs)",
      "echo (echo)",
      "foxtrot (foxtrot)",
      "gamma (gamma)",
    ]);
    expect(tabs.some((tab) => tab.getAttribute("aria-current") === "page")).toBe(false);
    expect(tabs[0]?.getAttribute("aria-label")).toBe("alpha (alpha), 1 waiting");
  });

  test("opening the overview does not change which board / opens", async () => {
    window.localStorage.setItem("kaban.recentBoards", JSON.stringify(["docs"]));
    await open(servers());
    expect(JSON.parse(window.localStorage.getItem("kaban.recentBoards") ?? "[]")).toEqual(["docs"]);
  });
});

describe("keeping current", () => {
  test("an event after the answer's last_event reads again; one already in it does not", async () => {
    const server = servers([onBuild(A, "approve")]);
    server.lastEventId = "evt-9";
    const page = await open(server);
    expect(server.count("getOverview")).toBe(1);
    await page.deliver(server.commentElsewhere(A, "old"));
    expect(server.count("getOverview")).toBe(1);
    const moved = server.moveElsewhere(A, "implement");
    server.lastEventId = "evt-z";
    await page.deliver({ ...moved, id: "evt-z" });
    await later(() => {
      expect(queryEntryIn("Waiting on me", A)).toBeNull();
    });
    expect(server.count("getOverview")).toBe(2);
  });

  test("a message the page does not parse, with an id after last_event, reads again", async () => {
    const server = servers([onBuild(A, "approve")]);
    server.lastEventId = "evt-1";
    const page = await open(server);
    act(() => {
      page.source().sendRaw("run.changed", JSON.stringify({ id: "evt-2", kind: "run.changed" }));
    });
    await later(() => {
      expect(server.count("getOverview")).toBe(2);
    });
  });

  test("a lost stream keeps the answer, shows the banner and disables every decision", async () => {
    const server = servers([onBuild(A, "approve")]);
    const page = await open(server);
    act(() => {
      page.source().fail();
    });
    await settle(6);
    expect(screen.getByRole("alert").textContent).toContain("may be out of date");
    const a = entryIn("Waiting on me", A);
    const buttons = within(a).getAllByRole("button", { name: new RegExp(`^Move ${A}`) });
    expect(buttons.length).toBeGreaterThan(0);
    expect(buttons.every((button) => (button as HTMLButtonElement).disabled)).toBe(true);
  });

  test("each reconnect reads again and shows what it answers", async () => {
    const server = servers([onBuild(A, "propose")]);
    const page = await open(server);
    act(() => {
      page.source().fail();
    });
    server.moveElsewhere(A, "approve");
    await settle(4);
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 1100));
    });
    await page.connect();
    await later(() => {
      expect(entryIn("Waiting on me", A)).toBeTruthy();
    });
  });
});

describe("failures", () => {
  test("a 502 on the first read: Could not reach, Retry, no group; Retry shows the groups", async () => {
    const server = servers();
    server.failNext("getOverview", { ok: false, kind: "unreachable" });
    await open(server);
    expect(screen.getByText(/Could not reach the Kaban server/)).toBeTruthy();
    expect(screen.queryByRole("region", { name: "Waiting on me" })).toBeNull();
    const retry = screen.getByRole("button", { name: "Retry" });
    retry.focus();
    await userEvent.keyboard("{Enter}");
    await later(() => {
      expect(region("Waiting on me")).toBeTruthy();
    });
    expect(server.count("getOverview")).toBe(2);
    // The focus is not left on nothing when Retry goes away.
    expect(document.activeElement).toBe(screen.getByRole("heading", { level: 1 }));
  });

  test("a refusal shows the server's text, not that it cannot be reached", async () => {
    const server = servers();
    server.failNext("getOverview", {
      ok: false,
      kind: "refused",
      status: 500,
      error: "store failed",
    });
    await open(server);
    expect(screen.getByText(/store failed/)).toBeTruthy();
    expect(screen.queryByText(/reach the Kaban server/)).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Retry" }));
    await later(() => {
      expect(region("Waiting on me")).toBeTruthy();
    });
    expect(screen.queryByText(/store failed/)).toBeNull();
  });
});

describe("decisions in the list", () => {
  test("one button per allowed lane, in the workflow's order", async () => {
    await open(
      servers([
        onBuild(A, "approve"),
        onDocs(F, "awaiting-decision"),
        onBuild(N, "needs-input", { previous_lane: "propose" }),
        onDocs(E, "open-for-comment"),
      ]),
    );
    expect(moveButtons(entryIn("Waiting on me", A), A)).toEqual([
      `Move ${A} to Backlog`,
      `Move ${A} to Inbox`,
      `Move ${A} to Propose`,
      `Move ${A} to Implement`,
      `Move ${A} to Verify`,
      `Move ${A} to Land`,
      `Move ${A} to Needs input`,
      `Move ${A} to Archive`,
    ]);
    expect(moveButtons(entryIn("Waiting on me", F), F)).toEqual([
      `Move ${F} to Drafted`,
      `Move ${F} to Open for comment`,
      `Move ${F} to Revising`,
      `Move ${F} to Decided`,
    ]);
    expect(moveButtons(entryIn("Waiting on me", N), N)).toEqual([
      `Move ${N} to Backlog`,
      `Move ${N} to Inbox`,
      `Move ${N} to Propose`,
      `Move ${N} to Approve`,
      `Move ${N} to Implement`,
      `Move ${N} to Verify`,
      `Move ${N} to Land`,
      `Move ${N} to Archive`,
    ]);
    expect(moveButtons(entryIn("Waiting on the outside", E), E)).toEqual([]);
    expect(
      within(entryIn("Waiting on me", A)).getByRole("button", { name: `Move ${A} to Implement` })
        .textContent,
    ).toBe("Implement");
  });

  test("a board whose workflow allows the app nothing shows No moves allowed", async () => {
    const server = servers([onDocs(F, "awaiting-decision")]);
    server.workflows["docs"] = {
      ...documentReview,
      actors: { owner: ["desk"], dispatcher: ["dispatcher"] },
    };
    await open(server);
    const f = entryIn("Waiting on me", F);
    expect(within(f).getByText("No moves allowed", shown)).toBeTruthy();
    expect(moveButtons(f, F)).toEqual([]);
  });

  test("no buttons until the board's workflow is held", async () => {
    const server = servers([onBuild(A, "approve")]);
    const held = [server.holdNext("getWorkflow"), server.holdNext("getWorkflow")];
    await open(server);
    expect(moveButtons(entryIn("Waiting on me", A), A)).toEqual([]);
    act(() => {
      for (const hold of held) hold.release();
    });
    await later(() => {
      expect(moveButtons(entryIn("Waiting on me", A), A)).toContain(`Move ${A} to Implement`);
    });
  });

  test("approve: the confirmation first, then one move with the revision, then the entry follows", async () => {
    const server = servers([onBuild(A, "approve", { revision: 3 })]);
    await open(server);
    await userEvent.click(screen.getByRole("button", { name: `Move ${A} to Implement` }));
    const dialog = screen.getByRole("dialog");
    expect(dialog.textContent).toContain(A);
    expect(dialog.textContent).toContain("Approve");
    expect(dialog.textContent).toContain("Implement");
    expect(server.count("moveCard")).toBe(0);
    expect(screen.queryByRole("dialog", { name: new RegExp(`^${A}`) })).toBeNull();
    await userEvent.click(within(dialog).getByRole("button", { name: /^Approve/ }));
    await settle(6);
    expect(server.callsOf("moveCard")).toEqual([
      { kind: "moveCard", board: "build", id: A, lane: "implement", revision: 3 },
    ]);
    await later(() => {
      expect(queryEntryIn("Waiting on me", A)).toBeNull();
    });
    expect(status()).toContain(`${A} moved to`);
    expect(status()).toContain("Implement");
    // The entry left an empty group: the focus went to the group's heading, not to nothing.
    expect(document.activeElement).toBe(heading("Waiting on me"));
  });

  describe("the Blocked sentence, as on the board", () => {
    const confirmText = async (server: FakeServer) => {
      await open(server);
      await userEvent.click(screen.getByRole("button", { name: `Move ${A} to Implement` }));
      await settle(4);
      return screen.getByRole("dialog").textContent;
    };

    test("names the dependencies not yet done, by their ids, and sends nothing", async () => {
      const text = await confirmText(
        servers([
          onBuild(A, "approve", { depends_on: [V, E] }),
          onBuild(V, "implement"),
          onBuild(E, "archive"),
        ]),
      );
      expect(text).toContain("It waits in Blocked until task-0002 reach Archive.");
    });

    test("says nothing of Blocked when every dependency is done", async () => {
      const text = await confirmText(
        servers([onBuild(A, "approve", { depends_on: [E] }), onBuild(E, "archive")]),
      );
      expect(text).not.toContain("Blocked");
    });

    test("when the page does not hold the board's cards yet, it reads them before it asks", async () => {
      const server = servers([onBuild(A, "approve", { depends_on: [V] }), onBuild(V, "implement")]);
      server.failNext("listCards", { ok: false, kind: "unreachable" });
      const text = await confirmText(server);
      expect(text).toContain("It waits in Blocked until task-0002 reach Archive.");
      expect(server.callsOf("listCards").filter((call) => call.board === "build")).toHaveLength(2);
      expect(server.count("moveCard")).toBe(0);
    });

    test("when they cannot be read, it says that the card may wait in Blocked", async () => {
      const server = servers([onBuild(A, "approve", { depends_on: [V] }), onBuild(V, "implement")]);
      // The reads on connecting (build, then docs), and the read before the confirmation.
      for (let n = 0; n < 3; n += 1)
        server.failNext("listCards", { ok: false, kind: "unreachable" });
      const text = await confirmText(server);
      expect(text).toContain("It has dependencies, so it may wait in Blocked");
    });
  });

  test("Cancel closes the confirmation and sends nothing", async () => {
    const server = servers([onBuild(V, "verify")]);
    await open(server);
    const button = screen.getByRole("button", { name: `Move ${V} to Archive` });
    await userEvent.click(button);
    await userEvent.click(screen.getByRole("button", { name: /^Cancel/ }));
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(server.count("moveCard")).toBe(0);
    expect(entryIn("Waiting on me", V)).toBeTruthy();
    expect(document.activeElement).toBe(
      screen.getByRole("button", { name: `Move ${V} to Archive` }),
    );
  });

  test("sending back from Needs input asks nothing; while it waits its buttons are disabled", async () => {
    const server = servers([onBuild(N, "needs-input", { previous_lane: "propose" })]);
    const hold = server.holdNext("moveCard");
    await open(server);
    await userEvent.click(screen.getByRole("button", { name: `Move ${N} to Propose` }));
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(server.callsOf("moveCard")[0]?.lane).toBe("propose");
    expect(
      screen.getByRole<HTMLButtonElement>("button", { name: `Move ${N} to Archive` }).disabled,
    ).toBe(true);
    act(() => {
      hold.release();
    });
    await settle(6);
  });

  test("after a decision succeeded, its buttons stay disabled until the list shows the change", async () => {
    const server = servers([onBuild(N, "needs-input", { previous_lane: "propose" })]);
    const page = await open(server);
    const computed = server.overview.bind(server);
    // The next answer is still the list as it was before the move.
    const stale = computed();
    server.overview = () => stale;
    await userEvent.click(screen.getByRole("button", { name: `Move ${N} to Propose` }));
    await settle(6);
    expect(server.count("moveCard")).toBe(1);
    await later(() => {
      expect(server.count("getOverview")).toBe(2);
    });
    await settle(4);
    const archive = screen.getByRole<HTMLButtonElement>("button", { name: `Move ${N} to Archive` });
    expect(archive.disabled).toBe(true);
    await userEvent.click(archive);
    expect(server.count("moveCard")).toBe(1);
    // An answer in which the card has moved on: the entry goes with it.
    server.overview = computed;
    await page.deliver(server.commentElsewhere(N, "later"));
    await later(() => {
      expect(queryEntryIn("Waiting on me", N)).toBeNull();
    });
  });

  test("the card changed while confirming: the confirmation closes, nothing is sent", async () => {
    const server = servers([onBuild(A, "approve")]);
    server.lastEventId = "evt-0";
    const page = await open(server);
    await userEvent.click(screen.getByRole("button", { name: `Move ${A} to Implement` }));
    expect(screen.getByRole("dialog")).toBeTruthy();
    const moved = server.moveElsewhere(A, "propose");
    server.lastEventId = "evt-1";
    await page.deliver({ ...moved, id: "evt-1" });
    await later(() => {
      expect(screen.queryByRole("dialog")).toBeNull();
    });
    await settle(4);
    const notices = within(screen.getByRole("region", { name: "Notices" })).getAllByRole("alert");
    expect(notices.some((notice) => /task-0001.*not sent/.test(notice.textContent))).toBe(true);
    expect(server.count("moveCard")).toBe(0);
  });

  test("a 409: a notice with the server's text, then the overview and the workflow read again", async () => {
    const server = servers([onBuild(A, "approve")]);
    server.failNext("moveCard", {
      ok: false,
      kind: "refused",
      status: 409,
      error: "the card is at revision 4, not the revision sent",
    });
    await open(server);
    const workflowsBefore = server
      .callsOf("getWorkflow")
      .filter((call) => call.board === "build").length;
    await userEvent.click(screen.getByRole("button", { name: `Move ${A} to Implement` }));
    await userEvent.click(screen.getByRole("button", { name: /^Approve/ }));
    await settle(6);
    expect(screen.getByRole("region", { name: "Notices" }).textContent).toMatch(
      /task-0001.*not the revision sent/,
    );
    await later(() => {
      expect(server.count("getOverview")).toBe(2);
    });
    expect(server.callsOf("getWorkflow").filter((call) => call.board === "build").length).toBe(
      workflowsBefore + 1,
    );
  });

  test.each([403, 421])(
    "a %i: the notice gives the address advice; 403 reads the workflow again",
    async (status) => {
      const server = servers([onBuild(N, "needs-input", { previous_lane: "propose" })]);
      server.failNext("moveCard", { ok: false, kind: "address", status, error: "wrong address" });
      await open(server);
      const before = server.callsOf("getWorkflow").filter((call) => call.board === "build").length;
      await userEvent.click(screen.getByRole("button", { name: `Move ${N} to Propose` }));
      await settle(6);
      const notices = screen.getByRole("region", { name: "Notices" }).textContent;
      expect(notices).toMatch(/task-0005.*wrong address/);
      expect(notices).toContain("Open Kaban at http://127.0.0.1");
      const after = server.callsOf("getWorkflow").filter((call) => call.board === "build").length;
      expect(after - before).toBe(status === 403 ? 1 : 0);
    },
  );

  test("a replaced workflow closes an open confirmation; nothing is sent", async () => {
    const server = servers([onDocs(F, "awaiting-decision")]);
    const page = await open(server);
    await userEvent.click(screen.getByRole("button", { name: `Move ${F} to Decided` }));
    expect(screen.getByRole("dialog")).toBeTruthy();
    const renamed = {
      ...documentReview,
      lanes: documentReview.lanes.map((lane) =>
        lane.slug === "decided" ? { ...lane, name: "Closed" } : lane,
      ),
    };
    await page.deliver(server.replaceWorkflow("docs", renamed));
    await later(() => {
      expect(screen.queryByRole("dialog")).toBeNull();
    });
    await settle(4);
    expect(screen.getByRole("region", { name: "Notices" }).textContent).toMatch(
      /task-0004.*not sent/,
    );
    expect(server.count("moveCard")).toBe(0);
  });

  test("a 502: Could not reach the Kaban server, and the entry stays", async () => {
    const server = servers([onBuild(N, "needs-input", { previous_lane: "propose" })]);
    server.failNext("moveCard", { ok: false, kind: "unreachable" });
    await open(server);
    await userEvent.click(screen.getByRole("button", { name: `Move ${N} to Propose` }));
    await settle(6);
    expect(screen.getByRole("region", { name: "Notices" }).textContent).toMatch(
      /task-0005.*Could not reach the Kaban server/,
    );
    expect(entryIn("Waiting on me", N)).toBeTruthy();
  });

  test("a replaced workflow renames the buttons", async () => {
    const server = servers([onDocs(F, "awaiting-decision")]);
    const page = await open(server);
    expect(screen.getByRole("button", { name: `Move ${F} to Decided` })).toBeTruthy();
    const renamed = {
      ...documentReview,
      lanes: documentReview.lanes.map((lane) =>
        lane.slug === "decided" ? { ...lane, name: "Closed" } : lane,
      ),
    };
    await page.deliver(server.replaceWorkflow("docs", renamed));
    await later(() => {
      expect(screen.getByRole("button", { name: `Move ${F} to Closed` })).toBeTruthy();
    });
    expect(screen.queryByRole("button", { name: `Move ${F} to Decided` })).toBeNull();
  });

  test("by keyboard alone: Tab to the button, Enter, Enter on Accept", async () => {
    const server = servers([onBuild(V, "verify")]);
    await open(server);
    screen.getByRole("link", { name: "Overview" }).focus();
    const target = screen.getByRole("button", { name: `Move ${V} to Archive` });
    for (let step = 0; step < 40 && document.activeElement !== target; step += 1) {
      await userEvent.tab();
    }
    expect(document.activeElement).toBe(target);
    await userEvent.keyboard("{Enter}");
    expect(document.activeElement?.textContent).toContain("Accept");
    await userEvent.keyboard("{Enter}");
    await settle(6);
    expect(server.callsOf("moveCard")[0]?.lane).toBe("archive");
    await later(() => {
      expect(entryIn("Recently done", V)).toBeTruthy();
    });
  });
});

describe("focus when an entry goes away", () => {
  const B = "task-0006";
  const C = "task-0007";
  const decideByKeyboard = async (id: string) => {
    entryIn("Waiting on me", id).focus();
    const target = screen.getByRole("button", { name: `Move ${id} to Archive` });
    for (let step = 0; step < 10 && document.activeElement !== target; step += 1) {
      await userEvent.tab();
    }
    expect(document.activeElement).toBe(target);
    await userEvent.keyboard("{Enter}");
    await userEvent.keyboard("{Enter}");
    await settle(6);
  };

  test("to the next entry of the group", async () => {
    const server = servers([onBuild(A, "verify"), onBuild(B, "verify"), onBuild(C, "verify")]);
    await open(server);
    await decideByKeyboard(A);
    await later(() => {
      expect(queryEntryIn("Waiting on me", A)).toBeNull();
    });
    expect(document.activeElement).toBe(entryIn("Waiting on me", B));
  });

  test("to the previous entry when it was the last", async () => {
    const server = servers([onBuild(A, "verify"), onBuild(B, "verify")]);
    await open(server);
    await decideByKeyboard(B);
    await later(() => {
      expect(queryEntryIn("Waiting on me", B)).toBeNull();
    });
    expect(document.activeElement).toBe(entryIn("Waiting on me", A));
  });

  test("to the group's heading when the group is now empty", async () => {
    const server = servers([onBuild(V, "verify")]);
    await open(server);
    await decideByKeyboard(V);
    await later(() => {
      expect(within(region("Waiting on me")).getByText("Nothing here")).toBeTruthy();
    });
    expect(document.activeElement).toBe(heading("Waiting on me"));
  });

  test("focus on the page body stays there, also after the user let go of an entry", async () => {
    const server = servers([onBuild(A, "approve"), onBuild(B, "approve")]);
    const page = await open(server);
    entryIn("Waiting on me", A).focus();
    act(() => {
      entryIn("Waiting on me", A).blur();
    });
    await settle(2);
    expect(document.activeElement).toBe(document.body);
    server.lastEventId = "evt-z";
    await page.deliver({ ...server.moveElsewhere(A, "implement"), id: "evt-z" });
    await later(() => {
      expect(queryEntryIn("Waiting on me", A)).toBeNull();
    });
    await settle(2);
    expect(document.activeElement).toBe(document.body);
  });
});

describe("the card panel over the overview", () => {
  const dialogOf = (id: string) => screen.queryByRole("dialog", { name: new RegExp(`^${id}`) });

  test("a click on the title opens the panel over the overview, at its own address", async () => {
    const server = servers([onDocs(F, "awaiting-decision", { title: "Storage design review" })]);
    await open(server);
    await userEvent.click(
      within(entryIn("Waiting on me", F)).getByText("Storage design review", shown),
    );
    await settle(8);
    expect(dialogOf(F)?.getAttribute("aria-label") ?? dialogOf(F)?.textContent).toBeTruthy();
    expect(window.location.pathname).toBe(`/overview/boards/docs/cards/${F}`);
    expect(screen.getByRole("heading", { level: 1, name: "Overview", hidden: true })).toBeTruthy();
    // The board's moves: its cards and its workflow are read for the panel.
    expect(server.callsOf("listCards").some((call) => call.board === "docs")).toBe(true);
  });

  test("Enter opens it; Escape closes it to /overview with the focus on the entry", async () => {
    const server = servers([onBuild(A, "approve")]);
    await open(server);
    entryIn("Waiting on me", A).focus();
    await userEvent.keyboard("{Enter}");
    await settle(8);
    expect(dialogOf(A)).toBeTruthy();
    await userEvent.keyboard("{Escape}");
    await settle(8);
    expect(dialogOf(A)).toBeNull();
    expect(window.location.pathname).toBe("/overview");
    expect(document.activeElement).toBe(entryIn("Waiting on me", A));
  });

  test("a decision button does not open the panel", async () => {
    await open(servers([onBuild(A, "approve")]));
    await userEvent.click(screen.getByRole("button", { name: `Move ${A} to Implement` }));
    expect(dialogOf(A)).toBeNull();
    expect(screen.getByRole("dialog")).toBeTruthy();
  });

  test("going back closes it", async () => {
    await open(servers([onBuild(A, "approve")]));
    await userEvent.click(within(entryIn("Waiting on me", A)).getByText(`Card ${A}`, shown));
    await settle(8);
    act(() => {
      window.history.back();
    });
    await later(() => {
      expect(window.location.pathname).toBe("/overview");
    });
    await later(() => {
      expect(dialogOf(A)).toBeNull();
    });
  });

  test("opened by its address, the overview is behind it", async () => {
    const server = servers([onBuild(A, "approve")]);
    await open(server, `/overview/boards/build/cards/${A}`);
    expect(dialogOf(A)).toBeTruthy();
    expect(server.callsOf("getCard").some((call) => call.id === A && call.board === "build")).toBe(
      true,
    );
    expect(screen.getByRole("heading", { level: 1, name: "Overview", hidden: true })).toBeTruthy();
  });

  test("an unknown card at a panel address: the panel says so over the overview", async () => {
    await open(servers([onBuild(A, "approve")]), "/overview/boards/build/cards/task-0404");
    const dialog = screen.getByRole("dialog", { name: /^task-0404/ });
    expect(dialog.textContent).toContain("Card task-0404 not found");
    expect(screen.getByRole("heading", { level: 1, name: "Overview", hidden: true })).toBeTruthy();
  });

  test("going back with unsaved changes asks first and keeps the card's path", async () => {
    const server = servers([onBuild(A, "approve")]);
    await open(server);
    await userEvent.click(within(entryIn("Waiting on me", A)).getByText(`Card ${A}`, shown));
    await settle(8);
    const dialog = dialogOf(A);
    if (dialog === null) throw new Error("no panel");
    await userEvent.type(await within(dialog).findByLabelText("Goal"), "Draft");
    act(() => {
      window.history.back();
    });
    await later(() => {
      expect(within(dialog).getByRole("alertdialog").textContent).toContain("unsaved changes");
    });
    expect(window.location.pathname).toBe(`/overview/boards/build/cards/${A}`);
    await userEvent.click(within(dialog).getByRole("button", { name: "Discard" }));
    await later(() => {
      expect(dialogOf(A)).toBeNull();
    });
    expect(window.location.pathname).toBe("/overview");
    expect(server.count("editCard")).toBe(0);
  });

  test("an unknown board whose extra list read fails is no unreachable server", async () => {
    const server = servers();
    await renderApp(server, { path: "/overview/boards/nosuch/cards/task-0001", connect: false });
    server.failNext("listBoards", { ok: false, kind: "unreachable" });
    await settle(8);
    expect(server.count("listBoards")).toBe(2);
    expect(screen.queryByText(/Cannot reach the Kaban server/)).toBeNull();
    expect(screen.getByRole("heading", { level: 1, name: "Overview" })).toBeTruthy();
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  test("an unknown board in the address: Board <key> not found, and no dialog", async () => {
    await open(servers(), "/overview/boards/nosuch/cards/task-0001");
    expect(
      screen.getByText((_text, element) => element?.textContent === "Board nosuch not found"),
    ).toBeTruthy();
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(screen.getByRole("heading", { level: 1, name: "Overview" })).toBeTruthy();
  });

  test("a save in the panel reads the overview again and the entry follows", async () => {
    const server = servers([onBuild(A, "approve", { revision: 2 })]);
    await open(server, `/overview/boards/build/cards/${A}`);
    const dialog = dialogOf(A);
    if (dialog === null) throw new Error("no panel");
    const title = within(dialog).getByRole("textbox", { name: /^Title/ });
    await userEvent.clear(title);
    await userEvent.type(title, "Renamed");
    await userEvent.click(within(dialog).getByRole("button", { name: /^Save/ }));
    await settle(6);
    expect(server.callsOf("editCard")[0]?.body).toMatchObject({ revision: 2, title: "Renamed" });
    await later(() => {
      expect(
        within(region("Waiting on me")).getByRole("listitem", {
          name: `${A} Renamed`,
          hidden: true,
        }),
      ).toBeTruthy();
    });
  });

  test("a move from the panel that takes the card out of every group: Close focuses the heading", async () => {
    const server = servers([onBuild(A, "approve")]);
    await open(server);
    await userEvent.click(within(entryIn("Waiting on me", A)).getByText(`Card ${A}`, shown));
    await settle(8);
    const dialog = dialogOf(A);
    if (dialog === null) throw new Error("no panel");
    await userEvent.click(within(dialog).getByRole("button", { name: new RegExp(`^Move ${A}`) }));
    await userEvent.click(screen.getByRole("menuitem", { name: "Implement" }));
    await userEvent.click(screen.getByRole("button", { name: /^Approve/ }));
    await settle(6);
    expect(server.callsOf("moveCard")[0]?.lane).toBe("implement");
    await later(() => {
      expect(server.count("getOverview")).toBe(2);
    });
    await settle(4);
    await userEvent.click(within(dialog).getByRole("button", { name: /^Close/ }));
    await settle(8);
    expect(window.location.pathname).toBe("/overview");
    expect(queryEntryIn("Waiting on me", A)).toBeNull();
    expect(document.activeElement).toBe(screen.getByRole("heading", { level: 1 }));
  });

  test("a move from the panel to a done lane: Close focuses the entry in Recently done", async () => {
    const server = servers([onDocs(F, "awaiting-decision")]);
    await open(server);
    fireEvent.click(within(entryIn("Waiting on me", F)).getByText(`Card ${F}`, shown));
    await settle(8);
    const dialog = dialogOf(F);
    if (dialog === null) throw new Error("no panel");
    await userEvent.click(within(dialog).getByRole("button", { name: new RegExp(`^Move ${F}`) }));
    await userEvent.click(screen.getByRole("menuitem", { name: "Decided" }));
    const confirm = screen
      .getAllByRole("dialog")
      .find((element) => element.matches("dialog.confirm"));
    if (confirm === undefined) throw new Error("no confirmation");
    await userEvent.click(within(confirm).getByRole("button", { name: /^Move/ }));
    await settle(6);
    await later(() => {
      expect(server.count("getOverview")).toBe(2);
    });
    await settle(4);
    await userEvent.click(within(dialog).getByRole("button", { name: /^Close/ }));
    await settle(8);
    expect(document.activeElement).toBe(entryIn("Recently done", F));
  });

  test("clicking the open entry hides the panel, and clicking another switches directly", async () => {
    const server = servers([
      onBuild(A, "approve", { title: "First item" }),
      onDocs(F, "awaiting-decision", { title: "Second item" }),
    ]);
    await open(server);

    const entryA = () => entryIn("Waiting on me", A);
    const entryF = () => entryIn("Waiting on me", F);

    await userEvent.click(within(entryA()).getByText("First item", shown));
    await settle(8);
    expect(dialogOf(A)).toBeTruthy();
    expect(document.querySelector(".app")?.hasAttribute("inert")).toBe(false);
    expect(entryA().getAttribute("data-open")).toBe("true");
    expect(entryA().classList.contains("is-open")).toBe(true);
    expect(entryF().getAttribute("data-open")).toBeNull();

    // Click another entry -> switches panel directly and replaces history.
    await userEvent.click(within(entryF()).getByText("Second item", shown));
    await settle(8);
    expect(dialogOf(A)).toBeNull();
    expect(dialogOf(F)).toBeTruthy();
    expect(window.location.pathname).toBe(`/overview/boards/docs/cards/${F}`);
    expect(entryA().getAttribute("data-open")).toBeNull();
    expect(entryF().getAttribute("data-open")).toBe("true");

    // Click the open entry again -> closes panel and returns to /overview.
    await userEvent.click(within(entryF()).getByText("Second item", shown));
    await settle(8);
    expect(dialogOf(F)).toBeNull();
    expect(window.location.pathname).toBe("/overview");
    expect(entryF().getAttribute("data-open")).toBeNull();
    expect(document.activeElement).toBe(entryF());
  });

  test("switching or toggling an overview panel with unsaved changes asks first", async () => {
    const server = servers([
      onBuild(A, "approve", { title: "First item" }),
      onDocs(F, "awaiting-decision", { title: "Second item" }),
    ]);
    await open(server);

    await userEvent.click(within(entryIn("Waiting on me", A)).getByText("First item", shown));
    await settle(8);
    const dialogA = dialogOf(A);
    if (dialogA === null) throw new Error("no panel");
    await userEvent.type(await within(dialogA).findByLabelText("Goal"), "Draft");

    // Click F -> asks before switching.
    await userEvent.click(within(entryIn("Waiting on me", F)).getByText("Second item", shown));
    const ask = within(dialogA).getByRole("alertdialog");
    expect(ask.textContent).toContain("unsaved changes");
    expect(ask.textContent).toContain(F);
    await userEvent.click(within(ask).getByRole("button", { name: "Keep editing" }));
    expect(dialogOf(A)).toBeTruthy();
    expect(window.location.pathname).toBe(`/overview/boards/build/cards/${A}`);

    await userEvent.click(within(entryIn("Waiting on me", F)).getByText("Second item", shown));
    await userEvent.click(within(dialogA).getByRole("button", { name: "Discard" }));
    await settle(8);
    expect(dialogOf(A)).toBeNull();
    expect(dialogOf(F)).toBeTruthy();
    expect(window.location.pathname).toBe(`/overview/boards/docs/cards/${F}`);
    expect(server.count("editCard")).toBe(0);
  });
});

describe("addresses under /overview", () => {
  test.each(["/overview/settings", "/overview/boards/alpha"])(
    "%s is Page not found, with no lane and no group",
    async (path) => {
      const server = new FakeServer([board("alpha")]);
      await open(server, path);
      expect(screen.getByText("Page not found")).toBeTruthy();
      expect(document.querySelector("[data-lane]")).toBeNull();
      expect(screen.queryByRole("region", { name: "Waiting on me" })).toBeNull();
      expect(server.count("getOverview")).toBe(0);
    },
  );

  test("a board page never reads the overview", async () => {
    const server = servers([onBuild(A, "approve")]);
    const page = await renderApp(server, { path: "/boards/build" });
    await page.deliver(server.moveElsewhere(A, "implement"));
    expect(server.count("getOverview")).toBe(0);
  });
});
