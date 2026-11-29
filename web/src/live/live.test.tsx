import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import { makeCard } from "../test/factory";
import { drag } from "../test/drag";
import { FakeServer, board, laneCount, renderApp, settle } from "../test/harness";

const lane = (name: string) => screen.getByRole("group", { name });
const card = (id: string) => screen.getByRole("listitem", { name: new RegExp(`^${id}`) });
const inLane = (name: string) =>
  within(lane(name))
    .queryAllByRole("listitem")
    .map((element) => element.getAttribute("aria-label")?.slice(0, 9));
const indicator = () => document.querySelector(".live .st")?.textContent;
const banner = () => screen.queryByText(/may be out of date/);

const A = "task-0001";

async function open(
  cards: ReturnType<typeof makeCard>[] = [makeCard({ id: A })],
  boards = ["alpha"],
) {
  const server = new FakeServer(
    boards.map((key) => board(key)),
    cards,
  );
  const page = await renderApp(server, { path: "/boards/alpha" });
  return { server, page };
}

describe("one stream for every board", () => {
  test("is opened without a board filter and kept when switching boards", async () => {
    const { page } = await open([], ["alpha", "beta"]);
    expect(page.sources).toHaveLength(1);
    expect(page.sources[0]?.url).toBe("/api/v1/events/stream");
    await userEvent.click(screen.getByRole("button", { name: /\(beta\)/ }));
    await settle();
    expect(page.sources).toHaveLength(1);
    expect(page.sources[0]?.closed).toBe(false);
  });
});

describe("changes from elsewhere", () => {
  test("a move appears in its lane with both counts changed, and is marked updated", async () => {
    const { server, page } = await open();
    await page.deliver(server.moveElsewhere(A, "propose"));
    expect(inLane("Propose")).toEqual([A]);
    expect(laneCount("Propose")).toBe("1");
    expect(laneCount("Inbox")).toBe("0");
    expect(card(A).getAttribute("data-marker")).toBe("updated");
  });

  test("several moves in a row leave the card in the last lane only", async () => {
    const { server, page } = await open();
    await page.deliver(server.moveElsewhere(A, "propose"));
    await page.deliver(server.moveElsewhere(A, "approve"));
    await page.deliver(server.moveElsewhere(A, "implement"));
    expect(inLane("Implement")).toEqual([A]);
    expect(screen.getAllByRole("listitem")).toHaveLength(1);
  });

  test("an event older than what the page shows changes nothing", async () => {
    const { server, page } = await open();
    const first = server.moveElsewhere(A, "propose");
    const second = server.moveElsewhere(A, "approve");
    await page.deliver(second);
    await page.deliver(first);
    expect(inLane("Approve")).toEqual([A]);
  });

  test("the app's own move is applied once and not marked", async () => {
    const { server, page } = await open();
    drag(card(A), lane("Propose"));
    await settle();
    await page.deliver({
      id: "e1",
      at: "2026-02-01T00:00:00Z",
      source: "board",
      kind: "card.moved",
      board: "alpha",
      card: A,
      lane: "propose",
      from: "inbox",
      revision: server.cards[0]?.revision ?? 0,
      key: "k",
      actor: "owner",
    });
    expect(inLane("Propose")).toEqual([A]);
    expect(laneCount("Propose")).toBe("1");
    expect(card(A).getAttribute("data-marker")).toBeNull();
  });

  test("a card created elsewhere is read and shown once, marked updated", async () => {
    const { server, page } = await open([]);
    const created = makeCard({ id: "task-0007", title: "From an agent", revision: 1 });
    await page.deliver(server.createElsewhere(created));
    await waitFor(() => {
      expect(inLane("Inbox")).toEqual(["task-0007"]);
    });
    expect(card("task-0007").getAttribute("data-marker")).toBe("updated");
    expect(screen.getAllByText("From an agent")).toHaveLength(1);
  });

  test("a card created on another board does not appear", async () => {
    const { server, page } = await open([], ["alpha", "beta"]);
    await page.deliver(
      server.createElsewhere(makeCard({ id: "task-0008", board: "beta", title: "Beta only" })),
    );
    expect(screen.queryByText("Beta only")).toBeNull();
  });
});

