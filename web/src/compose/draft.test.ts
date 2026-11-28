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

  test("sending clears the fields at once and waits; a created card ends the wait", () => {
    const sending = draftReducer(
      { ...initialDraft(), values: typed, moreOpen: true },
      { type: "sent" },
    );
    expect(sending).toMatchObject({ values: emptyValues, busy: true, errors: {} });
    expect(draftReducer(sending, { type: "created", epoch: 0 })).toMatchObject({
      busy: false,
      moreOpen: false,
    });
  });

  test("a failed create gives the sent values back unless something was typed meanwhile", () => {
    const sending = draftReducer({ ...initialDraft(), values: typed }, { type: "sent" });
    const back = draftReducer(sending, { type: "failed", sent: typed, epoch: 0 });
    expect(back.values).toEqual(typed);
    expect(back.moreOpen).toBe(true);
    const typedMeanwhile = draftReducer(sending, { type: "set", values: { title: "Other" } });
    expect(
      draftReducer(typedMeanwhile, { type: "failed", sent: typed, epoch: 0 }).values.title,
    ).toBe("Other");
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
    expect(draftReducer(closed, { type: "failed", sent: typed, epoch: 0 })).toBe(closed);
    expect(draftReducer(closed, { type: "created", epoch: 0 })).toBe(closed);
  });
});
