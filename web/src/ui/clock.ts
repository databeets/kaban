import { createContext, useCallback, useContext, useEffect, useState } from "react";

/** Every how often the page re-derives archive age and expires markers. */
export const TICK_MS = 30_000;

export interface Clock {
  /** The wall clock in ms (what the cards' timestamps are compared with). */
  now: () => number;
  /** A clock that only moves forward, whatever is done to the wall clock: for how long a mark lasts. */
  mono: () => number;
  /** Calls back every TICK_MS; returns a function that stops it. */
  everyTick(callback: () => void): () => void;
}

export const systemClock: Clock = {
  now: () => Date.now(),
  mono: () => performance.now(),
  everyTick: (callback) => {
    const timer = setInterval(callback, TICK_MS);
    return () => {
      clearInterval(timer);
    };
  },
};

export const ClockContext = createContext<Clock>(systemClock);

export interface PageClock {
  /** The page's time as of the last tick or refresh; the value to render with. */
  now: number;
  /** The forward-only clock as of the last tick or refresh. */
  mono: number;
  /** Reads the clock again now (even if it stepped back), for timers that end something early. */
  refresh: () => void;
  /** The clock itself, for timestamps taken in event handlers. */
  source: Clock;
}

export function useClock(): PageClock {
  const source = useContext(ClockContext);
  const [times, setTimes] = useState(() => ({ now: source.now(), mono: source.mono() }));
  useEffect(
    () =>
      source.everyTick(() => {
        setTimes({ now: source.now(), mono: source.mono() });
      }),
    [source],
  );
  const refresh = useCallback(() => {
    setTimes({ now: source.now(), mono: source.mono() });
  }, [source]);
  return { now: times.now, mono: times.mono, refresh, source };
}

/** The page's current time in ms, refreshed on every tick. */
export function useNow(): number {
  return useClock().now;
}
