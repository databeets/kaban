import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import { iso, makeCard } from "../test/factory";
import { FakeServer, board, laneCount, renderApp } from "../test/harness";

const lane = (name: string) => screen.getByRole("group", { name });
const item = (container: HTMLElement, id: string) =>
  within(container).getByRole("listitem", { name: new RegExp(`^${id}`) });
const ids = (container: HTMLElement) =>
  within(container)
    .queryAllByRole("listitem")
    .map((element) => element.getAttribute("aria-label")?.slice(0, 9));

const A = "task-0001";
const B = "task-0002";
const C = "task-0003";

function open(cards: ReturnType<typeof makeCard>[]) {
  const server = new FakeServer([board("alpha")], cards);
  return { server, page: renderApp(server, { path: "/boards/alpha" }) };
}

describe("the blocked rule and the Blocked section", () => {
  test("an open dependency blocks", async () => {
    await open([
      makeCard({ id: A, lane: "approve" }),
      makeCard({ id: C, lane: "implement", depends_on: [A] }),
    ]).page;
    expect(item(lane("Blocked"), C)).toBeTruthy();
  });

  test("archived dependencies do not block", async () => {
    await open([
      makeCard({ id: A, lane: "archive" }),
      makeCard({ id: B, lane: "archive" }),
      makeCard({ id: C, lane: "implement", depends_on: [A, B] }),
    ]).page;
    expect(ids(lane("Blocked"))).toEqual([]);
    expect(item(lane("Implement"), C)).toBeTruthy();
  });

  test("Implement is split, and the section has its count", async () => {
    await open([
      makeCard({ id: A, lane: "approve" }),
      makeCard({ id: B, lane: "implement" }),
      makeCard({ id: C, lane: "implement" }),
      makeCard({ id: "task-0004", lane: "implement", depends_on: [A] }),
    ]).page;
    const blocked = lane("Blocked");
    expect(ids(blocked)).toEqual(["task-0004"]);
    expect(blocked.querySelector(".blk-h .cnt")?.textContent).toBe("1");
    const work = lane("Implement").querySelector(".lane-b.work") as HTMLElement;
    expect(ids(work)).toEqual([B, C]);
  });

  test("an empty Blocked section is shown with count 0", async () => {
    await open([makeCard({ id: A, lane: "implement" })]).page;
    const blocked = lane("Blocked");
    expect(blocked.querySelector(".blk-h .cnt")?.textContent).toBe("0");
    expect(ids(blocked)).toEqual([]);
  });

  test("the header shows the total and the blocked count, and the navigator the total", async () => {
    await open([
      makeCard({ id: "task-0010", lane: "approve" }),
      makeCard({ id: "task-0011", lane: "implement" }),
      makeCard({ id: "task-0012", lane: "implement" }),
      makeCard({ id: "task-0013", lane: "implement" }),
      makeCard({ id: "task-0014", lane: "implement", depends_on: ["task-0010"] }),
      makeCard({ id: "task-0015", lane: "implement", depends_on: ["task-0010"] }),
    ]).page;
    expect(laneCount("Implement")).toBe("5");
    expect(lane("Implement").querySelector(".bpill")?.textContent).toContain("2 blocked");
  });

  test("a blocked card shows each open blocker with its lane, and not the archived one", async () => {
    await open([
      makeCard({ id: A, lane: "approve" }),
      makeCard({ id: B, lane: "verify" }),
      makeCard({ id: "task-0004", lane: "archive" }),
      makeCard({ id: C, lane: "implement", depends_on: [A, B, "task-0004"] }),
    ]).page;
    const card = item(lane("Blocked"), C);
    expect(
      within(card).getByRole("button", { name: `Blocked by ${A}, now in Approve` }),
    ).toBeTruthy();
    expect(
      within(card).getByRole("button", { name: `Blocked by ${B}, now in Verify` }),
    ).toBeTruthy();
    expect(within(card).queryByRole("button", { name: /task-0004/ })).toBeNull();
  });

  test("a dependency outside Implement is marked open with its lane, or done", async () => {
    await open([
      makeCard({ id: A, lane: "propose" }),
      makeCard({ id: B, lane: "archive" }),
      makeCard({ id: C, lane: "approve", depends_on: [A, B] }),
    ]).page;
    const card = item(lane("Approve"), C);
    expect(
      within(card).getByRole("button", { name: `${A}, dependency open, in Propose` }),
    ).toBeTruthy();
    expect(within(card).getByRole("button", { name: `${B}, dependency done` })).toBeTruthy();
  });
});

