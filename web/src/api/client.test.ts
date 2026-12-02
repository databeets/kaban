import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import { createClient, isOverview, readOverview } from "./client";
import type { Card } from "./types";

const card: Card = {
  id: "task-0001",
  board: "alpha",
  title: "A",
  lane: "propose",
  type: null,
  goal: null,
  impact: null,
  urgency: null,
  source: null,
  repo: null,
  change: null,
  depends_on: [],
  ai_budget_usd: null,
  external_ref: null,
  start_date: null,
  due_date: null,
  parent_id: null,
  revision: 2,
  previous_lane: null,
  created: "2026-01-01T00:00:00Z",
  updated: "2026-01-01T00:00:00Z",
};

function reply(status: number, body: unknown): Response {
  return new Response(typeof body === "string" ? body : JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function setup(answer: () => Promise<Response>) {
  const calls: { path: string; init: RequestInit }[] = [];
  const fetchStub = (path: string, init: RequestInit) => {
    calls.push({ path, init });
    return answer();
  };
  return { client: createClient(fetchStub), calls };
}

beforeEach(() => {
  vi.useFakeTimers();
});
afterEach(() => {
  vi.useRealTimers();
});

function headerOf(init: RequestInit): string | undefined {
  return (init.headers as Record<string, string> | undefined)?.["Content-Type"];
}

test("board create sends the path, header and exact body", async () => {
  const { client, calls } = setup(() =>
    Promise.resolve(reply(201, { key: "alpha", name: "A", created: "2026-01-01T00:00:00Z" })),
  );
  const result = await client.createBoard("alpha", "A");
  expect(result.ok).toBe(true);
  expect(calls[0]?.path).toBe("/api/v1/boards");
  expect(calls[0]?.init.method).toBe("POST");
  expect(headerOf(calls[0]?.init ?? {})).toBe("application/json");
  expect(JSON.parse(calls[0]?.init.body as string)).toEqual({
    key: "alpha",
    name: "A",
    actor: "owner",
  });
});

test("card create sends only what is set, plus the actor", async () => {
  const { client, calls } = setup(() => Promise.resolve(reply(201, { ...card, body: "" })));
  await client.createCard("alpha", { title: "Plain" });
  expect(calls[0]?.path).toBe("/api/v1/boards/alpha/cards");
  expect(calls[0]?.init.method).toBe("POST");
  expect(headerOf(calls[0]?.init ?? {})).toBe("application/json");
  expect(JSON.parse(calls[0]?.init.body as string)).toEqual({ title: "Plain", actor: "owner" });
});

test("move sends the lane slug and the actor", async () => {
  const { client, calls } = setup(() => Promise.resolve(reply(200, card)));
  const result = await client.moveCard("alpha", "task-0001", "propose");
  expect(result).toEqual({ ok: true, value: card });
  expect(calls[0]?.path).toBe("/api/v1/boards/alpha/cards/task-0001/move");
  expect(calls[0]?.init.method).toBe("POST");
  expect(headerOf(calls[0]?.init ?? {})).toBe("application/json");
  expect(JSON.parse(calls[0]?.init.body as string)).toEqual({ lane: "propose", actor: "owner" });
});

test("reads are plain GETs without a body", async () => {
  const { client, calls } = setup(() => Promise.resolve(reply(200, { cards: [card] })));
  const result = await client.listCards("alpha");
  expect(result).toEqual({ ok: true, value: [card] });
  expect(calls[0]?.init.method).toBe("GET");
  expect(calls[0]?.init.body).toBeUndefined();
});

test.each([400, 404, 409, 413, 415])("%i is a refusal with the server's text", async (status) => {
  const { client } = setup(() => Promise.resolve(reply(status, { error: "nope" })));
  expect(await client.moveCard("alpha", "task-0001", "propose")).toEqual({
    ok: false,
    kind: "refused",
    status,
    error: "nope",
  });
});

test.each([403, 421])("%i means the wrong address", async (status) => {
  const { client } = setup(() => Promise.resolve(reply(status, { error: "not allowed" })));
  expect(await client.listBoards()).toEqual({
    ok: false,
    kind: "address",
    status,
    error: "not allowed",
  });
});

test("a rejected fetch is unreachable", async () => {
  const { client } = setup(() => Promise.reject(new TypeError("Failed to fetch")));
  expect(await client.listBoards()).toEqual({ ok: false, kind: "unreachable" });
});

test("no answer within 10 seconds is unreachable", async () => {
  const { client } = setup(() => new Promise<Response>(() => undefined));
  const pending = client.listBoards();
  await vi.advanceTimersByTimeAsync(9_999);
  let settled = false;
  void pending.then(() => {
    settled = true;
  });
  await vi.advanceTimersByTimeAsync(0);
  expect(settled).toBe(false);
  await vi.advanceTimersByTimeAsync(1);
  expect(await pending).toEqual({ ok: false, kind: "unreachable" });
});

test("an answer that is not JSON is unreachable", async () => {
  const { client } = setup(() => Promise.resolve(reply(200, "<html>proxy</html>")));
  expect(await client.listBoards()).toEqual({ ok: false, kind: "unreachable" });
});

test("JSON of the wrong shape is unreachable", async () => {
  const { client } = setup(() => Promise.resolve(reply(200, { boards: [{ key: 1 }] })));
  expect(await client.listBoards()).toEqual({ ok: false, kind: "unreachable" });
});

test("a proxy's 502 is unreachable", async () => {
  const { client } = setup(() => Promise.resolve(reply(502, "Bad gateway")));
  expect(await client.listBoards()).toEqual({ ok: false, kind: "unreachable" });
});

test("one malformed card is left out and the rest of the list is kept (a quote in an id too)", async () => {
  const { client } = setup(() =>
    Promise.resolve(
      reply(200, {
        cards: [card, { ...card, id: 'bad"]id' }, { ...card, id: "task-0002", lane: "No Where" }],
      }),
    ),
  );
  expect(await client.listCards("alpha")).toEqual({ ok: true, value: [card] });
});

test("a 500 without a JSON body is a refusal with the status, not an unreachable server", async () => {
  const { client } = setup(() => Promise.resolve(reply(500, "Internal Server Error")));
  expect(await client.moveCard("alpha", "task-0001", "propose")).toEqual({
    ok: false,
    kind: "refused",
    status: 500,
    error: "The server answered 500",
  });
});

test.each([502, 504])("a %i with no JSON body is unreachable", async (status) => {
  const { client } = setup(() => Promise.resolve(reply(status, "gateway")));
  expect(await client.moveCard("alpha", "task-0001", "propose")).toEqual({
    ok: false,
    kind: "unreachable",
  });
});

test("a success whose body is not the expected JSON is unreachable", async () => {
  for (const body of ["not json", { id: "task-0001" }]) {
    const { client } = setup(() => Promise.resolve(reply(200, body)));
    expect(await client.moveCard("alpha", "task-0001", "propose")).toEqual({
      ok: false,
      kind: "unreachable",
    });
  }
});

test("a 500 without a JSON body is a refusal", async () => {
  const { client } = setup(() => Promise.resolve(reply(500, "oops")));
  const result = await client.createCard("alpha", { title: "A" });
  expect(result).toMatchObject({ ok: false, kind: "refused", status: 500 });
});

test("a card whose depends_on has a malformed entry stays, the entry kept for the page to show as unreadable", async () => {
  const { client } = setup(() =>
    Promise.resolve(reply(200, { cards: [{ ...card, depends_on: ["not-an-id", "task-0009"] }] })),
  );
  expect(await client.listCards("alpha")).toEqual({
    ok: true,
    value: [{ ...card, depends_on: ["not-an-id", "task-0009"] }],
  });
});

const detail = { ...card, lane_revision: 1, body: "Steps:\n1. Look" };

test("a move without a revision sends exactly the lane and the actor, with one it adds it", async () => {
  const first = setup(() => Promise.resolve(reply(200, card)));
  await first.client.moveCard("alpha", "task-0001", "propose");
  expect(Object.keys(JSON.parse(first.calls[0]?.init.body as string) as object).sort()).toEqual([
    "actor",
    "lane",
  ]);
  const second = setup(() => Promise.resolve(reply(200, card)));
  await second.client.moveCard("alpha", "task-0001", "propose", 4);
  expect(JSON.parse(second.calls[0]?.init.body as string)).toEqual({
    lane: "propose",
    actor: "owner",
    revision: 4,
  });
});

test("a refused move with a revision stays an ordinary refusal, even on 409", async () => {
  const { client } = setup(() => Promise.resolve(reply(409, { error: "stale", card: detail })));
  expect(await client.moveCard("alpha", "task-0001", "propose", 1)).toEqual({
    ok: false,
    kind: "refused",
    status: 409,
    error: "stale",
  });
});

describe("reading one card", () => {
  test("a 200 gives the card with its body, even without lane_revision", async () => {
    const { client, calls } = setup(() => Promise.resolve(reply(200, detail)));
    expect(await client.getCard("alpha", "task-0001")).toEqual({ ok: true, value: detail });
    expect(calls[0]?.path).toBe("/api/v1/boards/alpha/cards/task-0001");
    expect(calls[0]?.init.method).toBe("GET");
    expect(calls[0]?.init.body).toBeUndefined();
    const plain = { ...card, body: "" };
    const old = setup(() => Promise.resolve(reply(200, plain)));
    expect(await old.client.getCard("alpha", "task-0001")).toEqual({ ok: true, value: plain });
  });

  test("a 404 is a refusal with the server's text", async () => {
    const { client } = setup(() => Promise.resolve(reply(404, { error: "card not found" })));
    expect(await client.getCard("alpha", "task-0001")).toEqual({
      ok: false,
      kind: "refused",
      status: 404,
      error: "card not found",
    });
  });

  test("a 500 without JSON is a refusal, a 502 and a broken success are unreachable", async () => {
    const refused = setup(() => Promise.resolve(reply(500, "oops")));
    expect(await refused.client.getCard("alpha", "task-0001")).toMatchObject({
      kind: "refused",
      status: 500,
    });
    const gateway = setup(() => Promise.resolve(reply(502, "gateway")));
    expect(await gateway.client.getCard("alpha", "task-0001")).toEqual({
      ok: false,
      kind: "unreachable",
    });
    const broken = setup(() => Promise.resolve(reply(200, card)));
    // A card list entry has no body: not a card read.
    expect(await broken.client.getCard("alpha", "task-0001")).toEqual({
      ok: false,
      kind: "unreachable",
    });
  });

  test("no answer within 10 seconds is unreachable", async () => {
    const { client } = setup(() => new Promise<Response>(() => undefined));
    const pending = client.getCard("alpha", "task-0001");
    await vi.advanceTimersByTimeAsync(10_000);
    expect(await pending).toEqual({ ok: false, kind: "unreachable" });
  });
});

describe("editing one card", () => {
  test("a PATCH sends the JSON header, the given fields and the actor, and clears with null", async () => {
    const { client, calls } = setup(() => Promise.resolve(reply(200, detail)));
    const result = await client.editCard("alpha", "task-0001", {
      revision: 2,
      goal: null,
      depends_on: [],
    });
    expect(result).toEqual({ ok: true, value: detail });
    expect(calls[0]?.path).toBe("/api/v1/boards/alpha/cards/task-0001");
    expect(calls[0]?.init.method).toBe("PATCH");
    expect(headerOf(calls[0]?.init ?? {})).toBe("application/json");
    expect(JSON.parse(calls[0]?.init.body as string)).toEqual({
      revision: 2,
      actor: "owner",
      goal: null,
      depends_on: [],
    });
  });

  test("a 409 with the current card is a conflict that carries it", async () => {
    const current = { ...detail, revision: 3 };
    const { client } = setup(() => Promise.resolve(reply(409, { error: "stale", card: current })));
    expect(await client.editCard("alpha", "task-0001", { revision: 2, goal: "x" })).toEqual({
      ok: false,
      kind: "conflict",
      error: "stale",
      card: current,
    });
  });

  test("a 409 without a card, or with one that is not a card, is a conflict with null", async () => {
    for (const body of [{ error: "file changed by hand" }, { error: "x", card: { id: 1 } }]) {
      const { client } = setup(() => Promise.resolve(reply(409, body)));
      expect(await client.editCard("alpha", "task-0001", { revision: 2, goal: "x" })).toMatchObject(
        { ok: false, kind: "conflict", card: null },
      );
    }
    const bare = setup(() => Promise.resolve(reply(409, "conflict")));
    expect(await bare.client.editCard("alpha", "task-0001", { revision: 2 })).toEqual({
      ok: false,
      kind: "conflict",
      error: "The server answered 409",
      card: null,
    });
  });

  test("a 400 and a 404 are refusals with the server's text", async () => {
    for (const status of [400, 404]) {
      const { client } = setup(() =>
        Promise.resolve(reply(status, { error: "depends_on: cycle" })),
      );
      expect(await client.editCard("alpha", "task-0001", { revision: 2, goal: "x" })).toEqual({
        ok: false,
        kind: "refused",
        status,
        error: "depends_on: cycle",
      });
    }
  });

  test("a 500 without JSON is a refusal; a 502, a broken success and no answer are unreachable", async () => {
    const refused = setup(() => Promise.resolve(reply(500, "oops")));
    expect(await refused.client.editCard("alpha", "task-0001", { revision: 2 })).toMatchObject({
      kind: "refused",
      status: 500,
    });
    for (const answer of [
      () => Promise.resolve(reply(502, "gateway")),
      () => Promise.resolve(reply(200, { title: "x" })),
      () => new Promise<Response>(() => undefined),
    ]) {
      const { client } = setup(answer);
      const pending = client.editCard("alpha", "task-0001", { revision: 2 });
      await vi.advanceTimersByTimeAsync(10_000);
      expect(await pending).toEqual({ ok: false, kind: "unreachable" });
    }
  });
});

describe("reading a workflow", () => {
  const workflow = {
    start: "drafted",
    lanes: [{ slug: "drafted", name: "Drafted", kind: "queue", display: "column" }],
    transitions: [],
    actors: { owner: ["owner"], dispatcher: [] },
  };

  test("a GET of the board's workflow, parsed", async () => {
    const { client, calls } = setup(() => Promise.resolve(reply(200, workflow)));
    const result = await client.getWorkflow("docs");
    expect(calls[0]?.path).toBe("/api/v1/boards/docs/workflow");
    expect(calls[0]?.init.method).toBe("GET");
    expect(calls[0]?.init.body).toBeUndefined();
    expect(result).toEqual({
      ok: true,
      value: {
        start: "drafted",
        lanes: [{ slug: "drafted", name: "Drafted", kind: "queue", display: "column" }],
        transitions: [],
        actors: { owner: ["owner"], dispatcher: [] },
      },
    });
  });

  test("a 200 whose body is not a workflow is unreachable", async () => {
    const text = setup(() => Promise.resolve(reply(200, "not json")));
    expect(await text.client.getWorkflow("docs")).toEqual({ ok: false, kind: "unreachable" });
    const wrong = setup(() => Promise.resolve(reply(200, { lanes: 1 })));
    expect(await wrong.client.getWorkflow("docs")).toEqual({ ok: false, kind: "unreachable" });
  });

  test("a 500 with an error is a refusal with its text and status", async () => {
    const { client } = setup(() => Promise.resolve(reply(500, { error: "store failed" })));
    expect(await client.getWorkflow("docs")).toEqual({
      ok: false,
      kind: "refused",
      status: 500,
      error: "store failed",
    });
  });

  test("a 502 is unreachable and a 403 is the wrong address, with its status", async () => {
    const gateway = setup(() => Promise.resolve(reply(502, "Bad gateway")));
    expect(await gateway.client.getWorkflow("docs")).toEqual({ ok: false, kind: "unreachable" });
    const forbidden = setup(() => Promise.resolve(reply(403, { error: "origin" })));
    expect(await forbidden.client.getWorkflow("docs")).toEqual({
      ok: false,
      kind: "address",
      status: 403,
      error: "origin",
    });
  });
});

describe("the lanes of cards", () => {
  test("a card in a lane named by any slug is accepted, one with another lane is malformed", async () => {
    const drafted = { ...card, lane: "drafted" };
    const capital = { ...card, id: "task-0002", lane: "Drafted" };
    const { client } = setup(() => Promise.resolve(reply(200, { cards: [drafted, capital] })));
    expect(await client.listCards("docs")).toEqual({ ok: true, value: [drafted] });
  });

  test("a card without previous_lane is read with null, and a present one is kept", async () => {
    const bare: Record<string, unknown> = { ...card };
    delete bare["previous_lane"];
    const { client } = setup(() =>
      Promise.resolve(
        reply(200, { cards: [bare, { ...card, id: "task-0002", previous_lane: "inbox" }] }),
      ),
    );
    const result = await client.listCards("alpha");
    expect(result.ok ? result.value.map((item) => item.previous_lane) : []).toEqual([
      null,
      "inbox",
    ]);
  });

  test("a card whose previous_lane is not a slug or null is malformed", async () => {
    const { client } = setup(() =>
      Promise.resolve(reply(200, { cards: [{ ...card, previous_lane: 3 }, card] })),
    );
    expect(await client.listCards("alpha")).toEqual({ ok: true, value: [card] });
  });

  test("a move to a lane named by a string is sent as given", async () => {
    const { client, calls } = setup(() => Promise.resolve(reply(200, card)));
    await client.moveCard("docs", "task-0001", "open-for-comment");
    expect(JSON.parse(calls[0]?.init.body as string)).toEqual({
      lane: "open-for-comment",
      actor: "owner",
    });
  });
});

describe("the overview", () => {
  const entry = (overrides: Record<string, unknown> = {}) => ({
    card: { ...card, lane: "approve" },
    board_name: "Alpha",
    lane_name: "Approve",
    lane_entered: "2026-01-01T00:00:00Z",
    reasons: [],
    ...overrides,
  });
  const answer = (groups: unknown[]) => ({
    at: "2026-01-02T00:00:00Z",
    last_event: "0000000042",
    groups,
  });
  const five = () => [
    { group: "waiting-on-me", count: 1, entries: [entry()] },
    { group: "agents-working", count: 0, entries: [] },
    { group: "waiting-outside", count: 0, entries: [] },
    { group: "stuck", count: 0, entries: [] },
    { group: "recently-done", count: 0, entries: [] },
  ];

  test("a well-formed answer is an overview, read with a plain GET and no query", async () => {
    expect(isOverview(answer(five()))).toBe(true);
    const { client, calls } = setup(() => Promise.resolve(reply(200, answer(five()))));
    const result = await client.getOverview();
    expect(calls[0]?.path).toBe("/api/v1/overview");
    expect(calls[0]?.init.method).toBe("GET");
    expect(calls[0]?.init.body).toBeUndefined();
    expect(result.ok && result.value.groups.map((group) => group.group)).toEqual([
      "waiting-on-me",
      "agents-working",
      "waiting-outside",
      "stuck",
      "recently-done",
    ]);
    expect(result.ok && result.value.groups[0]?.entries[0]?.card.id).toBe("task-0001");
  });

  test("a null last_event is allowed", () => {
    expect(isOverview({ ...answer(five()), last_event: null })).toBe(true);
  });

  test.each([
    ["the board list", { boards: [] }],
    ["an unknown group id", answer([{ group: "later", count: 0, entries: [] }])],
    ["a group named twice", answer([...five(), { group: "stuck", count: 0, entries: [] }])],
    [
      "an entry without card",
      answer([{ group: "stuck", count: 1, entries: [{ ...entry(), card: undefined }] }]),
    ],
    [
      "a malformed card",
      answer([{ group: "stuck", count: 1, entries: [entry({ card: { id: "x" } })] }]),
    ],
    ["a count that is not whole", answer([{ group: "stuck", count: 1.5, entries: [] }])],
    ["a last_event that is a number", { ...answer(five()), last_event: 3 }],
  ])("%s is not an overview", (_name, value) => {
    expect(isOverview(value)).toBe(false);
  });

  test("a success that is not an overview is an unreachable server", async () => {
    const { client } = setup(() => Promise.resolve(reply(200, { boards: [] })));
    expect(await client.getOverview()).toEqual({ ok: false, kind: "unreachable" });
  });

  test("a reason this page does not know is left out", () => {
    const read = readOverview(
      answer([{ group: "stuck", count: 1, entries: [entry({ reasons: ["later", "lane-aged"] })] }]),
    );
    expect(read?.groups[0]?.entries[0]?.reasons).toEqual(["lane-aged"]);
  });
});

describe("a card's run", () => {
  const run = {
    id: "r1",
    state: "running",
    runner: "planner",
    claimed_by: "dispatcher",
    claimed: "2026-01-01T00:00:00Z",
    started: "2026-01-01T00:01:00Z",
    ended: null,
  };
  const listed = async (value: unknown) => {
    const { client } = setup(() => Promise.resolve(reply(200, { cards: [value] })));
    const result = await client.listCards("alpha");
    return result.ok ? result.value[0] : undefined;
  };

  test("is kept with exactly its seven keys", async () => {
    const read = await listed({ ...card, run: { ...run, extra: 1 } });
    expect(read?.run).toEqual(run);
  });

  test("absent stays absent, and null stays null", async () => {
    expect(await listed(card)).not.toHaveProperty("run");
    expect((await listed({ ...card, run: null }))?.run).toBeNull();
  });

  test("a malformed run, or one in an unknown state, counts as no run", async () => {
    expect((await listed({ ...card, run: { ...run, claimed: 3 } }))?.run).toBeNull();
    expect((await listed({ ...card, run: { ...run, state: "paused" } }))?.run).toBeNull();
  });
});

describe("a card's ETA fields", () => {
  const listed = async (value: unknown) => {
    const { client } = setup(() => Promise.resolve(reply(200, { cards: [value] })));
    const result = await client.listCards("alpha");
    return result.ok ? result.value[0] : undefined;
  };

  test("keeps valid ETA fields and nulls, while absent keys stay absent", async () => {
    const plain = await listed(card);
    expect(plain).not.toHaveProperty("eta");
    expect(plain).not.toHaveProperty("eta_status");

    const withEta = await listed({
      ...card,
      eta: "2026-11-29T14:35:00Z",
      eta_status: "on-track",
      eta_note: "Step 140",
      eta_updated: "2026-11-29T14:30:00Z",
    });
    expect(withEta?.eta).toBe("2026-11-29T14:35:00Z");
    expect(withEta?.eta_status).toBe("on-track");
    expect(withEta?.eta_note).toBe("Step 140");
    expect(withEta?.eta_updated).toBe("2026-11-29T14:30:00Z");

    const cleared = await listed({
      ...card,
      eta: null,
      eta_status: null,
      eta_note: null,
      eta_updated: null,
    });
    expect(cleared?.eta).toBeNull();
    expect(cleared?.eta_status).toBeNull();
  });

  test("sanitizes malformed ETA status or non-string fields to null", async () => {
    const bad = await listed({
      ...card,
      eta: 12345,
      eta_status: "bogus",
      eta_note: ["not", "string"],
      eta_updated: false,
    });
    expect(bad?.eta).toBeNull();
    expect(bad?.eta_status).toBeNull();
    expect(bad?.eta_note).toBeNull();
    expect(bad?.eta_updated).toBeNull();
  });
});

describe("listing a card's runs", () => {
  const fullRun = {
    id: "r2",
    board: "alpha",
    card: "task-0001",
    lane: "implement",
    lane_revision: 3,
    state: "done",
    skill: "implement-change",
    runner: "coder-1",
    claimed_by: "dispatcher",
    reporter: "coder-1",
    claimed: "2026-01-01T00:00:00Z",
    started: "2026-01-01T00:00:10Z",
    ended: "2026-01-01T00:02:10Z",
    end_reason: "reported",
    ended_by: "coder-1",
    cost_usd: 0.42,
    question: null,
    note: "All tests pass.",
  };

  test("GETs the runs route and parses full run records", async () => {
    const { client, calls } = setup(() => Promise.resolve(reply(200, { runs: [fullRun] })));
    const result = await client.listRuns("alpha", "task-0001");
    expect(calls[0]?.path).toBe("/api/v1/boards/alpha/cards/task-0001/runs");
    expect(calls[0]?.init.method).toBe("GET");
    expect(result).toEqual({ ok: true, value: [fullRun] });
  });

  test("rejects malformed run payloads as unreachable and 404 as refused", async () => {
    const badState = setup(() =>
      Promise.resolve(reply(200, { runs: [{ ...fullRun, state: "bogus" }] })),
    );
    expect(await badState.client.listRuns("alpha", "task-0001")).toEqual({
      ok: false,
      kind: "unreachable",
    });
    const missing = setup(() => Promise.resolve(reply(404, { error: "card not found" })));
    expect(await missing.client.listRuns("alpha", "task-0001")).toEqual({
      ok: false,
      kind: "refused",
      status: 404,
      error: "card not found",
    });
  });
});
