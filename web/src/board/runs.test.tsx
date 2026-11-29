import { screen, within } from "@testing-library/react";
import { describe, expect, test } from "vitest";
import type { Card, CardRun } from "../api/types";
import { makeCard, makeEvent } from "../test/factory";
import { FakeServer, board, renderApp } from "../test/harness";
import { defaultWorkflow } from "../workflow/fixtures";
import type { Action, BoardState } from "./state";
import { initialState, reducer } from "./state";

const NOW = Date.parse("2026-02-01T00:00:00Z");
const P = "task-0001";

const claimed: CardRun = {
  id: "r1",
  state: "claimed",
  runner: null,
  claimed_by: "dispatcher",
  claimed: "2026-01-31T23:50:00Z",
  started: null,
  ended: null,
};
const running: CardRun = {
  ...claimed,
  state: "running",
  runner: "planner",
  started: "2026-01-31T23:55:00Z",
};
const ended = (state: "done" | "needs-input" | "failed"): CardRun => ({
  ...running,
  state,
  ended: "2026-01-31T23:58:00Z",
});

function run(actions: Action[], from: BoardState = initialState(defaultWorkflow)): BoardState {
  return actions.reduce(reducer, from);
}
const loaded = (cards: Card[], since = Number.POSITIVE_INFINITY): Action => ({
  type: "listLoaded",
  cards,
  since,
  now: NOW,
});
const read = (card: Card): Action => ({ type: "cardRead", card, now: NOW });
const card = (overrides: Partial<Card> = {}) =>
  makeCard({ id: P, lane: "propose", revision: 2, ...overrides });

describe("the board's state keeps each card's run", () => {
  test("from the list, and a list entry without run has none", () => {
    expect(run([loaded([card({ run: claimed })])]).cards[P]?.run).toEqual(claimed);
    expect(run([loaded([card()])]).cards[P]).not.toHaveProperty("run");
  });

  test("a claim, running and an outcome read at the same revision change the run, unmarked", () => {
    let state = run([loaded([card({ run: null })])]);
    for (const next of [claimed, running, ended("done")]) {
      state = reducer(state, read(card({ run: next })));
      expect(state.cards[P]?.run).toEqual(next);
      expect(state.markers[P]).toBeUndefined();
    }
  });

  test("a read of an older revision changes nothing", () => {
    const state = run([loaded([card({ revision: 3, run: running })]), read(card({ run: null }))]);
    expect(state.cards[P]?.run).toEqual(running);
  });

  test("a read that brings a newer revision is a change elsewhere and is marked", () => {
    const state = run([loaded([card({ run: running })]), read(card({ revision: 3, run: null }))]);
    expect(state.cards[P]?.run).toBeNull();
    expect(state.markers[P]?.kind).toBe("updated");
  });

  describe("the move that ends a run: run.changed, then card.moved", () => {
    const moved = makeEvent(P, "inbox", 3, { from: "propose" });
    const afterMove = card({ lane: "inbox", revision: 3, previous_lane: "propose", run: null });

    test("the card read answers after the move event", () => {
      const state = run([
        loaded([card({ run: running })]),
        { type: "eventReceived", event: moved, now: NOW },
        read(afterMove),
      ]);
      expect(state.cards[P]?.lane).toBe("inbox");
      expect(state.cards[P]?.run).toBeNull();
    });

    test("the card read answers before the move event", () => {
      const state = run([
        loaded([card({ run: running })]),
        read(afterMove),
        { type: "eventReceived", event: moved, now: NOW },
      ]);
      expect(state.cards[P]?.lane).toBe("inbox");
      expect(state.cards[P]?.run).toBeNull();
    });

    test("the move event alone starts a visit without a run", () => {
      const state = run([
        loaded([card({ run: running })]),
        { type: "eventReceived", event: moved, now: NOW },
      ]);
      expect(state.cards[P]?.run).toBeNull();
    });
  });

  describe("a list read that started before a run change", () => {
    test("answering after the card read keeps the newer run", () => {
      const first = run([loaded([card({ run: null })])]);
      const since = first.mutation;
      const state = run(
        [read(card({ run: claimed })), loaded([card({ run: null })], since)],
        first,
      );
      expect(state.cards[P]?.run).toEqual(claimed);
    });

    test("answering before the card read is replaced by it", () => {
      const first = run([loaded([card({ run: null })])]);
      const since = first.mutation;
      const state = run(
        [loaded([card({ run: null })], since), read(card({ run: claimed }))],
        first,
      );
      expect(state.cards[P]?.run).toEqual(claimed);
    });
  });

  test("the answers to the page's own move and save carry the run", () => {
    const moved = run([
      loaded([card({ run: running })]),
      { type: "moveStarted", id: P, lane: "approve" },
      { type: "moveSucceeded", card: card({ lane: "approve", revision: 3, run: null }), now: NOW },
    ]);
    expect(moved.cards[P]?.run).toBeNull();
    const saved = run([
      loaded([card({ run: null })]),
      { type: "cardSaved", card: card({ revision: 3, run: claimed }), now: NOW },
    ]);
    expect(saved.cards[P]?.run).toEqual(claimed);
  });
});

