import { useCallback, useEffect, useReducer, useRef } from "react";
import { failureText } from "../api/client";
import type { Failure } from "../api/client";
import { addressAdvice, useDeps } from "../app/deps";
import type { EventBus } from "../live/bus";
import { useFeedback } from "../ui/notices";
import { commentProblem, commentsReducer, hasTypedText, initialCommentsState } from "./comments";
import type { CommentsState, SendNotice, Target } from "./comments";

export interface PanelComments {
  state: CommentsState;
  /** `New comment` or an answer field holds text: closing the panel asks first. */
  typed: boolean;
  /** Sending is possible: the connection is up, nothing waits, and the card is not gone. */
  canSend: boolean;
  retry: () => void;
  type: (target: Target, text: string) => void;
  openAnswer: (question: string) => void;
  cancelAnswer: (question: string) => void;
  /** Sends `New comment`. */
  sendComment: () => void;
  /** Sends the answer to `question`; `then` runs only after its 201 answer. */
  sendAnswer: (question: string, then?: () => void) => void;
}

function noticeOf(failure: Failure): SendNotice {
  if (failure.kind === "unreachable") return { kind: "unreachable" };
  if (failure.kind === "refused" && failure.status === 404) return { kind: "gone" };
  const advice = failure.kind === "address" ? ` ${addressAdvice()}` : "";
  return { kind: "refused", text: `${failureText(failure)}${advice}` };
}

/**
 * The comments of the open card: read on opening, again after `Retry comments`, after a
 * `card.commented` event for this card and after any refused send; and the sends themselves.
 * Remount it (with the panel) to open another card.
 */
export function useComments({
  board,
  id,
  bus,
  locked,
  cardGone,
}: {
  board: string;
  id: string;
  bus: EventBus;
  /** The live connection is not up: nothing is sent. */
  locked: boolean;
  /** The panel knows the card is gone: nothing is sent. */
  cardGone: boolean;
}): PanelComments {
  const { client } = useDeps();
  const { announce } = useFeedback();
  const [state, dispatch] = useReducer(commentsReducer, undefined, initialCommentsState);
  const inFlight = useRef(false);
  const alive = useRef(true);
  useEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false;
    };
  }, []);

  // Reading: every time the count of reads goes up, the newest read is the one that counts.
  const seq = state.readSeq;
  useEffect(() => {
    void client.listComments(board, id).then((result) => {
      if (!alive.current) return;
      if (result.ok) dispatch({ type: "readOk", seq, comments: result.value });
      else dispatch({ type: "readFailed", seq, failure: result });
    });
  }, [seq, board, id, client]);

  const reread = useCallback(() => {
    dispatch({ type: "readStarted" });
  }, []);

  // Comments made elsewhere (or this page's own, which the read then confirms).
  useEffect(
    () =>
      bus.subscribe((event) => {
        if (event.kind === "card.commented" && event.board === board && event.card === id) {
          reread();
        }
      }),
    [bus, board, id, reread],
  );

  const canSend = !locked && !cardGone && !state.gone && state.sending === null;

  const send = (target: Target, then?: () => void) => {
    if (!canSend || inFlight.current) return;
    const field = target.kind === "new" ? state.draft : state.answers[target.question];
    if (field === undefined) return;
    const answers = target.kind === "answer" ? target.question : undefined;
    const problem = commentProblem(field.text, answers);
    if (problem !== undefined) {
      dispatch({ type: "problem", target, problem });
      return;
    }
    inFlight.current = true;
    dispatch({ type: "sendStarted", target, back: then !== undefined });
    void client.addComment(board, id, field.text, answers).then((result) => {
      inFlight.current = false;
      if (!alive.current) return;
      if (result.ok) {
        dispatch({ type: "sendOk", target, comment: result.value });
        announce(target.kind === "new" ? `${id} comment added.` : `${id} answered.`);
        then?.();
        return;
      }
      dispatch({ type: "sendFailed", target, notice: noticeOf(result) });
      // After a refusal the comments may have changed (an answer from elsewhere, say).
      if (result.kind !== "unreachable") reread();
    });
  };

  return {
    state,
    typed: hasTypedText(state),
    canSend,
    retry: reread,
    type: useCallback((target, text) => {
      dispatch({ type: "typed", target, text });
    }, []),
    openAnswer: useCallback((question) => {
      dispatch({ type: "openAnswer", question });
    }, []),
    cancelAnswer: useCallback((question) => {
      dispatch({ type: "cancelAnswer", question });
    }, []),
    sendComment: () => {
      send({ kind: "new" });
    },
    sendAnswer: (question, then) => {
      send({ kind: "answer", question }, then);
    },
  };
}
