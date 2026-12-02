import { fireEvent, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, test } from "vitest";
import { iso, makeCard } from "../test/factory";
import { FakeServer, board, renderApp, settle } from "../test/harness";
import { defaultWorkflow } from "../workflow/fixtures";
import { applyScheduleDrag, buildTimelineHierarchy } from "./timelineModel";

const TODAY_MS = new Date(2026, 11, 10, 12, 0, 0).getTime(); // 2026-12-10 local

afterEach(() => {
  window.localStorage.clear();
  window.history.replaceState(null, "", "/");
});

describe("timelineModel", () => {
  test("groups scheduled parent/child cards, aggregates missing parent span, and separates unscheduled", () => {
    const epic = makeCard({
      id: "task-0001",
      title: "Platform rollout",
      lane: "propose",
      start_date: null,
      due_date: null,
    });
    const m1 = makeCard({
      id: "task-0002",
      title: "Schema v4",
      lane: "implement",
      parent_id: "task-0001",
      start_date: "2026-12-01",
      due_date: "2026-12-05",
    });
    const m2 = makeCard({
      id: "task-0003",
      title: "Launch milestone",
      lane: "approve",
      parent_id: "task-0001",
      start_date: null,
      due_date: "2026-12-15",
    });
    const solo = makeCard({
      id: "task-0004",
      title: "Standalone item",
      lane: "inbox",
      start_date: "2026-12-08",
      due_date: "2026-12-12",
    });
    const unsched = makeCard({
      id: "task-0005",
      title: "Backlog idea",
      lane: "inbox",
    });

    const expanded = buildTimelineHierarchy(
      [epic, m1, m2, solo, unsched],
      defaultWorkflow,
      new Set(),
      TODAY_MS,
    );
    expect(expanded.rows.map((r) => [r.card.id, r.depth])).toEqual([
      ["task-0001", 0],
      ["task-0002", 1],
      ["task-0003", 1],
      ["task-0004", 0],
    ]);
    const epicRow = expanded.rows[0];
    expect(epicRow?.isAggregated).toBe(true);
    expect(epicRow?.startIso).toBe("2026-12-01");
    expect(epicRow?.dueIso).toBe("2026-12-15");
    expect(expanded.rows[1]?.isOverdue).toBe(true);
    expect(expanded.rows[2]?.isMilestone).toBe(true);
    expect(expanded.unscheduled.map((c) => c.id)).toEqual(["task-0005"]);

    const collapsed = buildTimelineHierarchy(
      [epic, m1, m2, solo, unsched],
      defaultWorkflow,
      new Set(["task-0001"]),
      TODAY_MS,
    );
    expect(collapsed.rows.map((r) => r.card.id)).toEqual(["task-0001", "task-0004"]);
  });

  test("applyScheduleDrag shifts whole ranges and resizes edges without inverting dates", () => {
    expect(
      applyScheduleDrag({
        startDate: "2026-12-05",
        dueDate: "2026-12-10",
        mode: "move",
        deltaDays: 3,
      }),
    ).toEqual({ start_date: "2026-12-08", due_date: "2026-12-13" });

    expect(
      applyScheduleDrag({
        startDate: null,
        dueDate: "2026-12-10",
        mode: "move",
        deltaDays: -2,
      }),
    ).toEqual({ start_date: null, due_date: "2026-12-08" });

    expect(
      applyScheduleDrag({
        startDate: "2026-12-05",
        dueDate: "2026-12-10",
        mode: "start",
        deltaDays: 12,
      }),
    ).toEqual({ start_date: "2026-12-10", due_date: "2026-12-10" });

    expect(
      applyScheduleDrag({
        startDate: "2026-12-05",
        dueDate: "2026-12-10",
        mode: "end",
        deltaDays: -12,
      }),
    ).toEqual({ start_date: "2026-12-05", due_date: "2026-12-05" });

    // Resizing the start edge of a due-only milestone creates a span backward.
    expect(
      applyScheduleDrag({
        startDate: null,
        dueDate: "2026-12-10",
        mode: "start",
        deltaDays: -4,
      }),
    ).toEqual({ start_date: "2026-12-06", due_date: "2026-12-10" });
  });
});

