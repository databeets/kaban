import type {
  Card,
  CardCommentedEvent,
  CardDetail,
  CardEtaEvent,
  CardMovedEvent,
} from "../api/types";
import { lanesOfKind, laneNameIn } from "../workflow/rules";
import type { LaneSlug, Workflow } from "../workflow/types";
import { blockedAgentIds } from "./derive";

/** How long the `updated` and `unblocked` markers last. */
export const MARKER_MS = 120_000;

export interface Marker {
  kind: "updated" | "unblocked";
  until: number;
}

export interface Announcement {
  seq: number;
  text: string;
}

export interface BoardState {
  /** The board's workflow as the page holds it; `null` until the first read. */
  workflow: Workflow | null;
  /** The last known card by id; never replaced by data with a lower revision. */
  cards: Record<string, Card>;
  /** Moves in flight: card id to the lane it is moving to. */
  pending: Record<string, LaneSlug>;
  /** A gate move waiting for the owner's confirmation. */
  confirm: { id: string; to: LaneSlug; from: LaneSlug; revision: number } | null;
  /** Set when a confirmation was closed because its card changed under it. */
  voided: { seq: number; id: string } | null;
  /** Counts card changes (events, creates, move answers); a list read started before one cannot undo it. */
  mutation: number;
  /** For each card, the `mutation` count at its latest change. */
  touched: Record<string, number>;
  markers: Record<string, Marker>;
  /** Saves in flight (from the card panel): changes to these cards are the page's own. */
  saving: Record<string, true>;
  loaded: boolean;
  /** Counts up whenever the board's cards should be re-read. */
  rereadSeq: number;
  /** Counts up whenever the board's workflow should be read again (a card names a lane it lacks). */
  workflowRereadSeq: number;
  /** Messages for the polite live region, oldest first; each one is said, none replaces another. */
  announcements: Announcement[];
}

/** `now` in every action is the forward-only clock (`Clock.mono`): marks are measured on it. */
export type Action =
  /** The board's workflow was read; an equal one changes nothing. */
  | { type: "workflowLoaded"; workflow: Workflow }
  /** `since` is the `mutation` count when the read started. */
  | { type: "listLoaded"; cards: Card[]; since: number; now: number }
  | { type: "moveStarted"; id: string; lane: LaneSlug }
  | { type: "moveSucceeded"; card: Card; now: number }
  | { type: "moveFailed"; id: string }
  | { type: "eventReceived"; event: CardMovedEvent; now: number }
  | { type: "cardCreated"; card: Card; now: number }
  /**
   * A card read on its own after a `card.updated` or `run.changed` event (or learnt from a refused
   * save). At the card's own revision only its run is taken, unmarked.
   */
  | { type: "cardRead"; card: Card; now: number }
  /** A save answered 200: the board shows the returned card at once, unmarked. */
  | { type: "cardSaved"; card: Card; now: number }
  | { type: "saveStarted"; id: string }
  | { type: "saveEnded"; id: string }
  /** A `card.updated` event for a card the page does not hold. */
  | { type: "updatedUnknown"; card: string; now: number }
  | { type: "confirmRequested"; id: string; to: LaneSlug; from: LaneSlug; revision: number }
  | { type: "confirmCancelled" }
  /** A `card.commented` event: the card's comment keys change, nothing else does. */
  | { type: "commented"; event: CardCommentedEvent }
  /** A `card.eta` event: updates ETA fields in-place without changing revision or markers. */
  | { type: "etaUpdated"; event: CardEtaEvent }
  | { type: "tick"; now: number };

export function initialState(workflow: Workflow | null = null): BoardState {
  return {
    workflow,
    cards: {},
    pending: {},
    confirm: null,
    markers: {},
    saving: {},
    loaded: false,
    voided: null,
    mutation: 0,
    touched: {},
    rereadSeq: 0,
    workflowRereadSeq: 0,
    announcements: [],
  };
}

/** A lane's name in the board's workflow, or its slug while the workflow is not held. */
function nameOf(state: BoardState, slug: LaneSlug): string {
  return (state.workflow === null ? undefined : laneNameIn(state.workflow, slug)) ?? slug;
}

/** The ids of the cards that sit in a lane the held workflow lacks, in id order. */
function unknownLaneIds(state: BoardState): string[] {
  const workflow = state.workflow;
  if (workflow === null) return [];
  const known = new Set(workflow.lanes.map((lane) => lane.slug));
  return Object.values(state.cards)
    .filter((card) => !known.has(card.lane))
    .map((card) => card.id)
    .sort();
}