function tile(id: string) {
  return screen.getByRole("listitem", { name: new RegExp(`^${id}`) });
}
function described(element: HTMLElement): string {
  const ids = (element.getAttribute("aria-describedby") ?? "").split(" ");
  return ids.map((id) => document.getElementById(id)?.textContent ?? "").join(" ");
}
function timeValues(element: HTMLElement): string[] {
  return Array.from(element.querySelectorAll("time")).map(
    (time) => time.getAttribute("datetime") ?? "",
  );
}

describe.each(["compact", "comfortable"] as const)("the run marker in %s", (density) => {
  const show = async (cards: Card[]) => {
    window.localStorage.setItem("kaban.density", density);
    const server = new FakeServer([board("alpha")], cards);
    await renderApp(server, { path: "/boards/alpha" });
    return server;
  };

  test("a claim without a runner shows Claimed and its claim time", async () => {
    await show([card({ run: claimed })]);
    const element = tile(P);
    expect(within(element).getByText("Claimed")).toBeTruthy();
    expect(timeValues(element)).toContain(claimed.claimed);
    expect(described(element)).toContain("agent working");
  });

  test("a running agent shows Running, its runner and its start time", async () => {
    await show([card({ run: running }), makeCard({ id: "task-0002", lane: "propose" })]);
    const element = tile(P);
    expect(within(element).getByText("Running")).toBeTruthy();
    expect(within(element).getByText("planner")).toBeTruthy();
    expect(timeValues(element)).toContain(running.started);
    expect(timeValues(element)).not.toContain(running.claimed);
    const other = tile("task-0002");
    expect(within(other).queryByText(/Running|Claimed/)).toBeNull();
    expect(described(other)).not.toContain("agent working");
  });

  test("a failed run shows Run failed and its end time", async () => {
    await show([card({ run: ended("failed") })]);
    const element = tile(P);
    expect(within(element).getByText("Run failed")).toBeTruthy();
    expect(timeValues(element)).toContain("2026-01-31T23:58:00Z");
    expect(described(element)).toContain("run failed");
    expect(described(element)).not.toContain("agent working");
  });

  test.each(["done", "needs-input"] as const)(
    "an outcome %s shows Waiting to be moved and its end time",
    async (state) => {
      await show([card({ run: ended(state) })]);
      const element = tile(P);
      expect(within(element).getByText("Waiting to be moved")).toBeTruthy();
      expect(within(element).queryByText("Run failed")).toBeNull();
      expect(timeValues(element)).toContain("2026-01-31T23:58:00Z");
      expect(described(element)).toContain("waiting to be moved");
      expect(described(element)).not.toContain("agent working");
    },
  );

  test("no marker for run null or a card without run", async () => {
    await show([card({ run: null }), makeCard({ id: "task-0002", lane: "propose" })]);
    for (const id of [P, "task-0002"]) {
      expect(
        within(tile(id)).queryByText(/^(Claimed|Running|Run failed|Waiting to be moved)$/),
      ).toBeNull();
    }
  });
});

