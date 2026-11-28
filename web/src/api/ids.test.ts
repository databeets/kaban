import { expect, test } from "vitest";
import { cardNumber, sortedIds } from "./ids";

test("ids sort by number, not as text", () => {
  expect(sortedIds(["task-10000", "task-0010", "task-0002"])).toEqual([
    "task-0002",
    "task-0010",
    "task-10000",
  ]);
});

test("another four-letter prefix sorts by its number too", () => {
  expect(sortedIds(["task-0003", "zzzz-0002", "aaaa-0010"])).toEqual([
    "zzzz-0002",
    "task-0003",
    "aaaa-0010",
  ]);
  expect(cardNumber("zzzz-0002")).toBe(2);
});
