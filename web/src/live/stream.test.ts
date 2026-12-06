import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import type { ConnectionInfo, EventSourceLike, StreamHandlers } from "./stream";
import {
  STREAM_KINDS,
  connectionLabel,
  createStream,
  parseBoardDeleted,
  parseEvent,
} from "./stream";

class FakeSource implements EventSourceLike {
  onopen: ((event: Event) => void) | null = null;
  onerror: ((event: Event) => void) | null = null;
  closed = false;
  listeners: { type: string; listener: (event: MessageEvent<string>) => void }[] = [];
  constructor(readonly url: string) {}
  addEventListener(type: string, listener: (event: MessageEvent<string>) => void) {
    this.listeners.push({ type, listener });
  }
  close() {
    this.closed = true;
  }
  open() {
    this.onopen?.(new Event("open"));
  }
  fail() {
    this.onerror?.(new Event("error"));
  }
  send(data: string, type: string = "card.moved") {
    for (const entry of this.listeners) {
      if (entry.type === type) entry.listener(new MessageEvent(type, { data }));
    }
  }
}

const eventJson = (overrides: Record<string, unknown> = {}) =>
  JSON.stringify({
    id: "e1",
    at: "2026-01-02T00:00:00Z",
    source: "board",
    kind: "card.moved",
    board: "alpha",
    card: "task-0001",
    lane: "propose",
    from: "inbox",
    revision: 2,
    key: "task-0001:propose:2",
    actor: "x",
    ...overrides,
  });

const visible = { value: true };

function setup(
  check: () => Promise<"present" | "gone" | "unknown"> = () => Promise.resolve("present"),
  kinds?: readonly string[],
) {
  const ids: string[] = [];
  const sources: FakeSource[] = [];
  const states: ConnectionInfo[] = [];
  const events: unknown[] = [];
  const deleted: unknown[] = [];
  const handlers = {
    opens: 0,
    gone: 0,
  };
  const windowTarget = new EventTarget();
  const documentTarget = new EventTarget();
  const wired: StreamHandlers = {
    onOpen: () => {
      handlers.opens += 1;
    },
    onEvent: (event) => events.push(event),
    onBoardDeleted: (event) => deleted.push(event),
    onMessageId: (id) => ids.push(id),
    onState: (info) => states.push(info),
    checkBoard: check,
    onBoardGone: () => {
      handlers.gone += 1;
    },
  };
  const stream = createStream(
    {
      createSource: (url) => {
        const source = new FakeSource(url);
        sources.push(source);
        return source;
      },
      now: () => Date.now(),
      windowTarget,
      documentTarget,
      isVisible: () => visible.value,
      ...(kinds === undefined ? {} : { kinds }),
    },
    wired,
  );
  return { stream, sources, states, events, deleted, ids, handlers, windowTarget, documentTarget };
}

const PING = '{"kind":"stream.ping","at":"2026-01-02T03:04:05Z"}';

/** Lets `seconds` pass, with a ping from the source every 5 seconds, as the server sends. */
function runWithPings(source: FakeSource | undefined, seconds: number) {
  for (let elapsed = 0; elapsed < seconds; elapsed += 5) {
    vi.advanceTimersByTime(5_000);
    source?.send(PING, "stream.ping");
  }
}

beforeEach(() => {
  visible.value = true;
  vi.useFakeTimers();
  vi.setSystemTime(new Date("2026-02-01T00:00:00Z"));
});
afterEach(() => {
  vi.useRealTimers();
});

describe("connecting", () => {
  test("opens one unfiltered stream", () => {
    const { stream, sources } = setup();
    stream.start();
    expect(sources).toHaveLength(1);
    expect(sources[0]?.url).toBe("/api/v1/events/stream");
    expect(sources[0]?.url).not.toContain("board");
  });

  test("goes live on open, and asks for a re-read on every open", () => {
    const { stream, sources, states, handlers } = setup();
    stream.start();
    sources[0]?.open();
    expect(states.at(-1)).toEqual({ state: "live", lostAt: null });
    expect(handlers.opens).toBe(1);
    sources[0]?.fail();
    vi.advanceTimersByTime(1000);
    sources[1]?.open();
    expect(handlers.opens).toBe(2);
  });

  test("delivers events and ignores malformed ones", () => {
    const { stream, sources, events } = setup();
    stream.start();
    sources[0]?.open();
    sources[0]?.send("not json");
    sources[0]?.send(JSON.stringify({ kind: "other" }));
    sources[0]?.send(eventJson({ lane: "No Where" }));
    sources[0]?.send(eventJson({ revision: "2" }));
    sources[0]?.send(eventJson());
    expect(events).toHaveLength(1);
  });
});

