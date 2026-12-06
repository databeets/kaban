import { describe, expect, test } from "vitest";
import type { Card } from "../api/types";
import { makeCard } from "../test/factory";
import { defaultWorkflow, documentReview, factory } from "../workflow/fixtures";
import type { Workflow } from "../workflow/types";
import { WEEK_MS, countText, deriveBoard } from "./derive";
import { parseWorkflow } from "../workflow/parse";
import { initialState } from "./state";

const NOW = Date.parse("2026-02-01T00:00:00Z");
const stamp = (msAgo: number) => new Date(NOW - msAgo).toISOString().replace(/\.\d+Z$/, "Z");

function viewOf(workflow: Workflow, cards: Card[], pending: Record<string, string> = {}) {
  return deriveBoard(
    {
      ...initialState(workflow),
      cards: Object.fromEntries(cards.map((card) => [card.id, card])),
      pending,
    },
    NOW,
  );
}

const ids = (cards: Card[] | undefined) => (cards ?? []).map((card) => card.id);

describe("agent lanes", () => {
  test("Propose and Implement are split on the default board, Propose with nothing blocked", () => {
    const view = viewOf(defaultWorkflow, [
      makeCard({ id: "task-0001", lane: "approve" }),
      makeCard({ id: "task-0002", lane: "propose" }),
      makeCard({ id: "task-0003", lane: "implement", depends_on: ["task-0001"] }),
      makeCard({ id: "task-0004", lane: "implement" }),
    ]);
    expect(ids(view.work["propose"])).toEqual(["task-0002"]);
    expect(view.blocked["propose"]).toEqual([]);
    expect(ids(view.work["implement"])).toEqual(["task-0004"]);
    expect(ids(view.blocked["implement"])).toEqual(["task-0003"]);
    expect(view.work["inbox"]).toBeUndefined();
  });

  test("a blocked card in Propose is not workable", () => {
    const view = viewOf(defaultWorkflow, [
      makeCard({ id: "task-0001", lane: "approve" }),
      makeCard({ id: "task-0002", lane: "propose", depends_on: ["task-0001"] }),
      makeCard({ id: "task-0003", lane: "propose" }),
    ]);
    expect(ids(view.blocked["propose"])).toEqual(["task-0002"]);
    expect(ids(view.work["propose"])).toEqual(["task-0003"]);
    expect(countText(view, "propose")).toBe("2");
  });

  test("Revising is split on document-review, and Decided finishes a dependency", () => {
    const view = viewOf(documentReview, [
      makeCard({ id: "task-0001", lane: "drafted" }),
      makeCard({ id: "task-0002", lane: "decided" }),
      makeCard({ id: "task-0003", lane: "revising", depends_on: ["task-0001"] }),
      makeCard({ id: "task-0004", lane: "revising", depends_on: ["task-0002"] }),
    ]);
    expect(ids(view.blocked["revising"])).toEqual(["task-0003"]);
    expect(ids(view.work["revising"])).toEqual(["task-0004"]);
    expect(view.blockersOf(makeCard({ id: "task-0005", depends_on: ["task-0001"] }))).toEqual([
      { id: "task-0001", lane: "drafted" },
    ]);
    const marker = view.dependenciesOf(makeCard({ id: "task-0005", depends_on: ["task-0002"] }));
    expect(marker).toEqual([{ id: "task-0002", done: true, lane: "decided" }]);
  });

  test("a dependency in a lane the workflow lacks is open and its lane unknown", () => {
    const view = viewOf(defaultWorkflow, [
      makeCard({ id: "task-0001", lane: "drafted" }),
      makeCard({ id: "task-0002", lane: "implement", depends_on: ["task-0001"] }),
    ]);
    expect(view.blocked["implement"]?.[0]?.id).toBe("task-0002");
    expect(view.blockersOf(view.cardOf("task-0002") as Card)).toEqual([
      { id: "task-0001", lane: null },
    ]);
    expect(view.laneOf("task-0001")).toBeUndefined();
  });
});

