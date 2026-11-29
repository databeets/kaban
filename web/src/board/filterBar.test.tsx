import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test } from "vitest";
import { makeCard } from "../test/factory";
import { FakeServer, board, laneCount, renderApp, settle } from "../test/harness";

const lane = (name: string) => screen.getByRole("group", { name });
const cardIds = () =>
  screen
    .queryAllByRole("listitem")
    .map((item) => item.getAttribute("data-card-id"))
    .filter((id): id is string => id !== null);
const searchBox = () => screen.getByRole<HTMLInputElement>("searchbox", { name: "Search cards" });

async function openBoard(cards: ReturnType<typeof makeCard>[]) {
  const server = new FakeServer([board("alpha")], cards);
  await renderApp(server, { path: "/boards/alpha" });
  return { server, user: userEvent.setup() };
}

describe("board search and filter bar", () => {
  test("behaves identically when inactive: hides count badge, Clear filters, and repo dropdown when no repos exist", async () => {
    await openBoard([
      makeCard({ id: "task-0002", lane: "inbox", title: "Second" }),
      makeCard({ id: "task-0001", lane: "inbox", title: "First" }),
      makeCard({ id: "task-0003", lane: "propose", title: "Third" }),
    ]);

    expect(laneCount("Inbox")).toBe("2");
    expect(laneCount("Propose")).toBe("1");
    expect(cardIds()).toEqual(["task-0001", "task-0002", "task-0003"]);
    expect(screen.queryByRole("button", { name: "Clear filters" })).toBeNull();
    expect(screen.queryByText(/^Showing \d+ of \d+$/)).toBeNull();
    expect(screen.queryByLabelText("Filter by repo")).toBeNull();
  });

  test("text search matches case-insensitively across id, title, repo, goal, change, and external_ref", async () => {
    const { user } = await openBoard([
      makeCard({
        id: "task-0001",
        lane: "inbox",
        title: "Refactor authentication",
        repo: "org/web-ui",
        goal: "security-q4",
        change: "add-passkeys",
        external_ref: "GH-412",
      }),
      makeCard({
        id: "task-0002",
        lane: "propose",
        title: "Fix database pool",
        repo: "org/api-server",
        goal: "reliability",
        change: "pool-tuning",
        external_ref: "LIN-99",
      }),
    ]);

    const input = searchBox();
    const checks: [string, string[]][] = [
      ["TASK-0002", ["task-0002"]],
      ["AUTHENTICATION", ["task-0001"]],
      ["api-server", ["task-0002"]],
      ["SECURITY-Q4", ["task-0001"]],
      ["pool-tuning", ["task-0002"]],
      ["gh-412", ["task-0001"]],
      ["nonexistent-xyz", []],
    ];

    for (const [query, expected] of checks) {
      await user.clear(input);
      await user.type(input, query);
      expect(cardIds()).toEqual(expected);
      expect(screen.getByText(`Showing ${String(expected.length)} of 2`)).toBeTruthy();
    }

    await user.click(screen.getByRole("button", { name: "Clear filters" }));
    expect(input.value).toBe("");
    expect(cardIds()).toEqual(["task-0001", "task-0002"]);
    expect(screen.queryByRole("button", { name: "Clear filters" })).toBeNull();
  });

  test("Running, Blocked, and Needs attention toggle chips filter accurately", async () => {
    const { user } = await openBoard([
      makeCard({
        id: "task-0001",
        lane: "propose",
        title: "Agent running",
        run: {
          id: "r1",
          state: "running",
          runner: "worker-1",
          claimed_by: "dispatcher",
          claimed: "2026-01-02T10:00:00Z",
          started: "2026-01-02T10:00:05Z",
          ended: null,
        },
      }),
      makeCard({
        id: "task-0002",
        lane: "implement",
        title: "Agent claimed",
        run: {
          id: "r2",
          state: "claimed",
          runner: null,
          claimed_by: "dispatcher",
          claimed: "2026-01-02T10:00:00Z",
          started: null,
          ended: null,
        },
      }),
      makeCard({
        id: "task-0003",
        lane: "implement",
        title: "Blocked card",
        depends_on: ["task-0001"],
      }),
      makeCard({
        id: "task-0004",
        lane: "approve",
        title: "Open question card",
        open_questions: ["c1"],
      }),
      makeCard({
        id: "task-0005",
        lane: "implement",
        title: "Failed run card",
        run: {
          id: "r3",
          state: "failed",
          runner: "worker-2",
          claimed_by: "dispatcher",
          claimed: "2026-01-02T09:00:00Z",
          started: "2026-01-02T09:00:05Z",
          ended: "2026-01-02T09:01:00Z",
        },
      }),
      makeCard({
        id: "task-0006",
        lane: "needs-input",
        title: "Needs input run card",
        run: {
          id: "r4",
          state: "needs-input",
          runner: "worker-2",
          claimed_by: "dispatcher",
          claimed: "2026-01-02T09:00:00Z",
          started: "2026-01-02T09:00:05Z",
          ended: "2026-01-02T09:01:00Z",
        },
      }),
      makeCard({
        id: "task-0007",
        lane: "inbox",
        title: "Done dependency does not block",
        depends_on: ["task-0008"],
      }),
      makeCard({
        id: "task-0008",
        lane: "archive",
        title: "Completed dep",
      }),
    ]);

    const runningBtn = screen.getByRole("button", { name: "Running" });
    const blockedBtn = screen.getByRole("button", { name: "Blocked" });
    const attentionBtn = screen.getByRole("button", { name: "Needs attention" });

    await user.click(runningBtn);
    expect(runningBtn.getAttribute("aria-pressed")).toBe("true");
    expect(cardIds()).toEqual(["task-0001", "task-0002"]);
    expect(screen.getByText("Showing 2 of 8")).toBeTruthy();

    await user.click(runningBtn);
    await user.click(blockedBtn);
    expect(blockedBtn.getAttribute("aria-pressed")).toBe("true");
    expect(cardIds()).toEqual(["task-0003"]);
    expect(laneCount("Implement")).toBe("1");

    await user.click(blockedBtn);
    await user.click(attentionBtn);
    expect(attentionBtn.getAttribute("aria-pressed")).toBe("true");
    expect(cardIds()).toEqual(["task-0004", "task-0005", "task-0006"]);
    expect(screen.getByText("Showing 3 of 8")).toBeTruthy();

    await user.click(screen.getByRole("button", { name: "Clear filters" }));
    expect(runningBtn.getAttribute("aria-pressed")).toBe("false");
    expect(blockedBtn.getAttribute("aria-pressed")).toBe("false");
    expect(attentionBtn.getAttribute("aria-pressed")).toBe("false");
    expect(laneCount("Implement")).toBe("3");
  });

  test("Repo dropdown lists distinct repos and filters cleanly while keeping card clicks working", async () => {
    const { user } = await openBoard([
      makeCard({ id: "task-0001", lane: "inbox", title: "Alpha task", repo: "acme/frontend" }),
      makeCard({ id: "task-0002", lane: "propose", title: "Beta task", repo: "acme/backend" }),
      makeCard({ id: "task-0003", lane: "inbox", title: "No repo task", repo: null }),
    ]);

    const select = screen.getByLabelText<HTMLSelectElement>("Filter by repo");
    const options = Array.from(select.options).map((opt) => opt.value);
    expect(options).toEqual(["", "acme/backend", "acme/frontend"]);

    await user.selectOptions(select, "acme/frontend");
    expect(cardIds()).toEqual(["task-0001"]);
    expect(within(lane("Propose")).getByText("No matching cards")).toBeTruthy();

    // Clicking the visible filtered card still opens its panel seamlessly.
    await user.click(within(lane("Inbox")).getByRole("listitem", { name: /^task-0001/ }));
    await settle(6);
    expect(screen.getByRole("dialog", { name: /^task-0001/ })).toBeTruthy();
  });

  test("/ focuses the search input when not in an input or dialog, and Escape clears then blurs", async () => {
    const { user } = await openBoard([
      makeCard({ id: "task-0001", lane: "inbox", title: "First card" }),
      makeCard({ id: "task-0002", lane: "inbox", title: "Second card" }),
    ]);

    const input = searchBox();
    expect(document.activeElement).not.toBe(input);

    await user.keyboard("/");
    expect(document.activeElement).toBe(input);

    await user.keyboard("First");
    expect(input.value).toBe("First");
    expect(cardIds()).toEqual(["task-0001"]);

    // Escape clears query while keeping focus, then a second Escape blurs.
    await user.keyboard("{Escape}");
    expect(input.value).toBe("");
    expect(cardIds()).toEqual(["task-0001", "task-0002"]);
    expect(document.activeElement).toBe(input);

    await user.keyboard("{Escape}");
    expect(document.activeElement).not.toBe(input);

    // `/` does not steal focus while typing in the New card composer.
    await user.click(screen.getByRole("button", { name: /New card/ }));
    const titleInput = screen.getByLabelText("Title");
    await user.type(titleInput, "a/b");
    expect(document.activeElement).toBe(titleInput);
    expect((titleInput as HTMLInputElement).value).toBe("a/b");
    expect(input.value).toBe("");
  });

  test("Needs attention chip also matches cards with eta_status stuck", async () => {
    const { user } = await openBoard([
      makeCard({
        id: "task-0001",
        lane: "implement",
        title: "Stuck agent card",
        eta_status: "stuck",
        eta_note: "No activity for 6m",
      }),
      makeCard({
        id: "task-0002",
        lane: "implement",
        title: "On-track card",
        eta: "2026-11-29T15:00:00Z",
        eta_status: "on-track",
      }),
      makeCard({
        id: "task-0003",
        lane: "implement",
        title: "Delayed card",
        eta: "2026-11-29T15:00:00Z",
        eta_status: "delayed",
      }),
      makeCard({
        id: "task-0004",
        lane: "propose",
        title: "Open question card",
        open_questions: ["q1"],
      }),
    ]);

    const attentionBtn = screen.getByRole("button", { name: "Needs attention" });
    await user.click(attentionBtn);
    // `propose` (task-0004) appears before `implement` (task-0001) in lane order.
    expect(cardIds()).toEqual(["task-0004", "task-0001"]);
    expect(screen.getByText("Showing 2 of 4")).toBeTruthy();
  });
});
