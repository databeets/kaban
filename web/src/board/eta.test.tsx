import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test } from "vitest";
import type { Card, CardEtaEvent } from "../api/types";
import { makeCard, makeEvent } from "../test/factory";
import { FakeServer, board, renderApp, settle } from "../test/harness";
import { defaultWorkflow } from "../workflow/fixtures";
import { formatEtaRemaining, formatLocalTime, formatStamp } from "./format";
import type { Action, BoardState } from "./state";
import { initialState, reducer } from "./state";

const NOW = Date.parse("2026-11-29T14:30:00Z");
const A = "task-0001";

function isoOffset(offsetMs: number, baseMs: number = NOW): string {
  return new Date(baseMs + offsetMs).toISOString().replace(/\.\d+Z$/, "Z");
}

function run(actions: Action[], from: BoardState = initialState(defaultWorkflow)): BoardState {
  return actions.reduce(reducer, from);
}

const loaded = (cards: Card[], since = Number.POSITIVE_INFINITY): Action => ({
  type: "listLoaded",
  cards,
  since,
  now: NOW,
});

function makeEtaEvent(overrides: Partial<CardEtaEvent> = {}): CardEtaEvent {
  return {
    id: "evt-eta-1",
    at: isoOffset(0),
    source: "board",
    kind: "card.eta",
    board: "alpha",
    card: A,
    lane: "implement",
    eta: isoOffset(8 * 60_000),
    eta_status: "on-track",
    eta_note: "Step 140 · running tests",
    eta_updated: isoOffset(0),
    key: `${A}:eta:${isoOffset(0)}`,
    actor: "dispatcher",
    ...overrides,
  };
}

function tile(id: string): HTMLElement {
  return screen.getByRole("listitem", { name: new RegExp(`^${id}`) });
}

describe("formatEtaRemaining", () => {
  test("formats future seconds, minutes, and hours", () => {
    expect(formatEtaRemaining(isoOffset(30_000), NOW)).toBe("<1m");
    expect(formatEtaRemaining(isoOffset(59_000), NOW)).toBe("<1m");
    expect(formatEtaRemaining(isoOffset(12 * 60_000), NOW)).toBe("~12m");
    expect(formatEtaRemaining(isoOffset(60 * 60_000), NOW)).toBe("~1h");
    expect(formatEtaRemaining(isoOffset(75 * 60_000), NOW)).toBe("~1h 15m");
  });

  test("formats past timestamps as overdue", () => {
    expect(formatEtaRemaining(isoOffset(0), NOW)).toBe("overdue");
    expect(formatEtaRemaining(isoOffset(-30_000), NOW)).toBe("overdue");
    expect(formatEtaRemaining(isoOffset(-3 * 60_000), NOW)).toBe("overdue 3m");
    expect(formatEtaRemaining(isoOffset(-75 * 60_000), NOW)).toBe("overdue 1h 15m");
  });

  test("returns null for invalid ISO strings", () => {
    expect(formatEtaRemaining("not-a-timestamp", NOW)).toBeNull();
    expect(formatEtaRemaining("", NOW)).toBeNull();
  });
});

