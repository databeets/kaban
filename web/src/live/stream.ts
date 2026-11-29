import type { CardCommentedEvent, RunChangedEvent, StreamEvent } from "../api/types";
import { isLaneSlug } from "../workflow/types";

export const STREAM_URL = "/api/v1/events/stream";
/** Seconds to wait before the 1st, 2nd, ... retry; the last value repeats forever. */
export const RETRY_DELAYS_S = [1, 2, 4, 8, 10] as const;
/** After this long lost, the indicator reads Offline instead of Reconnecting. */
export const OFFLINE_AFTER_MS = 10_000;

export type ConnectionState = "connecting" | "live" | "lost";
export interface ConnectionInfo {
  state: ConnectionState;
  /** When the stream was lost, while it is lost. */
  lostAt: number | null;
}
export type ConnectionLabel = "Connecting" | "Live" | "Reconnecting" | "Offline";

export function connectionLabel(info: ConnectionInfo, now: number): ConnectionLabel {
  if (info.state === "live") return "Live";
  if (info.state === "connecting" || info.lostAt === null) return "Connecting";
  return now - info.lostAt < OFFLINE_AFTER_MS ? "Reconnecting" : "Offline";
}

/** The part of the platform's EventSource that the stream uses. */
export interface EventSourceLike {
  onopen: ((event: Event) => void) | null;
  onerror: ((event: Event) => void) | null;
  addEventListener(type: string, listener: (event: MessageEvent<string>) => void): void;
  close: () => void;
}

export interface StreamHandlers {
  /** Every open, including the first: re-read the board list and every board's cards. */
  onOpen: () => void;
  onEvent: (event: StreamEvent) => void;
  /**
   * The id of every message listened for that carries one, parsed or not, before `onEvent`. A
   * `stream.ping` carries none and is never listened for.
   */
  onMessageId?: (id: string) => void;
  onState: (info: ConnectionInfo) => void;
  /** After an error: does the shown board still exist? */
  checkBoard: () => Promise<"present" | "gone" | "unknown">;
  onBoardGone: () => void;
}

export interface StreamDeps {
  createSource: (url: string) => EventSourceLike;
  now: () => number;
  /** Receives `online`. */
  windowTarget?: EventTarget;
  /** Receives `visibilitychange`. */
  documentTarget?: EventTarget;
  isVisible?: () => boolean;
  /** The kinds listened for; `STREAM_KINDS` unless a test says otherwise. */
  kinds?: readonly string[];
}

export interface Stream {
  start: () => void;
  stop: () => void;
  /** Tries to connect at once instead of waiting out the delay. */
  retryNow: () => void;
  info: () => ConnectionInfo;
}

/**
 * Every kind of message the page listens for, in one place. A platform event source hands a named
 * event only to a listener for that name, so a kind the server adds (`board.deleted`, say) is added
 * here; the overview then reads again for it even before the page parses it.
 */
export const STREAM_KINDS = [
  "card.moved",
  "card.updated",
  "workflow.replaced",
  "card.commented",
  "run.changed",
] as const;

/**
 * Parses an event defensively; anything that is not a well-formed `card.moved`, `card.updated`,
 * `workflow.replaced`, `card.commented` or `run.changed` is null. A `stream.ping` (add-stream-ping)
 * is no event: it is never listened for, and its data parses as null.
 */
