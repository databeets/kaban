import { act, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import { iso, makeCard } from "../test/factory";
import { FakeServer, board, laneCount, renderApp } from "../test/harness";

const DAY = 24 * 3600 * 1000;
const rail = () => screen.getByRole("button", { name: /Open Archive/ });
const archive = () => screen.getByRole("group", { name: "Archive" });
const shownIds = () =>
  within(archive())
    .queryAllByRole("listitem")
    .map((element) => element.getAttribute("aria-label")?.slice(0, 9));

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date", "setInterval", "clearInterval"] });
});
afterEach(() => {
  vi.useRealTimers();
});

async function open(cards: ReturnType<typeof makeCard>[]) {
  return renderApp(new FakeServer([board("alpha")], cards), { path: "/boards/alpha" });
}

describe("the Archive rail", () => {
  test("starts closed with its name and count and no cards", async () => {
    await open([
      makeCard({ id: "task-0001", lane: "archive", updated: iso(0) }),
      makeCard({ id: "task-0002", lane: "archive", updated: iso(0) }),
      makeCard({ id: "task-0003", lane: "archive", updated: iso(0) }),
    ]);
    expect(within(rail()).getByText("Archive")).toBeTruthy();
    expect(laneCount("Archive")).toBe("3/3");
    expect(shownIds()).toEqual([]);
  });

  test("opens, shows its cards, closes again and keeps its count", async () => {
    await open([makeCard({ id: "task-0001", lane: "archive", updated: iso(0) })]);
    await userEvent.click(rail(), { advanceTimers: vi.advanceTimersByTime });
    expect(shownIds()).toEqual(["task-0001"]);
    await userEvent.click(screen.getByRole("button", { name: "Close Archive" }), {
      advanceTimers: vi.advanceTimersByTime,
    });
    expect(shownIds()).toEqual([]);
    expect(laneCount("Archive")).toBe("1/1");
  });
});

describe("the close control", () => {
  test("has an accessible name that contains its visible text", async () => {
    await open([makeCard({ id: "task-0001", lane: "archive", updated: iso(0) })]);
    await userEvent.click(rail(), { advanceTimers: vi.advanceTimersByTime });
    const close = screen.getByRole("button", { name: /Close/ });
    const name = close.getAttribute("aria-label") ?? close.textContent ?? "";
    expect(name.toLowerCase()).toContain((close.textContent ?? "").trim().toLowerCase());
    expect((close.textContent ?? "").trim()).not.toBe("");
  });
});

describe("cards older than a week", () => {
  const cards = () => [
    makeCard({ id: "task-0001", lane: "archive", updated: iso(0) }),
    makeCard({ id: "task-0002", lane: "archive", updated: iso(8 * DAY) }),
    makeCard({ id: "task-0003", lane: "archive", updated: iso(DAY) }),
  ];
  const user = () => userEvent.setup({ advanceTimers: vi.advanceTimersByTime });

  test("are hidden by default, with a toggle and the recent count", async () => {
    await open(cards());
    await user().click(rail());
    expect(shownIds()).toEqual(["task-0001", "task-0003"]);
    expect(screen.getByRole("button", { name: "Show 1 older than a week" })).toBeTruthy();
    expect(archive().querySelector(".lane-h .cnt")?.textContent).toBe("2/3");
  });

  test("are shown in their place by number, and hidden again", async () => {
    await open(cards());
    const u = user();
    await u.click(rail());
    await u.click(screen.getByRole("button", { name: "Show 1 older than a week" }));
    expect(shownIds()).toEqual(["task-0001", "task-0002", "task-0003"]);
    await u.click(screen.getByRole("button", { name: "Hide 1 older than a week" }));
    expect(shownIds()).toEqual(["task-0001", "task-0003"]);
  });

  test("age is re-checked while the page is open", async () => {
    await open([makeCard({ id: "task-0001", lane: "archive", updated: iso(7 * DAY - 60_000) })]);
    await user().click(rail());
    expect(shownIds()).toEqual(["task-0001"]);
    act(() => {
      vi.advanceTimersByTime(2 * 60_000);
    });
    expect(shownIds()).toEqual([]);
    expect(screen.getByRole("button", { name: "Show 1 older than a week" })).toBeTruthy();
    expect(archive().querySelector(".lane-h .cnt")?.textContent).toBe("0/1");
  });
});
