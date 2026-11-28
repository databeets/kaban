import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import { makeCard } from "../test/factory";
import type { Card } from "../api/types";
import { compareCardIds } from "../api/ids";
import { WEEK_MS, countText, deriveBoard } from "./derive";
import { defaultWorkflow } from "../workflow/fixtures";
import { MARKER_MS, initialState } from "./state";
import type { BoardState } from "./state";

const NOW = Date.parse("2026-02-01T00:00:00Z");

function stateOf(cards: Card[], extra: Partial<BoardState> = {}): BoardState {
  return {
    ...initialState(defaultWorkflow),
    loaded: true,
    cards: Object.fromEntries(cards.map((card) => [card.id, card])),
    ...extra,
  };
}

const ids = (list: Card[]) => list.map((card) => card.id);

describe("lanes", () => {
  test("cards are in id order with counts", () => {
    const view = deriveBoard(
      stateOf([
        makeCard({ id: "task-0010", lane: "propose" }),
        makeCard({ id: "task-0002", lane: "propose" }),
        makeCard({ id: "task-10000", lane: "propose" }),
        makeCard({ id: "task-0001", lane: "inbox" }),
      ]),
      NOW,
    );
    expect(ids(view.lanes["propose"] ?? [])).toEqual(["task-0002", "task-0010", "task-10000"]);
    expect(view.lanes["propose"]).toHaveLength(3);
    expect(view.lanes["inbox"]).toHaveLength(1);
  });
});

describe("blocked rule", () => {
  const blockerIn = (lane: Card["lane"]) => [
    makeCard({ id: "task-0001", lane }),
    makeCard({ id: "task-0002", lane: "implement", depends_on: ["task-0001"] }),
  ];

  test("an open dependency blocks", () => {
    const view = deriveBoard(stateOf(blockerIn("approve")), NOW);
    expect(ids(view.blocked["implement"] ?? [])).toEqual(["task-0002"]);
    expect(view.work["implement"]).toEqual([]);
  });

  test("an archived dependency does not block", () => {
    const view = deriveBoard(stateOf(blockerIn("archive")), NOW);
    expect(ids(view.work["implement"] ?? [])).toEqual(["task-0002"]);
    expect(view.blocked["implement"]).toEqual([]);
  });

  test("an unknown id counts as open, with an unknown lane", () => {
    const card = makeCard({ id: "task-0002", lane: "implement", depends_on: ["task-0099"] });
    const view = deriveBoard(stateOf([card]), NOW);
    expect(ids(view.blocked["implement"] ?? [])).toEqual(["task-0002"]);
    expect(view.blockersOf(card)).toEqual([{ id: "task-0099", lane: null }]);
  });

  test("Implement is split, with the total and blocked counts", () => {
    const view = deriveBoard(
      stateOf([
        makeCard({ id: "task-0001", lane: "approve" }),
        makeCard({ id: "task-0002", lane: "implement" }),
        makeCard({ id: "task-0003", lane: "implement" }),
        makeCard({ id: "task-0004", lane: "implement", depends_on: ["task-0001"] }),
      ]),
      NOW,
    );
    expect(ids(view.work["implement"] ?? [])).toEqual(["task-0002", "task-0003"]);
    expect(ids(view.blocked["implement"] ?? [])).toEqual(["task-0004"]);
    expect(view.lanes.implement).toHaveLength(3);
  });

  test("blockers are in depends_on order with lanes; archived ones are left out", () => {
    const card = makeCard({
      id: "task-0005",
      lane: "implement",
      depends_on: ["task-0002", "task-0001", "task-0003"],
    });
    const view = deriveBoard(
      stateOf([
        card,
        makeCard({ id: "task-0001", lane: "approve" }),
        makeCard({ id: "task-0002", lane: "verify" }),
        makeCard({ id: "task-0003", lane: "archive" }),
      ]),
      NOW,
    );
    expect(view.blockersOf(card)).toEqual([
      { id: "task-0002", lane: "verify" },
      { id: "task-0001", lane: "approve" },
    ]);
  });

  test("outside Implement every dependency is marked open or done", () => {
    const card = makeCard({
      id: "task-0005",
      lane: "approve",
      depends_on: ["task-0001", "task-0002"],
    });
    const view = deriveBoard(
      stateOf([
        card,
        makeCard({ id: "task-0001", lane: "propose" }),
        makeCard({ id: "task-0002", lane: "archive" }),
      ]),
      NOW,
    );
    expect(view.dependenciesOf(card)).toEqual([
      { id: "task-0001", done: false, lane: "propose" },
      { id: "task-0002", done: true, lane: "archive" },
    ]);
    expect(ids(view.lanes["approve"] ?? [])).toEqual(["task-0005"]);
  });

  test("re-blocking when a dependency leaves Archive", () => {
    const cards = blockerIn("archive");
    expect(deriveBoard(stateOf(cards), NOW).blocked["implement"]).toEqual([]);
    const moved = [makeCard({ id: "task-0001", lane: "verify" }), cards[1] as Card];
    expect(ids(deriveBoard(stateOf(moved), NOW).blocked["implement"] ?? [])).toEqual(["task-0002"]);
  });

  test("a pending move is taken into account", () => {
    const view = deriveBoard(
      stateOf(blockerIn("verify"), { pending: { "task-0001": "archive" } }),
      NOW,
    );
    expect(ids(view.work["implement"] ?? [])).toEqual(["task-0002"]);
  });
});

