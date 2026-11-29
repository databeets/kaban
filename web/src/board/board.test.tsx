import { screen, within } from "@testing-library/react";
import { describe, expect, test } from "vitest";
import { makeCard } from "../test/factory";
import { FakeServer, board, laneCount, renderApp } from "../test/harness";

const lane = (name: string) => screen.getByRole("group", { name });
const cardIn = (laneName: string, id: string) =>
  within(lane(laneName)).getByRole("listitem", { name: new RegExp(`^${id}`) });

function setup(
  cards: ReturnType<typeof makeCard>[],
  density: "compact" | "comfortable" = "compact",
) {
  window.localStorage.setItem("kaban.density", density);
  return new FakeServer([board("alpha")], cards);
}

describe("the lanes", () => {
  test("an empty board shows the Backlog rail, six lanes, and Archive rail in order, and no card", async () => {
    await renderApp(setup([]), { path: "/boards/alpha" });
    const order = Array.from(document.querySelectorAll("[data-lane]")).map((element) =>
      element.getAttribute("aria-label"),
    );
    expect(order).toEqual([
      "Backlog",
      "Inbox",
      "Propose",
      "Approve",
      "Implement",
      "Verify",
      "Needs input",
      "Archive",
    ]);
    expect(screen.queryAllByRole("listitem")).toEqual([]);
  });

  test("cards are in the lane the API reports, each in one lane only", async () => {
    const server = setup([
      makeCard({ id: "task-0001", lane: "inbox" }),
      makeCard({ id: "task-0002", lane: "needs-input" }),
      makeCard({ id: "task-0003", lane: "propose" }),
    ]);
    await renderApp(server, { path: "/boards/alpha" });
    expect(cardIn("Inbox", "task-0001")).toBeTruthy();
    expect(cardIn("Needs input", "task-0002")).toBeTruthy();
    expect(cardIn("Propose", "task-0003")).toBeTruthy();
    expect(screen.getAllByRole("listitem")).toHaveLength(3);
  });

  test("counts match the cards", async () => {
    const server = setup([
      makeCard({ id: "task-0001", lane: "inbox" }),
      makeCard({ id: "task-0002", lane: "inbox" }),
      makeCard({ id: "task-0003", lane: "inbox" }),
      makeCard({ id: "task-0004", lane: "verify" }),
      makeCard({ id: "task-0005", lane: "archive" }),
      makeCard({ id: "task-0006", lane: "archive" }),
    ]);
    await renderApp(server, { path: "/boards/alpha" });
    expect(laneCount("Inbox")).toBe("3");
    expect(laneCount("Verify")).toBe("1");
    expect(laneCount("Archive")).toBe("0/2");
    for (const name of ["Propose", "Approve", "Implement", "Needs input"]) {
      expect(laneCount(name)).toBe("0");
    }
  });

  test("cards are listed oldest first, and a moved card takes its place by number", async () => {
    const server = setup([
      makeCard({ id: "task-0003", lane: "propose" }),
      makeCard({ id: "task-0001", lane: "propose" }),
      makeCard({ id: "task-0002", lane: "inbox" }),
    ]);
    const page = await renderApp(server, { path: "/boards/alpha" });
    const order = () =>
      within(lane("Propose"))
        .getAllByRole("listitem")
        .map((item) => item.getAttribute("aria-label")?.slice(0, 9));
    expect(order()).toEqual(["task-0001", "task-0003"]);
    await page.deliver(server.moveElsewhere("task-0002", "propose"));
    expect(order()).toEqual(["task-0001", "task-0002", "task-0003"]);
  });

  test("lanes and cards are labelled groups and list items named by id and title", async () => {
    const server = setup([makeCard({ id: "task-0001", title: "Fix the login page" })]);
    await renderApp(server, { path: "/boards/alpha" });
    const item = within(lane("Inbox")).getByRole("listitem");
    expect(item.getAttribute("aria-label")).toBe("task-0001 Fix the login page");
    expect(within(lane("Inbox")).getByRole("list")).toBeTruthy();
  });

  test("the full text of a long title stays available", async () => {
    const title = "x".repeat(300);
    await renderApp(setup([makeCard({ id: "task-0001", title })]), { path: "/boards/alpha" });
    expect(within(lane("Inbox")).getByRole("listitem").getAttribute("aria-label")).toContain(title);
  });
});

