import { cleanup, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test } from "vitest";
import { iso, makeCard } from "../test/factory";
import { FakeServer, board, laneCount, renderApp, settle } from "../test/harness";
import { documentReview, factory } from "../workflow/fixtures";

const DAY = 24 * 3600 * 1000;
const lane = (name: string) => screen.getByRole("group", { name });
const order = () =>
  [...document.querySelectorAll("[data-lane]")].map((element) =>
    element.getAttribute("aria-label"),
  );
const idsIn = (name: string) =>
  within(lane(name))
    .queryAllByRole("listitem")
    .map((element) => element.getAttribute("aria-label")?.slice(0, 9));

async function openDocs(cards: ReturnType<typeof makeCard>[] = []) {
  const server = new FakeServer([board("docs"), board("alpha")], cards);
  server.workflows["docs"] = documentReview;
  const page = await renderApp(server, { path: "/boards/docs" });
  return { server, page };
}

async function openBuild(cards: ReturnType<typeof makeCard>[] = [], path = "/boards/build") {
  const server = new FakeServer([board("build"), board("alpha")], cards);
  server.workflows["build"] = factory;
  const page = await renderApp(server, { path });
  return { server, page };
}

const docsCard = (id: string, laneSlug: string, extra = {}) =>
  makeCard({ id, board: "docs", lane: laneSlug, ...extra });
const buildCard = (id: string, laneSlug: string, extra = {}) =>
  makeCard({ id, board: "build", lane: laneSlug, ...extra });

describe("the lanes of a board's own workflow", () => {
  test("a board with the default workflow keeps its lanes and the Backlog and Archive rails", async () => {
    const server = new FakeServer([board("alpha")]);
    await renderApp(server, { path: "/boards/alpha" });
    expect(order()).toEqual([
      "Backlog",
      "Inbox",
      "Propose",
      "Approve",
      "Implement",
      "Verify",
      "Needs input",
      "Archive",
    ]);
  });

  test("document-review shows its five lanes with Decided as a rail", async () => {
    await openDocs();
    expect(order()).toEqual([
      "Drafted",
      "Open for comment",
      "Revising",
      "Awaiting decision",
      "Decided",
    ]);
    expect(screen.getByRole("button", { name: "Open Decided, 0/0" })).toBeTruthy();
    expect(screen.queryByRole("group", { name: "Inbox" })).toBeNull();
  });

  test("cards sit in the lane the API reports, with counts", async () => {
    await openDocs([
      docsCard("task-0001", "drafted"),
      docsCard("task-0002", "drafted"),
      docsCard("task-0003", "decided", { updated: iso(0) }),
      docsCard("task-0004", "open-for-comment", { title: "Storage design review" }),
    ]);
    expect(idsIn("Drafted")).toEqual(["task-0001", "task-0002"]);
    expect(laneCount("Drafted")).toBe("2");
    expect(laneCount("Decided")).toBe("1/1");
    expect(laneCount("Revising")).toBe("0");
    expect(laneCount("Awaiting decision")).toBe("0");
    const item = within(lane("Open for comment")).getByRole("listitem");
    expect(item.getAttribute("aria-label")).toBe("task-0004 Storage design review");
  });

  test("empty lanes say so with their own names, the start lane invites the first card", async () => {
    await openDocs();
    expect(within(lane("Drafted")).getByText("This board is empty")).toBeTruthy();
    expect(lane("Revising").querySelector(".empty b")?.textContent).toBe("Revising is empty");
    expect(lane("Open for comment").querySelector(".empty b")?.textContent).toBe(
      "Open for comment is empty",
    );
  });

  test("the default lanes keep their own empty texts", async () => {
    const server = new FakeServer(
      [board("alpha")],
      [makeCard({ id: "task-0001", lane: "approve" })],
    );
    await renderApp(server, { path: "/boards/alpha" });
    expect(within(lane("Inbox")).getByText("Inbox is clear")).toBeTruthy();
    expect(within(lane("Verify")).getByText("Nothing to verify")).toBeTruthy();
    expect(within(lane("Needs input")).getByText("No agent is waiting on you")).toBeTruthy();
  });

  test("a gate lane of another workflow gets the generic tag", async () => {
    await openDocs();
    expect(within(lane("Awaiting decision")).getByText("Your gate")).toBeTruthy();
  });
});

