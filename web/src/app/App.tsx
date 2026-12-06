import {
  useCallback,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  useSyncExternalStore,
} from "react";
import type { ReactNode } from "react";
import type { AccessTokenRefused, ApiResult } from "../api/client";
import { forgetToken, getToken, saveToken } from "../api/token";
import type { BoardDeletedEvent, Board as BoardInfo, Card } from "../api/types";
import { Board } from "../board/Board";
import { cardSelector } from "../board/format";
import { createCoalescer } from "../board/reread";
import { CreateBoardForm } from "../boards/CreateBoardForm";
import { DeleteBoardDialog, focusAfterDelete, focusMore } from "../boards/DeleteBoardDialog";
import { NOTHING_FORGOTTEN, forget, isStale, liveBoards } from "../boards/forgotten";
import { defaultBoard, parseRecent, pushRecent } from "../boards/recent";
import { applyEvent, keepBoards, readAll, replaceBoard, waitingCount } from "../boards/waiting";
import type { WaitingIndex } from "../boards/waiting";
import { createBus } from "../live/bus";
import { OfflineBanner } from "../live/ConnectionStatus";
import { useLive } from "../live/useLive";
import { FeedbackProvider, useFeedback } from "../ui/notices";
import { SettingsProvider } from "../ui/settings";
import { lanesOfKind } from "../workflow/rules";
import { createWorkflowStore } from "../workflow/store";
import type { LaneSlug } from "../workflow/types";
import { WorkflowModal } from "../workflow/WorkflowModal";
import { AccessTokenDialog } from "./AccessTokenDialog";
import { TopBar } from "./TopBar";
import { DepsContext, addressAdvice, defaultDeps, useDeps } from "./deps";
import type { Deps } from "./deps";
import { OverviewPage } from "../overview/OverviewPage";
import { countWrites } from "../overview/writes";
import {
  boardPath,
  cardPath,
  isOverviewRoute,
  overviewCardPath,
  overviewPath,
  parsePath,
  pushPath,
  replacePath,
  routeBoardKey,
} from "./router";
import type { Route } from "./router";
import { STORAGE_KEYS, readStored, writeStored } from "./storage";
import { watchAccessToken } from "./tokenWatch";

type Load = "loading" | "ready" | "unreachable" | "address";

type PendingPanelAction = { kind: "close" } | { kind: "switch"; route: Route; label?: string };

const TOKEN_NEEDED =
  "Changes on this server need your access token. Enter it, then repeat the change.";
const TOKEN_REFUSED =
  "The server refused your saved access token. Enter a new one, then repeat the change.";

function isTextField(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  return (
    target instanceof HTMLInputElement ||
    target instanceof HTMLSelectElement ||
    target instanceof HTMLTextAreaElement ||
    target.isContentEditable
  );
}

function Message({ children }: { children: ReactNode }) {
  return <main className="board-msg">{children}</main>;
}

