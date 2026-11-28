import type { Card } from "../api/types";
import { CARD_ID, compareCardIds } from "../api/ids";
import { LANE_SLUGS } from "../lanes";
import type { LaneSlug } from "../lanes";
import type { BoardState, Marker } from "./state";

export const WEEK_MS = 7 * 24 * 60 * 60 * 1000;

/** A dependency that has not reached Archive. `lane` is null for a card the page does not hold. */
export interface Blocker {
  id: string;
  lane: LaneSlug | null;
  /** The entry is not a card id. */
  unreadable?: boolean;
}

export interface DependencyRef {
  id: string;
  done: boolean;
  lane: LaneSlug | null;
  /** The entry is not a card id. */
  unreadable?: boolean;
}

export interface BoardView {
  /** Cards by lane as shown (a card being moved is in its target lane), oldest first. */
  lanes: Record<LaneSlug, Card[]>;
  /** Implement without its blocked cards, and its blocked cards. */
  work: Card[];
  blocked: Card[];
  archiveRecent: Card[];
  archiveOlder: Card[];
  blockersOf: (card: Card) => Blocker[];
  dependenciesOf: (card: Card) => DependencyRef[];
  markerOf: (id: string) => Marker | undefined;
  /** The lane a card is shown in. */
  laneOf: (id: string) => LaneSlug | undefined;
  cardOf: (id: string) => Card | undefined;
}

type Cards = Record<string, Card>;

function blockersWith(card: Card, laneOf: (id: string) => LaneSlug | undefined) {
  const open: Blocker[] = [];
  for (const id of card.depends_on) {
    // An entry that is not a card id cannot be looked up: it stays open until a read drops it.
    if (!CARD_ID.test(id)) {
      open.push({ id, lane: null, unreadable: true });
      continue;
    }
    const lane = laneOf(id);
    if (lane !== "archive") open.push({ id, lane: lane ?? null });
  }
  return open;
}

/** The Implement cards (by confirmed lane) that have at least one dependency outside Archive. */
export function blockedImplementIds(cards: Cards): Set<string> {
  const laneOf = (id: string) => cards[id]?.lane;
  const ids = new Set<string>();
  for (const card of Object.values(cards)) {
    if (card.lane === "implement" && blockersWith(card, laneOf).length > 0) ids.add(card.id);
  }
  return ids;
}

export function deriveBoard(
  state: Pick<BoardState, "cards" | "pending" | "markers">,
  now: number,
  /** The forward-only clock, which the marks are measured on; defaults to `now`. */
  mono: number = now,
): BoardView {
  const { cards, pending, markers } = state;
  const laneOf = (id: string): LaneSlug | undefined => pending[id] ?? cards[id]?.lane;
  const lanes = Object.fromEntries(LANE_SLUGS.map((slug) => [slug, [] as Card[]])) as Record<
    LaneSlug,
    Card[]
  >;
  for (const card of Object.values(cards)) {
    lanes[laneOf(card.id) ?? card.lane].push(card);
  }
  for (const list of Object.values(lanes)) list.sort((a, b) => compareCardIds(a.id, b.id));

  const blockersOf = (card: Card): Blocker[] => blockersWith(card, laneOf);
  const work = lanes.implement.filter((card) => blockersOf(card).length === 0);
  const blocked = lanes.implement.filter((card) => blockersOf(card).length > 0);

  // A card dropped on Archive counts as archived now, before the server says so.
  const archivedAt = (card: Card): number =>
    pending[card.id] === "archive" ? now : Date.parse(card.updated);
  const archiveRecent: Card[] = [];
  const archiveOlder: Card[] = [];
  for (const card of lanes.archive) {
    (now - archivedAt(card) > WEEK_MS ? archiveOlder : archiveRecent).push(card);
  }

  return {
    lanes,
    work,
    blocked,
    archiveRecent,
    archiveOlder,
    blockersOf,
    dependenciesOf: (card) =>
      card.depends_on.map((id) => {
        if (!CARD_ID.test(id)) return { id, done: false, lane: null, unreadable: true };
        const lane = laneOf(id);
        return { id, done: lane === "archive", lane: lane ?? null };
      }),
    markerOf: (id) => {
      const marker = markers[id];
      return marker !== undefined && marker.until > mono ? marker : undefined;
    },
    laneOf,
    cardOf: (id) => cards[id],
  };
}