describe("Blocked sections", () => {
  test("Implement always shows one, Propose only while it holds a blocked card", async () => {
    const server = new FakeServer(
      [board("alpha")],
      [
        makeCard({ id: "task-0001", lane: "approve" }),
        makeCard({ id: "task-0002", lane: "propose" }),
      ],
    );
    await renderApp(server, { path: "/boards/alpha" });
    expect(within(lane("Implement")).getByRole("group", { name: "Blocked" })).toBeTruthy();
    expect(within(lane("Propose")).queryByRole("group", { name: "Blocked" })).toBeNull();
    expect(laneCount("Propose")).toBe("1");
  });

  test("a blocked card in Propose is in its Blocked section, not among the workable cards", async () => {
    const server = new FakeServer(
      [board("alpha")],
      [
        makeCard({ id: "task-0001", lane: "approve" }),
        makeCard({ id: "task-0002", lane: "propose", depends_on: ["task-0001"] }),
        makeCard({ id: "task-0003", lane: "propose" }),
      ],
    );
    await renderApp(server, { path: "/boards/alpha" });
    const blocked = within(lane("Propose")).getByRole("group", { name: "Blocked" });
    expect(
      within(blocked)
        .getAllByRole("listitem")
        .map((item) => item.getAttribute("aria-label")?.slice(0, 9)),
    ).toEqual(["task-0002"]);
    expect(blocked.querySelector(".blk-h .cnt")?.textContent).toBe("1");
    const work = lane("Propose").querySelector(".lane-b.work") as HTMLElement;
    expect(within(work).getAllByRole("listitem")).toHaveLength(1);
    expect(lane("Propose").querySelector(".bpill")?.textContent).toContain("1 blocked");
    expect(laneCount("Propose")).toBe("2");
  });

  test("on document-review only Revising can have one, and a Decided dependency does not block", async () => {
    await openDocs([
      docsCard("task-0001", "drafted"),
      docsCard("task-0002", "decided", { updated: iso(0) }),
      docsCard("task-0003", "revising", {
        depends_on: ["task-0001"],
        previous_lane: "open-for-comment",
      }),
      docsCard("task-0004", "revising", {
        depends_on: ["task-0002"],
        previous_lane: "open-for-comment",
      }),
    ]);
    const blocked = within(lane("Revising")).getByRole("group", { name: "Blocked" });
    expect(within(blocked).getAllByRole("listitem")).toHaveLength(1);
    expect(within(blocked).getByRole("listitem").getAttribute("aria-label")).toMatch(/^task-0003/);
    for (const name of ["Drafted", "Open for comment", "Awaiting decision"]) {
      expect(within(lane(name)).queryByRole("group", { name: "Blocked" })).toBeNull();
    }
  });
});

describe("lane names from the workflow", () => {
  test("a blocker is named with its lane's name", async () => {
    await openDocs([
      docsCard("task-0001", "open-for-comment"),
      docsCard("task-0002", "revising", { depends_on: ["task-0001"] }),
    ]);
    const card = screen.getByRole("listitem", { name: /^task-0002/ });
    const description = document.getElementById(card.getAttribute("aria-describedby") ?? "");
    expect(description?.textContent).toContain("blocked by task-0001 in Open for comment");
  });

  test("a move is announced with the lane's name", async () => {
    const { server } = await openDocs([docsCard("task-0001", "drafted")]);
    await userEvent.click(screen.getByRole("button", { name: "Move task-0001" }));
    await userEvent.click(screen.getByRole("menuitem", { name: "Open for comment" }));
    await settle(10);
    expect(server.callsOf("moveCard")[0]?.lane).toBe("open-for-comment");
    expect(screen.getByRole("status").textContent).toContain("task-0001 moved to Open for comment");
  });
});

