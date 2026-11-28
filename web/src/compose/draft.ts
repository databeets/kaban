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
}

export type DraftAction =
  | { type: "set"; values: Partial<ComposerValues> }
  | { type: "invalid"; errors: Errors; openMore: boolean }
  /** The create was sent: the fields are cleared at once, so what is typed next is the next card. */
  | { type: "sent" }
  | { type: "created" }
  /** The create failed: the sent values come back unless something else was typed meanwhile. */
  | { type: "failed"; sent: ComposerValues }
  | { type: "toggleMore" }
  | { type: "reset" };

export function initialDraft(): DraftState {
  return { values: emptyValues, errors: {}, busy: false, moreOpen: false };
}

function isEmpty(values: ComposerValues): boolean {
  return JSON.stringify(values) === JSON.stringify(emptyValues);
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
      return { ...state, errors: {}, busy: true, values: emptyValues };
    case "created":
      return { ...state, busy: false, moreOpen: false };
    case "failed": {
      const { sent } = action;
      return {
        ...state,
        busy: false,
        values: isEmpty(state.values) ? sent : state.values,
        // A value put back into a hidden field must be seen.
        moreOpen:
          state.moreOpen || sent.repo !== "" || sent.source !== "" || sent.dependsOn.length > 0,
      };
    }
    case "toggleMore":
      return { ...state, moreOpen: !state.moreOpen };
    case "reset":
      return initialDraft();
  }
}
