import { useCallback, useEffect, useReducer, useRef } from "react";
import type { Failure } from "../api/client";
import { CARD_ID } from "../api/ids";
import type { Run } from "../api/types";
import { useDeps } from "../app/deps";
import type { EventBus } from "../live/bus";

export type RunsReadState =
  { kind: "loading" } | { kind: "ready" } | { kind: "failed"; failure: Failure };

interface RunsState {
  runs: Run[] | null;
  read: RunsReadState;
  readSeq: number;
}

type RunsAction =
  | { type: "readStarted" }
  | { type: "readOk"; seq: number; runs: Run[] }
  | { type: "readFailed"; seq: number; failure: Failure };

export interface PanelRuns {
  runs: Run[] | null;
  read: RunsReadState;
  retry: () => void;
}

function initialRunsState(validId: boolean): RunsState {
  if (!validId) return { runs: [], read: { kind: "ready" }, readSeq: 0 };
  return { runs: null, read: { kind: "loading" }, readSeq: 1 };
}

function runsReducer(state: RunsState, action: RunsAction): RunsState {
  switch (action.type) {
    case "readStarted":
      return { ...state, readSeq: state.readSeq + 1 };
    case "readOk":
      if (action.seq !== state.readSeq) return state;
      return { ...state, runs: action.runs, read: { kind: "ready" } };
    case "readFailed":
      if (action.seq !== state.readSeq) return state;
      return { ...state, read: { kind: "failed", failure: action.failure } };
  }
}

/**
 * The runs of the open card, newest first: read on opening, on `Retry runs`, and whenever a
 * `run.changed` event arrives for this card. Remount with the panel to open another card.
 */
export function useRuns({
  board,
  id,
  bus,
}: {
  board: string;
  id: string;
  bus: EventBus;
}): PanelRuns {
  const { client } = useDeps();
  const validId = CARD_ID.test(id);
  const [state, dispatch] = useReducer(runsReducer, validId, initialRunsState);
  const alive = useRef(true);

  useEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false;
    };
  }, []);

  const seq = state.readSeq;
  useEffect(() => {
    if (seq === 0) return;
    void client.listRuns(board, id).then((result) => {
      if (!alive.current) return;
      if (result.ok) dispatch({ type: "readOk", seq, runs: result.value });
      else dispatch({ type: "readFailed", seq, failure: result });
    });
  }, [seq, board, id, client]);

  const reread = useCallback(() => {
    dispatch({ type: "readStarted" });
  }, []);

  useEffect(
    () =>
      bus.subscribe((event) => {
        if (validId && event.kind === "run.changed" && event.board === board && event.card === id) {
          reread();
        }
      }),
    [bus, board, id, validId, reread],
  );

  return {
    runs: state.runs,
    read: state.read,
    retry: reread,
  };
}