describe("archive age", () => {
  const archived = (id: string, agoMs: number) =>
    makeCard({
      id,
      lane: "archive",
      updated: new Date(NOW - agoMs).toISOString().replace(/\.\d+Z$/, "Z"),
    });

  test("six days 23 hours 59 minutes is recent, seven days and a minute is older", () => {
    const view = deriveBoard(
      stateOf([
        archived("task-0001", WEEK_MS - 60_000),
        archived("task-0002", WEEK_MS + 60_000),
        archived("task-0003", WEEK_MS),
      ]),
      NOW,
    );
    expect(ids(view.recent["archive"] ?? [])).toEqual(["task-0001", "task-0003"]);
    expect(ids(view.older["archive"] ?? [])).toEqual(["task-0002"]);
  });

  test("a card dropped on Archive counts as archived now", () => {
    const old = makeCard({ id: "task-0001", lane: "implement", updated: "2020-01-01T00:00:00Z" });
    const view = deriveBoard(stateOf([old], { pending: { "task-0001": "archive" } }), NOW);
    expect(ids(view.recent["archive"] ?? [])).toEqual(["task-0001"]);
  });
});

describe("done lane order", () => {
  const at = (secondsAgo: number) =>
    new Date(NOW - secondsAgo * 1000).toISOString().replace(/\.\d+Z$/, "Z");
  const archived = (id: string, secondsAgo: number) =>
    makeCard({ id, lane: "archive", updated: at(secondsAgo) });

  test("lists the most recently updated card first", () => {
    const view = deriveBoard(
      stateOf([archived("task-0001", 30), archived("task-0002", 10), archived("task-0003", 20)]),
      NOW,
    );
    expect(ids(view.lanes["archive"] ?? [])).toEqual(["task-0002", "task-0003", "task-0001"]);
  });

  test("lists equal times by the highest card number first", () => {
    const view = deriveBoard(
      stateOf([archived("task-0002", 60), archived("task-0010", 60), archived("task-0003", 60)]),
      NOW,
    );
    expect(ids(view.lanes["archive"] ?? [])).toEqual(["task-0010", "task-0003", "task-0002"]);
  });

  test("lists a time that cannot be read last, by card number", () => {
    const view = deriveBoard(
      stateOf([
        makeCard({ id: "task-0001", lane: "archive", updated: "not a time" }),
        makeCard({ id: "task-0002", lane: "archive", updated: "" }),
        archived("task-0003", 600),
      ]),
      NOW,
    );
    expect(ids(view.lanes["archive"] ?? [])).toEqual(["task-0003", "task-0002", "task-0001"]);
  });

  test("lists a card being moved in first, even when another card is updated after now", () => {
    const view = deriveBoard(
      stateOf(
        [
          makeCard({ id: "task-0001", lane: "approve", updated: "2020-01-01T00:00:00Z" }),
          archived("task-0002", -30),
        ],
        { pending: { "task-0001": "archive" } },
      ),
      NOW,
    );
    expect(ids(view.lanes["archive"] ?? [])).toEqual(["task-0001", "task-0002"]);
    expect(ids(view.recent["archive"] ?? [])).toEqual(["task-0001", "task-0002"]);
  });

  test("recent and older are each newest first", () => {
    const day = 24 * 60 * 60;
    const view = deriveBoard(
      stateOf([
        archived("task-0001", 8 * day),
        archived("task-0002", 9 * day),
        archived("task-0003", 3600),
        archived("task-0004", 7200),
        archived("task-0005", 10 * day),
      ]),
      NOW,
    );
    expect(ids(view.recent["archive"] ?? [])).toEqual(["task-0003", "task-0004"]);
    expect(ids(view.older["archive"] ?? [])).toEqual(["task-0001", "task-0002", "task-0005"]);
  });

  test("a card whose time cannot be read is shown last in the recent part and counted", () => {
    const view = deriveBoard(
      stateOf([
        makeCard({ id: "task-0001", lane: "archive", updated: "not a time" }),
        archived("task-0002", 600),
        archived("task-0003", 9 * 24 * 3600),
      ]),
      NOW,
    );
    expect(ids(view.recent["archive"] ?? [])).toEqual(["task-0002", "task-0001"]);
    expect(ids(view.older["archive"] ?? [])).toEqual(["task-0003"]);
    expect(countText(view, "archive")).toBe("2/3");
  });

  test("a few thousand cards come out as the simple rule orders them", () => {
    const cards = Array.from({ length: 3000 }, (_, index) =>
      makeCard({
        id: `task-${String(index + 1).padStart(4, "0")}`,
        lane: "archive",
        updated: at((index * 7919) % 50),
      }),
    );
    const expected = [...cards]
      .sort((a, b) => Date.parse(b.updated) - Date.parse(a.updated) || compareCardIds(b.id, a.id))
      .map((card) => card.id);
    const view = deriveBoard(stateOf(cards), NOW);
    expect(ids(view.lanes["archive"] ?? [])).toEqual(expected);
  });

  test("a queue lane, an agent lane and its blocked list stay in card number order", () => {
    const state = (lane: string, extra: Partial<Card> = {}) => [
      makeCard({ id: "task-0001", lane, updated: at(300), ...extra }),
      makeCard({ id: "task-0002", lane, updated: at(100), ...extra }),
      makeCard({ id: "task-0003", lane, updated: at(200), ...extra }),
    ];
    const view = deriveBoard(
      stateOf([
        ...state("inbox"),
        makeCard({ id: "task-0004", lane: "propose", updated: at(5) }),
        makeCard({ id: "task-0005", lane: "propose", updated: at(50) }),
        makeCard({ id: "task-0006", lane: "propose", updated: at(500), depends_on: ["task-0001"] }),
        makeCard({ id: "task-0007", lane: "propose", updated: at(5), depends_on: ["task-0001"] }),
      ]),
      NOW,
    );
    expect(ids(view.lanes["inbox"] ?? [])).toEqual(["task-0001", "task-0002", "task-0003"]);
    expect(ids(view.work["propose"] ?? [])).toEqual(["task-0004", "task-0005"]);
    expect(ids(view.blocked["propose"] ?? [])).toEqual(["task-0006", "task-0007"]);
  });
});

describe("markers", () => {
  beforeEach(() => {
    vi.useFakeTimers();
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  test("markers show until they expire", () => {
    const state = stateOf([makeCard({ id: "task-0001" })], {
      markers: { "task-0001": { kind: "unblocked", until: NOW + MARKER_MS } },
    });
    expect(deriveBoard(state, NOW + MARKER_MS - 1).markerOf("task-0001")?.kind).toBe("unblocked");
    expect(deriveBoard(state, NOW + MARKER_MS).markerOf("task-0001")).toBeUndefined();
  });
});

describe("unreadable dependencies", () => {
  test("an entry that is not a card id is an open, unreadable blocker, and the card is blocked", () => {
    const card = makeCard({
      id: "task-0002",
      lane: "implement",
      depends_on: ["task-0001", "not-an-id"],
    });
    const view = deriveBoard(stateOf([card, makeCard({ id: "task-0001", lane: "archive" })]), NOW);
    expect(ids(view.blocked["implement"] ?? [])).toEqual(["task-0002"]);
    expect(view.blockersOf(card)).toEqual([{ id: "not-an-id", lane: null, unreadable: true }]);
    expect(view.dependenciesOf(card).at(-1)).toMatchObject({ id: "not-an-id", unreadable: true });
  });
});
