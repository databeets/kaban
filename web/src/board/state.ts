import type { Card, CardDetail, CardMovedEvent } from "../api/types";
import { laneName } from "../lanes";
import type { LaneSlug } from "../lanes";
import { blockedImplementIds } from "./derive";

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
  /** Messages for the polite live region, oldest first; each one is said, none replaces another. */
  announcements: Announcement[];
}

/** `now` in every action is the forward-only clock (`Clock.mono`): marks are measured on it. */
export type Action =
  /** `since` is the `mutation` count when the read started. */
  | { type: "listLoaded"; cards: Card[]; since: number; now: number }
  | { type: "moveStarted"; id: string; lane: LaneSlug }
  | { type: "moveSucceeded"; card: Card; now: number }
  | { type: "moveFailed"; id: string }
  | { type: "eventReceived"; event: CardMovedEvent; now: number }
  | { type: "cardCreated"; card: Card; now: number }
  /** A card read on its own after a `card.updated` event (or learnt from a refused save). */
  | { type: "cardRead"; card: Card; now: number }
  /** A save answered 200: the board shows the returned card at once, unmarked. */
  | { type: "cardSaved"; card: Card; now: number }
  | { type: "saveStarted"; id: string }
  | { type: "saveEnded"; id: string }
  /** A `card.updated` event for a card the page does not hold. */
  | { type: "updatedUnknown"; card: string; now: number }
  | { type: "confirmRequested"; id: string; to: LaneSlug; from: LaneSlug; revision: number }
  | { type: "confirmCancelled" }
  | { type: "tick"; now: number };

export function initialState(): BoardState {
  return {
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
    announcements: [],
  };
}

function without<T>(record: Record<string, T>, key: string): Record<string, T> {
  return Object.fromEntries(Object.entries(record).filter(([candidate]) => candidate !== key));
}

/** Keeps the card with the higher revision; equal revisions take the incoming data. */
function merged(existing: Card | undefined, incoming: Card): Card {
  return existing !== undefined && existing.revision > incoming.revision ? existing : incoming;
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
        `${card.id} moved to ${laneName(action.card.lane)}`,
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
      };
      const own = state.pending[event.card] !== undefined;
      return touch(
        {
          ...state,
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
      if (known === undefined || action.card.revision <= known.revision) return state;
      return touch(
        {
          ...state,
          cards: { ...state.cards, [known.id]: action.card },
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
        `${card.id} added to Inbox`,
      );
    }
    case "confirmRequested":
      return {
        ...state,
        confirm: { id: action.id, to: action.to, from: action.from, revision: action.revision },
      };
    case "confirmCancelled":
      return { ...state, confirm: null };
    case "tick":
      return state;
  }
}

function nowOf(action: Action): number | undefined {
  return "now" in action ? action.now : undefined;
}

/**
 * The reducer: applies the action, then compares which Implement cards are blocked before and
 * after, marking and announcing the ones that were freed, and drops expired markers.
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
  const now = nowOf(action);
  if (now === undefined) return next;
  if (state.loaded) {
    const before = blockedImplementIds(state.cards);
    const after = blockedImplementIds(next.cards);
    const freed = [...before].filter((id) => {
      const card = next.cards[id];
      return card !== undefined && card.lane === "implement" && !after.has(id);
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
