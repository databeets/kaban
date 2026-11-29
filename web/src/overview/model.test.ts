import { expect, test } from "vitest";
import type { Overview } from "../api/types";
import { makeCard } from "../test/factory";
import { notYetShown } from "./model";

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
