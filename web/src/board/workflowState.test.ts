import { describe, expect, test } from "vitest";
import { makeCard, makeEvent } from "../test/factory";
import { defaultWorkflow, documentReview, variant } from "../workflow/fixtures";
import type { Workflow } from "../workflow/types";
import { deriveBoard } from "./derive";
import type { Action, BoardState } from "./state";
import { initialState, reducer } from "./state";

const NOW = Date.parse("2026-02-01T00:00:00Z");

function run(workflow: Workflow | null, actions: Action[]): BoardState {
  return actions.reduce(reducer, initialState(workflow));
}

const loaded = (...cards: ReturnType<typeof makeCard>[]): Action => ({
  type: "listLoaded",
  cards,
  since: Number.POSITIVE_INFINITY,
  now: NOW,
});

describe("previous_lane", () => {
  test("is taken from a list read and from a move answer", () => {
    const state = run(documentReview, [
      loaded(makeCard({ id: "task-0001", lane: "revising", previous_lane: "open-for-comment" })),
    ]);
    expect(state.cards["task-0001"]?.previous_lane).toBe("open-for-comment");
    const moved = makeCard({
      id: "task-0001",
      lane: "awaiting-decision",
      revision: 2,
      previous_lane: "revising",
    });
    const after = reducer(state, { type: "moveSucceeded", card: moved, now: NOW });
    expect(after.cards["task-0001"]?.previous_lane).toBe("revising");
  });

  test("is the from of a card.moved event", () => {
    const state = run(defaultWorkflow, [
      loaded(makeCard({ id: "task-0001", lane: "implement", previous_lane: "approve" })),
      {
        type: "eventReceived",
        event: makeEvent("task-0001", "needs-input", 2, { from: "implement" }),
        now: NOW,
      },
    ]);
    expect(state.cards["task-0001"]).toMatchObject({
      lane: "needs-input",
      previous_lane: "implement",
    });
  });

  test("a move in flight leaves it as it was", () => {
    const state = run(defaultWorkflow, [
      loaded(makeCard({ id: "task-0001", lane: "implement", previous_lane: "approve" })),
      { type: "moveStarted", id: "task-0001", lane: "verify" },
    ]);
    expect(state.cards["task-0001"]?.previous_lane).toBe("approve");
  });
});

describe("blocked cards in agent lanes", () => {
  test("a card in Propose freed by its dependency reaching Archive is marked unblocked", () => {
    const state = run(defaultWorkflow, [
      loaded(
        makeCard({ id: "task-0001", lane: "approve" }),
        makeCard({ id: "task-0002", lane: "propose", depends_on: ["task-0001"] }),
      ),
      { type: "eventReceived", event: makeEvent("task-0001", "archive", 2), now: NOW },
    ]);
    expect(state.markers["task-0002"]?.kind).toBe("unblocked");
    expect(state.announcements.map((item) => item.text)).toContain("task-0002 unblocked");
  });

  test("on document-review, Revising is an agent lane and Decided finishes a dependency", () => {
    const state = run(documentReview, [
      loaded(
        makeCard({ id: "task-0001", lane: "awaiting-decision" }),
        makeCard({ id: "task-0002", lane: "revising", depends_on: ["task-0001"] }),
      ),
      { type: "eventReceived", event: makeEvent("task-0001", "decided", 2), now: NOW },
    ]);
    expect(state.markers["task-0002"]?.kind).toBe("unblocked");
  });

  test("a card in a lane that is not an agent lane is never marked unblocked", () => {
    const state = run(documentReview, [
      loaded(
        makeCard({ id: "task-0001", lane: "awaiting-decision" }),
        makeCard({ id: "task-0002", lane: "drafted", depends_on: ["task-0001"] }),
      ),
      { type: "eventReceived", event: makeEvent("task-0001", "decided", 2), now: NOW },
    ]);
    expect(state.markers["task-0002"]).toBeUndefined();
  });
});