describe("losing the stream", () => {
  test("closes the old source and reads Reconnecting, then Offline after 10 seconds", () => {
    const { stream, sources, states } = setup();
    stream.start();
    sources[0]?.open();
    sources[0]?.fail();
    expect(sources[0]?.closed).toBe(true);
    const lost = states.at(-1) as ConnectionInfo;
    expect(lost.state).toBe("lost");
    const lostAt = Date.now();
    expect(connectionLabel(lost, lostAt + 9_999)).toBe("Reconnecting");
    expect(connectionLabel(lost, lostAt + 10_000)).toBe("Offline");
    expect(connectionLabel({ state: "live", lostAt: null }, lostAt)).toBe("Live");
  });

  test("retries after 1, 2, 4, 8, 10 and 10 seconds", () => {
    const { stream, sources } = setup();
    stream.start();
    sources[0]?.open();
    sources[0]?.fail();
    for (const [index, seconds] of [1, 2, 4, 8, 10, 10].entries()) {
      vi.advanceTimersByTime(seconds * 1000 - 1);
      expect(sources).toHaveLength(index + 1);
      vi.advanceTimersByTime(1);
      expect(sources).toHaveLength(index + 2);
      sources[index + 1]?.fail();
    }
  });

  test("the delay starts again after an open", () => {
    const { stream, sources } = setup();
    stream.start();
    sources[0]?.fail();
    vi.advanceTimersByTime(1000);
    sources[1]?.fail();
    vi.advanceTimersByTime(2000);
    sources[2]?.open();
    sources[2]?.fail();
    vi.advanceTimersByTime(1000);
    expect(sources).toHaveLength(4);
  });

  test("lostAt stays the time of the first loss across failed attempts", () => {
    const { stream, sources, states } = setup();
    stream.start();
    sources[0]?.open();
    sources[0]?.fail();
    const first = states.at(-1);
    vi.advanceTimersByTime(1000);
    sources[1]?.fail();
    expect(states.at(-1)?.lostAt).toBe(first?.lostAt);
  });

  test("retryNow connects at once", () => {
    const { stream, sources } = setup();
    stream.start();
    sources[0]?.open();
    sources[0]?.fail();
    stream.retryNow();
    expect(sources).toHaveLength(2);
    // The delayed retry that was waiting does not open a third source.
    vi.advanceTimersByTime(60_000);
    expect(sources).toHaveLength(2);
  });

  test("online and the page becoming visible retry at once", () => {
    const { stream, sources, windowTarget, documentTarget } = setup();
    stream.start();
    sources[0]?.fail();
    windowTarget.dispatchEvent(new Event("online"));
    expect(sources).toHaveLength(2);
    sources[1]?.fail();
    documentTarget.dispatchEvent(new Event("visibilitychange"));
    expect(sources).toHaveLength(3);
  });

  test("checks the board list after each error and stops when the board is gone", async () => {
    let answer: "present" | "gone" = "present";
    const { stream, sources, handlers } = setup(() => Promise.resolve(answer));
    stream.start();
    sources[0]?.fail();
    await vi.advanceTimersByTimeAsync(1000);
    expect(sources).toHaveLength(2);
    answer = "gone";
    sources[1]?.fail();
    await vi.advanceTimersByTimeAsync(60_000);
    expect(handlers.gone).toBe(1);
    expect(sources).toHaveLength(2);
  });
});

describe("one stream for the page", () => {
  test("stop closes it; start is idempotent", () => {
    const { stream, sources } = setup();
    stream.start();
    stream.start();
    expect(sources).toHaveLength(1);
    stream.stop();
    expect(sources[0]?.closed).toBe(true);
  });
});