describe("done lanes and rails", () => {
  test("Decided ages like Archive", () => {
    const view = viewOf(documentReview, [
      makeCard({ id: "task-0001", lane: "decided", updated: stamp(1000) }),
      makeCard({ id: "task-0002", lane: "decided", updated: stamp(WEEK_MS + 60_000) }),
    ]);
    expect(ids(view.recent["decided"])).toEqual(["task-0001"]);
    expect(ids(view.older["decided"])).toEqual(["task-0002"]);
    expect(countText(view, "decided")).toBe("1/2");
  });

  test("a card dropped on a done lane counts as finished now", () => {
    const old = makeCard({ id: "task-0001", lane: "approve", updated: stamp(WEEK_MS * 3) });
    const view = viewOf(defaultWorkflow, [old], { "task-0001": "archive" });
    expect(ids(view.recent["archive"])).toEqual(["task-0001"]);
  });

  test("Decided lists the most recently updated card first", () => {
    const view = viewOf(documentReview, [
      makeCard({ id: "task-0001", lane: "decided", updated: stamp(1000) }),
      makeCard({ id: "task-0002", lane: "decided", updated: stamp(3000) }),
      makeCard({ id: "task-0003", lane: "decided", updated: stamp(2000) }),
    ]);
    expect(ids(view.lanes["decided"])).toEqual(["task-0001", "task-0003", "task-0002"]);
  });

  test("a done lane shown as a column lists the most recently updated card first", () => {
    const columns = parseWorkflow({
      start: "todo",
      lanes: [
        {
          slug: "todo",
          name: "To do",
          kind: "queue",
          display: "column",
          skill: null,
          runner: null,
        },
        { slug: "done", name: "Done", kind: "done", display: "column", skill: null, runner: null },
      ],
      transitions: [{ from: "*", to: "*", by: ["owner"] }],
      actors: { owner: [], dispatcher: [] },
    });
    expect(columns).not.toBeNull();
    const view = viewOf(columns ?? defaultWorkflow, [
      makeCard({ id: "task-0001", lane: "done", updated: stamp(1000) }),
      makeCard({ id: "task-0002", lane: "done", updated: stamp(3000) }),
      makeCard({ id: "task-0003", lane: "done", updated: stamp(2000) }),
    ]);
    expect(ids(view.lanes["done"])).toEqual(["task-0001", "task-0003", "task-0002"]);
  });

  test("lanes of other kinds keep card number order when times differ", () => {
    const view = viewOf(documentReview, [
      makeCard({ id: "task-0001", lane: "revising", updated: stamp(3000) }),
      makeCard({ id: "task-0002", lane: "revising", updated: stamp(1000) }),
      makeCard({ id: "task-0003", lane: "revising", updated: stamp(2000) }),
    ]);
    expect(ids(view.lanes["revising"])).toEqual(["task-0001", "task-0002", "task-0003"]);
  });

  test("Backlog never ages", () => {
    const view = viewOf(factory, [
      makeCard({ id: "task-0001", lane: "backlog", updated: stamp(WEEK_MS * 3) }),
      makeCard({ id: "task-0002", lane: "backlog" }),
    ]);
    expect(view.recent["backlog"]).toBeUndefined();
    expect(view.older["backlog"]).toBeUndefined();
    expect(countText(view, "backlog")).toBe("2");
  });
});

describe("count texts", () => {
  test("a queue rail, a done rail and an agent lane with blocked cards", () => {
    const view = viewOf(factory, [
      makeCard({ id: "task-0001", lane: "backlog" }),
      makeCard({ id: "task-0002", lane: "backlog" }),
      makeCard({ id: "task-0003", lane: "archive", updated: stamp(1000) }),
      makeCard({ id: "task-0004", lane: "inbox" }),
      makeCard({ id: "task-0005", lane: "propose" }),
      makeCard({ id: "task-0006", lane: "propose", depends_on: ["task-0004"] }),
      makeCard({ id: "task-0007", lane: "propose", depends_on: ["task-0004"] }),
      makeCard({ id: "task-0008", lane: "propose" }),
      makeCard({ id: "task-0009", lane: "propose" }),
    ]);
    expect(countText(view, "backlog")).toBe("2");
    expect(countText(view, "archive")).toBe("1/1");
    expect(countText(view, "propose")).toBe("5");
  });
});

describe("allowedOf", () => {
  test("allows the owner to move to every other lane on document-review", () => {
    const view = viewOf(documentReview, [
      makeCard({ id: "task-0001", lane: "drafted" }),
      makeCard({ id: "task-0002", lane: "revising" }),
      makeCard({ id: "task-0003", lane: "awaiting-decision" }),
    ]);
    expect(view.allowedOf("task-0001")).toEqual([
      "open-for-comment",
      "revising",
      "awaiting-decision",
      "decided",
    ]);
    expect(view.allowedOf("task-0002")).toEqual([
      "drafted",
      "open-for-comment",
      "awaiting-decision",
      "decided",
    ]);
    expect(view.allowedOf("task-0003")).toEqual([
      "drafted",
      "open-for-comment",
      "revising",
      "decided",
    ]);
  });

  test("the way back uses previous_lane for non-owner actors", () => {
    const asDispatcher = {
      ...factory,
      actors: { owner: ["desk"], dispatcher: ["owner"] },
      transitions: [
        ...factory.transitions,
        { from: "needs-input", to: "@previous" as const, by: ["dispatcher" as const] },
      ],
    };
    const view = viewOf(asDispatcher, [
      makeCard({ id: "task-0001", lane: "needs-input", previous_lane: "implement" }),
      makeCard({ id: "task-0002", lane: "needs-input" }),
    ]);
    expect(view.allowedOf("task-0001")).toEqual(["implement"]);
    expect(view.allowedOf("task-0002")).toEqual([]);
  });

  test("a card being moved, an unknown card and a card in an unknown lane have none", () => {
    const view = viewOf(
      defaultWorkflow,
      [
        makeCard({ id: "task-0001", lane: "inbox" }),
        makeCard({ id: "task-0002", lane: "drafted" }),
      ],
      { "task-0001": "propose" },
    );
    expect(view.allowedOf("task-0001")).toEqual([]);
    expect(view.allowedOf("task-0002")).toEqual([]);
    expect(view.allowedOf("task-0009")).toEqual([]);
  });

  test("an agent's name has no moves on document-review", () => {
    const view = viewOf(
      { ...documentReview, actors: { owner: ["desk"], dispatcher: ["dispatcher"] } },
      [makeCard({ id: "task-0001", lane: "drafted" })],
    );
    expect(view.allowedOf("task-0001")).toEqual([]);
  });

  test("names come from the workflow", () => {
    const view = viewOf(documentReview, []);
    expect(view.nameOf("open-for-comment")).toBe("Open for comment");
  });
});
