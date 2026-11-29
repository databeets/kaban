import { useCallback, useEffect, useMemo, useReducer, useRef } from "react";
import type { MutableRefObject } from "react";
import { failureText } from "../api/client";
import { CARD_ID } from "../api/ids";
import type { Card, CardDetail } from "../api/types";
import { addressAdvice, useDeps } from "../app/deps";
import type { EventBus } from "../live/bus";
import { useFeedback } from "../ui/notices";
import {
  check,
  initialPanelState,
  changedKeys,
  panelReducer,
  patchBody,
  sizeProblem,
} from "./draft";
import type { FieldKey, PanelState, Values } from "./draft";

/** What the panel reports to the board it lies over. */
export interface PanelSync {
  /** A save of this card was sent: events for it are the page's own until it ends. */
  saveStarted: (id: string) => void;
  /** The save answered 200: the board shows the returned card at once. */
  saved: (card: CardDetail) => void;
  /** The save ended without success. */
  saveEnded: (id: string) => void;
  /** The server's current card, learnt from a refused save. */
  currentCard: (card: CardDetail) => void;
}

export interface PanelCard {
  state: PanelState;
  dirty: boolean;
  /** `Save` can be used: something changed, nothing is waiting, and the connection is up. */
  canSave: boolean;
  edit: (change: Partial<Values>) => void;
  takeCurrent: (key: FieldKey) => void;
  save: () => void;
  retry: () => void;
}

/**
 * The panel's state machine around one card: reading it, keeping the draft, saving, and following
 * changes made elsewhere. Remount it (give it a `key`) to open another card.
 */
export function usePanelCard({
  board,
  id,
  boardRevision,
  boardHasCard,
  locked,
  moving,
  sync,
  movedRef,
  bus,
}: {
  board: string;
  id: string;
  /** The revision the board's own list holds for this card, when it holds it. */
  boardRevision: number | undefined;
  boardHasCard: boolean;
  /** The live connection is not up: nothing is saved. */
  locked: boolean;
  /** A move of this card is in flight: its events are the page's own. */
  moving: boolean;
  sync: PanelSync;
  /** Set to the handler of a move made from the panel, which moves the card read forward. */
  movedRef: MutableRefObject<((card: Card) => void) | null>;
  /** The page's live event bus, used to sync `card.eta` in-place without disturbing edits. */
  bus: EventBus;
}): PanelCard {
  const { client } = useDeps();
  const { announce } = useFeedback();
  const [state, dispatch] = useReducer(panelReducer, id, initialPanelState);
  const inFlight = useRef(false);
  const everListed = useRef(false);
  const syncRef = useRef(sync);
  useEffect(() => {
    syncRef.current = sync;
  });

  const { base, draft, phase, saving } = state;
  // Worked out once per render: it compares the whole text, which may be very long.
  const changed = useMemo(
    () => (base !== null && draft !== null ? changedKeys(base, draft) : []),
    [base, draft],
  );
  const dirty = changed.length > 0;

  // Reading: on opening, and again after `Retry`.
  useEffect(() => {
    if (phase !== "loading") return;
    if (!CARD_ID.test(id)) {
      dispatch({ type: "notFound" });
      return;
    }
    let cancelled = false;
    void client.getCard(board, id).then((result) => {
      if (cancelled) return;
      if (result.ok) dispatch({ type: "readOk", card: result.value });
      else if (result.kind === "refused" && result.status === 404) dispatch({ type: "notFound" });
      else dispatch({ type: "readFailed", failure: result });
    });
    return () => {
      cancelled = true;
    };
  }, [phase, state.attempt, id, board, client]);

  // A card that is newer on the board than the panel's copy: read it again when nothing was
  // typed, and only say so when something was.
  const baseRevision = base?.revision;
  useEffect(() => {
    // The page's own move raises the board's revision before its answer moves the card read
    // forward: that is no change elsewhere.
    if (
      phase !== "ready" ||
      saving ||
      moving ||
      baseRevision === undefined ||
      boardRevision === undefined
    ) {
      return;
    }
    if (boardRevision <= baseRevision) return;
    if (dirty) {
      dispatch({ type: "elsewhere" });
      return;
    }
    let cancelled = false;
    void client.getCard(board, id).then((result) => {
      if (!cancelled && result.ok) dispatch({ type: "readOk", card: result.value });
    });
    return () => {
      cancelled = true;
    };
  }, [phase, saving, moving, baseRevision, boardRevision, dirty, board, id, client]);

  // A card the board's list held and no longer holds is gone.
  useEffect(() => {
    if (boardHasCard) everListed.current = true;
    else if (everListed.current) dispatch({ type: "gone" });
  }, [boardHasCard]);

  // A move made from the panel moves the card read forward at once.
  useEffect(() => {
    movedRef.current = (card) => {
      dispatch({ type: "moved", card });
    };
    return () => {
      movedRef.current = null;
    };
  }, [movedRef]);

  // Live `card.eta` updates sync ETA fields in-place without disturbing unsaved edits.
  useEffect(
    () =>
      bus.subscribe((event) => {
        if (event.kind === "card.eta" && event.board === board && event.card === id) {
          dispatch({ type: "etaUpdated", event });
        }
      }),
    [bus, board, id],
  );

  const save = useCallback(() => {
    if (base === null || draft === null || phase !== "ready" || saving) return;
    if (locked || inFlight.current) return;
    const problems = check(base, draft);
    if (Object.keys(problems).length > 0) {
      dispatch({ type: "problems", problems });
      return;
    }
    const body = patchBody(base, draft);
    if (Object.keys(body).length <= 1) return;
    const tooBig = sizeProblem(body);
    if (tooBig !== undefined) {
      dispatch({ type: "problems", problems: { body: tooBig } });
      return;
    }
    inFlight.current = true;
    dispatch({ type: "saveStarted" });
    syncRef.current.saveStarted(id);
    void client.editCard(board, id, body).then((result) => {
      inFlight.current = false;
      if (result.ok) {
        syncRef.current.saved(result.value);
        dispatch({ type: "saveOk", card: result.value });
        announce(`${id} saved.`);
        return;
      }
      syncRef.current.saveEnded(id);
      if (result.kind === "conflict") {
        if (result.card !== null) {
          syncRef.current.currentCard(result.card);
          dispatch({ type: "saveStale", card: result.card });
        } else {
          dispatch({ type: "saveFailed", notice: { kind: "hand", text: result.error } });
        }
      } else if (result.kind === "unreachable") {
        dispatch({ type: "saveFailed", notice: { kind: "unreachable" } });
      } else if (result.kind === "refused" && result.status === 404) {
        dispatch({ type: "saveFailed", notice: { kind: "gone" } });
      } else {
        const advice = result.kind === "address" ? ` ${addressAdvice()}` : "";
        dispatch({
          type: "saveFailed",
          notice: { kind: "refused", text: `${failureText(result)}${advice}` },
        });
      }
    });
  }, [base, draft, phase, saving, locked, id, board, client, announce]);

  return {
    state,
    dirty: saving || dirty,
    canSave: phase === "ready" && dirty && !saving && !locked,
    edit: useCallback((change) => {
      dispatch({ type: "edit", change });
    }, []),
    takeCurrent: useCallback((key) => {
      dispatch({ type: "useCurrent", key });
    }, []),
    save,
    retry: useCallback(() => {
      dispatch({ type: "retry" });
    }, []),
  };
}