describe("parseEvent", () => {
  test("accepts a create event with from null", () => {
    const event = parseEvent(eventJson({ from: null, lane: "inbox", revision: 1 }));
    expect(event?.kind === "card.moved" ? event.from : undefined).toBeNull();
  });

  test("accepts a well-formed card.updated with its field names", () => {
    expect(parseEvent(updatedJson())).toEqual({
      id: "e2",
      at: "2026-01-02T00:00:00Z",
      source: "board",
      kind: "card.updated",
      board: "alpha",
      card: "task-0001",
      lane: "propose",
      revision: 3,
      fields: ["goal", "title"],
      key: "task-0001:updated:3",
      actor: "x",
    });
  });

  test.each([
    ["a card id that is not one", { card: "nonsense" }],
    ["no fields", { fields: undefined }],
    ["fields that are not names", { fields: ["goal", 7] }],
    ["a lane that is not a slug", { lane: "Not A Slug" }],
    ["a revision that is not an integer", { revision: 3.5 }],
    ["no board", { board: undefined }],
  ])("drops a card.updated with %s", (_name, overrides) => {
    expect(parseEvent(updatedJson(overrides))).toBeNull();
  });

  test("a card.moved to any slug is parsed with its from", () => {
    const event = parseEvent(eventJson({ from: "drafted", lane: "open-for-comment", revision: 2 }));
    expect(event?.kind === "card.moved" ? [event.lane, event.from] : []).toEqual([
      "open-for-comment",
      "drafted",
    ]);
    expect(parseEvent(eventJson({ lane: "Not A Slug" }))).toBeNull();
  });

  test("a workflow.replaced needs a board and nothing else", () => {
    const json = (fields: Record<string, unknown>) =>
      JSON.stringify({
        id: "e9",
        at: "2026-01-02T00:00:00Z",
        kind: "workflow.replaced",
        ...fields,
      });
    expect(parseEvent(json({ board: "alpha" }))).toMatchObject({
      kind: "workflow.replaced",
      board: "alpha",
    });
    expect(parseEvent(json({}))).toBeNull();
    expect(parseEvent(json({ board: 4 }))).toBeNull();
  });

  test("a card.moved is still read as before, and a move needs its from", () => {
    expect(parseEvent(eventJson())?.kind).toBe("card.moved");
    expect(parseEvent(eventJson({ from: "Not A Slug" }))).toBeNull();
  });
});

const updatedJson = (overrides: Record<string, unknown> = {}) =>
  JSON.stringify({
    id: "e2",
    at: "2026-01-02T00:00:00Z",
    source: "board",
    kind: "card.updated",
    board: "alpha",
    card: "task-0001",
    lane: "propose",
    revision: 3,
    fields: ["goal", "title"],
    key: "task-0001:updated:3",
    actor: "x",
    ...overrides,
  });

describe("both kinds of event reach the handler", () => {
  test("a card.updated message is delivered, and a malformed one is not", () => {
    const { stream, sources, events } = setup();
    stream.start();
    sources[0]?.open();
    sources[0]?.send(updatedJson(), "card.updated");
    sources[0]?.send(updatedJson({ card: "bad" }), "card.updated");
    sources[0]?.send(eventJson());
    expect(events.map((event) => (event as { kind: string }).kind)).toEqual([
      "card.updated",
      "card.moved",
    ]);
  });
});

describe("a connection that may be dead without the browser knowing", () => {
  test("coming back online while live opens a fresh stream; becoming visible while healthy does not", () => {
    const { stream, sources, windowTarget, documentTarget, handlers } = setup();
    stream.start();
    sources[0]?.open();
    expect(handlers.opens).toBe(1);
    windowTarget.dispatchEvent(new Event("online"));
    expect(sources).toHaveLength(2);
    expect(sources[0]?.closed).toBe(true);
    sources[1]?.open();
    expect(handlers.opens).toBe(2);
    documentTarget.dispatchEvent(new Event("visibilitychange"));
    expect(sources).toHaveLength(2);
    expect(sources[1]?.closed).toBe(false);
    expect(handlers.opens).toBe(2);
  });

  test("a long gap between two looks (the machine slept) opens a fresh stream", () => {
    const { stream, sources } = setup();
    stream.start();
    sources[0]?.open();
    runWithPings(sources[0], 60);
    expect(sources).toHaveLength(1);
    // The timers did not run for a minute: the clock jumps, then a look happens.
    vi.setSystemTime(Date.now() + 120_000);
    vi.advanceTimersByTime(5_000);
    expect(sources).toHaveLength(2);
  });
});

