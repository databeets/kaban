import { describe, expect, test } from "vitest";
import { makeCard, makeEvent } from "../test/factory";
import type { WaitingIndex } from "./waiting";
import { applyEvent, keepBoards, readAll, replaceBoard, waitingCount } from "./waiting";

const beta = [
  makeCard({ id: "task-0001", board: "beta", lane: "approve" }),
  makeCard({ id: "task-0002", board: "beta", lane: "verify" }),
  makeCard({ id: "task-0003", board: "beta", lane: "needs-input" }),
  makeCard({ id: "task-0004", board: "beta", lane: "inbox" }),
];

describe("the waiting index", () => {
  test("counts the cards in the three waiting lanes", () => {
    expect(waitingCount(replaceBoard({}, "beta", beta), "beta")).toBe(3);
    expect(waitingCount({}, "beta")).toBe(0);
  });

  test("an event moves a card into and out of the waiting lanes", () => {
    let index = replaceBoard({}, "beta", [
      makeCard({ id: "task-0001", board: "beta", lane: "propose" }),
    ]);
    index = applyEvent(index, makeEvent("task-0001", "approve", 2, { board: "beta" })).index;
    expect(waitingCount(index, "beta")).toBe(1);
    index = applyEvent(index, makeEvent("task-0001", "archive", 3, { board: "beta" })).index;
    expect(waitingCount(index, "beta")).toBe(0);
  });

  test("a create event adds the card", () => {
    let index: WaitingIndex = replaceBoard({}, "beta", []);
    index = applyEvent(
      index,
      makeEvent("task-0009", "inbox", 1, { board: "beta", from: null }),
    ).index;
    index = applyEvent(index, makeEvent("task-0009", "verify", 2, { board: "beta" })).index;
    expect(waitingCount(index, "beta")).toBe(1);
  });

  test("a lower or equal revision is ignored", () => {
    const index = replaceBoard({}, "beta", [
      makeCard({ id: "task-0001", board: "beta", lane: "approve", revision: 5 }),
    ]);
    const result = applyEvent(index, makeEvent("task-0001", "archive", 4, { board: "beta" }));
    expect(result.index).toBe(index);
    expect(waitingCount(result.index, "beta")).toBe(1);
  });

  test("a re-read replaces a board's map, without lowering a revision", () => {
    const first = replaceBoard({}, "beta", [
      makeCard({ id: "task-0001", board: "beta", lane: "approve", revision: 5 }),
      makeCard({ id: "task-0002", board: "beta", lane: "approve" }),
    ]);
    const second = replaceBoard(first, "beta", [
      makeCard({ id: "task-0001", board: "beta", lane: "inbox", revision: 3 }),
    ]);
    expect(Object.keys(second["beta"] ?? {})).toEqual(["task-0001"]);
    expect(waitingCount(second, "beta")).toBe(1);
  });

  test("an unknown board in an event is reported", () => {
    const result = applyEvent({}, makeEvent("task-0001", "inbox", 1, { board: "zeta" }));
    expect(result.unknownBoard).toBe(true);
  });

  test("boards that vanished are dropped", () => {
    const index = replaceBoard(replaceBoard({}, "a", []), "b", []);
    expect(Object.keys(keepBoards(index, ["b"]))).toEqual(["b"]);
  });
});

describe("a list read that started before an event", () => {
  test("cannot remove or roll back what the event set", () => {
    let index = replaceBoard({}, "beta", [
      makeCard({ id: "task-0001", board: "beta", lane: "propose" }),
    ]);
    index = applyEvent(index, makeEvent("task-0001", "approve", 2, { board: "beta" }), 7).index;
    index = applyEvent(index, makeEvent("task-0002", "verify", 1, { board: "beta" }), 8).index;
    const stale = replaceBoard(
      index,
      "beta",
      [makeCard({ id: "task-0001", board: "beta", lane: "propose", revision: 1 })],
      6,
    );
    expect(waitingCount(stale, "beta")).toBe(2);
    // A read that started after both events is the truth and may drop task-0002.
    const fresh = replaceBoard(
      index,
      "beta",
      [makeCard({ id: "task-0001", board: "beta", lane: "approve", revision: 2 })],
      8,
    );
    expect(waitingCount(fresh, "beta")).toBe(1);
  });
});

describe("reading every board", () => {
  test("at most four list requests are in flight while reading six boards", async () => {
    let inFlight = 0;
    let peak = 0;
    const keys = ["a", "b", "c", "d", "e", "f"];
    const results = await readAll(keys, async (key) => {
      inFlight += 1;
      peak = Math.max(peak, inFlight);
      await new Promise((resolve) => setTimeout(resolve, 5));
      inFlight -= 1;
      return key.toUpperCase();
    });
    expect(peak).toBe(4);
    expect(results).toEqual(["A", "B", "C", "D", "E", "F"]);
  });
});