describe("jumping to a dependency", () => {
  test("a blocker brings its card into view and focuses it", async () => {
    await open([
      makeCard({ id: A, lane: "approve" }),
      makeCard({ id: C, lane: "implement", depends_on: [A] }),
    ]).page;
    await userEvent.click(screen.getByRole("button", { name: `Blocked by ${A}, now in Approve` }));
    expect(document.activeElement).toBe(item(lane("Approve"), A));
  });

  test("an archived dependency older than a week opens the rail and shows the card", async () => {
    await open([
      makeCard({ id: A, lane: "archive", updated: iso(9 * 24 * 3600 * 1000) }),
      makeCard({ id: C, lane: "propose", depends_on: [A] }),
    ]).page;
    expect(within(lane("Archive")).queryAllByRole("listitem")).toEqual([]);
    await userEvent.click(screen.getByRole("button", { name: `${A}, dependency done` }));
    expect(document.activeElement).toBe(item(lane("Archive"), A));
  });
});

describe("becoming unblocked", () => {
  const cards = () => [
    makeCard({ id: A, lane: "verify" }),
    makeCard({ id: B, lane: "approve" }),
    makeCard({ id: C, lane: "implement", depends_on: [A] }),
    makeCard({ id: "task-0004", lane: "implement", depends_on: [A, B] }),
  ];

  test("the last blocker archived in the page: marked, in the work part, announced", async () => {
    await open(cards()).page;
    await userEvent.click(
      within(item(lane("Verify"), A)).getByRole("button", { name: `Move ${A}` }),
    );
    await userEvent.click(screen.getByRole("menuitem", { name: "Archive" }));
    await userEvent.click(screen.getByRole("button", { name: "Accept" }));
    const work = lane("Implement").querySelector(".lane-b.work") as HTMLElement;
    await waitFor(() => {
      expect(item(work, C).getAttribute("data-marker")).toBe("unblocked");
      expect(screen.getByRole("status").textContent).toContain(`${C} unblocked`);
    });
    expect(within(item(work, C)).getByText("unblocked")).toBeTruthy();
    // Both facts are said, each in its own message, neither replacing the other.
    const said = screen.getAllByRole("status")[0]?.querySelectorAll("p") ?? [];
    expect([...said].map((message) => message.textContent)).toEqual(
      expect.arrayContaining([expect.stringContaining(`${A} moved to Archive`), `${C} unblocked`]),
    );
    // task-0004 still waits for B.
    expect(ids(lane("Blocked"))).toEqual(["task-0004"]);
    expect(
      within(item(lane("Blocked"), "task-0004")).queryByRole("button", { name: new RegExp(A) }),
    ).toBeNull();
    expect(
      within(item(lane("Blocked"), "task-0004")).getByRole("button", { name: new RegExp(B) }),
    ).toBeTruthy();
  });

  test("the last blocker archived elsewhere", async () => {
    const { server, page } = open(cards());
    const rendered = await page;
    await rendered.deliver(server.moveElsewhere(A, "archive"));
    const work = lane("Implement").querySelector(".lane-b.work") as HTMLElement;
    expect(item(work, C).getAttribute("data-marker")).toBe("unblocked");
  });

  test("a dependency moved out of Archive blocks its dependants again", async () => {
    const { server, page } = open([
      makeCard({ id: A, lane: "archive" }),
      makeCard({ id: C, lane: "implement", depends_on: [A] }),
    ]);
    const rendered = await page;
    expect(ids(lane("Blocked"))).toEqual([]);
    await rendered.deliver(server.moveElsewhere(A, "verify"));
    const card = item(lane("Blocked"), C);
    expect(
      within(card).getByRole("button", { name: `Blocked by ${A}, now in Verify` }),
    ).toBeTruthy();
  });
});

describe("the unblocked marker expires", () => {
  beforeEach(() => {
    vi.useFakeTimers();
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  test("when two minutes are up on the page's clock, between periodic ticks", async () => {
    const { server, page } = open([
      makeCard({ id: A, lane: "verify" }),
      makeCard({ id: C, lane: "implement", depends_on: [A] }),
    ]);
    const rendered = await page;
    act(() => {
      vi.advanceTimersByTime(7_000);
    });
    await rendered.deliver(server.moveElsewhere(A, "archive"));
    expect(item(lane("Implement"), C).getAttribute("data-marker")).toBe("unblocked");
    act(() => {
      vi.advanceTimersByTime(119_000);
    });
    expect(item(lane("Implement"), C).getAttribute("data-marker")).toBe("unblocked");
    act(() => {
      vi.advanceTimersByTime(1_100);
    });
    expect(item(lane("Implement"), C).getAttribute("data-marker")).toBeNull();
  });
});