describe("rails", () => {
  test("Backlog and Archive of the factory board are closed rails with their counts", async () => {
    await openBuild([
      buildCard("task-0001", "backlog"),
      buildCard("task-0002", "backlog"),
      buildCard("task-0003", "inbox"),
      buildCard("task-0004", "archive", { updated: iso(0) }),
    ]);
    expect(order()).toEqual([
      "Backlog",
      "Inbox",
      "Propose",
      "Approve",
      "Implement",
      "Verify",
      "Land",
      "Needs input",
      "Archive",
    ]);
    expect(screen.getByRole("button", { name: "Open Backlog, 2" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Open Archive, 1/1" })).toBeTruthy();
    expect(screen.queryByRole("listitem", { name: /^task-0001/ })).toBeNull();
    expect(screen.queryByRole("listitem", { name: /^task-0004/ })).toBeNull();
    expect(idsIn("Inbox")).toEqual(["task-0003"]);
  });

  test("a rail of a kind other than done counts all its cards and shows them all when open", async () => {
    await openBuild([
      buildCard("task-0001", "backlog", { updated: iso(8 * DAY) }),
      buildCard("task-0002", "backlog", { updated: iso(0) }),
    ]);
    expect(laneCount("Backlog")).toBe("2");
    await userEvent.click(screen.getByRole("button", { name: "Open Backlog, 2" }));
    expect(idsIn("Backlog")).toEqual(["task-0001", "task-0002"]);
    expect(screen.queryByRole("button", { name: /older than a week/ })).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Close Backlog" }));
    expect(idsIn("Backlog")).toEqual([]);
    expect(laneCount("Backlog")).toBe("2");
  });

  test("the accessible names of a rail", async () => {
    await openBuild([buildCard("task-0001", "backlog")]);
    const group = lane("Backlog");
    await userEvent.click(within(group).getByRole("button", { name: "Open Backlog, 1" }));
    expect(within(lane("Backlog")).getByRole("button", { name: "Close Backlog" })).toBeTruthy();
    const close = within(lane("Backlog")).getByRole("button", { name: "Close Backlog" });
    expect(close.getAttribute("aria-label")).toContain(close.textContent ?? "");
  });

  test("a rail is closed again after switching boards and after a reload", async () => {
    const { server } = await openBuild([buildCard("task-0001", "backlog")]);
    await userEvent.click(screen.getByRole("button", { name: "Open Backlog, 1" }));
    expect(idsIn("Backlog")).toEqual(["task-0001"]);
    await userEvent.click(screen.getByRole("button", { name: /alpha/ }));
    expect(screen.getByRole("group", { name: "Inbox" })).toBeTruthy();
    await userEvent.click(screen.getByRole("button", { name: /build/ }));
    expect(screen.getByRole("button", { name: "Open Backlog, 1" })).toBeTruthy();
    await userEvent.click(screen.getByRole("button", { name: "Open Backlog, 1" }));
    cleanup();
    await renderApp(server, { path: "/boards/build" });
    expect(screen.getByRole("button", { name: "Open Backlog, 1" })).toBeTruthy();
  });

  test("Decided of document-review is a done rail: it counts and hides old cards", async () => {
    await openDocs([
      docsCard("task-0001", "decided", { updated: iso(0) }),
      docsCard("task-0002", "decided", { updated: iso(8 * DAY) }),
    ]);
    expect(laneCount("Decided")).toBe("1/2");
    await userEvent.click(screen.getByRole("button", { name: "Open Decided, 1/2" }));
    expect(idsIn("Decided")).toEqual(["task-0001"]);
    await userEvent.click(screen.getByRole("button", { name: "Show 1 older than a week" }));
    expect(idsIn("Decided")).toEqual(["task-0001", "task-0002"]);
    await userEvent.click(screen.getByRole("button", { name: "Hide 1 older than a week" }));
    expect(idsIn("Decided")).toEqual(["task-0001"]);
  });

  test("a dependency marker jumps into a closed rail and opens it", async () => {
    await openBuild([
      buildCard("task-0001", "backlog"),
      buildCard("task-0002", "inbox", { depends_on: ["task-0001"] }),
    ]);
    await userEvent.click(screen.getByRole("button", { name: /task-0001, dependency open/ }));
    expect(idsIn("Backlog")).toEqual(["task-0001"]);
  });

  test("a dependency on an old card in a done rail shows it even so", async () => {
    await openBuild([
      buildCard("task-0001", "archive", { updated: iso(9 * DAY) }),
      buildCard("task-0002", "inbox", { depends_on: ["task-0001"] }),
    ]);
    expect(laneCount("Archive")).toBe("0/1");
    const marker = screen.getByRole("button", { name: /task-0001, dependency done/ });
    await userEvent.click(marker);
    expect(idsIn("Archive")).toEqual(["task-0001"]);
  });
});
