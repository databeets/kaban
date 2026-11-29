import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test } from "vitest";
import type { Run } from "../api/types";
import { makeCard } from "../test/factory";
import { FakeServer, board, renderApp, settle } from "../test/harness";

const A = "task-0001";
const B = "task-0002";

const dialog = () => screen.getByRole("dialog", { name: /^task-/ });
const runsRegion = () => within(dialog()).getByRole("region", { name: /^Runs/ });

function makeRun(overrides: Partial<Run> & { id: string }): Run {
  return {
    board: "alpha",
    card: A,
    lane: "implement",
    lane_revision: 2,
    state: "done",
    skill: "implement-change",
    runner: "coder-1",
    claimed_by: "dispatcher",
    reporter: "coder-1",
    claimed: "2026-01-02T10:00:00Z",
    started: "2026-01-02T10:00:10Z",
    ended: "2026-01-02T10:03:25Z",
    end_reason: "reported",
    ended_by: "coder-1",
    cost_usd: 0.42,
    question: null,
    note: null,
    ...overrides,
  };
}

describe("runs inside the card panel", () => {
  test("displays run history newest first with state, runner, lane, cost_usd, duration, end_reason and Markdown note", async () => {
    const server = new FakeServer([board("alpha")], [makeCard({ id: A, lane: "verify" })]);
    server.runs[A] = [
      makeRun({
        id: "r2",
        lane: "implement",
        state: "done",
        runner: "coder-1",
        cost_usd: 0.42,
        end_reason: "reported",
        note: "Implemented feature.\n- Tests pass\n- See [PR](https://example.com/pr/12)",
      }),
      makeRun({
        id: "r1",
        lane: "propose",
        state: "failed",
        runner: "planner-1",
        cost_usd: 0.0025,
        started: "2026-01-02T09:00:00Z",
        ended: "2026-01-02T09:00:45Z",
        end_reason: "card-moved",
        note: "Blocked on [bad](javascript:alert(1))",
      }),
    ];

    await renderApp(server, { path: `/boards/alpha/cards/${A}` });
    await settle(8);

    expect(server.callsOf("listRuns")).toEqual([{ kind: "listRuns", board: "alpha", id: A }]);
    const list = within(runsRegion()).getByRole("list", { name: `Runs on ${A}` });
    const items = within(list)
      .getAllByRole("listitem")
      .filter((item) => item.hasAttribute("data-run"));
    expect(items).toHaveLength(2);

    const first = items[0] as HTMLElement;
    expect(first.getAttribute("data-run")).toBe("r2");
    expect(first.getAttribute("data-run-state")).toBe("done");
    expect(first.textContent).toContain("Done");
    expect(first.textContent).toContain("coder-1");
    expect(first.textContent).toContain("Implement");
    expect(first.textContent).toContain("$0.42");
    expect(first.textContent).toContain("3m 15s");
    expect(first.textContent).toContain("reported");
    const link = within(first).getByRole("link", { name: "PR" });
    expect(link.getAttribute("href")).toBe("https://example.com/pr/12");
    expect(link.getAttribute("target")).toBe("_blank");
    expect(link.getAttribute("rel")).toBe("noopener noreferrer");

    const second = items[1] as HTMLElement;
    expect(second.getAttribute("data-run")).toBe("r1");
    expect(second.getAttribute("data-run-state")).toBe("failed");
    expect(second.textContent).toContain("Failed");
    expect(second.textContent).toContain("planner-1");
    expect(second.textContent).toContain("Propose");
    expect(second.textContent).toContain("$0.0025");
    expect(second.textContent).toContain("45s");
    expect(second.textContent).toContain("card-moved");
    expect(within(second).queryByRole("link")).toBeNull();
  });

  test("refreshes runs when a matching run.changed SSE event arrives, and ignores other cards", async () => {
    const server = new FakeServer(
      [board("alpha")],
      [makeCard({ id: A, lane: "implement" }), makeCard({ id: B, lane: "implement" })],
    );
    const page = await renderApp(server, { path: `/boards/alpha/cards/${A}` });
    await settle(8);
    expect(runsRegion().textContent).toContain("No runs yet");
    expect(server.count("listRuns")).toBe(1);

    // Event for another card does not re-fetch.
    await page.deliver(
      server.runElsewhere(B, {
        id: "r1",
        state: "running",
        runner: "other",
        claimed_by: "dispatcher",
        claimed: "2026-01-02T10:00:00Z",
        started: "2026-01-02T10:00:05Z",
        ended: null,
      }),
    );
    expect(server.count("listRuns")).toBe(1);

    // Event for this card refreshes RunsSection.
    server.runs[A] = [
      makeRun({
        id: "r1",
        state: "running",
        runner: "worker-7",
        ended: null,
        end_reason: null,
        ended_by: null,
        cost_usd: null,
        note: null,
      }),
    ];
    await page.deliver(
      server.runElsewhere(A, {
        id: "r1",
        state: "running",
        runner: "worker-7",
        claimed_by: "dispatcher",
        claimed: "2026-01-02T10:00:00Z",
        started: "2026-01-02T10:00:10Z",
        ended: null,
      }),
    );
    await settle(8);
    expect(server.count("listRuns")).toBe(2);
    expect(runsRegion().textContent).toContain("Running");
    expect(runsRegion().textContent).toContain("worker-7");
  });

  test("a failed runs read shows an alert and Retry runs without hiding card fields", async () => {
    const server = new FakeServer([board("alpha")], [makeCard({ id: A, title: "Still readable" })]);
    server.runs[A] = [makeRun({ id: "r1", state: "done", cost_usd: 1.25 })];
    server.failNext("listRuns", { ok: false, kind: "unreachable" });

    const user = userEvent.setup();
    await renderApp(server, { path: `/boards/alpha/cards/${A}` });
    await settle(8);

    expect(within(dialog()).getByLabelText<HTMLInputElement>("Title").value).toBe("Still readable");
    expect(runsRegion().textContent).toContain("Could not reach the Kaban server");
    await user.click(within(runsRegion()).getByRole("button", { name: "Retry runs" }));
    await settle(8);
    expect(server.count("listRuns")).toBe(2);
    expect(runsRegion().textContent).toContain("$1.25");
  });
});

