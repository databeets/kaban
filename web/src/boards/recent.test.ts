import { describe, expect, test } from "vitest";
import { MAX_SHOWN, defaultBoard, parseRecent, pushRecent, shownBoards } from "./recent";

// MAX_SHOWN + 1 boards in alphabetical key order so overflow, eviction, and backfill are exercised.
const all = ["alpha", "bravo", "charlie", "delta", "echo", "foxtrot", "golf", "hotel", "india"];

describe("Boards in the top bar", () => {
  test("current and recent boards are shown, in key order", () => {
    expect(all).toHaveLength(MAX_SHOWN + 1);
    expect(
      shownBoards(
        all,
        ["india", "alpha", "hotel", "charlie", "golf", "delta", "foxtrot", "echo"],
        "india",
      ),
    ).toEqual(["alpha", "charlie", "delta", "echo", "foxtrot", "golf", "hotel", "india"]);
  });

  test("a fresh browser fills up by key", () => {
    const shuffled = [
      "india",
      "delta",
      "golf",
      "bravo",
      "alpha",
      "hotel",
      "foxtrot",
      "charlie",
      "echo",
    ];
    expect(shownBoards(shuffled, ["india"], "india")).toEqual([
      "alpha",
      "bravo",
      "charlie",
      "delta",
      "echo",
      "foxtrot",
      "golf",
      "india",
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
    // alpha was opened less recently than bravo..hotel; the user is on hotel and chooses india.
    const recent = pushRecent(
      ["hotel", "golf", "foxtrot", "echo", "delta", "charlie", "bravo", "alpha"],
      "india",
    );
    expect(shownBoards(all, recent, "india")).toEqual([
      "bravo",
      "charlie",
      "delta",
      "echo",
      "foxtrot",
      "golf",
      "hotel",
      "india",
    ]);
  });
});

describe("Shown board no longer exists", () => {
  test("a vanished board is dropped and its place filled by key", () => {
    // bravo vanished from a 10-board set; delta precedes juliet by key so delta fills the slot.
    const remaining = [
      "alpha",
      "charlie",
      "delta",
      "echo",
      "foxtrot",
      "golf",
      "hotel",
      "india",
      "juliet",
    ];
    expect(
      shownBoards(
        remaining,
        ["alpha", "bravo", "charlie", "echo", "foxtrot", "golf", "hotel", "india"],
        "alpha",
      ),
    ).toEqual(["alpha", "charlie", "delta", "echo", "foxtrot", "golf", "hotel", "india"]);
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
