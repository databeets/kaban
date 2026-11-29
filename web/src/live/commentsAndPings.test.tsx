// What the stream ping and comments did not know about each other (merge of main, 2026-11-28):
// a ping is not an event for the comments code, a comment event counts as activity for the
// silence rule, and a comment does not move a card in a lane of kind `done`.
import { act, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, test, vi } from "vitest";
import { iso, makeCard } from "../test/factory";
import { FakeServer, board, renderApp, settle } from "../test/harness";
import type { ConnectionInfo, EventSourceLike, StreamHandlers } from "./stream";
import { createStream } from "./stream";

afterEach(() => {
  vi.useRealTimers();
});

const A = "task-0001";

describe("a ping is not an event for the comments code", () => {
  test("the open panel does not read its comments again, and the board marks nothing", async () => {
    const server = new FakeServer([board("alpha")], [makeCard({ id: A })]);
    server.commentElsewhere(A, "Which store?", { kind: "question" });
    const page = await renderApp(server, { path: `/boards/alpha/cards/${A}` });
    await settle(8);
    const reads = server.count("listComments");
    const calls = server.calls.length;
    act(() => {
      page.source().ping();
      page.source().ping();
    });
    await settle(8);
    expect(server.count("listComments")).toBe(reads);
    expect(server.calls.length).toBe(calls);
    const tile = document.querySelector(`[data-card-id="${A}"]`);
    expect(tile?.getAttribute("data-marker")).toBeNull();
    expect(tile?.textContent).toContain("Question");
  });
});

class Source implements EventSourceLike {
  onopen: ((event: Event) => void) | null = null;
  onerror: ((event: Event) => void) | null = null;
  closed = false;
  listeners: { type: string; listener: (event: MessageEvent<string>) => void }[] = [];
  addEventListener(type: string, listener: (event: MessageEvent<string>) => void) {
    this.listeners.push({ type, listener });
  }
  close() {
    this.closed = true;
  }
  send(type: string, data: string) {
    for (const entry of this.listeners) {
      if (entry.type === type) entry.listener(new MessageEvent(type, { data }));
    }
  }
}

const COMMENTED = JSON.stringify({
  id: "e1",
  at: "2026-01-02T00:00:00Z",
  source: "board",
  kind: "card.commented",
  board: "alpha",
  card: A,
  lane: "inbox",
  comment: "c1",
  comment_kind: "comment",
  answers: null,
  comment_count: 1,
  open_questions: [],
  key: `${A}:comment:c1`,
  actor: "x",
});

describe("a comment event counts as activity for the silence rule", () => {
  test("after one ping, comment events every 10 seconds keep the stream live", () => {
    vi.useFakeTimers();
    const sources: Source[] = [];
    const states: ConnectionInfo[] = [];
    const events: unknown[] = [];
    const handlers: StreamHandlers = {
      onOpen: () => undefined,
      onEvent: (event) => events.push(event),
      onBoardDeleted: () => undefined,
      onState: (info) => states.push(info),
      checkBoard: () => Promise.resolve("present"),
      onBoardGone: () => undefined,
    };
    const stream = createStream(
      {
        createSource: () => {
          const source = new Source();
          sources.push(source);
          return source;
        },
        now: () => Date.now(),
      },
      handlers,
    );
    stream.start();
    sources[0]?.onopen?.(new Event("open"));
    sources[0]?.send("stream.ping", '{"kind":"stream.ping","at":"2026-01-02T00:00:00Z"}');
    for (let step = 0; step < 6; step += 1) {
      vi.advanceTimersByTime(10_000);
      sources[0]?.send("card.commented", COMMENTED);
    }
    expect(states.at(-1)?.state).toBe("live");
    expect(sources).toHaveLength(1);
    expect(events).toHaveLength(6);
    vi.advanceTimersByTime(17_000);
    expect(states.at(-1)?.state).toBe("lost");
    stream.stop();
  });
});

describe("a comment does not move a card in a lane of kind done", () => {
  test("the most recently updated card stays first when an older one gets a comment", async () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    const server = new FakeServer(
      [board("alpha")],
      [
        makeCard({ id: "task-0001", lane: "archive", updated: iso(5 * 1000) }),
        makeCard({ id: "task-0002", lane: "archive", updated: iso(1000) }),
      ],
    );
    const page = await renderApp(server, { path: "/boards/alpha" });
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: /Open Archive/ }));
    const order = () =>
      within(screen.getByRole("group", { name: "Archive" }))
        .queryAllByRole("listitem")
        .map((element) => element.getAttribute("aria-label")?.slice(0, 9));
    expect(order()).toEqual(["task-0002", "task-0001"]);
    vi.setSystemTime(Date.now() + 1500);
    await page.deliver(server.commentElsewhere("task-0001", "Why?", { kind: "question" }));
    expect(order()).toEqual(["task-0002", "task-0001"]);
    const tile = screen.getByRole("listitem", { name: /^task-0001/ });
    expect(tile.textContent).toContain("Question");
  });
});
