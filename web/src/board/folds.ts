import { useCallback, useState } from "react";
import type { LaneSlug, Workflow } from "../workflow/types";

export interface Folds {
  /** The rails the user has opened. */
  openRails: ReadonlySet<LaneSlug>;
  /** The lanes of kind `done` that show their cards older than a week. */
  olderShown: ReadonlySet<LaneSlug>;
  openRail: (slug: LaneSlug) => void;
  closeRail: (slug: LaneSlug) => void;
  toggleOlder: (slug: LaneSlug) => void;
  /** Shows the older cards of a lane of kind `done` (jumping to a card among them). */
  showOlder: (slug: LaneSlug) => void;
}

interface State {
  open: ReadonlySet<LaneSlug>;
  older: ReadonlySet<LaneSlug>;
  /** The workflow the sets were last fitted to. */
  workflow: Workflow | null;
}

const without = (set: ReadonlySet<LaneSlug>, slug: LaneSlug): Set<LaneSlug> => {
  const next = new Set(set);
  next.delete(slug);
  return next;
};

/**
 * Which rails are open and which done lanes show their older cards. Everything starts closed,
 * and the board is remounted for each board shown, so rails are closed whenever a board is shown.
 * When the workflow is replaced, a lane that is a rail before and after keeps its state, and one
 * that stopped being a rail or a lane of kind `done` forgets it.
 */
export function useFolds(workflow: Workflow | null): Folds {
  const [state, setState] = useState<State>({ open: new Set(), older: new Set(), workflow });
  let current = state;
  if (workflow !== state.workflow) {
    // Adjusted while rendering, so that a redraw never shows a stale fold for one frame.
    const rails = new Set(
      (workflow?.lanes ?? []).filter((lane) => lane.display === "rail").map((lane) => lane.slug),
    );
    const done = new Set(
      (workflow?.lanes ?? []).filter((lane) => lane.kind === "done").map((lane) => lane.slug),
    );
    current = {
      open: new Set([...state.open].filter((slug) => rails.has(slug))),
      older: new Set([...state.older].filter((slug) => done.has(slug))),
      workflow,
    };
    setState(current);
  }
  const openRail = useCallback((slug: LaneSlug) => {
    setState((before) => ({ ...before, open: new Set(before.open).add(slug) }));
  }, []);
  const closeRail = useCallback((slug: LaneSlug) => {
    setState((before) => ({ ...before, open: without(before.open, slug) }));
  }, []);
  const toggleOlder = useCallback((slug: LaneSlug) => {
    setState((before) => ({
      ...before,
      older: before.older.has(slug) ? without(before.older, slug) : new Set(before.older).add(slug),
    }));
  }, []);
  const showOlder = useCallback((slug: LaneSlug) => {
    setState((before) => ({ ...before, older: new Set(before.older).add(slug) }));
  }, []);
  return {
    showOlder,
    openRails: current.open,
    olderShown: current.older,
    openRail,
    closeRail,
    toggleOlder,
  };
}