function without<T>(record: Record<string, T>, key: string): Record<string, T> {
  return Object.fromEntries(Object.entries(record).filter(([candidate]) => candidate !== key));
}

type CommentKeys = Pick<Card, "comment_count" | "open_questions">;

/**
 * The comment keys to keep when a held card meets another copy of it. `comment_count` only ever
 * grows, while comment events carry no revision: the side with the higher count has the newer
 * keys, whatever the revisions say; on a tie the side that arrived last (`incoming`). A side
 * without the keys (an older server) counts below any count.
 */
function newerCommentKeys(held: Card | undefined, incoming: CommentKeys): CommentKeys {
  const heldCount = held?.comment_count ?? -1;
  const incomingCount = incoming.comment_count ?? -1;
  const winner = held !== undefined && heldCount > incomingCount ? held : incoming;
  const keys: CommentKeys = {};
  if (winner.comment_count !== undefined) keys.comment_count = winner.comment_count;
  if (winner.open_questions !== undefined) keys.open_questions = [...winner.open_questions];
  return keys;
}

/** How far a visit's run has come: none, claimed, running, ended. A visit never loses its run. */
function runRank(run: Card["run"]): number {
  if (run === undefined || run === null) return 0;
  if (run.state === "claimed") return 1;
  if (run.state === "running") return 2;
  return 3;
}

/**
 * The run to keep of two copies of a card at the same revision. A run changes without a revision
 * (add-runs), so the revision cannot say which copy is newer; within one visit (the same
 * `lane_revision`) the run that is further along is, whichever copy arrived last. A copy without
 * the key (an older server) says nothing about the run.
 */
export function laterRun(held: Card, incoming: Card): Card["run"] {
  if (incoming.run === undefined) return held.run;
  if (held.run === undefined || held.lane_revision !== incoming.lane_revision) return incoming.run;
  return runRank(held.run) > runRank(incoming.run) ? held.run : incoming.run;
}

/** `card` with this run, or without the key when it is `undefined`. */
function withRun(card: Card, run: Card["run"]): Card {
  const result: Card = { ...card };
  delete result.run;
  return run === undefined ? result : { ...result, run };
}

/** `card` with the comment keys `newerCommentKeys` picks, and no others of its own. */
function withCommentKeys(card: Card, keys: CommentKeys): Card {
  const result: Card = { ...card };
  delete result.comment_count;
  delete result.open_questions;
  return { ...result, ...keys };
}

/**
 * Keeps the card with the higher revision; equal revisions take the incoming data. The comment
 * keys are judged on their own (see `newerCommentKeys`).
 */
function merged(existing: Card | undefined, incoming: Card): Card {
  const card =
    existing !== undefined && existing.revision > incoming.revision ? existing : incoming;
  const run =
    existing !== undefined && existing.revision === incoming.revision
      ? laterRun(existing, incoming)
      : card.run;
  return withCommentKeys(withRun(card, run), newerCommentKeys(existing, incoming));
}

function touch(state: BoardState, id: string): BoardState {
  const mutation = state.mutation + 1;
  return { ...state, mutation, touched: { ...state.touched, [id]: mutation } };
}

function announce(state: BoardState, text: string): BoardState {
  const seq = (state.announcements.at(-1)?.seq ?? 0) + 1;
  return { ...state, announcements: [...state.announcements, { seq, text }].slice(-20) };
}

function expire(markers: Record<string, Marker>, now: number): Record<string, Marker> {
  const kept = Object.entries(markers).filter(([, marker]) => marker.until > now);
  return kept.length === Object.keys(markers).length ? markers : Object.fromEntries(kept);
}

