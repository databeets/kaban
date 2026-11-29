import { expect, test } from "vitest";
import type { Overview } from "../api/types";
import { makeCard } from "../test/factory";
import { focusAfterRemoval, notYetShown, reasonText } from "./model";

const answer = (revision: number, lane = "approve"): Overview => ({
  at: "2026-01-01T00:00:00Z",
  last_event: null,
  groups: [
    {
      group: "waiting-on-me",
      count: 1,
      entries: [
        {
          card: makeCard({ id: "task-0001", board: "build", lane, revision }),
          board_name: "Build",
          lane_name: "Approve",
          lane_entered: "2026-01-01T00:00:00Z",
          reasons: [],
        },
      ],
    },
  ],
});

test("a decision stays until an answer shows its card at another revision or lane, or gone", () => {
  const decided = { "build/task-0001": { revision: 3, lane: "approve" } };
  expect(notYetShown(decided, answer(3))).toEqual(decided);
  expect(notYetShown(decided, answer(4))).toEqual({});
  expect(notYetShown(decided, answer(3, "implement"))).toEqual({});
  expect(notYetShown(decided, { ...answer(3), groups: [] })).toEqual({});
});

test("the focus goes to the next entry still there, else the previous, else the heading", () => {
  const list = (...ids: string[]): Overview => ({
    at: "2026-01-01T00:00:00Z",
    last_event: null,
    groups: [
      {
        group: "waiting-on-me",
        count: ids.length,
        entries: ids.map((id) => ({
          card: makeCard({ id, board: "build", lane: "approve" }),
          board_name: "Build",
          lane_name: "Approve",
          lane_entered: "2026-01-01T00:00:00Z",
          reasons: [],
        })),
      },
    ],
  });
  const before = list("task-0001", "task-0002", "task-0003");
  const target = (after: Overview, key: string) =>
    focusAfterRemoval(before, after, "waiting-on-me", key);
  expect(target(list("task-0002", "task-0003"), "build/task-0001")).toEqual({
    kind: "entry",
    group: "waiting-on-me",
    key: "build/task-0002",
  });
  expect(target(list("task-0001"), "build/task-0002")).toEqual({
    kind: "entry",
    group: "waiting-on-me",
    key: "build/task-0001",
  });
  expect(target(list(), "build/task-0003")).toEqual({ kind: "heading", group: "waiting-on-me" });
});

test("reasonText names every stuck reason in plain words", () => {
  expect(reasonText("run-failed", "Implement")).toBe("Run failed");
  expect(reasonText("run-stalled", "Implement")).toBe("Run stalled");
  expect(reasonText("run-aged", "Implement")).toBe("Run open too long");
  expect(reasonText("outcome-not-moved", "Implement")).toBe("Waiting to be moved");
  expect(reasonText("lane-aged", "Approve")).toBe("In Approve too long");
});