describe("with the clock", () => {
  beforeEach(() => {
    vi.useFakeTimers();
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  test("the updated marker ends exactly when its two minutes are up, between periodic ticks", async () => {
    const { server, page } = await open();
    act(() => {
      vi.advanceTimersByTime(7_000);
    });
    await page.deliver(server.moveElsewhere(A, "verify"));
    expect(card(A).getAttribute("data-marker")).toBe("updated");
    act(() => {
      vi.advanceTimersByTime(119_000);
    });
    expect(card(A).getAttribute("data-marker")).toBe("updated");
    act(() => {
      vi.advanceTimersByTime(1_100);
    });
    expect(card(A).getAttribute("data-marker")).toBeNull();
  });

  test("the indicator reads Live, Reconnecting for 10 seconds, then Offline", async () => {
    const { page } = await open();
    expect(indicator()).toBe("Live");
    act(() => {
      page.source().fail();
    });
    expect(indicator()).toBe("Reconnecting");
    act(() => {
      vi.advanceTimersByTime(9_000);
    });
    expect(indicator()).toBe("Reconnecting");
    act(() => {
      vi.advanceTimersByTime(2_000);
    });
    expect(indicator()).toBe("Offline");
    expect(screen.getAllByRole("listitem")).toHaveLength(1);
  });

  test("it reconnects by itself, never waiting more than 10 seconds", async () => {
    const { page } = await open();
    act(() => {
      page.source().fail();
    });
    await settle();
    for (const seconds of [1, 2, 4, 8, 10, 10]) {
      const before = page.sources.length;
      await act(async () => {
        await vi.advanceTimersByTimeAsync(seconds * 1000);
      });
      expect(page.sources.length).toBe(before + 1);
      act(() => {
        page.source().fail();
      });
    }
    await act(async () => {
      await vi.advanceTimersByTimeAsync(10_000);
    });
    act(() => {
      page.source().open();
    });
    await settle(6);
    expect(indicator()).toBe("Live");
    expect(banner()).toBeNull();
  });

  test("a board gone from the list stops the reconnecting and shows not found", async () => {
    const { server, page } = await open();
    server.boards = [];
    server.boards.push(board("other"));
    act(() => {
      page.source().fail();
    });
    await settle(8);
    expect(screen.getByText("Board alpha not found")).toBeTruthy();
    const count = page.sources.length;
    await act(async () => {
      await vi.advanceTimersByTimeAsync(60_000);
    });
    expect(page.sources.length).toBe(count);
    expect(screen.queryByRole("group", { name: "Inbox" })).toBeNull();
  });
});

describe("the out-of-date banner", () => {
  test("shows from the moment the stream is lost, and Retry now reconnects at once", async () => {
    const { page } = await open();
    expect(banner()).toBeNull();
    act(() => {
      page.source().fail();
    });
    expect(banner()).toBeTruthy();
    const before = page.sources.length;
    await userEvent.click(screen.getByRole("button", { name: "Retry now" }));
    expect(page.sources).toHaveLength(before + 1);
    act(() => {
      page.source().open();
    });
    await settle(6);
    expect(banner()).toBeNull();
    expect(indicator()).toBe("Live");
  });
});

describe("writes are disabled while the stream is down", () => {
  async function lost() {
    const ctx = await open();
    act(() => {
      ctx.page.source().fail();
    });
    await settle();
    return ctx;
  }

  test("cards are not draggable and their move control is disabled", async () => {
    await lost();
    expect(card(A).getAttribute("draggable")).toBe("false");
    expect(
      within(card(A)).getByRole<HTMLButtonElement>("button", { name: `Move ${A}` }).disabled,
    ).toBe(true);
  });

  test("New card and N open no composer", async () => {
    const { server } = await lost();
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: /New card/ }));
    card(A).focus();
    await user.keyboard("n");
    expect(screen.queryByRole("form", { name: "New card" })).toBeNull();
    expect(server.count("createCard")).toBe(0);
  });

  test("an open composer keeps its text, cannot send, and sends once the stream is back", async () => {
    const { server, page } = await open();
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: /New card/ }));
    await user.type(screen.getByLabelText("Title"), "Half typed");
    act(() => {
      page.source().fail();
    });
    await settle();
    await user.keyboard("{Enter}");
    expect(server.count("createCard")).toBe(0);
    expect(screen.getByLabelText<HTMLInputElement>("Title").value).toBe("Half typed");
    expect(screen.getByRole<HTMLButtonElement>("button", { name: "Add card" }).disabled).toBe(true);
    await user.click(screen.getByRole("button", { name: "Retry now" }));
    act(() => {
      page.source().open();
    });
    await settle(6);
    expect(screen.getByRole<HTMLButtonElement>("button", { name: "Add card" }).disabled).toBe(
      false,
    );
    await user.click(screen.getByRole("button", { name: "Add card" }));
    await settle();
    expect(server.callsOf("createCard")[0]?.body).toEqual({ title: "Half typed" });
  });
});