describe("a card in a lane the workflow does not have", () => {
  test("is kept, left out of the lanes, and asks once for the workflow to be read again", () => {
    const list = loaded(
      makeCard({ id: "task-0001", lane: "inbox" }),
      makeCard({ id: "task-0002", lane: "drafted" }),
    );
    const state = run(defaultWorkflow, [list]);
    expect(state.cards["task-0002"]?.lane).toBe("drafted");
    expect(state.workflowRereadSeq).toBe(1);
    const view = deriveBoard(state, NOW);
    expect(
      Object.values(view.lanes)
        .flat()
        .map((card) => card.id),
    ).toEqual(["task-0001"]);
    expect(reducer(state, list).workflowRereadSeq).toBe(1);
  });

  test("when the workflow arrives after the cards, the cards ask for a read", () => {
    const state = run(null, [
      loaded(makeCard({ id: "task-0002", lane: "drafted" })),
      { type: "workflowLoaded", workflow: defaultWorkflow },
    ]);
    expect(state.workflowRereadSeq).toBe(1);
  });

  test("a move event to such a lane asks for a card read as well", () => {
    const state = run(defaultWorkflow, [
      loaded(makeCard({ id: "task-0001", lane: "inbox" })),
      { type: "eventReceived", event: makeEvent("task-0001", "drafted", 2), now: NOW },
    ]);
    expect(state.workflowRereadSeq).toBe(1);
    expect(state.rereadSeq).toBe(1);
  });

  test("a workflow that has the lane ends the matter", () => {
    const state = run(defaultWorkflow, [
      loaded(makeCard({ id: "task-0002", lane: "drafted" })),
      { type: "workflowLoaded", workflow: documentReview },
    ]);
    const view = deriveBoard(state, NOW);
    expect(view.lanes["drafted"]?.map((card) => card.id)).toEqual(["task-0002"]);
    expect(state.workflowRereadSeq).toBe(1);
  });
});

describe("workflowLoaded", () => {
  const ask: Action = {
    type: "confirmRequested",
    id: "task-0001",
    to: "implement",
    from: "approve",
    revision: 1,
  };

  test("an equal workflow changes nothing and voids nothing", () => {
    const before = run(defaultWorkflow, [
      loaded(makeCard({ id: "task-0001", lane: "approve" })),
      ask,
    ]);
    const after = reducer(before, {
      type: "workflowLoaded",
      workflow: structuredClone(defaultWorkflow),
    });
    expect(after).toBe(before);
    expect(after.confirm).not.toBeNull();
  });

  test("a different workflow closes an open confirmation as a voided one", () => {
    const before = run(defaultWorkflow, [
      loaded(makeCard({ id: "task-0001", lane: "approve" })),
      ask,
    ]);
    const renamed = variant(defaultWorkflow, (copy) => {
      const lane = copy.lanes.find((candidate) => candidate.slug === "implement");
      if (lane !== undefined) lane.name = "Build";
    });
    const after = reducer(before, { type: "workflowLoaded", workflow: renamed });
    expect(after.confirm).toBeNull();
    expect(after.voided).toEqual({ seq: 1, id: "task-0001" });
    expect(after.workflow).toEqual(renamed);
  });

  test("the first workflow voids nothing", () => {
    const state = run(null, [
      loaded(makeCard({ id: "task-0001", lane: "approve" })),
      ask,
      { type: "workflowLoaded", workflow: defaultWorkflow },
    ]);
    expect(state.voided).toBeNull();
  });

  test("a workflow change never marks cards as unblocked", () => {
    const before = run(defaultWorkflow, [
      loaded(
        makeCard({ id: "task-0001", lane: "approve" }),
        makeCard({ id: "task-0002", lane: "implement", depends_on: ["task-0001"] }),
      ),
    ]);
    const approveIsDone = variant(defaultWorkflow, (copy) => {
      const lane = copy.lanes.find((candidate) => candidate.slug === "approve");
      if (lane !== undefined) lane.kind = "done";
    });
    const after = reducer(before, { type: "workflowLoaded", workflow: approveIsDone });
    expect(after.markers).toEqual({});
    expect(after.announcements).toEqual([]);
    expect(deriveBoard(after, NOW).blocked["implement"]).toEqual([]);
  });

  test("the move announcement and the added announcement use the workflow's lane names", () => {
    const state = run(documentReview, [
      loaded(makeCard({ id: "task-0001", lane: "drafted" })),
      {
        type: "moveSucceeded",
        card: makeCard({ id: "task-0001", lane: "open-for-comment", revision: 2 }),
        now: NOW,
      },
      {
        type: "cardCreated",
        card: makeCard({ id: "task-0002", lane: "drafted" }),
        now: NOW,
      },
    ]);
    expect(state.announcements.map((item) => item.text)).toEqual([
      "task-0001 moved to Open for comment",
      "task-0002 added to Drafted",
    ]);
  });
});