describe("a hidden page", () => {
  test("a healthy hidden page with pings never reopens on timer gaps or tab switches", () => {
    const { stream, sources, documentTarget, handlers } = setup();
    stream.start();
    sources[0]?.open();
    // Repeated quick tab switches (before and after pings arrive) keep the healthy stream.
    for (let cycle = 0; cycle < 3; cycle += 1) {
      visible.value = false;
      documentTarget.dispatchEvent(new Event("visibilitychange"));
      vi.advanceTimersByTime(2_000);
      visible.value = true;
      documentTarget.dispatchEvent(new Event("visibilitychange"));
    }
    expect(sources).toHaveLength(1);
    expect(handlers.opens).toBe(1);

    // Even after 10 minutes hidden with pings still arriving, becoming visible keeps the stream.
    visible.value = false;
    documentTarget.dispatchEvent(new Event("visibilitychange"));
    for (let minute = 0; minute < 10; minute += 1) {
      vi.setSystemTime(Date.now() + 60_000);
      vi.advanceTimersByTime(5_000);
      sources[0]?.send(PING, "stream.ping");
    }
    expect(sources).toHaveLength(1);
    visible.value = true;
    documentTarget.dispatchEvent(new Event("visibilitychange"));
    expect(sources).toHaveLength(1);
    expect(sources[0]?.closed).toBe(false);
    expect(handlers.opens).toBe(1);
    // The gap it saw while hidden is not counted again once visible.
    vi.advanceTimersByTime(5_000);
    expect(sources).toHaveLength(1);
  });

  test("a timer gap alone never reopens the stream; becoming visible after silence does, once", () => {
    const { stream, sources, documentTarget } = setup();
    stream.start();
    sources[0]?.open();
    sources[0]?.send(PING, "stream.ping");
    visible.value = false;
    documentTarget.dispatchEvent(new Event("visibilitychange"));
    // A hidden tab's timers run about once a minute: every tick looks like a long gap.
    for (let minute = 0; minute < 10; minute += 1) {
      vi.setSystemTime(Date.now() + 60_000);
      vi.advanceTimersByTime(5_000);
    }
    expect(sources).toHaveLength(1);
    visible.value = true;
    documentTarget.dispatchEvent(new Event("visibilitychange"));
    expect(sources).toHaveLength(2);
    // The gap it saw while hidden is not counted again once visible.
    vi.advanceTimersByTime(5_000);
    expect(sources).toHaveLength(2);
  });
});