function Shell() {
  const deps = useDeps();
  const { client } = deps;
  const { announce, notify } = useFeedback();
  // Nothing about tokens shows until one is held or a write has been refused for the lack of one.
  const [hasToken, setHasToken] = useState(() => getToken() !== null);
  const [askedForToken, setAskedForToken] = useState(false);
  const [tokenDialog, setTokenDialog] = useState(false);
  const [workflowDialog, setWorkflowDialog] = useState(false);
  /** The delete dialog is open for the shown board. */
  const [deleteDialog, setDeleteDialog] = useState(false);
  /** The key of the board this page's own delete request is for, while it waits. */
  const ownDelete = useRef<string | null>(null);
  /** The board's `board.deleted` arrived while this page's own delete of it waited. */
  const deletedMeanwhile = useRef(false);
  /** The boards this page learned were deleted: older answers do not bring them back. */
  const forgotten = useRef(NOTHING_FORGOTTEN);
  /** The keys of every board this page learned was deleted, for the overview. */
  const [deletedKeys, setDeletedKeys] = useState<readonly string[]>([]);
  /** Counts up when the delete dialog closed without a delete: the focus goes back to `More`. */
  const [returnToMore, setReturnToMore] = useState(0);
  // Once the dialog is gone and the page behind it is no longer inert.
  useEffect(() => {
    if (returnToMore > 0) focusMore();
  }, [returnToMore]);
  /** Counts up when the focus is to go to `More` once the page has redrawn. */
  const [focusMoreSeq, setFocusMoreSeq] = useState(0);
  // While a shell modal is open, everything behind it is inert: the board (through `.app`)
  // and the card panel, which is drawn into its own root outside `.app`. A layout effect, so the
  // panel is usable again before the dialog's own clean-up gives the focus back to it.
  useLayoutEffect(() => {
    const panelRoot = document.getElementById("panel-root");
    if (panelRoot === null) return;
    if (!tokenDialog && !workflowDialog && !deleteDialog) return;
    panelRoot.setAttribute("inert", "");
    return () => {
      panelRoot.removeAttribute("inert");
    };
  }, [tokenDialog, workflowDialog, deleteDialog]);
  const onTokenRefused = useCallback(
    (refusal: AccessTokenRefused) => {
      notify(refusal.hadToken ? TOKEN_REFUSED : TOKEN_NEEDED);
      setAskedForToken(true);
      setTokenDialog(true);
    },
    [notify],
  );
  // What the board, the composer and the board form write through: every 401 reaches the shell.
  const watchedDeps = useMemo(
    () => ({ ...deps, client: watchAccessToken(deps.client, onTokenRefused) }),
    [deps, onTokenRefused],
  );
  const [boards, setBoards] = useState<BoardInfo[]>([]);
  const [load, setLoad] = useState<Load>("loading");
  const [route, setRoute] = useState<Route>(() => parsePath(window.location.pathname));
  const [recent, setRecent] = useState<string[]>(() =>
    parseRecent(readStored(STORAGE_KEYS.recentBoards)),
  );
  const [index, setIndex] = useState<WaitingIndex>({});
  const [openSeq, setOpenSeq] = useState(0);
  /** Counts up when a close, switch, or back navigation asks before discarding unsaved changes. */
  const [askSeq, setAskSeq] = useState(0);
  /** Target label shown in `.pn-ask` when switching away from a dirty card panel, or null when closing. */
  const [askTargetLabel, setAskTargetLabel] = useState<string | null>(null);
  const [composer, setComposer] = useState<{ board: string | null; seq: number }>({
    board: null,
    seq: 0,
  });
  const bus = useMemo(() => createBus(), []);
  // The workflow of every board the page knows: the shown board is drawn by its own, and the
  // waiting badge of every other board counts the cards in its own `gate` lanes.
  const workflows = useMemo(() => createWorkflowStore((key) => client.getWorkflow(key)), [client]);
  const workflowEntries = useSyncExternalStore(workflows.subscribe, workflows.snapshot);
  const gateLanes = useMemo(() => {
    const sets: Record<string, ReadonlySet<LaneSlug>> = {};
    for (const [key, entry] of Object.entries(workflowEntries)) {
      if (entry.workflow !== null) sets[key] = lanesOfKind(entry.workflow, "gate");
    }
    return sets;
  }, [workflowEntries]);

  const indexRef = useRef(index);
  const boardsRef = useRef(boards);
  const routeRef = useRef(route);
  const recentRef = useRef(recent);
  const started = useRef(false);
  const stampRef = useRef(0);
  const wasLost = useRef(false);
  /** The stream has opened at least once since the page loaded. */
  const openedBefore = useRef(false);
  /** The open panel holds unsaved changes. */
  const dirtyRef = useRef(false);
  /** The open card's history entry was added by opening it from the board, so closing goes back. */
  const openedByPush = useRef(false);
  /** The panel is being closed on purpose: going back is then no question. */
  const closing = useRef(false);
  /** The deferred close or switch waiting on the dirty-panel confirmation. */
  const pendingActionRef = useRef<PendingPanelAction | null>(null);

  const updateIndex = useCallback((change: (current: WaitingIndex) => WaitingIndex) => {
    indexRef.current = change(indexRef.current);
    setIndex(indexRef.current);
  }, []);

  const routeKey = routeBoardKey(route);
  const currentKey: string | null =
    routeKey !== null && boards.some((board) => board.key === routeKey) ? routeKey : null;
  const openCardId = route.kind === "card" ? route.id : null;
  const onOverview = isOverviewRoute(route);
  /** The board of the card open over the overview, when the page knows it. */
  const overviewBoard =
    route.kind === "overviewCard" ? boards.find((board) => board.key === route.key) : undefined;
  /** Counts up after every successful write in the panel over the overview. */
  const [writeSeq, setWriteSeq] = useState(0);
  /** The board key of an overview card address that a fresh board list read did not find. */
  const [checkedMissing, setCheckedMissing] = useState<string | null>(null);
  const currentBoard = boards.find((board) => board.key === currentKey);
  const currentKeyRef = useRef(currentKey);

  useEffect(() => {
    boardsRef.current = boards;
    routeRef.current = route;
    recentRef.current = recent;
    currentKeyRef.current = currentKey;
  });

  const remember = useCallback((key: string) => {
    const next = pushRecent(recentRef.current, key);
    recentRef.current = next;
    setRecent(next);
    writeStored(STORAGE_KEYS.recentBoards, JSON.stringify(next));
  }, []);

  /**
   * Keeps nothing of a deleted board: it leaves the board list, the waiting index (and with it its
   * badge), the held workflows and the recency list. A board listed later under the same key is
   * read afresh.
   */
  const forgetBoard = useCallback(
    (key: string) => {
      forgotten.current = forget(forgotten.current, key);
      setDeletedKeys((keys) => (keys.includes(key) ? keys : [...keys, key]));
      const list = boardsRef.current.filter((board) => board.key !== key);
      boardsRef.current = list;
      setBoards(list);
      const keys = list.map((board) => board.key);
      updateIndex((current) => keepBoards(current, keys));
      workflows.keep(keys);
      if (recentRef.current.includes(key)) {
        const next = recentRef.current.filter((item) => item !== key);
        recentRef.current = next;
        setRecent(next);
        writeStored(STORAGE_KEYS.recentBoards, JSON.stringify(next));
      }
    },
    [updateIndex, workflows],
  );

  /** Shows a board: updates the address and the recency list. */
  const show = useCallback(
    (key: string, how: "push" | "replace") => {
      if (how === "push") pushPath(boardPath(key));
      else replacePath(boardPath(key));
      const next: Route = { kind: "board", key };
      routeRef.current = next;
      setRoute(next);
      remember(key);
    },
    [remember],
  );

  /** Takes a board list answer; the first success also settles which board `/` opens. */
  const applyBoards = useCallback(
    (answer: ApiResult<BoardInfo[]>, readFrom: number): BoardInfo[] | null => {
      if (!answer.ok) {
        if (!started.current) setLoad(answer.kind === "address" ? "address" : "unreachable");
        return null;
      }
      // A board deleted after this read started stays away, whatever the late answer says.
      const result = { ...answer, value: liveBoards(forgotten.current, answer.value, readFrom) };
      boardsRef.current = result.value;
      setBoards(result.value);
      if (!started.current) {
        started.current = true;
        const keys = result.value.map((board) => board.key);
        const where = routeRef.current;
        if (where.kind === "root" && keys.length > 0) {
          const key = defaultBoard(keys, recentRef.current);
          if (key !== null) show(key, "replace");
        } else if (routeBoardKey(where) !== null && keys.includes(routeBoardKey(where) ?? "")) {
          remember(routeBoardKey(where) ?? "");
        }
        setLoad("ready");
      }
      const keys = result.value.map((board) => board.key);
      updateIndex((current) => keepBoards(current, keys));
      workflows.keep(keys);
      return result.value;
    },
    [remember, show, updateIndex, workflows],
  );

  const loadBoards = useCallback(async (): Promise<BoardInfo[] | null> => {
    const readFrom = forgotten.current.step;
    return applyBoards(await client.listBoards(), readFrom);
  }, [client, applyBoards]);

  useEffect(() => {
    const readFrom = forgotten.current.step;
    void client.listBoards().then((answer) => applyBoards(answer, readFrom));
  }, [client, applyBoards]);

  const requestAsk = useCallback((action: PendingPanelAction) => {
    pendingActionRef.current = action;
    setAskTargetLabel(action.kind === "switch" ? (action.label ?? null) : null);
    setAskSeq((value) => value + 1);
  }, []);

  const cancelAsk = useCallback(() => {
    pendingActionRef.current = null;
    setAskTargetLabel(null);
  }, []);

  /** Whether a card list of `key`, read from step `readFrom`, may still be taken in. */
  const cardsWanted = useCallback(
    (key: string, readFrom: number) =>
      !isStale(forgotten.current, key, readFrom) &&
      boardsRef.current.some((board) => board.key === key),
    [],
  );

  useEffect(() => {
    const onPop = () => {
      const next = parsePath(window.location.pathname);
      const was = routeRef.current;
      const onPurpose = closing.current;
      closing.current = false;
      // Going back from a card with unsaved changes asks first: the card's address is put back.
      const sameCard =
        (was.kind === "card" || was.kind === "overviewCard") &&
        next.kind === was.kind &&
        next.key === was.key &&
        next.id === was.id;
      if (
        (was.kind === "card" || was.kind === "overviewCard") &&
        dirtyRef.current &&
        !onPurpose &&
        !sameCard
      ) {
        pushPath(
          was.kind === "card" ? cardPath(was.key, was.id) : overviewCardPath(was.key, was.id),
        );
        openedByPush.current = true;
        requestAsk({ kind: "close" });
        return;
      }
      cancelAsk();
      // An address reached by the history (forward, say) has no entry of ours to go back over.
      if (next.kind === "card" || next.kind === "overviewCard") openedByPush.current = false;
      routeRef.current = next;
      setRoute(next);
      const key = routeBoardKey(next);
      if (key !== null && boardsRef.current.some((board) => board.key === key)) remember(key);
    };
    window.addEventListener("popstate", onPop);
    return () => {
      window.removeEventListener("popstate", onPop);
    };
  }, [cancelAsk, remember, requestAsk]);

  /** Closes the panel; the card's history entry goes with it, so going back never reopens it. */
  const closeCard = useCallback(() => {
    const where = routeRef.current;
    if (where.kind !== "card" && where.kind !== "overviewCard") return;
    dirtyRef.current = false;
    pendingActionRef.current = null;
    setAskTargetLabel(null);
    if (openedByPush.current) {
      openedByPush.current = false;
      closing.current = true;
      window.history.back();
      return;
    }
    const next: Route =
      where.kind === "card" ? { kind: "board", key: where.key } : { kind: "overview" };
    replacePath(where.kind === "card" ? boardPath(where.key) : overviewPath());
    routeRef.current = next;
    setRoute(next);
  }, []);

  /**
   * Navigates from an open card panel to another card, board, or overview without leaving stale
   * card history entries behind.
   */
  const navigateFromPanel = useCallback(
    (target: Route) => {
      if (target.kind === "card") {
        replacePath(cardPath(target.key, target.id));
        routeRef.current = target;
        setRoute(target);
        return;
      }
      if (target.kind === "overviewCard") {
        replacePath(overviewCardPath(target.key, target.id));
        routeRef.current = target;
        setRoute(target);
        return;
      }
      if (target.kind === "board") {
        const how = openedByPush.current ? "replace" : "push";
        openedByPush.current = false;
        setWorkflowDialog(false);
        show(target.key, how);
        return;
      }
      if (target.kind === "overview") {
        if (routeRef.current.kind === "overviewCard") {
          closeCard();
          return;
        }
        const how = openedByPush.current ? "replace" : "push";
        openedByPush.current = false;
        setWorkflowDialog(false);
        if (how === "push") pushPath(overviewPath());
        else replacePath(overviewPath());
        routeRef.current = target;
        setRoute(target);
      }
    },
    [closeCard, show],
  );

  const confirmDiscard = useCallback(() => {
    const action = pendingActionRef.current;
    pendingActionRef.current = null;
    setAskTargetLabel(null);
    dirtyRef.current = false;
    if (action === null || action.kind === "close") {
      closeCard();
      return;
    }
    navigateFromPanel(action.route);
  }, [closeCard, navigateFromPanel]);

  const openCard = useCallback(
    (id: string) => {
      const key = currentKeyRef.current;
      if (key === null) return;
      const where = routeRef.current;
      if (where.kind === "card" && where.key === key) {
        if (where.id === id) {
          if (dirtyRef.current) requestAsk({ kind: "close" });
          else closeCard();
          return;
        }
        const target: Route = { kind: "card", key, id };
        if (dirtyRef.current) {
          requestAsk({ kind: "switch", route: target, label: id });
          return;
        }
        cancelAsk();
        replacePath(cardPath(key, id));
        routeRef.current = target;
        setRoute(target);
        return;
      }
      cancelAsk();
      pushPath(cardPath(key, id));
      openedByPush.current = true;
      const next: Route = { kind: "card", key, id };
      routeRef.current = next;
      setRoute(next);
    },
    [cancelAsk, closeCard, requestAsk],
  );

  /** Opens, toggles, or switches a card's panel over the overview. */
  const openOverviewCard = useCallback(
    (key: string, id: string) => {
      const where = routeRef.current;
      if (where.kind === "overviewCard") {
        if (where.key === key && where.id === id) {
          if (dirtyRef.current) requestAsk({ kind: "close" });
          else closeCard();
          return;
        }
        const target: Route = { kind: "overviewCard", key, id };
        if (dirtyRef.current) {
          requestAsk({ kind: "switch", route: target, label: id });
          return;
        }
        cancelAsk();
        replacePath(overviewCardPath(key, id));
        routeRef.current = target;
        setRoute(target);
        return;
      }
      cancelAsk();
      pushPath(overviewCardPath(key, id));
      openedByPush.current = true;
      const next: Route = { kind: "overviewCard", key, id };
      routeRef.current = next;
      setRoute(next);
    },
    [cancelAsk, closeCard, requestAsk],
  );

  /** Shows the overview, guarding unsaved changes in an open card panel. */
  const showOverview = useCallback(() => {
    const where = routeRef.current;
    if (where.kind === "overview") return;
    if (where.kind === "overviewCard") {
      if (dirtyRef.current) {
        requestAsk({ kind: "close" });
        return;
      }
      closeCard();
      return;
    }
    if (where.kind === "card") {
      const target: Route = { kind: "overview" };
      if (dirtyRef.current) {
        requestAsk({ kind: "switch", route: target, label: "Overview" });
        return;
      }
      cancelAsk();
      navigateFromPanel(target);
      return;
    }
    pushPath(overviewPath());
    const next: Route = { kind: "overview" };
    routeRef.current = next;
    setRoute(next);
  }, [cancelAsk, closeCard, navigateFromPanel, requestAsk]);

  /** Switches boards from the top bar, guarding unsaved changes in an open card panel. */
  const selectBoard = useCallback(
    (key: string) => {
      const where = routeRef.current;
      if (where.kind === "card" || where.kind === "overviewCard") {
        const target: Route = { kind: "board", key };
        if (dirtyRef.current) {
          const targetBoard = boardsRef.current.find((board) => board.key === key);
          requestAsk({ kind: "switch", route: target, label: targetBoard?.name ?? key });
          return;
        }
        cancelAsk();
        navigateFromPanel(target);
        return;
      }
      setWorkflowDialog(false);
      show(key, "push");
    },
    [cancelAsk, navigateFromPanel, requestAsk, show],
  );

  const onDirtyChange = useCallback((dirty: boolean) => {
    dirtyRef.current = dirty;
  }, []);

  // When the panel closes, the focus goes back to the card's tile, or to `New card` when the board
  // does not show the card. The board is no longer inert by now, so it can take the focus.
  const previousCard = useRef<string | null>(null);
  useEffect(() => {
    const before = previousCard.current;
    previousCard.current = openCardId;
    if (before === null || openCardId !== null) return;
    const target =
      document.querySelector<HTMLElement>(cardSelector(before)) ??
      document.querySelector<HTMLElement>("[data-new-card]");
    target?.focus();
  }, [openCardId]);

  // The shown board is drawn only once its workflow is read: read it as soon as the board is shown.
  useEffect(() => {
    if (currentKey === null) return;
    // A board whose workflow is not held, or whose last read failed, is read when it is shown.
    const held = workflows.get(currentKey);
    if (held.workflow === null || held.failure !== null) void workflows.read(currentKey);
  }, [currentKey, workflows]);

  /** Reads the cards and the workflow of the boards the index does not hold yet. */
  const readNewBoards = useCallback(
    async (list: readonly BoardInfo[]) => {
      const keys = list
        .map((board) => board.key)
        .filter((key) => indexRef.current[key] === undefined);
      const since = stampRef.current;
      const readFrom = forgotten.current.step;
      await readAll(keys, async (key) => {
        const workflow = workflows.read(key);
        const cards = await client.listCards(key);
        if (cards.ok && cardsWanted(key, readFrom)) {
          updateIndex((current) => replaceBoard(current, key, cards.value, since));
        }
        await workflow;
      });
    },
    [client, cardsWanted, updateIndex, workflows],
  );

  const refreshBoards = useCallback(async () => {
    const list = await loadBoards();
    if (list !== null) await readNewBoards(list);
  }, [loadBoards, readNewBoards]);

  /**
   * After every stream open: the board list, the workflow of every board, and the cards of every
   * other board (the shown board reads its own cards).
   */
  const refreshAll = useCallback(async () => {
    // The first connection of a page load does not read the shown board's workflow again: it is
    // being read already, and a failed read must stay on screen until `Retry` or a reconnect.
    // The connection counts as the first whatever the board list read does after it.
    const firstOpen = !openedBefore.current;
    openedBefore.current = true;
    const list = await loadBoards();
    if (list === null) return;
    const keys = list.map((board) => board.key);
    const since = stampRef.current;
    const readFrom = forgotten.current.step;
    await readAll(keys, async (key) => {
      const workflow =
        firstOpen && key === currentKeyRef.current ? workflows.settled(key) : workflows.read(key);
      if (key !== currentKeyRef.current) {
        // Each board's cards count as soon as they arrive, whatever the other reads are doing.
        const cards = await client.listCards(key);
        if (cards.ok && cardsWanted(key, readFrom)) {
          updateIndex((current) => replaceBoard(current, key, cards.value, since));
        }
      }
      await workflow;
    });
  }, [client, cardsWanted, loadBoards, updateIndex, workflows]);

  // Events for a board the page does not know yet come in bursts: one board-list read and one
  // read of its cards at a time, with at most one more waiting.
  const refreshRef = useRef(refreshBoards);
  const coalescedRefresh = useRef<(() => void) | null>(null);
  useEffect(() => {
    refreshRef.current = refreshBoards;
    coalescedRefresh.current ??= createCoalescer(() => refreshRef.current());
  }, [refreshBoards]);

  /** A board was deleted elsewhere (or by this page, whose own answer then decides). */
  const boardDeleted = (event: BoardDeletedEvent) => {
    const key = event.board;
    if (ownDelete.current === key) {
      deletedMeanwhile.current = true;
      return;
    }
    // A board this page has already forgotten (its own delete, say): nothing to do.
    if (!boardsRef.current.some((board) => board.key === key)) return;
    const shown = currentKeyRef.current === key;
    forgetBoard(key);
    const where = routeRef.current;
    if (where.kind === "overviewCard" && where.key === key) {
      // The panel over the overview shows a card of that board: it closes without sending, its
      // unsaved text is dropped, and the address goes back to the overview.
      dirtyRef.current = false;
      openedByPush.current = false;
      replacePath(overviewPath());
      const next: Route = { kind: "overview" };
      routeRef.current = next;
      setRoute(next);
      announce(`Board ${key} was deleted.`);
      return;
    }
    if (!shown) return;
    // The panel, the gate confirmation, the workflow modal and the composer go with the board.
    setDeleteDialog(false);
    setWorkflowDialog(false);
    setComposer((value) => ({ ...value, board: null }));
    dirtyRef.current = false;
    if (routeRef.current.kind === "card") {
      openedByPush.current = false;
      replacePath(boardPath(key));
      const next: Route = { kind: "board", key };
      routeRef.current = next;
      setRoute(next);
    }
    announce(`Board ${key} was deleted.`);
    // The panel or a dialog that held the focus is gone: it goes to `More`.
    setFocusMoreSeq((value) => value + 1);
  };

  /** This page deleted the board: show what `/` would show, in place of its history entry. */
  const afterOwnDelete = (key: string) => {
    ownDelete.current = null;
    deletedMeanwhile.current = false;
    setDeleteDialog(false);
    setWorkflowDialog(false);
    forgetBoard(key);
    const keys = boardsRef.current.map((board) => board.key);
    const next = defaultBoard(keys, recentRef.current);
    if (next !== null) {
      show(next, "replace");
    } else {
      replacePath("/");
      const root: Route = { kind: "root" };
      routeRef.current = root;
      setRoute(root);
    }
    announce(`Board ${key} deleted.`);
    setFocusMoreSeq((value) => value + 1);
  };

  // After the page's own delete, or the shown board deleted elsewhere: once the page has redrawn,
  // the focus goes to `More` (or to `Key` of the create-board form when no board is left) when it
  // was left nowhere (a closed panel or dialog held it).
  useEffect(() => {
    if (focusMoreSeq === 0) return;
    const active = document.activeElement;
    if (active === null || active === document.body || !active.isConnected) focusAfterDelete();
  }, [focusMoreSeq]);

  const streamEnabled =
    load === "ready" && !(routeKey !== null && currentKey === null) && route.kind !== "other";
  const live = useLive(streamEnabled, {
    onOpen: () => {
      setOpenSeq((value) => value + 1);
      void refreshAll();
    },
    onMessageId: (id) => {
      bus.emitId(id);
    },
    onEvent: (event) => {
      if (event.kind === "board.renamed") {
        const hasBoard = boardsRef.current.some((board) => board.key === event.board);
        if (!hasBoard) {
          coalescedRefresh.current?.();
        } else {
          const list = boardsRef.current.map((board) =>
            board.key === event.board && board.name !== event.name
              ? { ...board, name: event.name }
              : board,
          );
          if (list.some((board, index) => board !== boardsRef.current[index])) {
            boardsRef.current = list;
            setBoards(list);
          }
        }
        bus.emit(event);
        return;
      }
      if (event.kind === "workflow.replaced") {
        void workflows.read(event.board);
        bus.emit(event);
        return;
      }
      // A comment, a run or an ETA changes no lane or revision: only the shown board, its panel
      // and the overview follow it.
      if (
        event.kind === "card.commented" ||
        event.kind === "run.changed" ||
        event.kind === "card.eta"
      ) {
        bus.emit(event);
        return;
      }
      stampRef.current += 1;
      const result = applyEvent(indexRef.current, event, stampRef.current);
      // A card in a lane the held workflow lacks: that workflow may be out of date.
      const held = workflows.get(event.board).workflow;
      // (The shown board's own `Board` asks for that read, so that it happens once.)
      if (
        held !== null &&
        event.board !== currentKeyRef.current &&
        event.kind === "card.moved" &&
        !held.lanes.some((lane) => lane.slug === event.lane)
      ) {
        void workflows.read(event.board);
      }
      if (result.index !== indexRef.current) updateIndex(() => result.index);
      if (result.unknownBoard) coalescedRefresh.current?.();
      bus.emit(event);
    },
    onBoardDeleted: (event) => {
      boardDeleted(event);
    },
    checkBoard: async () => {
      const list = await loadBoards();
      if (list === null) return "unknown";
      const key = currentKeyRef.current;
      return key === null || list.some((board) => board.key === key) ? "present" : "gone";
    },
    onBoardGone: () => undefined,
    onStateChange: (info) => {
      // Say it, so that a screen-reader user hears that moves and adds are paused.
      if (info.state === "lost" && !wasLost.current) {
        wasLost.current = true;
        announce("The connection to the Kaban server was lost; moving and adding cards is paused.");
      } else if (info.state === "live" && wasLost.current) {
        wasLost.current = false;
        announce("The connection is back; moving and adding cards works again.");
      }
    },
  });
  const locked = live.info.state !== "live";

  // `N` opens the composer, unless typing in a field, holding a modifier, or the stream is down.
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== "n" && event.key !== "N") return;
      if (event.ctrlKey || event.metaKey || event.altKey || event.defaultPrevented) return;
      if (isTextField(event.target) || currentKeyRef.current === null || locked) return;
      // Not while a card panel is open, nor while a confirmation, the token dialog or a move menu
      // is: Escape would then close both.
      if (routeRef.current.kind === "card" || routeRef.current.kind === "overviewCard") return;
      if (
        document.querySelector(
          "dialog.confirm, dialog.token-dialog, dialog.workflow-dialog, dialog.delete-dialog, .move-menu",
        ) !== null
      ) {
        return;
      }
      event.preventDefault();
      setComposer((value) => ({ board: currentKeyRef.current, seq: value.seq + 1 }));
    };
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("keydown", onKey);
    };
  }, [locked]);

  const onCards = useCallback(
    (key: string, cards: readonly Card[], since: number) => {
      // The shown board's own read: not for a board this page has forgotten meanwhile.
      if (!boardsRef.current.some((board) => board.key === key)) return;
      updateIndex((current) => replaceBoard(current, key, cards, since));
    },
    [updateIndex],
  );

  const waiting = (key: string) => waitingCount(index, key, gateLanes[key]);

  // Boards deleted and not listed again: the overview shows none of their entries.
  const goneBoards = useMemo(
    () => new Set(deletedKeys.filter((key) => !boards.some((board) => board.key === key))),
    [deletedKeys, boards],
  );

  // An overview card address naming a board the list does not hold: the list may be older than
  // the board, so it is read once more before the page says the board is not found.
  const missingKey =
    load === "ready" && route.kind === "overviewCard" && overviewBoard === undefined
      ? route.key
      : null;
  useEffect(() => {
    if (missingKey === null) return;
    let cancelled = false;
    const readFrom = forgotten.current.step;
    void client.listBoards().then((result) => {
      if (cancelled) return;
      applyBoards(result, readFrom);
      setCheckedMissing(missingKey);
    });
    return () => {
      cancelled = true;
    };
  }, [missingKey, client, applyBoards]);

  // What the panel over the overview writes through: its successes make the overview read again.
  const panelDeps = useMemo(
    () => ({
      ...watchedDeps,
      client: countWrites(watchedDeps.client, () => {
        setWriteSeq((value) => value + 1);
      }),
    }),
    [watchedDeps],
  );

  let content: ReactNode;
  if (load === "loading") {
    content = <Message>Loading…</Message>;
  } else if (load === "unreachable") {
    content = (
      <Message>
        <p>Cannot reach the Kaban server.</p>
        <button
          type="button"
          className="btn primary"
          onClick={() => {
            void loadBoards();
          }}
        >
          Retry
        </button>
      </Message>
    );
  } else if (load === "address") {
    content = (
      <Message>
        <p>The Kaban server refused this address. {addressAdvice()}</p>
      </Message>
    );
  } else if (onOverview) {
    const entry = overviewBoard === undefined ? null : workflows.get(overviewBoard.key);
    content = (
      <>
        <OverviewPage
          live={live.info}
          openSeq={openSeq}
          bus={bus}
          workflows={workflows}
          workflowEntries={workflowEntries}
          locked={locked}
          writeSeq={writeSeq}
          cardLanes={index}
          missingBoard={missingKey !== null && checkedMissing === missingKey ? missingKey : null}
          panelFor={
            route.kind === "overviewCard" && overviewBoard !== undefined
              ? { board: route.key, id: route.id }
              : null
          }
          onOpenCard={openOverviewCard}
          goneBoards={goneBoards}
        />
        {route.kind === "overviewCard" && overviewBoard !== undefined && entry !== null ? (
          <DepsContext.Provider value={panelDeps}>
            <Board
              key={`overview:${overviewBoard.key}`}
              board={overviewBoard}
              workflow={entry.workflow}
              workflowFailure={entry.failure}
              onWorkflowRead={() => {
                void workflows.read(overviewBoard.key);
              }}
              locked={locked}
              openSeq={openSeq}
              bus={bus}
              composerOpen={false}
              composerSeq={0}
              onComposerClose={() => undefined}
              onCards={onCards}
              stamp={() => stampRef.current}
              openCardId={route.id}
              askSeq={askSeq}
              askTargetLabel={askTargetLabel}
              onOpenCard={(childId) => {
                openOverviewCard(overviewBoard.key, childId);
              }}
              onCloseCard={closeCard}
              onConfirmDiscard={confirmDiscard}
              onCancelAsk={cancelAsk}
              onDirtyChange={onDirtyChange}
              panelOnly
            />
          </DepsContext.Provider>
        ) : null}
      </>
    );
  } else if (boards.length === 0) {
    content = (
      <Message>
        <h1>No boards yet</h1>
        <p>Create the first board to start.</p>
        <CreateBoardForm
          onCreated={(board) => {
            setBoards([board]);
            show(board.key, route.kind === "root" ? "replace" : "push");
            void refreshBoards();
          }}
        />
      </Message>
    );
  } else if (routeKey !== null && currentBoard === undefined) {
    content = (
      <Message>
        <h1>Board {routeKey} not found</h1>
        <p>Choose a board above, or create one under More.</p>
      </Message>
    );
  } else if (route.kind === "other") {
    content = (
      <Message>
        <h1>Page not found</h1>
        <p>Choose a board above.</p>
      </Message>
    );
  } else if (currentBoard !== undefined) {
    const entry = workflows.get(currentBoard.key);
    content = (
      <Board
        key={currentBoard.key}
        board={currentBoard}
        workflow={entry.workflow}
        workflowFailure={entry.failure}
        onWorkflowRead={() => {
          void workflows.read(currentBoard.key);
        }}
        locked={locked}
        openSeq={openSeq}
        bus={bus}
        composerOpen={composer.board === currentBoard.key}
        composerSeq={composer.seq}
        onComposerClose={() => {
          setComposer((value) => ({ ...value, board: null }));
        }}
        onCards={onCards}
        stamp={() => stampRef.current}
        openCardId={openCardId}
        askSeq={askSeq}
        askTargetLabel={askTargetLabel}
        onOpenCard={openCard}
        onCloseCard={closeCard}
        onConfirmDiscard={confirmDiscard}
        onCancelAsk={cancelAsk}
        onDirtyChange={onDirtyChange}
      />
    );
  }

  const showingBoard = load === "ready" && currentBoard !== undefined;
  const currentWorkflow =
    currentBoard === undefined ? null : (workflowEntries[currentBoard.key]?.workflow ?? null);
  const workflowShown = workflowDialog && showingBoard && currentWorkflow !== null;
  const panelShown =
    (openCardId !== null && currentBoard !== undefined) ||
    (route.kind === "overviewCard" && overviewBoard !== undefined);
  return (
    <DepsContext.Provider value={watchedDeps}>
      <div
        className={panelShown ? "app has-panel" : "app"}
        inert={tokenDialog || workflowShown || deleteDialog}
      >
        <TopBar
          boards={load === "ready" ? boards : []}
          recent={recent}
          current={currentKey}
          overviewCurrent={onOverview}
          onOverview={() => {
            setWorkflowDialog(false);
            showOverview();
          }}
          waiting={waiting}
          connection={load === "ready" && streamEnabled ? live.info : null}
          canAdd={showingBoard}
          addDisabled={locked}
          onNewCard={() => {
            setComposer((value) => ({ board: currentKey, seq: value.seq + 1 }));
          }}
          canViewWorkflow={showingBoard && currentWorkflow !== null}
          onWorkflowOpen={() => {
            setWorkflowDialog(true);
          }}
          onSelectBoard={selectBoard}
          onMoreOpen={() => {
            void refreshBoards();
          }}
          onBoardCreated={(board) => {
            setBoards((list) =>
              list.some((item) => item.key === board.key) ? list : [...list, board],
            );
            openedByPush.current = false;
            cancelAsk();
            show(board.key, "push");
            void refreshBoards();
          }}
          {...(showingBoard
            ? {
                onDeleteBoard: () => {
                  setWorkflowDialog(false);
                  setDeleteDialog(true);
                },
              }
            : {})}
          showTokenControl={hasToken || askedForToken}
          onTokenControl={() => {
            setTokenDialog(true);
          }}
        />
        {showingBoard || (load === "ready" && onOverview) ? (
          <OfflineBanner info={live.info} onRetry={live.retryNow} />
        ) : null}
        {content}
      </div>
      {deleteDialog && showingBoard && !tokenDialog ? (
        <DeleteBoardDialog
          key={currentBoard.key}
          board={currentBoard}
          cards={Object.keys(index[currentBoard.key] ?? {}).length}
          live={!locked}
          onClose={() => {
            setDeleteDialog(false);
            setReturnToMore((value) => value + 1);
          }}
          onPending={(pending) => {
            ownDelete.current = pending ? currentBoard.key : null;
          }}
          onDeleted={afterOwnDelete}
          onRefused={() => {
            // The server says the board is gone: follow it, as for any change made elsewhere.
            if (!deletedMeanwhile.current) return false;
            afterOwnDelete(currentBoard.key);
            return true;
          }}
        />
      ) : null}
      {workflowShown && currentBoard !== undefined && currentWorkflow !== null ? (
        <WorkflowModal
          boardName={currentBoard.name}
          workflow={currentWorkflow}
          onClose={() => {
            setWorkflowDialog(false);
          }}
        />
      ) : null}
      {/* Outside the part of the page made inert while a card panel is open: the dialog may
          open over the panel, when the panel's save is refused for want of a token. */}
      {tokenDialog ? (
        <AccessTokenDialog
          hasSaved={hasToken}
          onSave={(token) => {
            saveToken(token);
            setHasToken(getToken() !== null);
            setTokenDialog(false);
            announce("The access token is saved. Repeat the change.");
          }}
          onForget={() => {
            forgetToken();
            setHasToken(false);
            setAskedForToken(true);
            setTokenDialog(false);
            announce("The access token is forgotten.");
          }}
          onClose={() => {
            setTokenDialog(false);
          }}
        />
      ) : null}
    </DepsContext.Provider>
  );
}

export function App({ deps = defaultDeps }: { deps?: Deps }) {
  return (
    <DepsContext.Provider value={deps}>
      <SettingsProvider>
        <FeedbackProvider>
          <Shell />
        </FeedbackProvider>
      </SettingsProvider>
    </DepsContext.Provider>
  );
}