describe("the Compact face", () => {
  test("a card with only a title", async () => {
    await renderApp(setup([makeCard({ id: "task-0001", title: "Fix the login page" })]), {
      path: "/boards/alpha",
    });
    const item = cardIn("Inbox", "task-0001");
    expect(within(item).getByText("0001")).toBeTruthy();
    expect(within(item).getByText("Fix the login page")).toBeTruthy();
    expect(within(item).getByRole("meter", { name: "impact not set" })).toBeTruthy();
    expect(within(item).getByRole("meter", { name: "urgency not set" })).toBeTruthy();
    expect(item.querySelector(".goal, .ttag, .m, .src")).toBeNull();
  });

  const full = makeCard({
    id: "task-0004",
    type: "note",
    goal: "g1",
    impact: 2,
    urgency: 3,
    repo: "someone/kaban",
    source: "chat",
    change: "add-web-board",
    external_ref: "ABC-123",
    ai_budget_usd: 8,
    revision: 5,
  });

  test("a card with fields shows the short forms and hides the rest", async () => {
    await renderApp(setup([full]), { path: "/boards/alpha" });
    const item = cardIn("Inbox", "task-0004");
    for (const text of ["note", "g1", "kaban", "$8"])
      expect(within(item).getByText(text)).toBeTruthy();
    expect(within(item).getByRole("meter", { name: "impact 2 of 3" })).toBeTruthy();
    expect(within(item).getByRole("meter", { name: "urgency 3 of 3" })).toBeTruthy();
    const source = within(item).getByRole("img", { name: /source/ });
    expect(source.getAttribute("aria-label")).toContain("chat");
    const text = item.textContent ?? "";
    for (const hidden of ["someone/", "add-web-board", "ABC-123"])
      expect(text).not.toContain(hidden);
    expect(item.querySelector("time")).toBeNull();
  });

  test("type change is not shown", async () => {
    await renderApp(setup([makeCard({ id: "task-0001", type: "change" })]), {
      path: "/boards/alpha",
    });
    expect(cardIn("Inbox", "task-0001").querySelector(".ttag")).toBeNull();
  });

  test("a budget with cents", async () => {
    await renderApp(setup([makeCard({ id: "task-0001", ai_budget_usd: 2.5 })]), {
      path: "/boards/alpha",
    });
    expect(within(cardIn("Inbox", "task-0001")).getByText("$2.50")).toBeTruthy();
  });

  test("meters fill as many steps as the value", async () => {
    await renderApp(setup([makeCard({ id: "task-0001", impact: 1 })]), { path: "/boards/alpha" });
    const item = cardIn("Inbox", "task-0001");
    expect(
      within(item).getByRole("meter", { name: "impact 1 of 3" }).querySelectorAll("i.on"),
    ).toHaveLength(1);
    expect(
      within(item).getByRole("meter", { name: "urgency not set" }).querySelectorAll("i.on"),
    ).toHaveLength(0);
    expect(
      within(item).getByRole("meter", { name: "urgency not set" }).querySelectorAll("i"),
    ).toHaveLength(3);
  });
});

describe("the Comfortable face", () => {
  test("shows the full id, labelled fields, the revision and exact timestamps", async () => {
    const card = makeCard({
      id: "task-0004",
      impact: 2,
      urgency: 3,
      repo: "someone/kaban",
      change: "add-web-board",
      external_ref: "ABC-123",
      revision: 1,
      created: "2026-01-01T10:00:00Z",
      updated: "2026-01-02T11:00:00Z",
    });
    await renderApp(setup([card], "comfortable"), { path: "/boards/alpha" });
    const item = cardIn("Inbox", "task-0004");
    expect(within(item).getByText("task-0004")).toBeTruthy();
    const labelled = (label: string) =>
      within(item).getByText(label).nextElementSibling?.textContent;
    expect(labelled("repo")).toBe("someone/kaban");
    expect(labelled("change")).toBe("add-web-board");
    expect(labelled("external_ref")).toBe("ABC-123");
    expect(item.querySelector(".rev")?.textContent).toBe("rev 1");
    const times = Array.from(item.querySelectorAll("time")).map((time) =>
      time.getAttribute("datetime"),
    );
    expect(times).toEqual(["2026-01-02T11:00:00Z", "2026-01-01T10:00:00Z"]);
    expect(item.textContent).toContain("2");
    expect(item.textContent).toContain("3");
  });
});