describe("board.deleted (add-board-delete)", () => {
  const deletedJson = (overrides: Record<string, unknown> = {}) =>
    JSON.stringify({
      id: "e9",
      at: "2026-01-02T00:00:00Z",
      source: "board",
      kind: "board.deleted",
      board: "alpha",
      actor: "owner",
      ...overrides,
    });

  test("a valid event reaches its own handler, not onEvent", () => {
    const { stream, sources, events, deleted } = setup();
    stream.start();
    sources[0]?.open();
    sources[0]?.send(deletedJson(), "board.deleted");
    expect(deleted).toEqual([
      {
        id: "e9",
        at: "2026-01-02T00:00:00Z",
        source: "board",
        kind: "board.deleted",
        board: "alpha",
        actor: "owner",
      },
    ]);
    expect(events).toHaveLength(0);
  });

  test("an event without a board, or of another kind, is dropped", () => {
    const { stream, sources, deleted } = setup();
    stream.start();
    sources[0]?.open();
    sources[0]?.send(deletedJson({ board: undefined }), "board.deleted");
    sources[0]?.send(deletedJson({ board: 7 }), "board.deleted");
    sources[0]?.send(deletedJson({ kind: "card.moved" }), "board.deleted");
    sources[0]?.send("not json", "board.deleted");
    expect(deleted).toHaveLength(0);
    expect(parseBoardDeleted(deletedJson({ board: "" }))).toBeNull();
    expect(parseBoardDeleted("[1]")).toBeNull();
  });

  test("other kinds are handled as before", () => {
    const { stream, sources, events, deleted } = setup();
    stream.start();
    sources[0]?.open();
    sources[0]?.send(eventJson());
    expect(events).toHaveLength(1);
    expect(deleted).toHaveLength(0);
    expect(parseEvent(deletedJson())).toBeNull();
  });

  test("a board.deleted message counts as activity", () => {
    const { stream, sources } = setup();
    stream.start();
    sources[0]?.open();
    sources[0]?.send(PING, "stream.ping");
    for (let elapsed = 0; elapsed < 60; elapsed += 5) {
      vi.advanceTimersByTime(5_000);
      sources[0]?.send(deletedJson(), "board.deleted");
    }
    expect(sources).toHaveLength(1);
    expect(sources[0]?.closed).toBe(false);
  });

  test("is on the stream kinds: its id goes to onMessageId", () => {
    expect(STREAM_KINDS).toContain("board.deleted");
    const { stream, sources, ids, deleted } = setup();
    stream.start();
    sources[0]?.open();
    sources[0]?.send(deletedJson(), "board.deleted");
    sources[0]?.send("not json", "board.deleted");
    expect(ids).toEqual(["e9"]);
    expect(deleted).toHaveLength(1);
  });
});

const runJson = (overrides: Record<string, unknown> = {}) =>
  JSON.stringify({
    id: "e7",
    at: "2026-01-02T00:00:00Z",
    source: "board",
    kind: "run.changed",
    board: "alpha",
    card: "task-0001",
    run: "r1",
    lane: "propose",
    lane_revision: 2,
    state: "claimed",
    skill: null,
    runner: null,
    claimed_by: "dispatcher",
    reporter: null,
    end_reason: null,
    cost_usd: null,
    question: null,
    key: "task-0001:run:r1:claimed",
    actor: "dispatcher",
    ...overrides,
  });

describe("run.changed", () => {
  test("is parsed with its board, card, run and state", () => {
    expect(parseEvent(runJson())).toEqual({
      id: "e7",
      at: "2026-01-02T00:00:00Z",
      source: "board",
      kind: "run.changed",
      board: "alpha",
      card: "task-0001",
      run: "r1",
      state: "claimed",
      key: "task-0001:run:r1:claimed",
      actor: "dispatcher",
    });
  });

  test("without a board or a well-formed card id it is no event", () => {
    expect(parseEvent(runJson({ board: 3 }))).toBeNull();
    expect(parseEvent(runJson({ card: "nope" }))).toBeNull();
  });

  test("is listened for and delivered in the stream's order; a stream.ping is not an event", () => {
    const { stream, sources, events } = setup();
    stream.start();
    sources[0]?.open();
    sources[0]?.send(runJson({ state: "failed" }), "run.changed");
    sources[0]?.send(
      JSON.stringify({ kind: "stream.ping", at: "2026-01-02T00:00:05Z" }),
      "stream.ping",
    );
    sources[0]?.send(eventJson({ id: "e8" }));
    expect(events.map((event) => (event as { kind: string; id: string }).id)).toEqual(["e7", "e8"]);
    expect(parseEvent(JSON.stringify({ kind: "stream.ping", at: "x" }))).toBeNull();
  });
});

const etaJson = (overrides: Record<string, unknown> = {}) =>
  JSON.stringify({
    id: "e12",
    at: "2026-11-29T14:30:00Z",
    source: "board",
    kind: "card.eta",
    board: "alpha",
    card: "task-0001",
    lane: "implement",
    eta: "2026-11-29T14:35:00Z",
    eta_status: "on-track",
    eta_note: "Step 140 · running tests",
    eta_updated: "2026-11-29T14:30:00Z",
    key: "task-0001:eta:2026-11-29T14:30:00Z",
    actor: "dispatcher",
    ...overrides,
  });

