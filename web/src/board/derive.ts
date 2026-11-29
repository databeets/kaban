import { ACTOR } from "../api/client";
import type { Card } from "../api/types";
import { CARD_ID, compareCardIds } from "../api/ids";
import { actorKind, allowedTargets, lanesOfKind } from "../workflow/rules";
import type { LaneSlug, Workflow } from "../workflow/types";
import { wordingFor } from "../workflow/wording";
import type { Tone } from "../workflow/wording";
import type { BoardState, Marker } from "./state";

export const WEEK_MS = 7 * 24 * 60 * 60 * 1000;

/** What the page draws for a board whose workflow it does not hold: no lanes. */
const NO_WORKFLOW: Workflow = {
  start: "",
  lanes: [],
  transitions: [],
  actors: { owner: [], dispatcher: [] },
};

/** A dependency that has not reached a lane of kind `done`. `lane` is null for a card the page does not hold. */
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
  workflow: Workflow;
  /** Cards by lane of the workflow as shown (a card being moved is in its target lane): by card number, and newest first in a lane of kind `done`. */
  lanes: Record<LaneSlug, Card[]>;
  /** Of each lane of kind `agent`: its cards without an open dependency, and its blocked cards. */
  work: Record<LaneSlug, Card[]>;
  blocked: Record<LaneSlug, Card[]>;
  /** Of each lane of kind `done`: its cards not older than a week, and the older ones. */
  recent: Record<LaneSlug, Card[]>;
  older: Record<LaneSlug, Card[]>;
  blockersOf: (card: Card) => Blocker[];
  dependenciesOf: (card: Card) => DependencyRef[];
  markerOf: (id: string) => Marker | undefined;
  /** The lane a card is shown in; `undefined` for a card in a lane the workflow does not have. */
  laneOf: (id: string) => LaneSlug | undefined;
  cardOf: (id: string) => Card | undefined;
  /** The lanes the workflow allows the app as targets for the card, in the workflow's order. */
  allowedOf: (id: string) => LaneSlug[];
  /** The lane's name in the workflow. */
  nameOf: (slug: LaneSlug) => string;
  /** How the lane is coloured; `plain` for a lane the workflow does not have. */
  toneOf: (slug: LaneSlug) => Tone;
}

type Cards = Record<string, Card>;

function blockersWith(
  card: Card,
  laneOf: (id: string) => LaneSlug | undefined,
  done: ReadonlySet<LaneSlug>,
) {
  const open: Blocker[] = [];
  for (const id of card.depends_on) {
    // An entry that is not a card id cannot be looked up: it stays open until a read drops it.
    if (!CARD_ID.test(id)) {
      open.push({ id, lane: null, unreadable: true });
      continue;
    }
    const lane = laneOf(id);
    if (lane === undefined || !done.has(lane)) open.push({ id, lane: lane ?? null });
  }
  return open;
}

/** The cards in lanes of kind `agent` (by confirmed lane) that have at least one open dependency. */
export function blockedAgentIds(cards: Cards, workflow: Workflow | null): Set<string> {
  const ids = new Set<string>();
  if (workflow === null) return ids;
  const agent = lanesOfKind(workflow, "agent");
  const done = lanesOfKind(workflow, "done");
  const laneOf = (id: string) => {
    const lane = cards[id]?.lane;
    return lane !== undefined && workflow.lanes.some((candidate) => candidate.slug === lane)
      ? lane
      : undefined;
  };
  for (const card of Object.values(cards)) {
    if (agent.has(card.lane) && blockersWith(card, laneOf, done).length > 0) ids.add(card.id);
  }
  return ids;
}

/** The count a lane shows: `<recent>/<total>` for a lane of kind `done`, the total otherwise. */
export function countText(view: BoardView, slug: LaneSlug): string {
  const total = view.lanes[slug]?.length ?? 0;
  const recent = view.recent[slug];
  return recent === undefined ? String(total) : `${String(recent.length)}/${String(total)}`;
}

