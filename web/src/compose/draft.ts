import { emptyValues } from "./build";
import type { ComposerValues, Errors } from "./build";

/**
 * Everything the add-card composer holds between keystrokes. `Board` owns it, so the composer's
 * view can be drawn again (in another lane, say) without losing what was typed or a create that
 * is still waiting.
 */
export interface DraftState {
  values: ComposerValues;
  errors: Errors;
  /** A create is waiting for its answer. */
  busy: boolean;
  /** `More fields` holds Repo, Source and Depends on; it is closed whenever the composer opens. */
  moreOpen: boolean;
  /** Counts up whenever the draft is reset, so that an answer to a create from before it is ignored. */
  epoch: number;
}

export type DraftAction =
  | { type: "set"; values: Partial<ComposerValues> }
  | { type: "invalid"; errors: Errors; openMore: boolean }
  /** The create was sent: typed values stay visible while the request waits. */
  | { type: "sent" }
  /** The create succeeded: reset the draft for the next time the composer opens. */
  | { type: "created"; epoch: number }
  /** The create failed: end the wait, keep the values, and reveal populated optional fields. */
  | { type: "failed"; epoch: number }
  | { type: "toggleMore" }
  | { type: "reset" };

export function initialDraft(): DraftState {
  return { values: emptyValues, errors: {}, busy: false, moreOpen: false, epoch: 0 };
}

export function draftReducer(state: DraftState, action: DraftAction): DraftState {
  switch (action.type) {
    case "set":
      return { ...state, values: { ...state.values, ...action.values } };
    case "invalid":
      return {
        ...state,
        errors: action.errors,
        // A flagged field must be seen: the disclosure opens when it holds the flagged one.
        moreOpen: state.moreOpen || action.openMore,
      };
    case "sent":
      return { ...state, errors: {}, busy: true };
    case "created":
      if (action.epoch !== state.epoch) return state;
      return { ...initialDraft(), epoch: state.epoch + 1 };
    case "failed": {
      // A composer closed since the create was sent is not changed by its answer.
      if (action.epoch !== state.epoch) return state;
      const { values } = state;
      return {
        ...state,
        busy: false,
        // Any value in a hidden optional field must be seen so the user can inspect or fix it.
        moreOpen:
          state.moreOpen ||
          values.repo !== "" ||
          values.source !== "" ||
          values.dependsOn.length > 0,
      };
    }
    case "toggleMore":
      return { ...state, moreOpen: !state.moreOpen };
    case "reset":
      return { ...initialDraft(), epoch: state.epoch + 1 };
  }
}
