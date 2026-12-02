import { describe, expect, test } from "vitest";
import { makeCard } from "../test/factory";
import {
  addDaysIsoDate,
  descendantIdsOf,
  formatIsoDate,
  parseIsoDate,
  scheduleMarker,
  todayIsoDate,
} from "./schedule";

describe("calendar date helpers", () => {
  test("parses strict YYYY-MM-DD dates and rejects invalid calendar dates", () => {
    const day = parseIsoDate("2026-12-01");
    expect(day).not.toBeNull();
    expect(formatIsoDate(day as number)).toBe("2026-12-01");
    expect(addDaysIsoDate("2026-12-01", 5)).toBe("2026-12-06");
    expect(addDaysIsoDate("2026-12-01", -1)).toBe("2026-11-30");

    for (const bad of [
      null,
      undefined,
      "",
      "2026-02-30",
      "20261201",
      "2026-12-1",
      "2026-12-01T00:00:00Z",
    ]) {
      expect(parseIsoDate(bad)).toBeNull();
    }
  });
});

describe("scheduleMarker", () => {
  const now = new Date(2026, 11, 10, 12, 0, 0).getTime(); // 2026-12-10 local

  test("returns overdue, due-soon, and neutral tones by lane kind and due distance", () => {
    expect(todayIsoDate(now)).toBe("2026-12-10");

    expect(scheduleMarker({ start_date: null, due_date: null }, "queue", now)).toBeNull();

    const overdue = scheduleMarker(
      { start_date: "2026-12-01", due_date: "2026-12-09" },
      "agent",
      now,
    );
    expect(overdue?.tone).toBe("overdue");
    expect(overdue?.label).toBe("Overdue · Dec 9");

    const donePast = scheduleMarker(
      { start_date: "2026-12-01", due_date: "2026-12-09" },
      "done",
      now,
    );
    expect(donePast?.tone).toBe("scheduled");

    const dueToday = scheduleMarker({ start_date: null, due_date: "2026-12-10" }, "gate", now);
    expect(dueToday?.tone).toBe("due-soon");
    expect(dueToday?.label).toBe("Due today");

    const dueThreeDays = scheduleMarker(
      { start_date: null, due_date: "2026-12-13" },
      "waiting",
      now,
    );
    expect(dueThreeDays?.tone).toBe("due-soon");

    const later = scheduleMarker({ start_date: null, due_date: "2026-12-14" }, "queue", now);
    expect(later?.tone).toBe("scheduled");

    const startOnly = scheduleMarker({ start_date: "2026-12-20", due_date: null }, "queue", now);
    expect(startOnly?.tone).toBe("scheduled");
    expect(startOnly?.label).toBe("Starts Dec 20");
  });
});

describe("descendantIdsOf", () => {
  test("collects descendants transitively and tolerates cycles without looping", () => {
    const cards = [
      makeCard({ id: "task-0001", parent_id: "task-0003" }),
      makeCard({ id: "task-0002", parent_id: "task-0001" }),
      makeCard({ id: "task-0003", parent_id: "task-0002" }),
      makeCard({ id: "task-0004", parent_id: null }),
    ];
    expect(descendantIdsOf(cards, "task-0001")).toEqual(new Set(["task-0002", "task-0003"]));
    expect(descendantIdsOf(cards, "task-0004")).toEqual(new Set());
  });
});
