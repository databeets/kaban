import type { ApiResult, Failure } from "../api/client";
import type { Overview } from "../api/types";

/**
 * No two reads start less than a second apart: this much by the forward-only clock, the extra
 * tenth so that timer and network jitter never make two requests arrive closer than a second.
 */
export const READ_SPACING_MS = 1_100;
/** While the page is visible and live, the overview is read again this long after the last read. */
export const AGING_READ_MS = 60_000;

export type ReadStatus = "loading" | "shown" | "unreachable" | "refused";

export interface ReaderSnapshot {
  /** The answer shown: the latest one accepted, kept when a later read fails. */
  answer: Overview | null;
  /** `shown` once an answer is shown and the newest read gave one; else why not. */
  status: ReadStatus;
  /** The newest read's failure, while it is the newest thing known. */
  failure: Failure | null;
  /** Counts the reads that ended (accepted, dropped or failed): a read has ended since a value. */
  ended: number;
  /** A read is running or waiting to start. */
  busy: boolean;
}

export interface ReaderDeps {
  fetch: () => Promise<ApiResult<Overview>>;
  /** The forward-only clock, in ms. */
  mono: () => number;
  setTimer: (callback: () => void, ms: number) => unknown;
  clearTimer: (handle: unknown) => void;
  onChange: (snapshot: ReaderSnapshot) => void;
}

export interface OverviewReader {
  /** The stream connected: the first time, the first read; after that, a read whose answer counts whatever it says. */
  connected: () => void;
  /** An event arrived on the stream (never a `stream.ping`): its id. */
  event: (id: string) => void;
  /** The page's periodic tick: reads again for aging when visible, live and due. */
  tick: (visible: boolean, live: boolean) => void;
  /** The page became visible. */
  becameVisible: () => void;
  /** A read now (still spaced): `Retry`, or after the page's own write. */
  request: () => void;
  stop: () => void;
  snapshot: () => ReaderSnapshot;
}

/**
 * Whether an answer replaces the one shown. An answer whose `last_event` sorts before the shown
 * one's never does; equal ids do (a later read may carry later aging). A `null` `last_event`
 * replaces only a `null` one, unless the read followed a reconnect (the server may have
 * restarted, and its event ids with it).
 */
export function accepts(
  shown: Overview | null,
  incoming: Overview,
  afterReconnect: boolean,
): boolean {
  if (shown === null || afterReconnect) return true;
  if (incoming.last_event === null) return shown.last_event === null;
  if (shown.last_event === null) return true;
  return incoming.last_event >= shown.last_event;
}

/** An event with this id is not in the shown answer yet. */
export function isNewer(id: string, shown: Overview | null): boolean {
  return shown === null || shown.last_event === null || id > shown.last_event;
}

/**
 * The overview reader: when to read `GET /api/v1/overview`, and which answer to show. At most one
 * read runs at a time and the next starts no sooner than `READ_SPACING_MS` after the previous
 * one started; any number of reasons to read meanwhile make one read.
 */
export function createOverviewReader(deps: ReaderDeps): OverviewReader {
  let answer: Overview | null = null;
  let status: ReadStatus = "loading";
  let failure: Failure | null = null;
  let ended = 0;
  /** The stream has connected at least once: reads may start. */
  let started = false;
  let wanted = false;
  /** The read wanted follows a reconnect. */
  let wantedAfterReconnect = false;
  let inFlight = false;
  let lastStart: number | null = null;
  /** The newest event id that arrived while the read in flight ran, if any. */
  let newestDuring: string | null = null;
  let timer: unknown = null;
  let stopped = false;

  const snapshot = (): ReaderSnapshot => ({
    answer,
    status,
    failure,
    ended,
    busy: inFlight || wanted,
  });
  const changed = () => {
    if (!stopped) deps.onChange(snapshot());
  };

  const pump = () => {
    if (stopped || !started || !wanted || inFlight) return;
    const now = deps.mono();
    const wait = lastStart === null ? 0 : lastStart + READ_SPACING_MS - now;
    if (wait > 0) {
      if (timer === null) {
        timer = deps.setTimer(() => {
          timer = null;
          pump();
        }, wait);
      }
      return;
    }
    start(now);
  };

  const start = (now: number) => {
    const afterReconnect = wantedAfterReconnect;
    wanted = false;
    wantedAfterReconnect = false;
    inFlight = true;
    lastStart = now;
    newestDuring = null;
    void deps.fetch().then(
      (result) => {
        finish(result, afterReconnect);
      },
      () => {
        finish({ ok: false, kind: "unreachable" }, afterReconnect);
      },
    );
  };

  const finish = (result: ApiResult<Overview>, afterReconnect: boolean) => {
    inFlight = false;
    if (stopped) return;
    ended += 1;
    const during = newestDuring;
    newestDuring = null;
    if (result.ok) {
      if (accepts(answer, result.value, afterReconnect)) answer = result.value;
      status = "shown";
      failure = null;
      // An event that arrived while the read ran may be after what the answer reflects.
      const reflected = result.value.last_event;
      if (during !== null && (reflected === null || during > reflected)) wanted = true;
    } else {
      status = result.kind === "unreachable" ? "unreachable" : "refused";
      failure = result;
      if (during !== null) wanted = true;
      // A reconnect's read that failed still owes the page a read that counts whatever it says.
      if (afterReconnect) wantedAfterReconnect = true;
    }
    changed();
    pump();
  };

  const want = (afterReconnect = false) => {
    if (stopped) return;
    const was = wanted || inFlight;
    wanted = true;
    if (afterReconnect) wantedAfterReconnect = true;
    if (!was) changed();
    pump();
  };

  return {
    connected: () => {
      if (!started) {
        started = true;
        want();
        return;
      }
      want(true);
    },
    event: (id) => {
      if (inFlight) {
        if (newestDuring === null || id > newestDuring) newestDuring = id;
        return;
      }
      if (isNewer(id, answer)) want();
    },
    tick: (visible, live) => {
      if (!visible || !live || !started || inFlight || wanted || lastStart === null) return;
      if (deps.mono() - lastStart >= AGING_READ_MS) want();
    },
    becameVisible: () => {
      if (started) want();
    },
    request: () => {
      if (started) want();
    },
    stop: () => {
      stopped = true;
      if (timer !== null) deps.clearTimer(timer);
      timer = null;
    },
    snapshot,
  };
}
