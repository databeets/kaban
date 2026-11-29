import { useContext, useEffect, useRef, useState } from "react";
import { ClockContext } from "../ui/clock";
import { useDeps } from "../app/deps";
import { createStream } from "./stream";
import type { ConnectionInfo, Stream, StreamHandlers } from "./stream";

/**
 * Holds the page's single event stream while `enabled`. The handlers may change on every render;
 * the stream always calls the latest ones.
 */
export function useLive(
  enabled: boolean,
  handlers: Omit<StreamHandlers, "onState"> & { onStateChange?: (info: ConnectionInfo) => void },
): { info: ConnectionInfo; retryNow: () => void } {
  const { createSource } = useDeps();
  const clock = useContext(ClockContext);
  const [info, setInfo] = useState<ConnectionInfo>({ state: "connecting", lostAt: null });
  const handlersRef = useRef(handlers);
  const streamRef = useRef<Stream | null>(null);

  useEffect(() => {
    handlersRef.current = handlers;
  });

  useEffect(() => {
    if (!enabled) return;
    const stream = createStream(
      {
        createSource,
        now: () => clock.now(),
        windowTarget: window,
        documentTarget: document,
        isVisible: () => document.visibilityState === "visible",
      },
      {
        onOpen: () => {
          handlersRef.current.onOpen();
        },
        onEvent: (event) => {
          handlersRef.current.onEvent(event);
        },
        onBoardDeleted: (event) => {
          handlersRef.current.onBoardDeleted(event);
        },
        onMessageId: (id) => {
          handlersRef.current.onMessageId?.(id);
        },
        onState: (next) => {
          setInfo(next);
          handlersRef.current.onStateChange?.(next);
        },
        checkBoard: () => handlersRef.current.checkBoard(),
        onBoardGone: () => {
          handlersRef.current.onBoardGone();
        },
      },
    );
    streamRef.current = stream;
    stream.start();
    return () => {
      stream.stop();
      streamRef.current = null;
    };
  }, [enabled, createSource, clock]);

  return {
    info,
    retryNow: () => {
      streamRef.current?.retryNow();
    },
  };
}
