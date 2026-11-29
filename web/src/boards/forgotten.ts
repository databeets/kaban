/**
 * Which boards the page has learned were deleted, and when, counted in the page's own steps. A
 * read of the board list or of a board's cards notes the step at which it started; its answer
 * then does not bring back a board deleted after that step: the answer is older than the
 * deletion. A board created again with the same key and read after the deletion is read as
 * usual.
 */
export interface Forgotten {
  /** Counts up with each deletion the page learns of. */
  step: number;
  /** Per board key, the step of its latest deletion. */
  at: Readonly<Record<string, number>>;
}

export const NOTHING_FORGOTTEN: Forgotten = { step: 0, at: {} };

/** The page learned that `key` was deleted. */
export function forget(state: Forgotten, key: string): Forgotten {
  const step = state.step + 1;
  return { step, at: { ...state.at, [key]: step } };
}

/** Whether an answer about `key` to a read started at `started` is older than its deletion. */
export function isStale(state: Forgotten, key: string, started: number): boolean {
  return (state.at[key] ?? 0) > started;
}

/** The boards of a list answer to a read started at `started`, without those deleted since. */
export function liveBoards<T extends { key: string }>(
  state: Forgotten,
  boards: readonly T[],
  started: number,
): T[] {
  return boards.filter((board) => !isStale(state, board.key, started));
}
