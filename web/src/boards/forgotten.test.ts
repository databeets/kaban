import { describe, expect, test } from "vitest";
import { NOTHING_FORGOTTEN, forget, isStale, liveBoards } from "./forgotten";

const boards = [{ key: "alpha" }, { key: "beta" }];

describe("the board list", () => {
  test("a read started before the deletion does not bring the board back", () => {
    const started = NOTHING_FORGOTTEN.step;
    const after = forget(NOTHING_FORGOTTEN, "beta");
    expect(liveBoards(after, boards, started)).toEqual([{ key: "alpha" }]);
  });

  test("a read started after the deletion lists a board made again with the key", () => {
    const after = forget(NOTHING_FORGOTTEN, "beta");
    expect(liveBoards(after, boards, after.step)).toEqual(boards);
  });

  test("a second deletion of the same key counts from its own step", () => {
    const once = forget(NOTHING_FORGOTTEN, "beta");
    const readBetween = once.step;
    const twice = forget(once, "beta");
    expect(liveBoards(twice, boards, readBetween)).toEqual([{ key: "alpha" }]);
    expect(liveBoards(twice, boards, twice.step)).toEqual(boards);
  });
});

describe("a board's cards", () => {
  test("a read started before the deletion is stale", () => {
    const started = NOTHING_FORGOTTEN.step;
    const after = forget(NOTHING_FORGOTTEN, "beta");
    expect(isStale(after, "beta", started)).toBe(true);
    expect(isStale(after, "alpha", started)).toBe(false);
  });

  test("a read started after the deletion is not", () => {
    const after = forget(NOTHING_FORGOTTEN, "beta");
    expect(isStale(after, "beta", after.step)).toBe(false);
  });
});
