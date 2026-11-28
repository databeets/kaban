import { describe, expect, test } from "vitest";
import { makeCard, makeEvent } from "../test/factory";
import { deriveBoard } from "./derive";
import { defaultWorkflow } from "../workflow/fixtures";
import type { LaneSlug } from "../workflow/types";
import type { Action, BoardState } from "./state";
import { MARKER_MS, initialState, reducer } from "./state";

const said = (state: BoardState) => state.announcements.map((m) => m.text).join(" | ");
const NOW = Date.parse("2026-02-01T00:00:00Z");

function run(actions: Action[], from: BoardState = initialState(defaultWorkflow)): BoardState {
  return actions.reduce(reducer, from);
}

const ask = (id: string, to: LaneSlug, from: LaneSlug, revision: number): Action => ({
  type: "confirmRequested",
  id,
  to,
  from,
  revision,
});

const loaded = (...cards: ReturnType<typeof makeCard>[]): Action => ({
  type: "listLoaded",
  cards,
  since: Number.POSITIVE_INFINITY,
  now: NOW,
});

describe("moves", () => {
  test("a pending move is shown in its target lane", () => {
    const state = run([
      loaded(makeCard({ id: "task-0001" })),
      { type: "moveStarted", id: "task-0001", lane: "propose" },
    ]);
    const view = deriveBoard(state, NOW);
    expect(view.lanes["propose"]?.map((card) => card.id)).toEqual(["task-0001"]);
    expect(view.lanes["inbox"]).toEqual([]);
  });

  test("a failed move puts the card back", () => {
    const state = run([
      loaded(makeCard({ id: "task-0001" })),
      { type: "moveStarted", id: "task-0001", lane: "propose" },
      { type: "moveFailed", id: "task-0001" },
    ]);
    const view = deriveBoard(state, NOW);
    expect(view.lanes["inbox"]?.map((card) => card.id)).toEqual(["task-0001"]);
    expect(state.pending).toEqual({});
  });

  test("a successful move takes the response", () => {
    const moved = makeCard({ id: "task-0001", lane: "propose", revision: 2 });
    const state = run([
      loaded(makeCard({ id: "task-0001" })),
      { type: "moveStarted", id: "task-0001", lane: "propose" },
      { type: "moveSucceeded", card: moved, now: NOW },
    ]);
    expect(state.cards["task-0001"]).toEqual(moved);
    expect(state.pending).toEqual({});
    expect(said(state)).toContain("task-0001");
    expect(said(state)).toContain("Propose");
  });

  test("a gate move is held in confirm until confirmed or cancelled", () => {
    const base = run([loaded(makeCard({ id: "task-0001", lane: "approve" }))]);
    const asked = reducer(base, ask("task-0001", "implement", "approve", 1));
    expect(asked.confirm).toEqual({
      id: "task-0001",
      to: "implement",
      from: "approve",
      revision: 1,
    });
    expect(deriveBoard(asked, NOW).lanes.approve).toHaveLength(1);
    expect(reducer(asked, { type: "confirmCancelled" }).confirm).toBeNull();
    const confirmed = reducer(asked, { type: "moveStarted", id: "task-0001", lane: "implement" });
    expect(confirmed.confirm).toBeNull();
    expect(confirmed.pending).toEqual({ "task-0001": "implement" });
  });
});