describe("board state reducer ETA handling", () => {
  test("etaUpdated updates ETA fields in-place without bumping revision or setting markers", () => {
    const initial = run([loaded([makeCard({ id: A, lane: "implement", revision: 4 })])]);
    const event = makeEtaEvent({
      eta: isoOffset(6 * 60_000),
      eta_status: "delayed",
      eta_note: "Waiting on CI",
      eta_updated: isoOffset(0),
    });
    const next = reducer(initial, { type: "etaUpdated", event });
    expect(next.cards[A]?.revision).toBe(4);
    expect(next.cards[A]?.eta).toBe(event.eta);
    expect(next.cards[A]?.eta_status).toBe("delayed");
    expect(next.cards[A]?.eta_note).toBe("Waiting on CI");
    expect(next.cards[A]?.eta_updated).toBe(event.eta_updated);
    expect(next.markers[A]).toBeUndefined();

    // Idempotent when unchanged.
    expect(reducer(next, { type: "etaUpdated", event })).toBe(next);

    // Clearing all fields to null works cleanly.
    const cleared = reducer(next, {
      type: "etaUpdated",
      event: makeEtaEvent({ eta: null, eta_status: null, eta_note: null, eta_updated: null }),
    });
    expect(cleared.cards[A]?.eta).toBeNull();
    expect(cleared.cards[A]?.eta_status).toBeNull();
    expect(cleared.cards[A]?.eta_note).toBeNull();
    expect(cleared.cards[A]?.eta_updated).toBeNull();
    expect(cleared.cards[A]?.revision).toBe(4);
    expect(cleared.markers[A]).toBeUndefined();
  });

  test("etaUpdated ignores cards not held on the board", () => {
    const initial = run([loaded([makeCard({ id: A })])]);
    const next = reducer(initial, {
      type: "etaUpdated",
      event: makeEtaEvent({ card: "task-9999" }),
    });
    expect(next).toBe(initial);
  });

  test("card.moved clears ETA fields on the moved card", () => {
    const initial = run([
      loaded([
        makeCard({
          id: A,
          lane: "implement",
          revision: 2,
          eta: isoOffset(10 * 60_000),
          eta_status: "on-track",
          eta_note: "Running",
          eta_updated: isoOffset(0),
        }),
      ]),
    ]);
    const next = reducer(initial, {
      type: "eventReceived",
      event: makeEvent(A, "verify", 3, { from: "implement" }),
      now: NOW,
    });
    expect(next.cards[A]?.lane).toBe("verify");
    expect(next.cards[A]?.eta).toBeNull();
    expect(next.cards[A]?.eta_status).toBeNull();
    expect(next.cards[A]?.eta_note).toBeNull();
    expect(next.cards[A]?.eta_updated).toBeNull();
  });

  test("cardRead at same revision syncs ETA fields alongside run without marking", () => {
    const base = makeCard({ id: A, lane: "implement", revision: 2, eta: null, eta_status: null });
    const initial = run([loaded([base])]);
    const updatedEta = isoOffset(15 * 60_000);
    const next = reducer(initial, {
      type: "cardRead",
      card: {
        ...base,
        eta: updatedEta,
        eta_status: "on-track",
        eta_note: "Synced on read",
        eta_updated: isoOffset(0),
      },
      now: NOW,
    });
    expect(next.cards[A]?.eta).toBe(updatedEta);
    expect(next.cards[A]?.eta_status).toBe("on-track");
    expect(next.cards[A]?.eta_note).toBe("Synced on read");
    expect(next.markers[A]).toBeUndefined();
  });
});

describe("CardTile ETA badge rendering", () => {
  test("renders on-track, queued, delayed, stuck, and overdue ETA badges with tooltips and <time>", async () => {
    const now = Date.now();
    const etaFuture5m = isoOffset(5 * 60_000, now);
    const etaFuture14m = isoOffset(14 * 60_000, now);
    const etaFuture8m = isoOffset(8 * 60_000, now);
    const etaPast3m = isoOffset(-3 * 60_000, now);

    const server = new FakeServer(
      [board("alpha")],
      [
        makeCard({
          id: "task-0001",
          lane: "implement",
          title: "On track card",
          eta: etaFuture5m,
          eta_status: "on-track",
          eta_note: "Running unit tests",
        }),
        makeCard({
          id: "task-0002",
          lane: "implement",
          title: "Queued card",
          eta: etaFuture14m,
          eta_status: "queued",
          eta_note: "Waiting for runner slot",
        }),
        makeCard({
          id: "task-0003",
          lane: "implement",
          title: "Delayed card",
          eta: etaFuture8m,
          eta_status: "delayed",
          eta_note: "Retrying flaky test",
        }),
        makeCard({
          id: "task-0004",
          lane: "implement",
          title: "Stuck card",
          eta: etaPast3m,
          eta_status: "stuck",
          eta_note: "No activity for 6m",
        }),
        makeCard({
          id: "task-0005",
          lane: "implement",
          title: "Overdue on-track card",
          eta: etaPast3m,
          eta_status: "on-track",
          eta_note: "Wrapping up",
        }),
        makeCard({
          id: "task-0006",
          lane: "implement",
          title: "Plain card without ETA",
        }),
      ],
    );

    await renderApp(server, { path: "/boards/alpha" });

    const onTrack = tile("task-0001").querySelector<HTMLElement>("[data-eta-status='on-track']");
    expect(onTrack).not.toBeNull();
    expect(onTrack?.textContent).toBe("ETA ~5m");
    expect(onTrack?.querySelector("time")?.getAttribute("dateTime")).toBe(etaFuture5m);
    expect(onTrack?.getAttribute("title")).toBe(
      `ETA ${formatStamp(etaFuture5m)} — Running unit tests`,
    );

    const queued = tile("task-0002").querySelector<HTMLElement>("[data-eta-status='queued']");
    expect(queued).not.toBeNull();
    expect(queued?.textContent).toBe("Queued · ETA ~14m");
    expect(queued?.querySelector("time")?.getAttribute("dateTime")).toBe(etaFuture14m);
    expect(queued?.getAttribute("title")).toBe(
      `ETA ${formatStamp(etaFuture14m)} — Waiting for runner slot`,
    );

    const delayed = tile("task-0003").querySelector<HTMLElement>("[data-eta-status='delayed']");
    expect(delayed).not.toBeNull();
    expect(delayed?.textContent).toBe("ETA ~8m");
    expect(delayed?.getAttribute("title")).toBe(
      `ETA ${formatStamp(etaFuture8m)} — Retrying flaky test`,
    );

    const stuck = tile("task-0004").querySelector<HTMLElement>("[data-eta-status='stuck']");
    expect(stuck).not.toBeNull();
    expect(stuck?.textContent).toBe("Stuck");
    expect(stuck?.getAttribute("title")).toBe(`ETA ${formatStamp(etaPast3m)} — No activity for 6m`);

    const overdue = tile("task-0005").querySelector<HTMLElement>("[data-eta-status='delayed']");
    expect(overdue).not.toBeNull();
    expect(overdue?.textContent).toBe("ETA overdue 3m");
    expect(overdue?.querySelector("time")?.getAttribute("dateTime")).toBe(etaPast3m);

    expect(tile("task-0006").querySelector("[data-eta-status]")).toBeNull();
  });
});