export function parseEvent(data: string): StreamEvent | null {
  let value: unknown;
  try {
    value = JSON.parse(data);
  } catch {
    return null;
  }
  if (typeof value !== "object" || value === null) return null;
  const record = value as Record<string, unknown>;
  const { kind, board, card, lane, from, revision, at, fields } = record;
  if (kind === "card.commented") return parseCommented(record);
  if (kind === "run.changed") return parseRunChanged(record);
  if (kind !== "card.moved" && kind !== "card.updated" && kind !== "workflow.replaced") {
    return null;
  }
  if (typeof board !== "string") return null;
  if (kind === "workflow.replaced") {
    return {
      id: typeof record["id"] === "string" ? record["id"] : "",
      at: typeof at === "string" ? at : "",
      source: typeof record["source"] === "string" ? record["source"] : "",
      kind,
      board,
    };
  }
  if (typeof card !== "string") return null;
  if (!/^[a-z]{4}-[0-9]{4,}$/.test(card)) return null;
  if (!isLaneSlug(lane)) return null;
  if (typeof revision !== "number" || !Number.isInteger(revision)) return null;
  if (typeof at !== "string") return null;
  if (kind === "card.updated") {
    if (!Array.isArray(fields) || !fields.every((name) => typeof name === "string")) return null;
    return {
      id: typeof record["id"] === "string" ? record["id"] : "",
      at,
      source: typeof record["source"] === "string" ? record["source"] : "",
      kind,
      board,
      card,
      lane,
      revision,
      fields,
      key: typeof record["key"] === "string" ? record["key"] : "",
      actor: typeof record["actor"] === "string" ? record["actor"] : "",
    };
  }
  if (from !== null && !isLaneSlug(from)) return null;
  return {
    id: typeof record["id"] === "string" ? record["id"] : "",
    at,
    source: typeof record["source"] === "string" ? record["source"] : "",
    kind,
    board,
    card,
    lane,
    from,
    revision,
    key: typeof record["key"] === "string" ? record["key"] : "",
    actor: typeof record["actor"] === "string" ? record["actor"] : "",
  };
}

/** A message's id: its SSE id, or else the `id` its data carries; empty when it has none. */
function messageId(message: MessageEvent<string>): string {
  if (typeof message.lastEventId === "string" && message.lastEventId !== "") {
    return message.lastEventId;
  }
  try {
    const value: unknown = JSON.parse(message.data);
    const id = typeof value === "object" && value !== null ? (value as { id?: unknown }).id : null;
    return typeof id === "string" ? id : "";
  } catch {
    return "";
  }
}

/** A `run.changed` event: the page reads which card of which board it is about. */
function parseRunChanged(record: Record<string, unknown>): RunChangedEvent | null {
  const text = (key: string) => (typeof record[key] === "string" ? record[key] : "");
  const { board, card } = record;
  if (typeof board !== "string" || typeof card !== "string") return null;
  if (!/^[a-z]{4}-[0-9]{4,}$/.test(card)) return null;
  return {
    id: text("id"),
    at: text("at"),
    source: text("source"),
    kind: "run.changed",
    board,
    card,
    run: text("run"),
    state: text("state"),
    key: text("key"),
    actor: text("actor"),
  };
}

const COMMENT_KINDS: readonly string[] = ["comment", "question", "answer"];

/** A `card.commented` event: the page reads its card, board and `open_questions`. */
function parseCommented(record: Record<string, unknown>): CardCommentedEvent | null {
  const text = (key: string) => (typeof record[key] === "string" ? record[key] : "");
  const { board, card, lane, comment, answers, at } = record;
  const kind = record["comment_kind"];
  const count = record["comment_count"];
  const open = record["open_questions"];
  if (typeof board !== "string" || typeof card !== "string") return null;
  if (!/^[a-z]{4}-[0-9]{4,}$/.test(card) || !isLaneSlug(lane)) return null;
  if (typeof comment !== "string" || typeof kind !== "string" || !COMMENT_KINDS.includes(kind)) {
    return null;
  }
  if (answers !== null && typeof answers !== "string") return null;
  if (typeof count !== "number" || !Number.isInteger(count)) return null;
  if (!Array.isArray(open) || !open.every((id) => typeof id === "string")) return null;
  return {
    id: text("id"),
    at: typeof at === "string" ? at : "",
    source: text("source"),
    kind: "card.commented",
    board,
    card,
    lane,
    comment,
    comment_kind: kind as CardCommentedEvent["comment_kind"],
    answers,
    comment_count: count,
    open_questions: [...open],
    key: text("key"),
    actor: text("actor"),
  };
}

