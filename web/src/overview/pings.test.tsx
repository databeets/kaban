// What the stream ping and the overview did not know about each other (merge of add-overview,
// 2026-11-28): a ping is no event for the reader, every listened kind counts as activity, a
// stream lost to silence locks the decisions and is caught up by the reconnect rule, and the
// page's own timers stay quiet on an idle or hidden page.
import { act, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import type { Card } from "../api/types";
import { makeCard } from "../test/factory";
import { FakeServer, board, renderApp, settle } from "../test/harness";
import { factory } from "../workflow/fixtures";

const A = "task-0001";
const indicator = () => document.querySelector(".live .st")?.textContent;
const region = (name: string) => screen.getByRole("region", { name });

function setup(cards: Card[] = [makeCard({ id: A, board: "build", lane: "approve" })]) {
  const server = new FakeServer([board("build", "Build things")], cards);
  server.workflows["build"] = factory;
  server.lastEventId = "evt-5";
  return server;
}

async function advance(ms: number) {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms);
  });
}

beforeEach(() => {
  vi.useFakeTimers();
});
afterEach(() => {
  vi.useRealTimers();
  Object.defineProperty(document, "visibilityState", { value: "visible", configurable: true });
});

describe("pings on the overview", () => {
  test("an idle page with pings stays Live for 40 seconds and reads nothing more", async () => {
    const server = setup();
    const page = await renderApp(server, { path: "/overview" });
    await settle(8);
    expect(server.count("getOverview")).toBe(1);
    for (let elapsed = 0; elapsed < 40; elapsed += 5) {
      await advance(5_000);
      act(() => {
        page.source().ping();
      });
    }
    await settle(4);
    expect(indicator()).toBe("Live");
    expect(page.sources).toHaveLength(1);
    expect(server.count("getOverview")).toBe(1);
  });

  test("a listened kind the page does not parse counts as activity, and without an id reads nothing", async () => {
    const server = setup();
    const page = await renderApp(server, { path: "/overview" });
    await settle(8);
    act(() => {
      page.source().ping();
    });
    for (let elapsed = 0; elapsed < 40; elapsed += 5) {
      await advance(5_000);
      act(() => {
        page.source().sendRaw("run.changed", JSON.stringify({ kind: "run.changed" }));
      });
    }
    await settle(4);
    expect(indicator()).toBe("Live");
    expect(page.sources).toHaveLength(1);
    expect(server.count("getOverview")).toBe(1);
  });

  test("lost to silence: Reconnecting, decisions locked, the answer kept; the reconnect's read counts", async () => {
    const server = setup();
    const page = await renderApp(server, { path: "/overview" });
    await settle(8);
    act(() => {
      page.source().ping();
    });
    await advance(21_000);
    expect(indicator()).toBe("Reconnecting");
    const entry = within(region("Waiting on me")).getByRole("listitem", {
      name: new RegExp(`^${A} `),
    });
    const buttons = within(entry).getAllByRole<HTMLButtonElement>("button", {
      name: new RegExp(`^Move ${A}`),
    });
    expect(buttons.every((button) => button.disabled)).toBe(true);
    // While the page was cut off the card moved on, and the server restarted (no events since).
    server.moveElsewhere(A, "implement");
    server.lastEventId = null;
    await advance(1_000);
    expect(page.sources.length).toBeGreaterThan(1);
    act(() => {
      page.source().open();
    });
    await settle(8);
    await advance(2_000);
    await settle(4);
    expect(indicator()).toBe("Live");
    expect(server.count("getOverview")).toBe(2);
    expect(
      within(region("Waiting on me")).queryByRole("listitem", { name: new RegExp(`^${A} `) }),
    ).toBeNull();
  });

  test("a hidden page with pings reads nothing for 10 minutes", async () => {
    const server = setup();
    const page = await renderApp(server, { path: "/overview" });
    await settle(8);
    Object.defineProperty(document, "visibilityState", { value: "hidden", configurable: true });
    for (let elapsed = 0; elapsed < 600; elapsed += 5) {
      await advance(5_000);
      act(() => {
        page.source().ping();
      });
    }
    expect(server.count("getOverview")).toBe(1);
    expect(page.sources).toHaveLength(1);
  });
});