describe("Board and Timeline integration", () => {
  function isoDaysFromNow(days: number): string {
    const d = new Date();
    d.setDate(d.getDate() + days);
    const two = (n: number) => String(n).padStart(2, "0");
    return `${String(d.getFullYear())}-${two(d.getMonth() + 1)}-${two(d.getDate())}`;
  }

  test("renders date pills on Board tiles and opens Subtasks / Parent options in CardPanel", async () => {
    const parent = makeCard({
      id: "task-0001",
      title: "Parent Epic",
      lane: "propose",
      start_date: isoDaysFromNow(-5),
      due_date: isoDaysFromNow(5),
    });
    const child = makeCard({
      id: "task-0002",
      title: "Overdue Milestone",
      lane: "implement",
      parent_id: "task-0001",
      due_date: isoDaysFromNow(-2),
    });
    const doneLate = makeCard({
      id: "task-0003",
      title: "Finished Past Due",
      lane: "archive",
      due_date: isoDaysFromNow(-4),
      updated: iso(0),
    });
    const server = new FakeServer([board("alpha")], [parent, child, doneLate]);
    const user = userEvent.setup();
    await renderApp(server, { path: "/boards/alpha" });

    const childTile = screen.getByRole("listitem", { name: /^task-0002/ });
    const overdueBadge = childTile.querySelector<HTMLElement>("[data-date-tone='overdue']");
    expect(overdueBadge).not.toBeNull();
    expect(overdueBadge?.textContent).toContain("Overdue");

    await user.click(screen.getByRole("button", { name: /Open Archive/ }));
    const doneTile = screen.getByRole("listitem", { name: /^task-0003/ });
    expect(doneTile.querySelector("[data-date-tone='overdue']")).toBeNull();
    expect(doneTile.querySelector("[data-date-tone='scheduled']")).not.toBeNull();

    // Open Parent card panel: shows Subtasks section, excludes descendant task-0002 from Parent select.
    await user.click(
      within(screen.getByRole("listitem", { name: /^task-0001/ })).getByText("Parent Epic"),
    );
    await settle(6);

    const dialog = screen.getByRole("dialog", { name: /^task-0001/ });
    const parentSelect = within(dialog).getByLabelText<HTMLSelectElement>("Parent");
    const parentValues = Array.from(parentSelect.options).map((o) => o.value);
    expect(parentValues).not.toContain("task-0001");
    expect(parentValues).not.toContain("task-0002");
    expect(parentValues).toContain("task-0003");

    const subtasksList = within(dialog).getByRole("list", { name: "Subtasks of task-0001" });
    const childBtn = within(subtasksList).getByRole("button", { name: /Overdue Milestone/ });
    await user.click(childBtn);
    await settle(6);

    const childDialog = screen.getByRole("dialog", { name: /^task-0002/ });
    expect(within(childDialog).getByLabelText<HTMLSelectElement>("Parent").value).toBe("task-0001");
  });

  test("toggles Board | Timeline, persists per board, filters, collapses parents & unscheduled, and drags bars", async () => {
    const start = isoDaysFromNow(0);
    const due = isoDaysFromNow(3);
    const parent = makeCard({
      id: "task-0001",
      title: "Alpha Epic",
      lane: "propose",
      repo: "acme/core",
    });
    const child = makeCard({
      id: "task-0002",
      title: "Child Delivery",
      lane: "implement",
      parent_id: "task-0001",
      repo: "acme/core",
      start_date: start,
      due_date: due,
    });
    const unscheduled = makeCard({
      id: "task-0003",
      title: "Needs Scheduling",
      lane: "inbox",
      repo: "acme/web",
    });
    const server = new FakeServer([board("alpha")], [parent, child, unscheduled]);
    const user = userEvent.setup();
    await renderApp(server, { path: "/boards/alpha" });

    const timelineBtn = screen.getByRole("button", { name: "Timeline" });
    await user.click(timelineBtn);

    expect(timelineBtn.getAttribute("aria-pressed")).toBe("true");
    expect(window.location.hash).toBe("#timeline");
    expect(window.localStorage.getItem("kaban.boardView.alpha")).toBe("timeline");
    expect(screen.getByRole("main", { name: "alpha timeline" })).toBeTruthy();

    // Parent aggregated bar & child bar both rendered; Today highlight present.
    expect(
      document.querySelector("[data-timeline-bar='task-0001'][data-aggregated='true']"),
    ).not.toBeNull();
    const childBar = document.querySelector<HTMLElement>("[data-timeline-bar='task-0002']");
    expect(childBar).not.toBeNull();
    expect(document.querySelector("[data-today-line]")).not.toBeNull();

    // Collapse parent row hides child row.
    await user.click(screen.getByRole("button", { name: "Collapse task-0001" }));
    expect(document.querySelector("[data-timeline-bar='task-0002']")).toBeNull();
    await user.click(screen.getByRole("button", { name: "Expand task-0001" }));
    expect(document.querySelector("[data-timeline-bar='task-0002']")).not.toBeNull();

    // Switch zoom to Month & back to Week.
    const monthBtn = screen.getByRole("button", { name: "Month" });
    await user.click(monthBtn);
    expect(monthBtn.getAttribute("aria-pressed")).toBe("true");
    await user.click(screen.getByRole("button", { name: "Week" }));

    // Drag bar button +40px (+1 day in Week zoom) to shift schedule and verify PATCH.
    const activeChildBar = document.querySelector<HTMLElement>("[data-timeline-bar='task-0002']");
    expect(activeChildBar).not.toBeNull();
    const childBtn = activeChildBar?.querySelector("button.tl-bar-btn") as HTMLButtonElement;
    fireEvent.pointerDown(childBtn, { button: 0, clientX: 100 });
    fireEvent.pointerMove(window, { clientX: 140 });
    fireEvent.pointerUp(window, { clientX: 140 });
    await settle(6);

    const patches = server.callsOf("editCard");
    expect(patches.length).toBeGreaterThanOrEqual(1);
    expect(patches.at(-1)?.id).toBe("task-0002");
    expect(patches.at(-1)?.body).toMatchObject({
      start_date: isoDaysFromNow(1),
      due_date: isoDaysFromNow(4),
    });

    // Unscheduled section lists task-0003 and Schedule opens CardPanel.
    const unscheduledSection = screen.getByRole("region", { name: "Unscheduled cards" });
    expect(within(unscheduledSection).getByText("Needs Scheduling")).toBeTruthy();
    await user.click(within(unscheduledSection).getByRole("button", { name: "Schedule" }));
    await settle(6);
    expect(screen.getByRole("dialog", { name: /^task-0003/ })).toBeTruthy();

    // Filter bar search applies directly to Timeline rows & Unscheduled list.
    await user.type(screen.getByRole("searchbox", { name: "Search cards" }), "Scheduling");
    expect(document.querySelector("[data-timeline-bar='task-0002']")).toBeNull();
    expect(document.querySelector("[data-unscheduled-card='task-0003']")).not.toBeNull();
  });
});