describe("events", () => {
  const base = run([loaded(makeCard({ id: "task-0001" }))]);

  test("a higher revision is applied and marked updated", () => {
    const state = reducer(base, {
      type: "eventReceived",
      event: makeEvent("task-0001", "verify", 2),
      now: NOW,
    });
    expect(state.cards["task-0001"]?.lane).toBe("verify");
    expect(state.cards["task-0001"]?.revision).toBe(2);
    expect(state.cards["task-0001"]?.updated).toBe("2026-01-02T00:00:00Z");
    expect(state.markers["task-0001"]).toEqual({ kind: "updated", until: NOW + MARKER_MS });
  });

  test("an equal or lower revision changes nothing", () => {
    const moved = run(
      [{ type: "eventReceived", event: makeEvent("task-0001", "verify", 3), now: NOW }],
      base,
    );
    for (const revision of [3, 2]) {
      const again = reducer(moved, {
        type: "eventReceived",
        event: makeEvent("task-0001", "inbox", revision),
        now: NOW,
      });
      expect(again).toBe(moved);
    }
  });

  test("the app's own move is not marked, whichever comes first", () => {
    const started = reducer(base, { type: "moveStarted", id: "task-0001", lane: "propose" });
    const eventFirst = reducer(started, {
      type: "eventReceived",
      event: makeEvent("task-0001", "propose", 2),
      now: NOW,
    });
    expect(eventFirst.markers).toEqual({});
    const responseFirst = run(
      [
        {
          type: "moveSucceeded",
          card: makeCard({ id: "task-0001", lane: "propose", revision: 2 }),
          now: NOW,
        },
        { type: "eventReceived", event: makeEvent("task-0001", "propose", 2), now: NOW },
      ],
      started,
    );
    expect(responseFirst.markers).toEqual({});
  });

  test("an event for an unknown card signals a re-read", () => {
    const state = reducer(base, {
      type: "eventReceived",
      event: makeEvent("task-0009", "inbox", 1),
      now: NOW,
    });
    expect(state.rereadSeq).toBe(base.rereadSeq + 1);
    expect(state.markers["task-0009"]?.kind).toBe("updated");
  });

  test("the app's own create answer clears the mark its event left, and only that card's", () => {
    const state = run(
      [
        { type: "eventReceived", event: makeEvent("task-0009", "inbox", 1), now: NOW },
        { type: "eventReceived", event: makeEvent("task-0010", "inbox", 1), now: NOW },
        { type: "cardCreated", card: makeCard({ id: "task-0009" }), now: NOW },
      ],
      base,
    );
    expect(Object.keys(state.markers)).toEqual(["task-0010"]);
  });
});

describe("list loads and creates", () => {
  test("a list load removes absent cards and never lowers a revision", () => {
    const state = run([
      loaded(
        makeCard({ id: "task-0001", revision: 5, lane: "verify" }),
        makeCard({ id: "task-0002" }),
      ),
      loaded(makeCard({ id: "task-0001", revision: 3, lane: "inbox" })),
    ]);
    expect(Object.keys(state.cards)).toEqual(["task-0001"]);
    expect(state.cards["task-0001"]?.revision).toBe(5);
    expect(state.cards["task-0001"]?.lane).toBe("verify");
  });

  test("a created card is added once, even when its event arrives first", () => {
    const created = makeCard({ id: "task-0007", title: "New" });
    const state = run([
      loaded(),
      { type: "eventReceived", event: makeEvent("task-0007", "inbox", 1), now: NOW },
      { type: "cardCreated", card: created, now: NOW },
      { type: "eventReceived", event: makeEvent("task-0007", "inbox", 1), now: NOW },
    ]);
    expect(Object.keys(state.cards)).toEqual(["task-0007"]);
    expect(state.markers).toEqual({});
    const again = reducer(state, { type: "cardCreated", card: created, now: NOW });
    expect(Object.keys(again.cards)).toEqual(["task-0007"]);
  });

  test("a list read that started before a create cannot remove the created card", () => {
    const base = run([loaded(makeCard({ id: "task-0001" }))]);
    const since = base.mutation;
    const withCreate = reducer(base, {
      type: "cardCreated",
      card: makeCard({ id: "task-0002" }),
      now: NOW,
    });
    const stale = reducer(withCreate, {
      type: "listLoaded",
      cards: [makeCard({ id: "task-0001" })],
      since,
      now: NOW,
    });
    expect(Object.keys(stale.cards).sort()).toEqual(["task-0001", "task-0002"]);
    // A read that started after the create does not have it, and may remove it.
    const fresh = reducer(withCreate, {
      type: "listLoaded",
      cards: [makeCard({ id: "task-0001" })],
      since: withCreate.mutation,
      now: NOW,
    });
    expect(Object.keys(fresh.cards)).toEqual(["task-0001"]);
  });

  test("a list read that started before a change cannot roll the card back", () => {
    const base = run([loaded(makeCard({ id: "task-0001" }))]);
    const since = base.mutation;
    const moved = reducer(base, {
      type: "eventReceived",
      event: makeEvent("task-0001", "verify", 2),
      now: NOW,
    });
    const stale = reducer(moved, {
      type: "listLoaded",
      cards: [makeCard({ id: "task-0001", lane: "inbox", revision: 1 })],
      since,
      now: NOW,
    });
    expect(stale.cards["task-0001"]?.lane).toBe("verify");
  });
});

