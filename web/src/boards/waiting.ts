import type { Card, CardEvent } from "../api/types";
import type { LaneSlug } from "../workflow/types";

interface Entry {
  lane: LaneSlug;
  revision: number;
  /** The page's change counter when this entry was last set by an event; 0 when set by a read. */
  stamp: number;
}

/** Per board key, per card id: where the card is and at which revision. */
export type WaitingIndex = Record<string, Record<string, Entry>>;

export const MAX_PARALLEL_READS = 4;

/**
 * The cards of a board in its `gate` lanes (`gateLanes`, from its workflow). `undefined` for a
 * board whose workflow is not known: nothing is counted then, and the badge stays away.
 */
export function waitingCount(
  index: WaitingIndex,
  boardKey: string,
  gateLanes: ReadonlySet<LaneSlug> | undefined,
): number {
  if (gateLanes === undefined) return 0;
  const entries = Object.values(index[boardKey] ?? {});
  return entries.filter((entry) => gateLanes.has(entry.lane)).length;
}

/**
 * Replaces a board's map with what a list read returned, never lowering a card's revision. An
 * entry set by an event after the read started (`stamp` above `since`) is newer than the list and
 * stays, even when the list does not have it.
 */
export function replaceBoard(
  index: WaitingIndex,
  boardKey: string,
  cards: readonly Card[],
  since: number = Number.POSITIVE_INFINITY,
): WaitingIndex {
  const previous = index[boardKey] ?? {};
  const next: Record<string, Entry> = {};
  for (const card of cards) {
    const known = previous[card.id];
    next[card.id] =
      known !== undefined && known.revision > card.revision
        ? known
        : { lane: card.lane, revision: card.revision, stamp: 0 };
  }
  for (const [id, entry] of Object.entries(previous)) {
    if (next[id] === undefined && entry.stamp > since) next[id] = entry;
  }
  return { ...index, [boardKey]: next };
}

/** Keeps only the boards that still exist. */
export function keepBoards(index: WaitingIndex, keys: readonly string[]): WaitingIndex {
  return Object.fromEntries(Object.entries(index).filter(([key]) => keys.includes(key)));
}

export function applyEvent(
  index: WaitingIndex,
  event: CardEvent,
  stamp: number = 0,
): { index: WaitingIndex; unknownBoard: boolean } {
  const board = index[event.board];
  if (board === undefined) return { index, unknownBoard: true };
  const known = board[event.card];
  if (known !== undefined && known.revision >= event.revision)
    return { index, unknownBoard: false };
  return {
    index: {
      ...index,
      [event.board]: {
        ...board,
        [event.card]: { lane: event.lane, revision: event.revision, stamp },
      },
    },
    unknownBoard: false,
  };
}

/** Runs `read` for every key with at most `limit` in flight; results are in key order. */
export async function readAll<T>(
  keys: readonly string[],
  read: (key: string) => Promise<T>,
  limit: number = MAX_PARALLEL_READS,
): Promise<T[]> {
  const results = new Array<T>(keys.length);
  let next = 0;
  const worker = async () => {
    while (next < keys.length) {
      const position = next;
      next += 1;
      results[position] = await read(keys[position] as string);
    }
  };
  await Promise.all(Array.from({ length: Math.min(limit, keys.length) }, worker));
  return results;
}