function apply(state: BoardState, action: Action): BoardState {
  switch (action.type) {
    case "workflowLoaded": {
      if (JSON.stringify(state.workflow) === JSON.stringify(action.workflow)) return state;
      // A confirmation was offered under rules that no longer hold: it closes, nothing is sent.
      const asked = state.confirm;
      const closed =
        state.workflow !== null && asked !== null
          ? { confirm: null, voided: { seq: (state.voided?.seq ?? 0) + 1, id: asked.id } }
          : {};
      return { ...state, workflow: action.workflow, ...closed };
    }
    case "listLoaded": {
      const cards: Record<string, Card> = {};
      for (const card of action.cards) {
        cards[card.id] = merged(state.cards[card.id], card);
      }
      // A card added or changed after this read started is newer than the list: keep it.
      for (const [id, card] of Object.entries(state.cards)) {
        if (cards[id] === undefined && (state.touched[id] ?? 0) > action.since) cards[id] = card;
      }
      const pending = Object.fromEntries(
        Object.entries(state.pending).filter(([id]) => cards[id] !== undefined),
      );
      // An open confirmation whose card is gone is closed by the check at the end of `reducer`,
      // which also says so in a notice.
      return { ...state, cards, pending, loaded: true };
    }
    case "moveStarted":
      return { ...state, pending: { ...state.pending, [action.id]: action.lane }, confirm: null };
    case "moveSucceeded": {
      const card = merged(state.cards[action.card.id], action.card);
      return announce(
        touch(
          {
            ...state,
            cards: { ...state.cards, [card.id]: card },
            pending: without(state.pending, card.id),
          },
          card.id,
        ),
        `${card.id} moved to ${nameOf(state, action.card.lane)}`,
      );
    }
    case "moveFailed":
      return { ...state, pending: without(state.pending, action.id) };
    case "eventReceived": {
      const { event } = action;
      const known = state.cards[event.card];
      if (known === undefined) {
        // Marked until the app's own create answers for this id (then it is not a change from elsewhere).
        const markers = {
          ...state.markers,
          [event.card]: { kind: "updated" as const, until: action.now + MARKER_MS },
        };
        return { ...state, markers, rereadSeq: state.rereadSeq + 1 };
      }
      if (event.revision <= known.revision) return state;
      const updated: Card = {
        ...known,
        lane: event.lane,
        revision: event.revision,
        updated: event.at,
        previous_lane: event.from,
        // A move starts a new visit to a lane, which has no run yet.
        ...(known.run === undefined ? {} : { run: null }),
        ...(known.lane_revision === undefined || event.lane === known.lane
          ? {}
          : { lane_revision: event.revision }),
        // Moving a card clears its ETA (matching server behavior).
        eta: null,
        eta_status: null,
        eta_note: null,
        eta_updated: null,
      };
      const own = state.pending[event.card] !== undefined;
      // A lane the held workflow lacks: the cards are read again, and the workflow with them.
      const unknownLane =
        state.workflow !== null && !state.workflow.lanes.some((lane) => lane.slug === event.lane);
      return touch(
        {
          ...state,
          rereadSeq: unknownLane ? state.rereadSeq + 1 : state.rereadSeq,
          cards: { ...state.cards, [event.card]: updated },
          markers: own
            ? state.markers
            : {
                ...state.markers,
                [event.card]: { kind: "updated", until: action.now + MARKER_MS },
              },
        },
        event.card,
      );
    }
    case "cardRead": {
      const known = state.cards[action.card.id];
      // Only a card the page holds, and only a newer one: a read never takes the board backwards.
      if (known === undefined || action.card.revision < known.revision) return state;
      // The same revision: only the run or ETA can have changed (read after `run.changed` or a
      // conflict). Neither is a revision bump on the card, so it is not marked.
      if (action.card.revision === known.revision) {
        const run = laterRun(known, action.card);
        const etaChanged =
          (action.card.eta !== undefined && action.card.eta !== known.eta) ||
          (action.card.eta_status !== undefined && action.card.eta_status !== known.eta_status) ||
          (action.card.eta_note !== undefined && action.card.eta_note !== known.eta_note) ||
          (action.card.eta_updated !== undefined && action.card.eta_updated !== known.eta_updated);
        if (run === known.run && !etaChanged) return state;
        let nextCard = withRun(known, run);
        if (etaChanged) {
          nextCard = {
            ...nextCard,
            ...(action.card.eta !== undefined ? { eta: action.card.eta } : {}),
            ...(action.card.eta_status !== undefined ? { eta_status: action.card.eta_status } : {}),
            ...(action.card.eta_note !== undefined ? { eta_note: action.card.eta_note } : {}),
            ...(action.card.eta_updated !== undefined
              ? { eta_updated: action.card.eta_updated }
              : {}),
          };
        }
        return touch({ ...state, cards: { ...state.cards, [known.id]: nextCard } }, known.id);
      }
      return touch(
        {
          ...state,
          cards: {
            ...state.cards,
            [known.id]: withCommentKeys(action.card, newerCommentKeys(known, action.card)),
          },
          markers:
            state.saving[known.id] === true
              ? state.markers
              : {
                  ...state.markers,
                  [known.id]: { kind: "updated", until: action.now + MARKER_MS },
                },
        },
        known.id,
      );
    }
    case "cardSaved": {
      const card = merged(state.cards[action.card.id], action.card);
      return touch(
        {
          ...state,
          cards: { ...state.cards, [card.id]: card },
          saving: without(state.saving, card.id),
        },
        card.id,
      );
    }
    case "saveStarted":
      return { ...state, saving: { ...state.saving, [action.id]: true } };
    case "saveEnded":
      return { ...state, saving: without(state.saving, action.id) };
    case "updatedUnknown": {
      if (state.cards[action.card] !== undefined) return state;
      const markers = {
        ...state.markers,
        [action.card]: { kind: "updated" as const, until: action.now + MARKER_MS },
      };
      return { ...state, markers, rereadSeq: state.rereadSeq + 1 };
    }
    case "cardCreated": {
      const card = merged(state.cards[action.card.id], action.card);
      return announce(
        touch(
          {
            ...state,
            cards: { ...state.cards, [card.id]: card },
            markers: without(state.markers, card.id),
          },
          card.id,
        ),
        `${card.id} added to ${nameOf(state, card.lane)}`,
      );
    }
    case "confirmRequested":
      return {
        ...state,
        confirm: { id: action.id, to: action.to, from: action.from, revision: action.revision },
      };
    case "confirmCancelled":
      return { ...state, confirm: null };
    case "commented": {
      const known = state.cards[action.event.card];
      if (known === undefined) return state;
      const card = withCommentKeys(known, newerCommentKeys(known, action.event));
      return touch({ ...state, cards: { ...state.cards, [card.id]: card } }, card.id);
    }
    case "etaUpdated": {
      const known = state.cards[action.event.card];
      if (known === undefined) return state;
      const { eta, eta_status, eta_note, eta_updated } = action.event;
      if (
        known.eta === eta &&
        known.eta_status === eta_status &&
        known.eta_note === eta_note &&
        known.eta_updated === eta_updated
      ) {
        return state;
      }
      const card: Card = { ...known, eta, eta_status, eta_note, eta_updated };
      return touch({ ...state, cards: { ...state.cards, [card.id]: card } }, card.id);
    }
    case "tick":
      return state;
  }
}