describe("an open confirmation", () => {
  const open = () =>
    reducer(
      run([loaded(makeCard({ id: "task-0001", lane: "approve" }))]),
      ask("task-0001", "implement", "approve", 1),
    );

  test("closes, sending nothing, when its card moves elsewhere", () => {
    const state = reducer(open(), {
      type: "eventReceived",
      event: makeEvent("task-0001", "verify", 2),
      now: NOW,
    });
    expect(state.confirm).toBeNull();
    expect(state.voided?.id).toBe("task-0001");
    expect(state.pending).toEqual({});
  });

  test("closes when a re-read shows the card gone or at another revision", () => {
    expect(reducer(open(), loaded()).confirm).toBeNull();
    const changed = reducer(
      open(),
      loaded(makeCard({ id: "task-0001", lane: "approve", revision: 3 })),
    );
    expect(changed.confirm).toBeNull();
    expect(changed.voided?.id).toBe("task-0001");
  });

  test("stays open when nothing about its card changed", () => {
    const state = reducer(open(), loaded(makeCard({ id: "task-0001", lane: "approve" })));
    expect(state.confirm).not.toBeNull();
    expect(state.voided).toBeNull();
  });
});

describe("unblocking", () => {
  const cards = [
    makeCard({ id: "task-0001", lane: "verify" }),
    makeCard({ id: "task-0002", lane: "approve" }),
    makeCard({ id: "task-0003", lane: "implement", depends_on: ["task-0001"] }),
    makeCard({ id: "task-0004", lane: "implement", depends_on: ["task-0001", "task-0002"] }),
  ];

  test("the last blocker reaching Archive marks and announces the card", () => {
    const state = run([
      loaded(...cards),
      { type: "eventReceived", event: makeEvent("task-0001", "archive", 2), now: NOW },
    ]);
    expect(state.markers["task-0003"]).toEqual({ kind: "unblocked", until: NOW + MARKER_MS });
    expect(said(state)).toContain("task-0003 unblocked");
    // task-0004 still waits on task-0002.
    expect(state.markers["task-0004"]).toBeUndefined();
  });

  test("a card is announced with the move that freed it", () => {
    const state = run([
      loaded(...cards),
      { type: "moveStarted", id: "task-0001", lane: "archive" },
      {
        type: "moveSucceeded",
        card: makeCard({ id: "task-0001", lane: "archive", revision: 2 }),
        now: NOW,
      },
    ]);
    expect(said(state)).toContain("task-0001");
    expect(said(state)).toContain("task-0003 unblocked");
  });

  test("the unblock is not overwritten by the move's own announcement", () => {
    const state = run([
      loaded(...cards),
      { type: "moveStarted", id: "task-0001", lane: "archive" },
      { type: "eventReceived", event: makeEvent("task-0001", "archive", 2), now: NOW },
      {
        type: "moveSucceeded",
        card: makeCard({ id: "task-0001", lane: "archive", revision: 2 }),
        now: NOW,
      },
    ]);
    expect(state.announcements.map((message) => message.text)).toEqual([
      "task-0003 unblocked",
      "task-0001 moved to Archive",
    ]);
  });

  test("the first load marks nothing", () => {
    expect(run([loaded(...cards)]).markers).toEqual({});
  });

  test("markers expire on a later action", () => {
    const marked = run([
      loaded(...cards),
      { type: "eventReceived", event: makeEvent("task-0001", "archive", 2), now: NOW },
    ]);
    const later = reducer(marked, { type: "tick", now: NOW + MARKER_MS });
    expect(later.markers).toEqual({});
  });
});

