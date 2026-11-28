import { describe, expect, test } from "vitest";
import { defaultBoard, parseRecent, pushRecent, shownBoards } from "./recent";

const all = ["alpha", "beta", "gamma", "delta"];

describe("Boards in the top bar", () => {
  test("current and recent boards are shown, in key order", () => {
    expect(shownBoards(all, ["delta", "alpha", "gamma"], "delta")).toEqual([
      "alpha",
      "delta",
      "gamma",
    ]);
  });

  test("a fresh browser fills up by key", () => {
    expect(shownBoards(["delta", "beta", "alpha", "gamma"], ["gamma"], "gamma")).toEqual([
      "alpha",
      "beta",
      "gamma",
    ]);
  });

  test("only one board", () => {
    expect(shownBoards(["alpha"], ["alpha"], "alpha")).toEqual(["alpha"]);
  });

  test("no boards", () => {
    expect(shownBoards([], [], null)).toEqual([]);
  });

  test("an unknown current board is not shown", () => {
    expect(shownBoards(["alpha"], [], "nosuch")).toEqual(["alpha"]);
  });
});

describe("More boards", () => {
  test("choosing from More promotes the board in place of the least recent", () => {
    // alpha was opened less recently than beta; the user is on gamma and chooses delta.
    const recent = pushRecent(["gamma", "beta", "alpha"], "delta");
    expect(shownBoards(all, recent, "delta")).toEqual(["beta", "delta", "gamma"]);
  });
});

describe("Shown board no longer exists", () => {
  test("a vanished board is dropped and its place filled by key", () => {
    const remaining = ["alpha", "gamma", "delta"];
    expect(shownBoards(remaining, ["alpha", "beta", "gamma"], "alpha")).toEqual([
      "alpha",
      "delta",
      "gamma",
    ]);
  });
});

describe("the recency list", () => {
  test("is trimmed to 20 keys, most recent first, without repeats", () => {
    let recent: string[] = [];
    for (let index = 0; index < 25; index += 1) recent = pushRecent(recent, `b${String(index)}`);
    expect(recent).toHaveLength(20);
    expect(recent[0]).toBe("b24");
    expect(pushRecent(recent, "b10")[0]).toBe("b10");
    expect(pushRecent(recent, "b10").filter((key) => key === "b10")).toHaveLength(1);
  });

  test("a stored list is parsed defensively", () => {
    expect(parseRecent(null)).toEqual([]);
    expect(parseRecent("not json")).toEqual([]);
    expect(parseRecent('{"a":1}')).toEqual([]);
    expect(parseRecent('["a", 3, "b"]')).toEqual(["a", "b"]);
  });

  test("the default board is the last one shown that exists, else the first by key", () => {
    expect(defaultBoard(["beta", "alpha"], [])).toBe("alpha");
    expect(defaultBoard(["alpha", "beta"], ["gone", "beta"])).toBe("beta");
    expect(defaultBoard([], ["beta"])).toBeNull();
  });
});