function nowOf(action: Action): number | undefined {
  return "now" in action ? action.now : undefined;
}

/**
 * The reducer: applies the action, then compares which cards in lanes of kind `agent` are blocked
 * before and after, marking and announcing the ones that were freed, and drops expired markers.
 * An action without a clock (a workflow change, say) never marks anything as unblocked.
 */
export function reducer(state: BoardState, action: Action): BoardState {
  let next = apply(state, action);
  // A confirmation is about one card in one lane at one revision; when that changes, it is closed
  // and nothing is sent.
  if (next.confirm !== null) {
    const asked = next.confirm;
    const card = next.cards[asked.id];
    if (card === undefined || card.lane !== asked.from || card.revision !== asked.revision) {
      next = { ...next, confirm: null, voided: { seq: (next.voided?.seq ?? 0) + 1, id: asked.id } };
    }
  }
  // A card now in a lane the held workflow lacks asks for the workflow to be read again, once.
  const unknownBefore = unknownLaneIds(state);
  if (unknownLaneIds(next).some((id) => !unknownBefore.includes(id))) {
    next = { ...next, workflowRereadSeq: next.workflowRereadSeq + 1 };
  }
  const now = nowOf(action);
  if (now === undefined) return next;
  if (state.loaded) {
    const before = blockedAgentIds(state.cards, state.workflow);
    const after = blockedAgentIds(next.cards, next.workflow);
    const agent = next.workflow === null ? new Set<string>() : lanesOfKind(next.workflow, "agent");
    const freed = [...before].filter((id) => {
      const card = next.cards[id];
      return card !== undefined && agent.has(card.lane) && !after.has(id);
    });
    if (freed.length > 0) {
      const markers = { ...next.markers };
      for (const id of freed) markers[id] = { kind: "unblocked", until: now + MARKER_MS };
      next = { ...next, markers };
      const message = `${freed.join(", ")} unblocked`;
      next = announce(next, message);
    }
  }
  const markers = expire(next.markers, now);
  return markers === next.markers ? next : { ...next, markers };
}

/** A card as the list holds it: what a read of one card returns, without its text. */
export function listCardOf(detail: CardDetail): Card {
  const card: Card & { body?: string } = { ...detail };
  delete card.body;
  return card;
}