describe("an unreadable dependency", () => {
  test("unblocks, marked, only when a list read no longer has the entry", () => {
    const blocked = makeCard({ id: "task-0002", lane: "implement", depends_on: ["not-an-id"] });
    const state = run([loaded(blocked)]);
    expect(Object.keys(state.markers)).toEqual([]);
    const still = reducer(state, loaded(blocked));
    expect(still.markers).toEqual({});
    const gone = reducer(still, loaded({ ...blocked, depends_on: [], revision: 2 }));
    expect(gone.markers["task-0002"]?.kind).toBe("unblocked");
    expect(said(gone)).toContain("task-0002 unblocked");
  });
});

describe("edits made elsewhere and saves of the page's own", () => {
  const A = "task-0001";
  const read = (revision: number, title: string, overrides = {}): Action => ({
    type: "cardRead",
    card: makeCard({ id: A, revision, title, ...overrides }),
    now: NOW,
  });

  test("a card read with a higher revision replaces the card's fields and marks it updated", () => {
    const state = run([
      loaded(makeCard({ id: A, title: "Old", revision: 1 })),
      read(2, "New", { goal: "g1", lane: "propose" }),
    ]);
    expect(state.cards[A]).toMatchObject({
      title: "New",
      goal: "g1",
      lane: "propose",
      revision: 2,
    });
    expect(state.markers[A]).toEqual({ kind: "updated", until: NOW + MARKER_MS });
  });

  test("a read never takes the board backwards, and an equal revision changes nothing", () => {
    const loadedState = run([loaded(makeCard({ id: A, title: "Newest", revision: 3 }))]);
    expect(run([read(2, "Older")], loadedState)).toBe(loadedState);
    expect(run([read(3, "Same")], loadedState)).toBe(loadedState);
  });

  test("a read of a card the page does not hold is left alone", () => {
    const state = run([loaded(makeCard({ id: "task-0002" })), read(2, "New")]);
    expect(state.cards[A]).toBeUndefined();
  });

  test("while the page's own save waits, a read is not marked", () => {
    const state = run([
      loaded(makeCard({ id: A, revision: 1 })),
      { type: "saveStarted", id: A },
      read(2, "Mine"),
    ]);
    expect(state.cards[A]?.title).toBe("Mine");
    expect(state.markers[A]).toBeUndefined();
  });

  test("a save's answer is applied at once, unmarked, and ends the save", () => {
    const state = run([
      loaded(makeCard({ id: A, title: "Old", revision: 1 })),
      { type: "saveStarted", id: A },
      { type: "cardSaved", card: makeCard({ id: A, title: "New", revision: 2 }), now: NOW },
    ]);
    expect(state.cards[A]?.title).toBe("New");
    expect(state.markers[A]).toBeUndefined();
    expect(state.saving).toEqual({});
  });

  test("a save's answer does not take the board backwards", () => {
    const state = run([
      loaded(makeCard({ id: A, title: "Newer", revision: 5 })),
      { type: "cardSaved", card: makeCard({ id: A, title: "Late", revision: 3 }), now: NOW },
    ]);
    expect(state.cards[A]?.title).toBe("Newer");
  });

  test("a save that ends without an answer clears its mark of ownership", () => {
    const state = run([
      loaded(makeCard({ id: A })),
      { type: "saveStarted", id: A },
      { type: "saveEnded", id: A },
    ]);
    expect(state.saving).toEqual({});
  });

  test("an edit event for a card the page does not hold marks it and asks for a re-read", () => {
    const state = run([loaded(), { type: "updatedUnknown", card: A, now: NOW }]);
    expect(state.markers[A]?.kind).toBe("updated");
    expect(state.rereadSeq).toBe(1);
  });

  test("a saved edit that frees a blocked card marks and announces it", () => {
    const state = run([
      loaded(
        makeCard({ id: A, lane: "propose" }),
        makeCard({ id: "task-0002", lane: "implement", depends_on: [A] }),
      ),
      {
        type: "cardSaved",
        card: makeCard({ id: "task-0002", lane: "implement", depends_on: [], revision: 2 }),
        now: NOW,
      },
    ]);
    expect(state.markers["task-0002"]?.kind).toBe("unblocked");
    expect(said(state)).toContain("task-0002 unblocked");
  });
});
