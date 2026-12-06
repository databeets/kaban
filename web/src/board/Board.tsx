import {
  useCallback,
  useEffect,
  useLayoutEffect,
  useMemo,
  useReducer,
  useRef,
  useState,
} from "react";
import { createPortal } from "react-dom";
import { ACTOR } from "../api/client";
import type { Failure } from "../api/client";
import type { Board as BoardInfo, Card } from "../api/types";
import { LaneNavigator } from "../app/LaneNavigator";
import type { NavigatorEntry } from "../app/LaneNavigator";
import { addressAdvice, useDeps } from "../app/deps";
import { readBoardViewMode, writeBoardViewMode } from "../app/storage";
import type { BoardViewMode } from "../app/storage";
import { Composer } from "../compose/Composer";
import { draftReducer, initialDraft } from "../compose/draft";
import type { EventBus } from "../live/bus";
import { PanelHost } from "../panel/PanelHost";
import type { PanelSync } from "../panel/usePanelCard";
import { usePanelRoot } from "../panel/root";
import { useClock } from "../ui/clock";
import { useFeedback } from "../ui/notices";
import { useSettings } from "../ui/settings";
import { actorKind, explainDisallowedMove } from "../workflow/rules";
import { wordingFor } from "../workflow/wording";
import type { LaneSlug, Workflow } from "../workflow/types";
import { EMPTY_FILTER, FilterBar, filterBoardView, isFilterActive } from "./FilterBar";
import type { BoardFilter } from "./FilterBar";
import { GateConfirm } from "./GateConfirm";
import { LaneView, railSideOf } from "./Lane";
import { MoveExplainer } from "./MoveExplainer";
import { Timeline } from "./Timeline";
import { BoardContext } from "./context";
import type { BoardApi } from "./context";
import { countText, deriveBoard } from "./derive";
import { useDnd } from "./dnd";
import { useFolds } from "./folds";
import { cardSelector, idNumber } from "./format";
import { asksFirst, moveOutcome } from "./moves";
import { createCoalescer } from "./reread";
import { initialState, listCardOf, reducer } from "./state";

const FLASH_MS = 2600;

