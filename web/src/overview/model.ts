import type { Overview, OverviewEntry, OverviewGroupId, StuckReason } from "../api/types";
import type { LaneSlug } from "../workflow/types";

/** The page's name of each group, by its id. */
export const GROUP_NAMES: Readonly<Record<OverviewGroupId, string>> = {
  "waiting-on-me": "Waiting on me",
  "agents-working": "Agents working",
  "waiting-outside": "Waiting on the outside",
  stuck: "Stuck",
  "recently-done": "Recently done",
};

/** A stuck reason in words; `lane-aged` names the card's lane. */
export function reasonText(reason: StuckReason, laneName: string): string {
  switch (reason) {
    case "run-failed":
      return "Run failed";
    case "run-stalled":
      return "Run stalled";
    case "run-aged":
      return "Run open too long";
    case "outcome-not-moved":
      return "Waiting to be moved";
    case "lane-aged":
      return `In ${laneName} too long`;
  }
}

/** One card of one board: card ids are numbered per board, so the board's key is part of it. */
export function entryKey(board: string, id: string): string {
  return `${board}/${id}`;
}

/** A selector for every entry of one card, in the page's order. */
export function entrySelector(board: string, id: string): string {
  return `[data-entry="${entryKey(board, id).replace(/["\\]/g, "\\$&")}"]`;
}

/** The keys of the boards with an entry in `Waiting on me`, in the answer's order, once each. */
export function decisionBoards(answer: Overview | null): string[] {
  const keys: string[] = [];
  for (const entry of answer?.groups.find((group) => group.group === "waiting-on-me")?.entries ??
    []) {
    if (!keys.includes(entry.card.board)) keys.push(entry.card.board);
  }
  return keys;
}

/** The card's entry in the answer, from any group, if it has one. */
export function findEntry(
  answer: Overview | null,
  board: string,
  id: string,
): OverviewEntry | undefined {
  for (const group of answer?.groups ?? []) {
    const entry = group.entries.find((item) => item.card.board === board && item.card.id === id);
    if (entry !== undefined) return entry;
  }
  return undefined;
}

/** A decision waiting for the owner's confirmation: the card as it was when it was asked. */
export interface Asked {
  board: string;
  id: string;
  from: LaneSlug;
  to: LaneSlug;
  revision: number;
}

/**
 * A confirmation applies to the card as it was: it holds while the newest answer shows the card
 * in the same lane at the same revision, and not once the card is gone from it.
 */
export function askedStillHolds(asked: Asked, answer: Overview | null): boolean {
  const entry = findEntry(answer, asked.board, asked.id);
  return (
    entry !== undefined && entry.card.lane === asked.from && entry.card.revision === asked.revision
  );
}

/** A decision whose move succeeded: the card as its entry showed it when the decision was made. */
export interface Decided {
  revision: number;
  lane: LaneSlug;
}

/**
 * The decisions the answer does not reflect yet: those whose card it still shows at the revision
 * and in the lane the entry had. The others are dropped (the card changed, or its entry is gone).
 */
export function notYetShown(
  decided: Readonly<Record<string, Decided>>,
  answer: Overview | null,
): Record<string, Decided> {
  const kept: Record<string, Decided> = {};
  for (const [key, was] of Object.entries(decided)) {
    const slash = key.indexOf("/");
    const entry = findEntry(answer, key.slice(0, slash), key.slice(slash + 1));
    if (
      entry !== undefined &&
      entry.card.revision === was.revision &&
      entry.card.lane === was.lane
    ) {
      kept[key] = was;
    }
  }
  return kept;
}

/** Where the focus goes when the entry that had it is gone from its group. */
export type FocusTarget =
  | { kind: "entry"; group: OverviewGroupId; key: string }
  | { kind: "heading"; group: OverviewGroupId };

/**
 * The owner works down a list and keeps his place: the entry after the removed one in its group
 * as the earlier answer had them, that is still in the group, else the one before it, else the
 * group's heading.
 */
export function focusAfterRemoval(
  before: Overview | null,
  after: Overview | null,
  group: OverviewGroupId,
  key: string,
): FocusTarget {
  const keysOf = (answer: Overview | null) =>
    (answer?.groups.find((item) => item.group === group)?.entries ?? []).map((entry) =>
      entryKey(entry.card.board, entry.card.id),
    );
  const old = keysOf(before);
  const now = new Set(keysOf(after));
  const at = old.indexOf(key);
  if (at >= 0) {
    const next = old.slice(at + 1).find((candidate) => now.has(candidate));
    if (next !== undefined) return { kind: "entry", group, key: next };
    const previous = old
      .slice(0, at)
      .reverse()
      .find((candidate) => now.has(candidate));
    if (previous !== undefined) return { kind: "entry", group, key: previous };
  }
  const first = keysOf(after)[0];
  if (at < 0 && first !== undefined) return { kind: "entry", group, key: first };
  return { kind: "heading", group };
}

/**
 * The answer without the entries of boards the page learned were deleted (add-board-delete): an
 * answer read before the deletion may still hold them, and none of them may be shown or acted on
 * meanwhile. Each group's `count` drops by the entries taken out.
 */
export function withoutBoards(answer: Overview | null, gone: ReadonlySet<string>): Overview | null {
  if (answer === null || gone.size === 0) return answer;
  let changed = false;
  const groups = answer.groups.map((group) => {
    const entries = group.entries.filter((entry) => !gone.has(entry.card.board));
    if (entries.length === group.entries.length) return group;
    changed = true;
    return { ...group, entries, count: group.count - (group.entries.length - entries.length) };
  });
  return changed ? { ...answer, groups } : answer;
}
