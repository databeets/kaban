import { act, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import { makeCard } from "../test/factory";
import { FakeServer, board, renderApp } from "../test/harness";

/** Stands in for IntersectionObserver: the test says how much of each lane is visible. */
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

beforeEach(() => {
  FakeObserver.all = [];
  vi.stubGlobal("IntersectionObserver", FakeObserver);
});
afterEach(() => {
  vi.unstubAllGlobals();
});

const cards = () => [
  makeCard({ id: "task-0001", lane: "inbox" }),
  makeCard({ id: "task-0002", lane: "inbox" }),
  makeCard({ id: "task-0003", lane: "inbox" }),
  makeCard({ id: "task-0004", lane: "verify" }),
  makeCard({ id: "task-0005", lane: "archive", updated: "2020-01-01T00:00:00Z" }),
];

const report = (ratio: (lane: string) => number) => {
  act(() => {
    for (const observer of FakeObserver.all) observer.report(ratio);
  });
};
const navigator = () => screen.queryByRole("navigation", { name: "Jump to lane" });

describe("the lane navigator", () => {
  test("is absent while every lane is within the visible area", async () => {
    await renderApp(new FakeServer([board("alpha")], cards()), { path: "/boards/alpha" });
    expect(FakeObserver.all.length).toBeGreaterThan(0);
    report(() => 1);
    expect(navigator()).toBeNull();
  });

  test("is present with eight counted entries while one lane is not", async () => {
    await renderApp(new FakeServer([board("alpha")], cards()), { path: "/boards/alpha" });
    report((lane) => (lane === "needs-input" ? 0 : 1));
    const nav = navigator() as HTMLElement;
    const names = within(nav)
      .getAllByRole("button")
      .map((button) => button.getAttribute("aria-label"));
    expect(names).toEqual([
      "Backlog 0",
      "Inbox 3",
      "Propose 0",
      "Approve 0",
      "Implement 0",
      "Verify 1",
      "Needs input 0",
      "Archive 0/1",
    ]);
  });

  test("activating Backlog opens the left rail", async () => {
    await renderApp(new FakeServer([board("alpha")], cards()), { path: "/boards/alpha" });
    report((lane) => (lane === "backlog" ? 0 : 1));
    expect(screen.queryByRole("button", { name: "Close Backlog" })).toBeNull();
    await userEvent.click(
      within(navigator() as HTMLElement).getByRole("button", { name: /^Backlog/ }),
    );
    expect(screen.getByRole("button", { name: "Close Backlog" })).toBeTruthy();
  });

  test("activating Archive opens the rail", async () => {
    await renderApp(new FakeServer([board("alpha")], cards()), { path: "/boards/alpha" });
    report((lane) => (lane === "archive" ? 0 : 1));
    expect(screen.queryByRole("button", { name: "Close Archive" })).toBeNull();
    await userEvent.click(
      within(navigator() as HTMLElement).getByRole("button", { name: /^Archive/ }),
    );
    expect(screen.getByRole("button", { name: "Close Archive" })).toBeTruthy();
  });

  test("shows the Implement total", async () => {
    const server = new FakeServer(
      [board("alpha")],
      [
        makeCard({ id: "task-0001", lane: "approve" }),
        makeCard({ id: "task-0002", lane: "implement" }),
        makeCard({ id: "task-0003", lane: "implement", depends_on: ["task-0001"] }),
      ],
    );
    await renderApp(server, { path: "/boards/alpha" });
    report(() => 0.5);
    expect(
      within(navigator() as HTMLElement).getByRole("button", { name: /^Implement 2/ }),
    ).toBeTruthy();
  });
});