describe("card.eta", () => {
  test("parses valid card.eta events and cleared null fields", () => {
    expect(parseEvent(etaJson())).toEqual({
      id: "e12",
      at: "2026-11-29T14:30:00Z",
      source: "board",
      kind: "card.eta",
      board: "alpha",
      card: "task-0001",
      lane: "implement",
      eta: "2026-11-29T14:35:00Z",
      eta_status: "on-track",
      eta_note: "Step 140 · running tests",
      eta_updated: "2026-11-29T14:30:00Z",
      key: "task-0001:eta:2026-11-29T14:30:00Z",
      actor: "dispatcher",
    });
    expect(
      parseEvent(etaJson({ eta: null, eta_status: null, eta_note: null, eta_updated: null })),
    ).toMatchObject({
      kind: "card.eta",
      eta: null,
      eta_status: null,
      eta_note: null,
      eta_updated: null,
    });
  });

  test.each([
    ["unknown eta_status", { eta_status: "paused" }],
    ["non-string eta", { eta: 123 }],
    ["non-string eta_note", { eta_note: ["x"] }],
    ["non-string eta_updated", { eta_updated: true }],
    ["bad card id", { card: "bad" }],
    ["bad lane", { lane: "Not A Slug" }],
    ["missing board", { board: undefined }],
  ])("drops a card.eta with %s", (_name, overrides) => {
    expect(parseEvent(etaJson(overrides))).toBeNull();
  });

  test("is subscribed on the stream and delivered to onEvent", () => {
    const { stream, sources, events } = setup();
    stream.start();
    sources[0]?.open();
    sources[0]?.send(etaJson(), "card.eta");
    sources[0]?.send(etaJson({ eta_status: "bad" }), "card.eta");
    expect(events).toHaveLength(1);
    expect(events[0]).toMatchObject({
      kind: "card.eta",
      card: "task-0001",
      eta_status: "on-track",
    });
  });
});

const renamedJson = (overrides: Record<string, unknown> = {}) =>
  JSON.stringify({
    id: "e13",
    at: "2026-01-02T00:00:00Z",
    source: "board",
    kind: "board.renamed",
    board: "alpha",
    name: "👩‍💻 amy",
    actor: "owner",
    ...overrides,
  });

describe("board.renamed", () => {
  test("is on STREAM_KINDS and parsed with board, name, and actor", () => {
    expect(STREAM_KINDS).toContain("board.renamed");
    expect(parseEvent(renamedJson())).toEqual({
      id: "e13",
      at: "2026-01-02T00:00:00Z",
      source: "board",
      kind: "board.renamed",
      board: "alpha",
      name: "👩‍💻 amy",
      actor: "owner",
    });
  });

  test.each([
    ["missing board", { board: undefined }],
    ["empty board", { board: "" }],
    ["missing name", { name: undefined }],
    ["blank name", { name: "   " }],
    ["non-string name", { name: 42 }],
  ])("drops a board.renamed with %s", (_label, overrides) => {
    expect(parseEvent(renamedJson(overrides))).toBeNull();
  });

  test("is delivered on the stream, forwards its id, and counts as activity", () => {
    const { stream, sources, events, ids } = setup();
    stream.start();
    sources[0]?.open();
    sources[0]?.send(PING, "stream.ping");
    vi.advanceTimersByTime(10_000);
    sources[0]?.send(renamedJson(), "board.renamed");
    sources[0]?.send(renamedJson({ name: "" }), "board.renamed");
    expect(ids).toEqual(["e13", "e13"]);
    expect(events).toEqual([
      {
        id: "e13",
        at: "2026-01-02T00:00:00Z",
        source: "board",
        kind: "board.renamed",
        board: "alpha",
        name: "👩‍💻 amy",
        actor: "owner",
      },
    ]);
    expect(sources[0]?.closed).toBe(false);
  });
});

