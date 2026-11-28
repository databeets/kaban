// `card.commented` on the board: the card's open questions follow the event, nothing else does
// (task 5.2).
import { describe, expect, test } from "vitest";
import type { CardCommentedEvent } from "../api/types";
import { parseEvent } from "../live/stream";
import { makeCard } from "../test/factory";
import { defaultWorkflow } from "../workflow/fixtures";
import type { Action, BoardState } from "./state";
import { initialState, reducer } from "./state";

const NOW = Date.parse("2026-02-01T00:00:00Z");
const A = "task-0001";

function run(actions: Action[], from: BoardState = initialState(defaultWorkflow)): BoardState {
  return actions.reduce(reducer, from);
}

const loaded = (
  cards: ReturnType<typeof makeCard>[],
  since = Number.POSITIVE_INFINITY,
): Action => ({
  type: "listLoaded",
  cards,
  since,
  now: NOW,
});

function commented(overrides: Partial<CardCommentedEvent> = {}): CardCommentedEvent {
  return {
    id: "evt-1",
    at: "2026-01-02T00:00:00Z",
    source: "board",
    kind: "card.commented",
    board: "alpha",
    card: A,
    lane: "inbox",
    comment: "c1",
    comment_kind: "question",
    answers: null,
    comment_count: 1,
    open_questions: ["c1"],
    key: `${A}:comment:c1`,
    actor: "agent:writer",
    ...overrides,
  };
}

describe("card.commented", () => {
  test("a question sets the card's open questions, without a mark or a read", () => {
    const before = run([loaded([makeCard({ id: A })])]);
    const after = reducer(before, { type: "commented", event: commented() });
    expect(after.cards[A]?.open_questions).toEqual(["c1"]);
    expect(after.cards[A]?.comment_count).toBe(1);
    expect(after.cards[A]?.revision).toBe(1);
    expect(after.markers).toEqual({});
    expect(after.rereadSeq).toBe(before.rereadSeq);
  });

  test("an answer takes the question away", () => {
    const state = run([
      loaded([makeCard({ id: A, comment_count: 1, open_questions: ["c1"] })]),
      {
        type: "commented",
        event: commented({
          comment: "c2",
          comment_kind: "answer",
          answers: "c1",
          comment_count: 2,
          open_questions: [],
        }),
      },
    ]);
    expect(state.cards[A]?.open_questions).toEqual([]);
    expect(state.cards[A]?.comment_count).toBe(2);
  });

  test("an event for a card the page does not hold changes nothing and reads nothing", () => {
    const before = run([loaded([makeCard({ id: A })])]);
    const after = reducer(before, {
      type: "commented",
      event: commented({ card: "task-0002" }),
    });
    expect(after).toBe(before);
  });

  test("a list read taken after the event replaces the value", () => {
    const state = run([loaded([makeCard({ id: A })]), { type: "commented", event: commented() }]);
    const after = reducer(
      state,
      loaded([makeCard({ id: A, comment_count: 2, open_questions: [] })], state.mutation),
    );
    expect(after.cards[A]?.open_questions).toEqual([]);
  });

  test("a list read started before the event does not take the question away", () => {
    const before = run([loaded([makeCard({ id: A })])]);
    const since = before.mutation;
    const state = reducer(before, { type: "commented", event: commented() });
    const after = reducer(state, loaded([makeCard({ id: A })], since));
    expect(after.cards[A]?.open_questions).toEqual(["c1"]);
  });

  test("the stream reads a comment event, and refuses a malformed one", () => {
    expect(parseEvent(JSON.stringify(commented()))).toEqual(commented());
    expect(parseEvent(JSON.stringify({ ...commented(), extra: 1 }))).toEqual(commented());
    for (const broken of [
      { ...commented(), open_questions: "c1" },
      { ...commented(), card: "nope" },
      { ...commented(), comment_kind: "note" },
      { ...commented(), comment_count: "1" },
    ]) {
      expect(parseEvent(JSON.stringify(broken))).toBeNull();
    }
  });
});