export function createStream(deps: StreamDeps, handlers: StreamHandlers): Stream {
  let source: EventSourceLike | null = null;
  let timer: ReturnType<typeof setTimeout> | undefined;
  let running = false;
  let attempt = 0;
  let connection: ConnectionInfo = { state: "connecting", lostAt: null };

  const setConnection = (next: ConnectionInfo) => {
    connection = next;
    handlers.onState(next);
  };

  const closeSource = () => {
    if (source !== null) {
      source.onopen = null;
      source.onerror = null;
      source.close();
      source = null;
    }
  };

  const open = () => {
    if (!running) return;
    clearTimeout(timer);
    timer = undefined;
    closeSource();
    const current = deps.createSource(STREAM_URL);
    source = current;
    current.onopen = () => {
      if (source !== current) return;
      attempt = 0;
      setConnection({ state: "live", lostAt: null });
      handlers.onOpen();
    };
    for (const type of deps.kinds ?? STREAM_KINDS) {
      current.addEventListener(type, (message) => {
        if (source !== current) return;
        const id = messageId(message);
        if (id !== "") handlers.onMessageId?.(id);
        const event = parseEvent(message.data);
        if (event !== null) handlers.onEvent(event);
      });
    }
    current.onerror = () => {
      if (source !== current) return;
      closeSource();
      setConnection(
        connection.state === "lost" ? connection : { state: "lost", lostAt: deps.now() },
      );
      const seconds = RETRY_DELAYS_S[Math.min(attempt, RETRY_DELAYS_S.length - 1)] ?? 10;
      attempt += 1;
      timer = setTimeout(open, seconds * 1000);
      void handlers.checkBoard().then((answer) => {
        if (answer === "gone" && running) {
          stop();
          handlers.onBoardGone();
        }
      });
    };
  };

  // Lost: try at once. Live: the connection may be dead without the browser knowing (the machine
  // slept, the network changed), so open a fresh one; opening re-reads everything.
  const retryIfLost = () => {
    if (!running) return;
    if (connection.state === "lost" || connection.state === "live") open();
  };
  const onOnline = () => {
    retryIfLost();
  };
  const onVisibility = () => {
    if (deps.isVisible?.() ?? true) {
      lastLook = deps.now();
      retryIfLost();
    }
  };

  let watch: ReturnType<typeof setInterval> | undefined;
  let lastLook = 0;
  const WAKE_CHECK_MS = 5_000;
  const WAKE_GAP_MS = 20_000;

  function stop() {
    running = false;
    clearInterval(watch);
    watch = undefined;
    clearTimeout(timer);
    timer = undefined;
    closeSource();
    deps.windowTarget?.removeEventListener("online", onOnline);
    deps.documentTarget?.removeEventListener("visibilitychange", onVisibility);
  }

  return {
    start() {
      if (running) return;
      running = true;
      attempt = 0;
      setConnection({ state: "connecting", lostAt: null });
      lastLook = deps.now();
      // A long gap between two looks means the machine slept: the connection is not to be trusted.
      watch = setInterval(() => {
        const current = deps.now();
        const gap = current - lastLook;
        lastLook = current;
        // A hidden page's timers are slowed by the browser to about one a minute: that gap is not
        // a sleep. Becoming visible is what reopens the stream then.
        if (gap > WAKE_GAP_MS && (deps.isVisible?.() ?? true)) retryIfLost();
      }, WAKE_CHECK_MS);
      deps.windowTarget?.addEventListener("online", onOnline);
      deps.documentTarget?.addEventListener("visibilitychange", onVisibility);
      open();
    },
    stop,
    retryNow() {
      if (running && connection.state !== "live") open();
    },
    info: () => connection,
  };
}
