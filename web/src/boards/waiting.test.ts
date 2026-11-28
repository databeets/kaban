import { describe, expect, test } from "vitest";
import { makeCard, makeEvent } from "../test/factory";
import { defaultWorkflow, documentReview, factory, variant } from "../workflow/fixtures";
import { lanesOfKind } from "../workflow/rules";
import type { WaitingIndex } from "./waiting";
import { applyEvent, keepBoards, readAll, replaceBoard, waitingCount } from "./waiting";

const gates = lanesOfKind(defaultWorkflow, "gate");

const beta = [
  makeCard({ id: "task-0001", board: "beta", lane: "approve" }),
  makeCard({ id: "task-0002", board: "beta", lane: "verify" }),
  makeCard({ id: "task-0003", board: "beta", lane: "needs-input" }),
  makeCard({ id: "task-0004", board: "beta", lane: "inbox" }),
];

describe("the waiting index", () => {
  test("counts the cards in the three waiting lanes", () => {
    expect(waitingCount(replaceBoard({}, "beta", beta), "beta", gates)).toBe(3);
    expect(waitingCount({}, "beta", gates)).toBe(0);
  });

  test("an event moves a card into and out of the waiting lanes", () => {
    let index = replaceBoard({}, "beta", [
      makeCard({ id: "task-0001", board: "beta", lane: "propose" }),
    ]);
    index = applyEvent(index, makeEvent("task-0001", "approve", 2, { board: "beta" })).index;
    expect(waitingCount(index, "beta", gates)).toBe(1);
    index = applyEvent(index, makeEvent("task-0001", "archive", 3, { board: "beta" })).index;
    expect(waitingCount(index, "beta", gates)).toBe(0);
  });

  test("a create event adds the card", () => {
    let index: WaitingIndex = replaceBoard({}, "beta", []);
    index = applyEvent(
      index,
      makeEvent("task-0009", "inbox", 1, { board: "beta", from: null }),
    ).index;
    index = applyEvent(index, makeEvent("task-0009", "verify", 2, { board: "beta" })).index;
    expect(waitingCount(index, "beta", gates)).toBe(1);
  });

  test("a lower or equal revision is ignored", () => {
    const index = replaceBoard({}, "beta", [
      makeCard({ id: "task-0001", board: "beta", lane: "approve", revision: 5 }),
    ]);
    const result = applyEvent(index, makeEvent("task-0001", "archive", 4, { board: "beta" }));
    expect(result.index).toBe(index);
    expect(waitingCount(result.index, "beta", gates)).toBe(1);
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
    expect(waitingCount(second, "beta", gates)).toBe(1);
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
    expect(waitingCount(stale, "beta", gates)).toBe(2);
    // A read that started after both events is the truth and may drop task-0002.
    const fresh = replaceBoard(
      index,
      "beta",
      [makeCard({ id: "task-0001", board: "beta", lane: "approve", revision: 2 })],
      8,
    );
    expect(waitingCount(fresh, "beta", gates)).toBe(1);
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

describe("the gate lanes of each board's own workflow", () => {
  const cardIn = (lane: string, number: number) =>
    makeCard({ id: `task-${String(number).padStart(4, "0")}`, board: "beta", lane });
  const lanesOf = (slugs: string[]) =>
    replaceBoard(
      {},
      "beta",
      slugs.map((lane, at) => cardIn(lane, at + 1)),
    );

  test("the default board counts its three gate lanes", () => {
    const index = lanesOf(["approve", "verify", "needs-input", "inbox"]);
    expect(waitingCount(index, "beta", lanesOfKind(defaultWorkflow, "gate"))).toBe(3);
  });

  test("document-review counts only Awaiting decision", () => {
    const index = lanesOf(["drafted", "open-for-comment", "revising", "awaiting-decision"]);
    expect(waitingCount(index, "beta", lanesOfKind(documentReview, "gate"))).toBe(1);
  });

  test("factory counts nothing for cards in Backlog and Inbox", () => {
    const index = lanesOf(["backlog", "backlog", "inbox"]);
    expect(waitingCount(index, "beta", lanesOfKind(factory, "gate"))).toBe(0);
  });

  test("a board whose workflow is not known shows no count", () => {
    const index = lanesOf(["approve"]);
    expect(waitingCount(index, "beta", undefined)).toBe(0);
  });

  test("a workflow that makes Inbox a gate gives a new count", () => {
    const index = lanesOf(["inbox"]);
    expect(waitingCount(index, "beta", lanesOfKind(defaultWorkflow, "gate"))).toBe(0);
    const changed = variant(defaultWorkflow, (copy) => {
      const inbox = copy.lanes.find((lane) => lane.slug === "inbox");
      if (inbox !== undefined) inbox.kind = "gate";
    });
    expect(waitingCount(index, "beta", lanesOfKind(changed, "gate"))).toBe(1);
  });
});
