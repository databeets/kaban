import { useCallback, useContext, useEffect, useRef, useState } from "react";
import { useDeps } from "../app/deps";
import type { EventBus } from "../live/bus";
import type { ConnectionInfo } from "../live/stream";
import { ClockContext } from "../ui/clock";
import { createOverviewReader } from "./reader";
import type { OverviewReader, ReaderSnapshot } from "./reader";

/**
 * How often the page looks whether an aging read is due: once a second, as the stream's own look
 * at the clock does, so the read comes 60 to 61 seconds after the last one whatever the phase of
 * the timer. A look reads nothing unless the read is due, the page is visible and the stream is
 * `Live`.
 */
export const AGING_CHECK_MS = 1_000;

const INITIAL: ReaderSnapshot = {
  answer: null,
  status: "loading",
  failure: null,
  ended: 0,
  busy: false,
};

function isVisible(): boolean {
  return document.visibilityState === "visible";
}

/**
 * The overview as the page shows it, kept current by the reader's rules: first read once the
 * stream is connected, again after newer events, every 60 seconds while visible and live, on
 * every later connect, when the page becomes visible, and on `request`.
 */
export function useOverview({
  live,
  openSeq,
  bus,
}: {
  live: ConnectionInfo;
  /** Counts the stream's opens. */
  openSeq: number;
  bus: EventBus;
}): { snapshot: ReaderSnapshot; request: () => void } {
  const { client } = useDeps();
  const clock = useContext(ClockContext);
  const [snapshot, setSnapshot] = useState<ReaderSnapshot>(INITIAL);
  const readerRef = useRef<OverviewReader | null>(null);
  const liveRef = useRef(live);
  const openSeqRef = useRef(openSeq);
  /** The stream open the reader last heard of. */
  const seenOpen = useRef(openSeq);
  useEffect(() => {
    liveRef.current = live;
    openSeqRef.current = openSeq;
  });

  useEffect(() => {
    const reader = createOverviewReader({
      fetch: () => client.getOverview(),
      mono: () => clock.mono(),
      setTimer: (callback, ms) => setTimeout(callback, ms),
      clearTimer: (handle) => {
        clearTimeout(handle as ReturnType<typeof setTimeout>);
      },
      onChange: setSnapshot,
    });
    readerRef.current = reader;
    // Already connected (the overview opened from a board): the first read starts at once.
    if (liveRef.current.state === "live") reader.connected();
    seenOpen.current = openSeqRef.current;
    // Every message with an id counts, whatever its kind, so that no change the page does not
    // parse yet (a board deleted, say) leaves its entries behind.
    const unsubscribe = bus.subscribeIds((id) => {
      reader.event(id);
    });
    const timer = setInterval(() => {
      reader.tick(isVisible(), liveRef.current.state === "live");
    }, AGING_CHECK_MS);
    const onVisibility = () => {
      if (isVisible()) reader.becameVisible();
    };
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      reader.stop();
      readerRef.current = null;
      unsubscribe();
      clearInterval(timer);
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [client, clock, bus]);

  // Every stream open after the reader started: the first one it hears of starts its first read,
  // the later ones are reconnects.
  useEffect(() => {
    if (openSeq === seenOpen.current) return;
    seenOpen.current = openSeq;
    readerRef.current?.connected();
  }, [openSeq]);

  const request = useCallback(() => {
    readerRef.current?.request();
  }, []);
  return { snapshot, request };
}
