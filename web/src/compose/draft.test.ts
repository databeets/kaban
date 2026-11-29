import { describe, expect, test } from "vitest";
import { emptyValues } from "./build";
import type { ComposerValues } from "./build";
import { draftReducer, initialDraft } from "./draft";

const typed: ComposerValues = { ...emptyValues, title: "Half typed", repo: "a/b" };

describe("the composer's draft", () => {
  test("starts empty with More fields closed", () => {
    expect(initialDraft()).toEqual({
      values: emptyValues,
      errors: {},
      busy: false,
      moreOpen: false,
      epoch: 0,
    });
  });

  test("keeps what is typed, one field at a time", () => {
    let state = draftReducer(initialDraft(), { type: "set", values: { title: "Half" } });
    state = draftReducer(state, { type: "set", values: { goal: "g1" } });
    expect(state.values).toMatchObject({ title: "Half", goal: "g1" });
  });

  test("sending keeps the typed values while waiting; a created card resets the draft", () => {
    const sending = draftReducer(
      { ...initialDraft(), values: typed, errors: { title: "bad" }, moreOpen: true },
      { type: "sent" },
    );
    expect(sending).toMatchObject({ values: typed, busy: true, errors: {}, moreOpen: true });
    expect(draftReducer(sending, { type: "created", epoch: 0 })).toEqual({
      ...initialDraft(),
      epoch: 1,
    });
  });

  test("a failed create ends the wait, preserves values, and opens More fields when populated", () => {
    const sending = draftReducer({ ...initialDraft(), values: typed }, { type: "sent" });
    const failed = draftReducer(sending, { type: "failed", epoch: 0 });
    expect(failed.busy).toBe(false);
    expect(failed.values).toEqual(typed);
    expect(failed.moreOpen).toBe(true);
    const plain = draftReducer(
      { ...initialDraft(), values: { ...emptyValues, title: "Plain" } },
      { type: "sent" },
    );
    const plainFailed = draftReducer(plain, { type: "failed", epoch: 0 });
    expect(plainFailed.busy).toBe(false);
    expect(plainFailed.values.title).toBe("Plain");
    expect(plainFailed.moreOpen).toBe(false);
  });

  test("a flagged hidden field opens More fields, and reset forgets everything", () => {
    const flagged = draftReducer(initialDraft(), {
      type: "invalid",
      errors: { repo: "bad" },
      openMore: true,
    });
    expect(flagged.moreOpen).toBe(true);
    expect(draftReducer(flagged, { type: "toggleMore" }).moreOpen).toBe(false);
    expect(draftReducer({ ...flagged, values: typed }, { type: "reset" })).toEqual({
      ...initialDraft(),
      epoch: 1,
    });
  });

  test("the answer to a create from before a reset is ignored", () => {
    const sending = draftReducer({ ...initialDraft(), values: typed }, { type: "sent" });
    const closed = draftReducer(sending, { type: "reset" });
    expect(draftReducer(closed, { type: "failed", epoch: 0 })).toBe(closed);
    expect(draftReducer(closed, { type: "created", epoch: 0 })).toBe(closed);
  });
});