describe("body Markdown preview and clickable source links in PanelFields", () => {
  test("Preview toggles Markdown rendering of Text while Edit keeps unsaved edits intact", async () => {
    const server = new FakeServer([board("alpha")], [makeCard({ id: A })]);
    server.bodies[A] = "## Plan\n- Check **safety** and [docs](https://example.com)";
    const user = userEvent.setup();
    await renderApp(server, { path: `/boards/alpha/cards/${A}` });
    await settle(8);

    // Defaults to editable textarea on open.
    const textarea = within(dialog()).getByLabelText<HTMLTextAreaElement>("Text");
    expect(textarea.value).toContain("## Plan");

    await user.click(within(dialog()).getByRole("button", { name: "Preview" }));
    const preview = within(dialog()).getByLabelText("Text preview");
    expect(within(preview).getByRole("heading", { name: "Plan" })).toBeTruthy();
    expect(preview.querySelector("strong")?.textContent).toBe("safety");
    const link = within(preview).getByRole("link", { name: "docs" });
    expect(link.getAttribute("href")).toBe("https://example.com/");
    expect(link.getAttribute("target")).toBe("_blank");
    expect(link.getAttribute("rel")).toBe("noopener noreferrer");

    await user.click(within(dialog()).getByRole("button", { name: "Edit" }));
    expect(within(dialog()).getByLabelText<HTMLTextAreaElement>("Text").value).toContain("## Plan");
  });

  test("Open source link appears for http(s) URLs and never for non-URLs or javascript:", async () => {
    const server = new FakeServer(
      [board("alpha")],
      [makeCard({ id: A, source: "https://example.com/issue/42" })],
    );
    const user = userEvent.setup();
    await renderApp(server, { path: `/boards/alpha/cards/${A}` });
    await settle(8);

    const openLink = within(dialog()).getByRole("link", { name: "Open source" });
    expect(openLink.getAttribute("href")).toBe("https://example.com/issue/42");
    expect(openLink.getAttribute("target")).toBe("_blank");
    expect(openLink.getAttribute("rel")).toBe("noopener noreferrer");

    const sourceInput = within(dialog()).getByLabelText("Source");
    await user.clear(sourceInput);
    await user.type(sourceInput, "javascript:alert(1)");
    expect(within(dialog()).queryByRole("link", { name: "Open source" })).toBeNull();
  });
});