describe("live card.eta SSE on Board and CardPanel", () => {
  test("updates tile in-place without refetching or flashing updated marker, and syncs open CardPanel without disrupting edits", async () => {
    const now = Date.now();
    const eta6m = isoOffset(6 * 60_000, now);
    const updatedNow = isoOffset(0, now);
    const server = new FakeServer(
      [board("alpha")],
      [makeCard({ id: A, lane: "implement", title: "Live ETA task", revision: 2 })],
    );
    const user = userEvent.setup();
    const page = await renderApp(server, { path: "/boards/alpha" });

    // Open card panel and start editing the title (unsaved draft).
    await user.click(tile(A));
    await settle(6);
    const dialog = screen.getByRole("dialog", { name: new RegExp(`^${A}`) });
    const titleInput = within(dialog).getByLabelText<HTMLInputElement>("Title");
    await user.clear(titleInput);
    await user.type(titleInput, "My unsaved draft title");
    expect(within(dialog).getByText("Unsaved changes")).toBeTruthy();

    const listCallsBefore = server.count("listCards");
    const getCardCallsBefore = server.count("getCard");

    // Deliver a live `card.eta` SSE event while panel has unsaved edits.
    await page.deliver(
      server.etaElsewhere(A, {
        eta: eta6m,
        eta_status: "on-track",
        eta_note: "Step 140 · running tests",
        eta_updated: updatedNow,
      }),
    );

    // Zero network refetches, no updated marker flashed, and draft edits preserved.
    expect(server.count("listCards")).toBe(listCallsBefore);
    expect(server.count("getCard")).toBe(getCardCallsBefore);
    expect(tile(A).getAttribute("data-marker")).toBeNull();
    expect(titleInput.value).toBe("My unsaved draft title");
    expect(within(dialog).queryByText(/changed elsewhere/i)).toBeNull();

    // Tile badge updated live.
    const tileBadge = tile(A).querySelector<HTMLElement>("[data-eta-status='on-track']");
    expect(tileBadge?.textContent).toBe("ETA ~6m");

    // Panel ETA section updated live with status pill, remaining + local clock, full note, updated time.
    const etaPanel = dialog.querySelector<HTMLElement>("[data-eta-panel]");
    expect(etaPanel).not.toBeNull();
    expect(etaPanel?.textContent).toContain("On track");
    expect(etaPanel?.textContent).toContain(`~6m left (${formatLocalTime(eta6m, now)})`);
    expect(etaPanel?.textContent).toContain("Step 140 · running tests");
    expect(etaPanel?.textContent).toContain("Updated just now");

    // Transition live to Stuck.
    await page.deliver(
      server.etaElsewhere(A, {
        eta: eta6m,
        eta_status: "stuck",
        eta_note: "No activity for 6m",
        eta_updated: updatedNow,
      }),
    );
    expect(tile(A).querySelector("[data-eta-status='stuck']")?.textContent).toBe("Stuck");
    expect(dialog.querySelector("[data-eta-panel]")?.textContent).toContain("Stuck");
    expect(dialog.querySelector("[data-eta-panel]")?.textContent).toContain("No activity for 6m");
    expect(titleInput.value).toBe("My unsaved draft title");

    // Clear ETA live.
    await page.deliver(
      server.etaElsewhere(A, {
        eta: null,
        eta_status: null,
        eta_note: null,
        eta_updated: null,
      }),
    );
    expect(tile(A).querySelector("[data-eta-status]")).toBeNull();
    expect(dialog.querySelector("[data-eta-panel]")).toBeNull();
    expect(titleInput.value).toBe("My unsaved draft title");
  });
});
