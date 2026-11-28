import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { createClient } from "./client";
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
  revision: 2,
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
        cards: [card, { ...card, id: 'bad"]id' }, { ...card, id: "task-0002", lane: "nowhere" }],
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