describe("run.changed on the stream", () => {
  test("reads that one card, shows its marker unmarked, and reads no list for it", async () => {
    const server = new FakeServer([board("alpha")], [card({ run: null })]);
    const page = await renderApp(server, { path: "/boards/alpha" });
    const lists = server.count("listCards");
    await page.deliver(server.runElsewhere(P, claimed));
    expect(within(tile(P)).getByText("Claimed")).toBeTruthy();
    expect(tile(P).getAttribute("data-marker")).toBeNull();
    expect(server.callsOf("getCard").map((call) => call.id)).toEqual([P]);
    expect(server.count("listCards")).toBe(lists);
    await page.deliver(server.runElsewhere(P, running));
    expect(within(tile(P)).getByText("Running")).toBeTruthy();
    await page.deliver(server.runElsewhere(P, ended("done")));
    expect(within(tile(P)).getByText("Waiting to be moved")).toBeTruthy();
    expect(within(tile(P)).queryByText(/^(Running|Claimed)$/)).toBeNull();
  });

  test("a move that ends the run clears the marker", async () => {
    const server = new FakeServer([board("alpha")], [card({ run: running })]);
    const page = await renderApp(server, { path: "/boards/alpha" });
    const runEvent = server.runElsewhere(P, ended("failed"));
    const moved = server.moveElsewhere(P, "inbox");
    server.cards[0] = { ...server.cards[0], run: null } as Card;
    await page.deliver(runEvent, moved);
    const element = within(screen.getByRole("group", { name: "Inbox" })).getByRole("listitem", {
      name: new RegExp(`^${P}`),
    });
    expect(
      within(element).queryByText(/^(Running|Claimed|Run failed|Waiting to be moved)$/),
    ).toBeNull();
  });

  test("an event for another board, or a card the board does not hold, reads nothing", async () => {
    const server = new FakeServer(
      [board("alpha"), board("beta")],
      [card(), makeCard({ id: "task-0009", board: "beta", lane: "propose" })],
    );
    const page = await renderApp(server, { path: "/boards/alpha" });
    const before = server.calls.length;
    await page.deliver(server.runElsewhere("task-0009", claimed));
    await page.deliver({ ...server.runElsewhere(P, claimed), card: "task-0404" });
    expect(server.calls.slice(before)).toEqual([]);
  });
});

describe("a visit never loses its run to a copy at the same revision", () => {
  // The factory flow: the owner moves a card into an agent lane, a dispatcher claims it before
  // the move's answer arrives, and that answer (same revision, run null) must not wipe the claim.
  const inAgent = (extra: Partial<Card> = {}) =>
    card({ lane: "propose", revision: 3, lane_revision: 3, previous_lane: "inbox", ...extra });
  const start = () =>
    run([
      loaded([card({ lane: "inbox", revision: 2, lane_revision: 1 })]),
      { type: "moveStarted", id: P, lane: "propose" },
    ]);
  const answered: Action = { type: "moveSucceeded", card: inAgent({ run: null }), now: NOW };
  const claimRead = read(inAgent({ run: claimed }));
  const movedEvent: Action = {
    type: "eventReceived",
    event: makeEvent(P, "propose", 3, { from: "inbox" }),
    now: NOW,
  };

  test("the move's answer held until after the claim: the claim stays", () => {
    const state = run([movedEvent, claimRead, answered], start());
    expect(state.cards[P]?.run).toEqual(claimed);
  });

  test("the move's answer before the claim: the claim shows", () => {
    const state = run([answered, movedEvent, claimRead], start());
    expect(state.cards[P]?.run).toEqual(claimed);
  });

  const paths: [string, (copy: Card) => Action][] = [
    ["a list read", (copy) => loaded([copy], 0)],
    ["a card read", (copy) => read(copy)],
    ["the answer to a move", (copy) => ({ type: "moveSucceeded", card: copy, now: NOW })],
    ["the answer to a save", (copy) => ({ type: "cardSaved", card: copy, now: NOW })],
    ["the answer to a create", (copy) => ({ type: "cardCreated", card: copy, now: NOW })],
  ];
  describe.each(paths)("through %s", (_name, through) => {
    test("an older run arriving after a newer one changes nothing", () => {
      for (const [newer, older] of [
        [claimed, null],
        [running, claimed],
        [ended("failed"), running],
        [ended("done"), null],
      ] as const) {
        const state = run([loaded([inAgent({ run: newer })]), through(inAgent({ run: older }))]);
        expect(state.cards[P]?.run).toEqual(newer);
      }
    });

    test("a run further along arriving later is taken", () => {
      for (const [older, newer] of [
        [null, claimed],
        [claimed, running],
        [running, ended("needs-input")],
      ] as const) {
        const state = run([loaded([inAgent({ run: older })]), through(inAgent({ run: newer }))]);
        expect(state.cards[P]?.run).toEqual(newer);
      }
    });

    test("a newer revision wins whatever its run", () => {
      const state = run([
        loaded([inAgent({ run: running })]),
        through(inAgent({ revision: 4, lane: "inbox", lane_revision: 4, run: null })),
      ]);
      expect(state.cards[P]?.run).toBeNull();
    });
  });

  test("a copy without the key says nothing about the run", () => {
    const state = run([loaded([inAgent({ run: running })]), loaded([inAgent()], 0)]);
    expect(state.cards[P]?.run).toEqual(running);
  });
});