describe("catching up after a reconnect", () => {
  test("a move and a create missed while disconnected show after the re-read", async () => {
    const { server, page } = await open();
    act(() => {
      page.source().fail();
    });
    await settle();
    server.moveElsewhere(A, "verify");
    server.createElsewhere(makeCard({ id: "task-0009", title: "Missed it" }));
    const listsBefore = server.callsOf("listCards").length;
    await userEvent.click(screen.getByRole("button", { name: "Retry now" }));
    act(() => {
      page.source().open();
    });
    await waitFor(() => {
      expect(inLane("Verify")).toEqual([A]);
      expect(inLane("Inbox")).toEqual(["task-0009"]);
    });
    expect(server.callsOf("listCards").length).toBeGreaterThan(listsBefore);
  });
});

describe("a stream that goes silent without closing", () => {
  beforeEach(() => {
    vi.useFakeTimers();
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  /** The page's stream sends a ping every 5 seconds for `seconds`, then nothing more. */
  async function quietAfterPings(seconds: number) {
    const ctx = await open();
    for (let elapsed = 0; elapsed < seconds; elapsed += 5) {
      await act(async () => {
        await vi.advanceTimersByTimeAsync(5_000);
      });
      act(() => {
        ctx.page.source().ping();
      });
    }
    return ctx;
  }

  test("pings keep the page live, with no banner and no second stream", async () => {
    const { page } = await quietAfterPings(60);
    expect(indicator()).toBe("Live");
    expect(banner()).toBeNull();
    expect(page.sources).toHaveLength(1);
  });

  test("shows Reconnecting and the banner, disables writes, then reconnects and re-reads", async () => {
    const { server, page } = await quietAfterPings(10);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(9_000);
    });
    expect(indicator()).toBe("Live");
    await act(async () => {
      await vi.advanceTimersByTimeAsync(6_000);
    });
    expect(indicator()).toBe("Reconnecting");
    expect(banner()).toBeTruthy();
    expect(screen.getByRole("button", { name: "Retry now" })).toBeTruthy();
    expect(screen.getByRole("status").textContent).toMatch(/connection/);
    expect(page.sources[0]?.closed).toBe(true);
    expect(
      within(card(A)).getByRole<HTMLButtonElement>("button", { name: `Move ${A}` }).disabled,
    ).toBe(true);
    act(() => {
      screen.getByRole("button", { name: /New card/ }).click();
    });
    expect(screen.queryByRole("form", { name: "New card" })).toBeNull();

    // By itself, after the first retry delay (1 second), without the user acting.
    const before = page.sources.length;
    const listsBefore = server.callsOf("listCards").length;
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1_000);
    });
    expect(page.sources).toHaveLength(before + 1);
    act(() => {
      page.source().open();
    });
    await settle(8);
    expect(indicator()).toBe("Live");
    expect(banner()).toBeNull();
    expect(server.callsOf("listCards").length).toBeGreaterThan(listsBefore);
  });
});

describe("switching browser tabs while healthy", () => {
  afterEach(() => {
    Object.defineProperty(document, "visibilityState", { value: "visible", configurable: true });
  });

  test("keeps the live stream open and triggers no API storm on return", async () => {
    const { server, page } = await open([makeCard({ id: A })], ["alpha", "beta"]);
    await settle(8);
    act(() => {
      page.source().ping();
    });
    const callsBefore = server.calls.length;
    Object.defineProperty(document, "visibilityState", { value: "hidden", configurable: true });
    document.dispatchEvent(new Event("visibilitychange"));
    Object.defineProperty(document, "visibilityState", { value: "visible", configurable: true });
    document.dispatchEvent(new Event("visibilitychange"));
    await settle(8);
    expect(page.sources).toHaveLength(1);
    expect(page.sources[0]?.closed).toBe(false);
    expect(indicator()).toBe("Live");
    expect(server.calls.length).toBe(callsBefore);
  });
});
