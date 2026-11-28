// `card.commented` on the board: the card's open questions follow the event, nothing else does
// (task 5.2).
import { describe, expect, test } from "vitest";
import type { Card, CardCommentedEvent } from "../api/types";
import { parseEvent } from "../live/stream";
import { makeCard, makeEvent } from "../test/factory";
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

// Review round 1, item 1: every path that replaces a held card keeps the comment keys of the side
// with the higher `comment_count` (on a tie, the side that arrived last).
describe("comment keys against every path that replaces a card", () => {
  const asked = commented();
  const withQuestion = (revision: number) =>
    makeCard({ id: A, revision, comment_count: 1, open_questions: ["c1"] });
  const withoutQuestion = (revision: number) =>
    makeCard({ id: A, revision, comment_count: 0, open_questions: [] });
  const start = () => run([loaded([withoutQuestion(1)])]);
  const open = (state: BoardState) => state.cards[A]?.open_questions;

  const paths: { name: string; replace: (card: Card) => Action }[] = [
    { name: "a list read", replace: (card) => loaded([card], 0) },
    { name: "a card read", replace: (card) => ({ type: "cardRead", card, now: NOW }) },
    {
      name: "a move's answer",
      replace: (card) => ({ type: "moveSucceeded", card: { ...card, lane: "propose" }, now: NOW }),
    },
    { name: "a save's answer", replace: (card) => ({ type: "cardSaved", card, now: NOW }) },
  ];

  for (const path of paths) {
    test(`${path.name} that predates the question does not take it away`, () => {
      const state = run(
        [{ type: "commented", event: asked }, path.replace(withoutQuestion(2))],
        start(),
      );
      expect(state.cards[A]?.revision).toBe(2);
      expect(open(state)).toEqual(["c1"]);
      expect(state.cards[A]?.comment_count).toBe(1);
    });

    test(`${path.name} that holds the question, before the event, keeps it`, () => {
      const state = run(
        [path.replace(withQuestion(2)), { type: "commented", event: asked }],
        start(),
      );
      expect(open(state)).toEqual(["c1"]);
    });

    test(`${path.name} with more comments than the held card wins`, () => {
      const state = run([{ type: "commented", event: asked }], start());
      const answered = makeCard({ id: A, revision: 2, comment_count: 2, open_questions: [] });
      expect(open(reducer(state, path.replace(answered)))).toEqual([]);
    });

    test(`${path.name} with the same count, arriving last, is taken`, () => {
      const state = run([{ type: "commented", event: asked }], start());
      const same = makeCard({ id: A, revision: 2, comment_count: 1, open_questions: [] });
      expect(open(reducer(state, path.replace(same)))).toEqual([]);
    });
  }

  test("an older comment event after a newer read changes nothing", () => {
    const state = run(
      [
        loaded([makeCard({ id: A, revision: 1, comment_count: 2, open_questions: [] })], 0),
        { type: "commented", event: asked },
      ],
      start(),
    );
    expect(open(state)).toEqual([]);
    expect(state.cards[A]?.comment_count).toBe(2);
  });

  test("sequence (a): a move event before the list read that holds the question", () => {
    const before = start();
    const since = before.mutation;
    const state = run(
      [
        // The stream dropped; meanwhile the agent asked c1 and moved the card.
        { type: "eventReceived", event: makeEvent(A, "propose", 2, { from: "inbox" }), now: NOW },
        {
          type: "listLoaded",
          cards: [{ ...withQuestion(2), lane: "propose" }],
          since,
          now: NOW,
        },
      ],
      before,
    );
    expect(state.cards[A]?.lane).toBe("propose");
    expect(open(state)).toEqual(["c1"]);
  });

  test("sequence (b): a card read answered before the question arrives after its event", () => {
    const state = run(
      [
        { type: "commented", event: asked },
        { type: "cardRead", card: withoutQuestion(2), now: NOW },
      ],
      start(),
    );
    expect(state.cards[A]?.revision).toBe(2);
    expect(open(state)).toEqual(["c1"]);
  });
});