/** One shown board: its cards, lanes, moves, composer and live changes. */
export function Board({
  board,
  workflow,
  workflowFailure,
  onWorkflowRead,
  locked,
  openSeq,
  bus,
  composerOpen,
  composerSeq,
  onComposerClose,
  onCards,
  stamp,
  openCardId,
  askSeq,
  askTargetLabel = null,
  onOpenCard,
  onCloseCard,
  onConfirmDiscard,
  onCancelAsk,
  onDirtyChange,
  panelOnly = false,
}: {
  board: BoardInfo;
  /** The board's workflow, once the page holds it; the board is drawn only then. */
  workflow: Workflow | null;
  /** Why the workflow could not be read, while the page holds none. */
  workflowFailure: Failure | null;
  /** Reads the board's workflow again (`Retry`, and after a refused move or an unknown lane). */
  onWorkflowRead: () => void;
  /** Writes are disabled: the live connection is not up. */
  locked: boolean;
  /** Counts up on every stream open: re-read the cards. */
  openSeq: number;
  bus: EventBus;
  composerOpen: boolean;
  composerSeq: number;
  onComposerClose: () => void;
  /** Reports a list read, for the waiting badges. */
  onCards: (boardKey: string, cards: readonly Card[], since: number) => void;
  /** The page's change counter for the waiting index, read when a list read starts. */
  stamp: () => number;
  /** The card whose panel is open, if any. */
  openCardId: string | null;
  /** Counts up when a close, switch, or back navigation asks before discarding unsaved changes. */
  askSeq: number;
  /** Target label shown in `.pn-ask` when switching away from a dirty card, or null when closing. */
  askTargetLabel?: string | null;
  onOpenCard: (id: string) => void;
  onCloseCard: () => void;
  onConfirmDiscard?: () => void;
  onCancelAsk?: () => void;
  onDirtyChange: (dirty: boolean) => void;
  /**
   * Over the overview: the board draws no lanes, only the open card's panel and its gate
   * confirmation, while it reads and follows its cards and judges moves exactly as when shown.
   */
  panelOnly?: boolean;
}) {
  const { client } = useDeps();
  const { notify, announce } = useFeedback();
  const { density } = useSettings();
  const { now, mono, refresh, source: clockSource } = useClock();
  const [state, dispatch] = useReducer(reducer, workflow, initialState);
  const [draft, dispatchDraft] = useReducer(draftReducer, undefined, initialDraft);
  const [loadError, setLoadError] = useState<Failure | null>(null);
  const folds = useFolds(state.workflow);
  /** The control of the composer that holds the focus; a closed composer starts at `Title`. */
  const composerFocus = useRef<number | null>(0);
  const draftEpoch = useRef(draft.epoch);
  useLayoutEffect(() => {
    draftEpoch.current = draft.epoch;
  }, [draft.epoch]);
  useEffect(() => {
    if (!composerOpen) composerFocus.current = 0;
  }, [composerOpen]);
  const [flashId, setFlashId] = useState<string | null>(null);
  const [explainer, setExplainer] = useState<{
    id: string;
    from: LaneSlug;
    to: LaneSlug;
    revision: number;
    workflow: Workflow;
  } | null>(null);
  const [filter, setFilter] = useState<BoardFilter>(EMPTY_FILTER);
  const [viewMode, setViewMode] = useState<BoardViewMode>(() => {
    if (!panelOnly && window.location.hash === "#timeline") return "timeline";
    return readBoardViewMode(board.key) ?? "board";
  });
  const [navigatorShown, setNavigatorShown] = useState(false);

  useEffect(() => {
    if (panelOnly) return;
    const targetHash = viewMode === "timeline" ? "#timeline" : "";
    if (window.location.hash !== targetHash) {
      window.history.replaceState(
        null,
        "",
        `${window.location.pathname}${window.location.search}${targetHash}`,
      );
    }
  }, [panelOnly, viewMode, openCardId]);

  const changeViewMode = (mode: BoardViewMode) => {
    setViewMode(mode);
    writeBoardViewMode(board.key, mode);
  };
  const [, setLayoutTick] = useState(0);
  const boardRef = useRef<HTMLElement>(null);
  const afterRender = useRef<(() => void) | null>(null);
  const onCardsRef = useRef(onCards);
  const onWorkflowReadRef = useRef(onWorkflowRead);
  const alive = useRef(true);
  const mutationRef = useRef(0);
  const stampRef = useRef(stamp);
  const announced = useRef(0);
  const stateRef = useRef(state);
  const panelRoot = usePanelRoot();
  /** The revision a move from the panel is based on, by card id; moves from the board have none. */
  const moveRevisions = useRef(new Map<string, number>());
  /** Set by the open panel to the handler of its own successful move. */
  const panelMoved = useRef<((card: Card) => void) | null>(null);
  /**
   * Where the focus goes when a move the panel asked for ends or its confirmation closes, instead
   * of the panel's move control: `New comment`, after an answer sent the card back.
   */
  const panelFocusBack = useRef<{ id: string; element: HTMLElement } | null>(null);
  /** One coalesced read per card, for `card.updated` and `run.changed` events. */
  const cardReaders = useRef(new Map<string, () => void>());
  /** The newest revision an edit event named while the page's own save of the card waited. */
  const missedRevisions = useRef(new Map<string, number>());

  useEffect(() => {
    onCardsRef.current = onCards;
    onWorkflowReadRef.current = onWorkflowRead;
    stampRef.current = stamp;
  }, [onCards, onWorkflowRead, stamp]);
  // The workflow the page holds is the one the board is drawn and judged by: it goes through the
  // reducer, which closes a confirmation offered under rules that no longer hold.
  useEffect(() => {
    if (workflow !== null) dispatch({ type: "workflowLoaded", workflow });
  }, [workflow]);
  useEffect(() => {
    if (state.workflowRereadSeq > 0) onWorkflowReadRef.current();
  }, [state.workflowRereadSeq]);
  useEffect(() => {
    mutationRef.current = state.mutation;
    stateRef.current = state;
  }, [state.mutation, state]);
  useEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false;
    };
  }, []);

  // A mark ends when its two minutes are up, not at the next periodic tick: a timer wakes the page
  // at the earliest expiry and brings the clock up to date.
  const view = useMemo(() => deriveBoard(state, now, mono), [state, now, mono]);
  const filtering = isFilterActive(filter);
  const displayView = useMemo(() => filterBoardView(view, filter), [view, filter]);
  const filteredCards = useMemo(
    () => displayView.workflow.lanes.flatMap((lane) => displayView.lanes[lane.slug] ?? []),
    [displayView],
  );
  const drawn = state.loaded && state.workflow !== null;
  const laneKey = view.workflow.lanes.map((lane) => lane.slug).join(",");
  useEffect(() => {
    const ends = Object.values(state.markers).map((marker) => marker.until);
    if (ends.length === 0) return;
    const wait = Math.max(0, Math.min(...ends) - clockSource.mono()) + 1;
    const timer = setTimeout(() => {
      refresh();
      dispatch({ type: "tick", now: clockSource.mono() });
    }, wait);
    return () => {
      clearTimeout(timer);
    };
  }, [state.markers, mono, refresh, clockSource]);

  // Reading the cards: once on mount, after every stream open, and when an event names a card the
  // page does not hold. At most one read runs at a time and one waits.
  const rereadRef = useRef<(() => void) | null>(null);
  useEffect(() => {
    rereadRef.current = createCoalescer(async () => {
      const since = mutationRef.current;
      const stampSince = stampRef.current();
      const result = await client.listCards(board.key);
      if (!alive.current) return;
      if (result.ok) {
        dispatch({ type: "listLoaded", cards: result.value, since, now: clockSource.mono() });
        onCardsRef.current(board.key, result.value, stampSince);
        setLoadError(null);
      } else {
        setLoadError(result);
      }
    });
    return () => {
      rereadRef.current = null;
    };
  }, [client, board.key, clockSource]);
  useEffect(() => {
    rereadRef.current?.();
  }, [openSeq, board.key, client]);
  useEffect(() => {
    if (state.rereadSeq > 0) rereadRef.current?.();
  }, [state.rereadSeq]);

  /** Reads one card and applies it; a burst of edits of one card costs at most two reads. */
  const readCard = (id: string) => {
    let read = cardReaders.current.get(id);
    if (read === undefined) {
      read = createCoalescer(async () => {
        const result = await client.getCard(board.key, id);
        if (!alive.current) return;
        if (result.ok) {
          dispatch({ type: "cardRead", card: listCardOf(result.value), now: clockSource.mono() });
        } else if (result.kind === "refused" && result.status === 404) {
          rereadRef.current?.();
        }
      });
      cardReaders.current.set(id, read);
    }
    read();
  };
  const readCardRef = useRef(readCard);
  useEffect(() => {
    readCardRef.current = readCard;
  });

  // The readers of cards that left the board are dropped.
  useEffect(() => {
    for (const id of [...cardReaders.current.keys(), ...missedRevisions.current.keys()]) {
      if (state.cards[id] === undefined) {
        cardReaders.current.delete(id);
        missedRevisions.current.delete(id);
      }
    }
  }, [state.cards]);

  useEffect(
    () =>
      bus.subscribe((event) => {
        if (
          event.board !== board.key ||
          event.kind === "workflow.replaced" ||
          event.kind === "board.renamed"
        ) {
          return;
        }
        if (event.kind === "card.moved") {
          dispatch({ type: "eventReceived", event, now: clockSource.mono() });
          return;
        }
        if (event.kind === "card.commented") {
          dispatch({ type: "commented", event });
          return;
        }
        if (event.kind === "card.eta") {
          dispatch({ type: "etaUpdated", event });
          return;
        }
        const state = stateRef.current;
        if (event.kind === "run.changed") {
          // The event carries no times: the card read does. A card the board does not hold has no
          // marker to show, and its run is in the next list read.
          if (state.cards[event.card] !== undefined) readCardRef.current(event.card);
          return;
        }
        const known = state.cards[event.card];
        if (known === undefined) {
          dispatch({ type: "updatedUnknown", card: event.card, now: clockSource.mono() });
        } else if (event.revision > known.revision) {
          if (state.saving[event.card] === true) {
            // While the page's own save of this card waits, its answer brings the card; what the
            // answer does not cover is read when the save ends.
            const seen = missedRevisions.current.get(event.card) ?? 0;
            missedRevisions.current.set(event.card, Math.max(seen, event.revision));
          } else {
            readCardRef.current(event.card);
          }
        }
      }),
    [bus, board.key, clockSource],
  );

  useEffect(() => {
    dispatch({ type: "tick", now: mono });
  }, [mono]);

  useEffect(() => {
    for (const message of state.announcements) {
      if (message.seq > announced.current) {
        announced.current = message.seq;
        announce(message.text);
      }
    }
  }, [state.announcements, announce]);

  // A confirmation closed because its card changed under it: say so; nothing was sent.
  const voidedSeen = useRef(0);
  useEffect(() => {
    const voided = state.voided;
    if (voided !== null && voided.seq > voidedSeen.current) {
      voidedSeen.current = voided.seq;
      moveRevisions.current.delete(voided.id);
      // The confirmation is gone by now: if focus was inside it, it fell to the page and goes to
      // the card; if it was somewhere else (the composer's Title, say), it stays there.
      const active = document.activeElement;
      if (active === null || active === document.body) {
        document.querySelector<HTMLElement>(cardSelector(voided.id))?.focus();
      }
      notify(
        `${voided.id} changed while you were deciding, so the move was not sent. Check where it is now and try again.`,
        voided.id,
      );
    }
  }, [state.voided, notify]);

  // The view as last drawn, for actions that run after the next render.
  const viewRef = useRef(view);
  useLayoutEffect(() => {
    viewRef.current = view;
  });
  // Actions that need the DOM after the next render: focusing a moved card, scrolling to a lane.
  useLayoutEffect(() => {
    const action = afterRender.current;
    if (action !== null) {
      afterRender.current = null;
      action();
    }
  });
  const later = (action: () => void) => {
    afterRender.current = action;
    setLayoutTick((value) => value + 1);
  };
  const focusCard = (id: string, scroll: boolean) => {
    later(() => {
      // While the card's panel is open the board is out of reach: its move control is the card.
      if (openCardId === id) {
        const back = panelFocusBack.current;
        panelFocusBack.current = null;
        if (back !== null && back.id === id && back.element.isConnected) back.element.focus();
        else document.querySelector<HTMLElement>("[data-panel-move]")?.focus();
        return;
      }
      const element = boardRef.current?.querySelector<HTMLElement>(cardSelector(id));
      if (element === null || element === undefined) {
        // A card now in a closed rail is not drawn: its rail's open control takes the focus.
        const lane = viewRef.current.laneOf(id);
        if (lane !== undefined) {
          boardRef.current
            ?.querySelector<HTMLElement>(`[data-lane="${lane}"] .rail`)
            ?.focus({ preventScroll: true });
        }
        return;
      }
      element.focus({ preventScroll: true });
      if (scroll && typeof element.scrollIntoView === "function") {
        element.scrollIntoView({ block: "nearest", inline: "nearest" });
      }
    });
  };

  // The lane navigator shows only while some lane is outside the board's visible area.
  useEffect(() => {
    const root = boardRef.current;
    if (root === null || typeof IntersectionObserver === "undefined") return;
    const ratios = new Map<Element, number>();
    const observer = new IntersectionObserver(
      (entries) => {
        for (const entry of entries) ratios.set(entry.target, entry.intersectionRatio);
        setNavigatorShown([...ratios.values()].some((ratio) => ratio < 0.98));
      },
      { root, threshold: [0, 0.25, 0.5, 0.75, 0.98, 1] },
    );
    for (const lane of root.querySelectorAll("[data-lane]")) observer.observe(lane);
    return () => {
      observer.disconnect();
    };
  }, [density, drawn, laneKey]);

  const startMove = (id: string, to: LaneSlug) => {
    // No move starts while the connection is down, whatever asked for it (the confirmation's
    // button is disabled too, but this is the guard that cannot be forgotten).
    if (locked) return;
    const revision = moveRevisions.current.get(id);
    moveRevisions.current.delete(id);
    dispatch({ type: "moveStarted", id, lane: to });
    void client.moveCard(board.key, id, to, revision).then((result) => {
      if (!alive.current) return;
      if (result.ok) {
        dispatch({ type: "moveSucceeded", card: result.value, now: clockSource.mono() });
        if (revision !== undefined) panelMoved.current?.(result.value);
        return;
      }
      dispatch({ type: "moveFailed", id });
      // The rolled-back card is a new element: give it the focus the old one may have had.
      // (The element holding it is about to be replaced, so look at it before that happens.)
      const active = document.activeElement;
      if (
        active === null ||
        active === document.body ||
        active.closest(cardSelector(id)) !== null
      ) {
        focusCard(id, false);
      }
      const outcome = moveOutcome(id, result, addressAdvice);
      if (outcome.ok) return;
      notify(outcome.notice, id);
      if (outcome.rereadCards) rereadRef.current?.();
      // A move the server refuses for its rules means the page's rules may be out of date.
      if (outcome.rereadWorkflow) onWorkflowReadRef.current();
    });
  };

  /**
   * Why a move cannot start now, in words (the start of a sentence after "because"), or null
   * when it can. The guard that cannot be forgotten: whatever asked, only a move the workflow
   * allows goes on.
   */
  const moveRefusal = (id: string, to: LaneSlug): string | null => {
    if (locked) return "the connection to the Kaban server is down";
    const card = state.cards[id];
    if (card === undefined) return "the board no longer holds the card";
    if (state.pending[id] !== undefined) return "another move of the card is under way";
    if (card.lane === to) return `it is already in ${view.nameOf(to)}`;
    if (!view.allowedOf(id).includes(to)) {
      return `it is now in ${view.nameOf(card.lane)}, from where it cannot go to ${view.nameOf(to)}`;
    }
    return null;
  };

  const requestMove = (
    id: string,
    to: LaneSlug,
    keyboard: boolean,
    revision?: number,
    focusBack?: HTMLElement,
  ): string | null => {
    const refused = moveRefusal(id, to);
    if (refused !== null) return refused;
    const card = state.cards[id];
    if (card === undefined) return null; // checked by `moveRefusal`
    setExplainer(null);
    panelFocusBack.current = focusBack === undefined ? null : { id, element: focusBack };
    if (revision === undefined) moveRevisions.current.delete(id);
    else moveRevisions.current.set(id, revision);
    if (asksFirst(view.workflow, card.lane)) {
      dispatch({
        type: "confirmRequested",
        id,
        to,
        from: card.lane,
        revision: card.revision,
      });
      return null;
    }
    startMove(id, to);
    if (keyboard) focusCard(id, false);
    return null;
  };
  // The panel asks for a move after an answer was saved: it must judge the board as it is then.
  const requestMoveRef = useRef(requestMove);
  useEffect(() => {
    requestMoveRef.current = requestMove;
  });
  const requestMoveLatest = useCallback(
    (...args: Parameters<typeof requestMove>) => requestMoveRef.current(...args),
    [],
  );

  const dnd = useDnd(
    (id, lane) => {
      requestMove(id, lane, false);
    },
    (id, lane) => view.allowedOf(id).includes(lane),
    (id) => view.laneOf(id),
    (id, lane) => {
      if (locked) return;
      const card = state.cards[id];
      if (card === undefined || state.pending[id] !== undefined || card.lane === lane) return;
      const details = explainDisallowedMove(
        view.workflow,
        card.lane,
        lane,
        card.previous_lane,
        actorKind(view.workflow, ACTOR),
      );
      if (details === null) return;
      setExplainer({
        id,
        from: card.lane,
        to: lane,
        revision: card.revision,
        workflow: view.workflow,
      });
    },
  );

  const isRail = (slug: LaneSlug) =>
    view.workflow.lanes.some((lane) => lane.slug === slug && lane.display === "rail");

  // `New card` opens the start lane first when it is a rail, so that the composer can be seen.
  const openStartRail = useRef<() => void>(() => undefined);
  useEffect(() => {
    openStartRail.current = () => {
      if (isRail(view.workflow.start)) folds.openRail(view.workflow.start);
    };
  });
  // It also does so when a replacement changes the start lane or draws it as a rail.
  const startLane = view.workflow.start;
  const startIsRail = isRail(startLane);
  useEffect(() => {
    if (composerOpen) openStartRail.current();
  }, [composerOpen, composerSeq, startLane, startIsRail]);

  // Focus is never left on the page when a replacement takes away what held it: the lane that
  // held it, if it is now a closed rail, gets it back on its open control, otherwise the first
  // lane's heading takes it.
  const focusedLane = useRef<string | null>(null);
  useEffect(() => {
    // Focus dropped to nothing while its element is still there (a click on empty space): nothing
    // is remembered. An element removed from under the focus keeps its lane remembered.
    const onBlur = (event: FocusEvent) => {
      const target = event.target;
      if (event.relatedTarget !== null || !(target instanceof Element)) return;
      setTimeout(() => {
        if (document.activeElement === document.body && target.isConnected) {
          focusedLane.current = null;
        }
      }, 0);
    };
    const onFocus = (event: FocusEvent) => {
      const target = event.target;
      focusedLane.current =
        target instanceof Element
          ? (target.closest("[data-lane]")?.getAttribute("data-lane") ?? null)
          : null;
    };
    document.addEventListener("focusin", onFocus);
    document.addEventListener("focusout", onBlur);
    return () => {
      document.removeEventListener("focusin", onFocus);
      document.removeEventListener("focusout", onBlur);
    };
  }, []);
  useEffect(() => {
    const lane = focusedLane.current;
    const active = document.activeElement;
    if (lane === null || (active !== null && active !== document.body)) return;
    const root = boardRef.current;
    const held = root?.querySelector(`[data-lane="${lane}"]`);
    const rail = held?.querySelector<HTMLElement>(".rail");
    // Only a lane the replacement took away, or turned into a closed rail, takes the focus along.
    if (held !== null && held !== undefined && rail === null) return;
    const first = root?.querySelector("[data-lane]");
    (rail ?? first?.querySelector<HTMLElement>("h2, .rail"))?.focus({ preventScroll: true });
  }, [state.workflow]);

  const jumpTo = (id: string) => {
    const lane = view.laneOf(id);
    if (view.cardOf(id) === undefined || lane === undefined) return;
    if (filtering && !(displayView.lanes[lane]?.some((card) => card.id === id) === true)) {
      setFilter(EMPTY_FILTER);
    }
    if (isRail(lane)) folds.openRail(lane);
    if (view.older[lane]?.some((card) => card.id === id) === true) folds.showOlder(lane);
    setFlashId(id);
    focusCard(id, true);
  };
  useEffect(() => {
    if (flashId === null) return;
    const timer = setTimeout(() => {
      setFlashId(null);
    }, FLASH_MS);
    return () => {
      clearTimeout(timer);
    };
  }, [flashId]);

  const goToLane = (lane: LaneSlug) => {
    if (isRail(lane)) folds.openRail(lane);
    later(() => {
      const element = boardRef.current?.querySelector<HTMLElement>(`[data-lane="${lane}"]`);
      if (
        element !== null &&
        element !== undefined &&
        typeof element.scrollIntoView === "function"
      ) {
        element.scrollIntoView({ block: "nearest", inline: "start", behavior: "smooth" });
      }
    });
  };

  const api: BoardApi = {
    density,
    now,
    view: displayView,
    filtering,
    pending: state.pending,
    locked,
    dnd,
    flashId,
    confirmingId: state.confirm?.id ?? null,
    openCardId,
    requestMove,
    openCard: (id) => {
      setExplainer(null);
      onOpenCard(id);
    },
    jumpTo,
    openRails: folds.openRails,
    olderShown: folds.olderShown,
    openRail: folds.openRail,
    closeRail: (slug) => {
      // Closing the start lane's rail closes the composer in it, as Escape does.
      if (composerOpen && slug === view.workflow.start) {
        composerFocus.current = null;
        draftEpoch.current = draft.epoch + 1;
        dispatchDraft({ type: "reset" });
        onComposerClose();
      }
      folds.closeRail(slug);
    },
    toggleOlder: folds.toggleOlder,
  };

  const confirmCard = state.confirm === null ? undefined : state.cards[state.confirm.id];
  const confirm = state.confirm;
  const cards = Object.values(state.cards);
  const repos = useMemo(
    () =>
      [
        ...new Set(
          Object.values(state.cards)
            .map((card) => card.repo)
            .filter((repo): repo is string => repo !== null && repo !== ""),
        ),
      ].sort(),
    [state.cards],
  );
  const totalCount = useMemo(
    () => view.workflow.lanes.reduce((sum, lane) => sum + (view.lanes[lane.slug]?.length ?? 0), 0),
    [view],
  );
  const shownCount = useMemo(
    () =>
      displayView.workflow.lanes.reduce(
        (sum, lane) => sum + (displayView.lanes[lane.slug]?.length ?? 0),
        0,
      ),
    [displayView],
  );

  const entries: NavigatorEntry[] = displayView.workflow.lanes.map((lane) => ({
    slug: lane.slug,
    name: lane.name,
    short: wordingFor(lane).short,
    tone: wordingFor(lane).tone,
    count: countText(displayView, lane.slug),
    blocked: displayView.blocked[lane.slug]?.length ?? 0,
  }));

  const sync: PanelSync = {
    saveStarted: (id) => {
      dispatch({ type: "saveStarted", id });
    },
    saved: (card) => {
      dispatch({ type: "cardSaved", card: listCardOf(card), now: clockSource.mono() });
      const missed = missedRevisions.current.get(card.id);
      missedRevisions.current.delete(card.id);
      if (missed !== undefined && missed > card.revision) readCardRef.current(card.id);
    },
    saveEnded: (id) => {
      dispatch({ type: "saveEnded", id });
      if (missedRevisions.current.delete(id)) readCardRef.current(id);
    },
    currentCard: (card) => {
      dispatch({ type: "cardRead", card: listCardOf(card), now: clockSource.mono() });
    },
  };
  // The panel lies over the board in `#panel-root`, outside `.app` so shell modals can mark
  // both `.app` and `#panel-root` inert independently.
  const panel =
    openCardId === null ? null : (
      <PanelHost
        key={openCardId}
        board={board.key}
        id={openCardId}
        boardCard={state.cards[openCardId]}
        cards={cards}
        view={view}
        now={now}
        locked={locked}
        moving={state.pending[openCardId] !== undefined}
        askSeq={askSeq}
        askTargetLabel={askTargetLabel}
        sync={sync}
        movedRef={panelMoved}
        requestMove={requestMoveLatest}
        onOpenCard={onOpenCard}
        onClose={onCloseCard}
        onConfirmDiscard={onConfirmDiscard ?? onCloseCard}
        onCancelAsk={onCancelAsk ?? (() => undefined)}
        onDirtyChange={onDirtyChange}
        root={panelRoot}
        bus={bus}
      />
    );

  if (panelOnly) {
    // The confirmation of a move asked for in the panel lies over the panel, as on the board.
    const gate = drawn ? gateConfirm() : null;
    return (
      <>
        {panel}
        {gate !== null ? createPortal(gate, panelRoot) : null}
      </>
    );
  }

  if (!drawn) {
    return (
      <>
        <main className="board-msg" aria-label={`${board.name} board`}>
          {state.workflow === null && workflowFailure !== null ? (
            <>
              {workflowFailure.kind === "address" ? (
                <p>{addressAdvice()}</p>
              ) : workflowFailure.kind === "refused" ? (
                <p>The server refused to give the workflow: {workflowFailure.error}</p>
              ) : workflowFailure.kind === "unreachable" ? (
                <p>Could not reach the Kaban server. The board will load when it is back.</p>
              ) : (
                <p>{workflowFailure.error}</p>
              )}
              <button type="button" className="btn primary" onClick={onWorkflowRead}>
                Retry
              </button>
            </>
          ) : loadError === null || state.loaded ? (
            <p>Loading the board…</p>
          ) : loadError.kind === "address" ? (
            <p>{addressAdvice()}</p>
          ) : loadError.kind === "refused" ? (
            <p>The server refused to give the cards: {loadError.error}</p>
          ) : (
            <p>Could not reach the Kaban server. The cards will load when it is back.</p>
          )}
        </main>
        {panel}
      </>
    );
  }

  function gateConfirm() {
    const fromLane =
      confirm === null ? undefined : view.workflow.lanes.find((lane) => lane.slug === confirm.from);
    const toLane =
      confirm === null ? undefined : view.workflow.lanes.find((lane) => lane.slug === confirm.to);
    return confirm !== null &&
      confirmCard !== undefined &&
      fromLane !== undefined &&
      toLane !== undefined ? (
      <GateConfirm
        card={confirmCard}
        from={fromLane}
        locked={locked}
        to={toLane}
        waitsOn={view.blockersOf(confirmCard).map((blocker) => idNumber(blocker.id))}
        nameOf={view.nameOf}
        onConfirm={() => {
          startMove(confirm.id, confirm.to);
          focusCard(confirm.id, false);
        }}
        onCancel={() => {
          moveRevisions.current.delete(confirm.id);
          dispatch({ type: "confirmCancelled" });
          focusCard(confirm.id, false);
        }}
      />
    ) : null;
  }
  const gate = gateConfirm();

  function moveExplainer() {
    if (explainer === null || state.confirm !== null || openCardId !== null) return null;
    if (state.workflow !== explainer.workflow) return null;
    const card = state.cards[explainer.id];
    if (
      card === undefined ||
      state.pending[explainer.id] !== undefined ||
      card.lane !== explainer.from ||
      card.revision !== explainer.revision
    ) {
      return null;
    }
    const fromLane = view.workflow.lanes.find((lane) => lane.slug === explainer.from);
    const toLane = view.workflow.lanes.find((lane) => lane.slug === explainer.to);
    if (fromLane === undefined || toLane === undefined) return null;
    const explanation = explainDisallowedMove(
      view.workflow,
      card.lane,
      explainer.to,
      card.previous_lane,
      actorKind(view.workflow, ACTOR),
    );
    if (explanation === null) return null;
    const allowedLanes = explanation.allowed
      .map((slug) => view.workflow.lanes.find((lane) => lane.slug === slug))
      .filter((lane): lane is NonNullable<typeof lane> => lane !== undefined);
    return (
      <MoveExplainer
        card={card}
        from={fromLane}
        to={toLane}
        explanation={explanation}
        allowedLanes={allowedLanes}
        nameOf={view.nameOf}
        locked={locked}
        onChoose={(target) => {
          setExplainer(null);
          requestMove(card.id, target, false);
        }}
        onDismiss={() => {
          const id = card.id;
          setExplainer(null);
          focusCard(id, false);
        }}
      />
    );
  }
  const disallowedPopup = moveExplainer();

  const composer = composerOpen ? (
    <Composer
      boardKey={board.key}
      draft={draft}
      dispatch={dispatchDraft}
      cards={cards}
      locked={locked}
      focusSeq={composerSeq}
      focusRef={composerFocus}
      epochRef={draftEpoch}
      onClose={() => {
        if (!alive.current) return;
        onComposerClose();
      }}
      onCreated={(card, focusNewCard) => {
        if (!alive.current) return;
        dispatch({ type: "cardCreated", card, now: clockSource.mono() });
        if (focusNewCard) {
          later(() => {
            const tile = boardRef.current?.querySelector<HTMLElement>(cardSelector(card.id));
            const target = tile ?? document.querySelector<HTMLElement>("[data-new-card]");
            target?.focus({ preventScroll: true });
          });
        }
      }}
    />
  ) : undefined;

  const handleScheduleSave = async (
    card: Card,
    next: { start_date: string | null; due_date: string | null },
  ): Promise<void> => {
    if (locked) return;
    const result = await client.editCard(board.key, card.id, {
      revision: card.revision,
      start_date: next.start_date,
      due_date: next.due_date,
    });
    if (!alive.current) return;
    if (result.ok) {
      dispatch({ type: "cardSaved", card: listCardOf(result.value), now: clockSource.mono() });
      announce(`Updated schedule for ${card.id}.`);
      return;
    }
    if (result.kind === "conflict") {
      if (result.card !== null) {
        dispatch({ type: "cardRead", card: listCardOf(result.card), now: clockSource.mono() });
      } else {
        rereadRef.current?.();
      }
      notify(`Could not update ${card.id}: this card changed elsewhere.`, card.id);
      return;
    }
    if (result.kind === "unreachable") {
      notify(`Could not reach the Kaban server to save ${card.id}.`, card.id);
      return;
    }
    notify(result.error, card.id);
  };

  return (
    <>
      <BoardContext.Provider value={api}>
        {viewMode === "board" && navigatorShown ? (
          <LaneNavigator entries={entries} onGo={goToLane} />
        ) : null}
        <FilterBar
          filter={filter}
          repos={repos}
          shownCount={shownCount}
          totalCount={totalCount}
          onChange={setFilter}
          onClear={() => {
            setFilter(EMPTY_FILTER);
          }}
          viewMode={viewMode}
          onViewModeChange={changeViewMode}
        />
        {viewMode === "timeline" ? (
          <>
            {composer !== undefined ? <div className="tl-composer">{composer}</div> : null}
            <Timeline
              boardName={board.name}
              cards={filteredCards}
              allCardsCount={cards.length}
              filtering={filtering}
              workflow={view.workflow}
              now={now}
              locked={locked}
              openCardId={openCardId}
              onOpenCard={(id) => {
                setExplainer(null);
                onOpenCard(id);
              }}
              onScheduleSave={handleScheduleSave}
            />
          </>
        ) : (
          <main className="board" ref={boardRef} aria-label={`${board.name} board`}>
            {view.workflow.lanes.map((lane, index) => (
              <LaneView
                key={lane.slug}
                lane={lane}
                railSide={railSideOf(view.workflow.lanes, index)}
                boardEmpty={cards.length === 0}
                top={lane.slug === view.workflow.start ? composer : undefined}
              />
            ))}
          </main>
        )}
        {openCardId !== null && gate !== null ? createPortal(gate, panelRoot) : gate}
        {disallowedPopup}
      </BoardContext.Provider>
      {panel}
    </>
  );
}