describe("message ids", () => {
  test("a kind added to the list but not parsed hands its id on, and is no event", () => {
    // `board.deleted` and `board.renamed` are known now; a later kind stands in for a future one.
    const { stream, sources, events, ids } = setup(undefined, [...STREAM_KINDS, "board.archived"]);
    stream.start();
    sources[0]?.open();
    sources[0]?.send(
      JSON.stringify({ id: "e9", kind: "board.archived", board: "alpha" }),
      "board.archived",
    );
    expect(ids).toEqual(["e9"]);
    expect(events).toEqual([]);
  });

  test("a known kind that does not parse still hands its id on; a ping never does", () => {
    const { stream, sources, events, ids } = setup();
    stream.start();
    sources[0]?.open();
    sources[0]?.send(runJson({ id: "e10", card: "not-an-id" }), "run.changed");
    sources[0]?.send(JSON.stringify({ kind: "stream.ping", at: "x" }), "stream.ping");
    sources[0]?.send(eventJson({ id: "e11" }));
    expect(ids).toEqual(["e10", "e11"]);
    expect(events).toHaveLength(1);
    expect(STREAM_KINDS).not.toContain("stream.ping");
  });
});

describe("a silent stream counts as lost", () => {
  test("pings every 5 seconds keep the stream live for a minute", () => {
    const { stream, sources, states } = setup();
    stream.start();
    sources[0]?.open();
    runWithPings(sources[0], 60);
    expect(sources).toHaveLength(1);
    expect(sources[0]?.closed).toBe(false);
    expect(states.at(-1)).toEqual({ state: "live", lostAt: null });
  });

  test("15 seconds without a message after a ping is a loss within 20, and closes the source", () => {
    const { stream, sources, states } = setup();
    stream.start();
    sources[0]?.open();
    runWithPings(sources[0], 10);
    const lastPing = Date.now();
    vi.advanceTimersByTime(9_000);
    expect(states.at(-1)?.state).toBe("live");
    expect(sources[0]?.closed).toBe(false);
    vi.advanceTimersByTime(11_000);
    expect(states.at(-1)?.state).toBe("lost");
    expect(sources[0]?.closed).toBe(true);
    const lostAt = states.at(-1)?.lostAt ?? 0;
    expect(lostAt - lastPing).toBeGreaterThanOrEqual(15_000);
    expect(lostAt - lastPing).toBeLessThanOrEqual(20_000);
  });

  test("a ping just after a look is still judged within a second of the limit", () => {
    const { stream, sources, states } = setup();
    stream.start();
    sources[0]?.open();
    // The worst phase: each ping lands one millisecond after the page's look at the clock.
    vi.advanceTimersByTime(1);
    for (let elapsed = 0; elapsed < 10; elapsed += 5) {
      vi.advanceTimersByTime(5_000);
      sources[0]?.send(PING, "stream.ping");
    }
    const lastPing = Date.now();
    // Live throughout the 14 seconds after the last ping, and for the whole 15.
    for (let step = 0; step < 15; step += 1) {
      vi.advanceTimersByTime(1_000);
      if (Date.now() - lastPing < 15_000) {
        expect(states.at(-1)?.state).toBe("live");
        expect(sources[0]?.closed).toBe(false);
      }
    }
    // Lost and closed within one look after the limit: well inside 21 and 22 seconds.
    vi.advanceTimersByTime(1_000);
    expect(states.at(-1)?.state).toBe("lost");
    expect(sources[0]?.closed).toBe(true);
    const lostAt = states.at(-1)?.lostAt ?? 0;
    expect(lostAt - lastPing).toBeGreaterThanOrEqual(15_000);
    expect(lostAt - lastPing).toBeLessThanOrEqual(16_000);
  });

  test("a lost silent stream reconnects by itself after the first retry delay", () => {
    const { stream, sources } = setup();
    stream.start();
    sources[0]?.open();
    sources[0]?.send(PING, "stream.ping");
    vi.advanceTimersByTime(15_000);
    expect(sources[0]?.closed).toBe(true);
    expect(sources).toHaveLength(1);
    vi.advanceTimersByTime(1_000);
    expect(sources).toHaveLength(2);
  });

  test("a card.moved message counts as activity", () => {
    const { stream, sources } = setup();
    stream.start();
    sources[0]?.open();
    for (let elapsed = 0; elapsed < 60; elapsed += 5) {
      vi.advanceTimersByTime(5_000);
      sources[0]?.send(eventJson());
    }
    expect(sources).toHaveLength(1);
    expect(sources[0]?.closed).toBe(false);
  });

  test("a run.changed message counts as activity, and reaches no handler", () => {
    const { stream, sources, events } = setup();
    stream.start();
    sources[0]?.open();
    sources[0]?.send(PING, "stream.ping");
    for (let elapsed = 0; elapsed < 60; elapsed += 5) {
      vi.advanceTimersByTime(5_000);
      sources[0]?.send(JSON.stringify({ kind: "run.changed", board: "alpha" }), "run.changed");
    }
    expect(sources).toHaveLength(1);
    expect(sources[0]?.closed).toBe(false);
    expect(events).toEqual([]);
  });

  test("a malformed ping counts as activity", () => {
    const { stream, sources } = setup();
    stream.start();
    sources[0]?.open();
    for (let elapsed = 0; elapsed < 60; elapsed += 5) {
      vi.advanceTimersByTime(5_000);
      sources[0]?.send("not json", "stream.ping");
    }
    expect(sources).toHaveLength(1);
    expect(sources[0]?.closed).toBe(false);
  });

  test("a stream that pings once at its open and then says nothing counts from that ping", () => {
    const { stream, sources, states } = setup();
    stream.start();
    vi.advanceTimersByTime(30_000);
    sources[0]?.open();
    sources[0]?.send(PING, "stream.ping");
    vi.advanceTimersByTime(10_000);
    expect(states.at(-1)?.state).toBe("live");
    vi.advanceTimersByTime(10_000);
    expect(states.at(-1)?.state).toBe("lost");
  });

  test("a source that opens and never pings stays live through a minute of silence", () => {
    const { stream, sources, states } = setup();
    stream.start();
    sources[0]?.open();
    vi.advanceTimersByTime(60_000);
    expect(states.at(-1)?.state).toBe("live");
    expect(sources).toHaveLength(1);
    expect(sources[0]?.closed).toBe(false);
  });

  test("after a reconnect the rule is unarmed until that connection's first ping", () => {
    const { stream, sources, states } = setup();
    stream.start();
    sources[0]?.open();
    sources[0]?.send(PING, "stream.ping");
    vi.advanceTimersByTime(20_000);
    expect(states.at(-1)?.state).toBe("lost");
    vi.advanceTimersByTime(1_000);
    expect(sources).toHaveLength(2);
    sources[1]?.open();
    vi.advanceTimersByTime(60_000);
    expect(states.at(-1)?.state).toBe("live");
    expect(sources).toHaveLength(2);
    sources[1]?.send(PING, "stream.ping");
    vi.advanceTimersByTime(20_000);
    expect(states.at(-1)?.state).toBe("lost");
  });

  test("a hidden page stays live and opens nothing; becoming visible after silence reopens", () => {
    const { stream, sources, states, documentTarget } = setup();
    stream.start();
    sources[0]?.open();
    sources[0]?.send(PING, "stream.ping");
    visible.value = false;
    documentTarget.dispatchEvent(new Event("visibilitychange"));
    vi.advanceTimersByTime(60_000);
    expect(states.at(-1)?.state).toBe("live");
    expect(sources).toHaveLength(1);
    expect(sources[0]?.closed).toBe(false);
    visible.value = true;
    documentTarget.dispatchEvent(new Event("visibilitychange"));
    expect(sources).toHaveLength(2);
    expect(sources[0]?.closed).toBe(true);
    // The fresh stream is judged from its own opening, not from the old silence.
    vi.advanceTimersByTime(10_000);
    expect(states.at(-1)?.state).toBe("live");
  });

  test("a clock jump after sleep reopens once, without showing a loss", () => {
    const { stream, sources, states } = setup();
    stream.start();
    sources[0]?.open();
    runWithPings(sources[0], 10);
    const before = states.length;
    vi.setSystemTime(Date.now() + 120_000);
    vi.advanceTimersByTime(5_000);
    expect(sources).toHaveLength(2);
    expect(states.slice(before).some((info) => info.state === "lost")).toBe(false);
    vi.advanceTimersByTime(5_000);
    expect(sources).toHaveLength(2);
  });
});