export function deriveBoard(
  state: Pick<BoardState, "cards" | "pending" | "markers" | "workflow">,
  now: number,
  /** The forward-only clock, which the marks are measured on; defaults to `now`. */
  mono: number = now,
): BoardView {
  const { cards, pending, markers } = state;
  const workflow = state.workflow ?? NO_WORKFLOW;
  const known = new Set(workflow.lanes.map((lane) => lane.slug));
  const agent = lanesOfKind(workflow, "agent");
  const done = lanesOfKind(workflow, "done");
  const kind = actorKind(workflow, ACTOR);

  const laneOf = (id: string): LaneSlug | undefined => {
    const lane = pending[id] ?? cards[id]?.lane;
    return lane !== undefined && known.has(lane) ? lane : undefined;
  };
  const lanes: Record<LaneSlug, Card[]> = Object.fromEntries(
    workflow.lanes.map((lane) => [lane.slug, [] as Card[]]),
  );
  for (const card of Object.values(cards)) {
    const lane = laneOf(card.id);
    if (lane !== undefined) lanes[lane]?.push(card);
  }
  for (const list of Object.values(lanes)) list.sort((a, b) => compareCardIds(a.id, b.id));
  // A lane of kind `done` lists its most recently updated card first. A card the page is moving in
  // ranks above all others until the answer; a time that cannot be read ranks last; ties go by
  // the highest card number. Each time is read once, before the sort.
  const times = new Map<string, number>();
  const timeOf = (card: Card): number => times.get(card.id) ?? Number.NaN;
  const byRecency = (a: Card, b: Card): number => {
    const movingA = pending[a.id] !== undefined;
    const movingB = pending[b.id] !== undefined;
    if (movingA !== movingB) return movingA ? -1 : 1;
    if (!movingA) {
      const timeA = timeOf(a);
      const timeB = timeOf(b);
      const readableA = !Number.isNaN(timeA);
      const readableB = !Number.isNaN(timeB);
      if (readableA !== readableB) return readableA ? -1 : 1;
      if (readableA && timeA !== timeB) return timeB - timeA;
    }
    return compareCardIds(b.id, a.id);
  };
  for (const [slug, list] of Object.entries(lanes)) {
    if (!done.has(slug)) continue;
    for (const card of list) times.set(card.id, Date.parse(card.updated));
    list.sort(byRecency);
  }

  const blockersOf = (card: Card): Blocker[] => blockersWith(card, laneOf, done);
  const work: Record<LaneSlug, Card[]> = {};
  const blocked: Record<LaneSlug, Card[]> = {};
  const recent: Record<LaneSlug, Card[]> = {};
  const older: Record<LaneSlug, Card[]> = {};
  for (const [slug, list] of Object.entries(lanes)) {
    if (agent.has(slug)) {
      work[slug] = list.filter((card) => blockersOf(card).length === 0);
      blocked[slug] = list.filter((card) => blockersOf(card).length > 0);
    }
    if (done.has(slug)) {
      // A card dropped on a lane of kind `done` counts as finished now, before the server says so.
      const finishedAt = (card: Card): number =>
        pending[card.id] !== undefined ? now : timeOf(card);
      // A card whose time cannot be read is not older than a week: it stays in the recent part.
      const aged = (card: Card): boolean => now - finishedAt(card) > WEEK_MS;
      recent[slug] = list.filter((card) => !aged(card));
      older[slug] = list.filter(aged);
    }
  }

  const allowed = new Map<string, LaneSlug[]>();
  const allowedOf = (id: string): LaneSlug[] => {
    const cached = allowed.get(id);
    if (cached !== undefined) return cached;
    const card = cards[id];
    const targets =
      card === undefined || pending[id] !== undefined || !known.has(card.lane)
        ? []
        : allowedTargets(workflow, card.lane, card.previous_lane, kind);
    allowed.set(id, targets);
    return targets;
  };

  return {
    workflow,
    lanes,
    work,
    blocked,
    recent,
    older,
    blockersOf,
    dependenciesOf: (card) =>
      card.depends_on.map((id) => {
        if (!CARD_ID.test(id)) return { id, done: false, lane: null, unreadable: true };
        const lane = laneOf(id);
        return { id, done: lane !== undefined && done.has(lane), lane: lane ?? null };
      }),
    markerOf: (id) => {
      const marker = markers[id];
      return marker !== undefined && marker.until > mono ? marker : undefined;
    },
    laneOf,
    cardOf: (id) => cards[id],
    allowedOf,
    nameOf: (slug) => workflow.lanes.find((lane) => lane.slug === slug)?.name ?? slug,
    toneOf: (slug) => {
      const lane = workflow.lanes.find((candidate) => candidate.slug === slug);
      return lane === undefined ? "plain" : wordingFor(lane).tone;
    },
  };
}
