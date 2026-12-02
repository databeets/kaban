import { beforeEach, describe, expect, test } from "vitest";
import { madeUpToken } from "../test/tokens";
import { accessTokenRefused, createClient, requestHeaders } from "./client";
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
const board = { key: "alpha", name: "Alpha", created: "2026-01-01T00:00:00Z" };
const REFUSAL = {
  error: "a valid access token is needed for changes: send Authorization: Bearer <token>",
};

function reply(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function setup(token: string | null, answer: (path: string, init: RequestInit) => Response) {
  const calls: { path: string; init: RequestInit }[] = [];
  const fetchStub = (path: string, init: RequestInit) => {
    calls.push({ path, init });
    return Promise.resolve(answer(path, init));
  };
  return { client: createClient(fetchStub, 10_000, () => token), calls };
}

function authorization(init: RequestInit): string | undefined {
  return (init.headers as Record<string, string> | undefined)?.["Authorization"];
}

function answerAll(path: string, init: RequestInit): Response {
  if (init.method === "GET") {
    if (path === "/api/v1/boards") return reply(200, { boards: [board] });
    return reply(200, { cards: [card] });
  }
  if (path === "/api/v1/boards") return reply(201, board);
  if (path.endsWith("/move")) return reply(200, card);
  return reply(201, { ...card, body: "" });
}

let token: string;
beforeEach(() => {
  token = madeUpToken();
});

describe("with a token held", () => {
  test("a move, a create and a board create carry it", async () => {
    const { client, calls } = setup(token, answerAll);
    expect((await client.moveCard("alpha", "task-0001", "propose")).ok).toBe(true);
    expect((await client.createCard("alpha", { title: "A" })).ok).toBe(true);
    expect((await client.createBoard("beta", "Beta")).ok).toBe(true);
    expect(calls.map((call) => [call.init.method, authorization(call.init)])).toEqual([
      ["POST", `Bearer ${token}`],
      ["POST", `Bearer ${token}`],
      ["POST", `Bearer ${token}`],
    ]);
  });

  test("the panel's edit (PATCH) carries it, and its card read does not", async () => {
    const { client, calls } = setup(token, (_path, init) =>
      reply(200, { ...card, body: "", revision: init.method === "PATCH" ? 3 : 2 }),
    );
    expect((await client.getCard("alpha", "task-0001")).ok).toBe(true);
    expect((await client.editCard("alpha", "task-0001", { revision: 2, goal: "g" })).ok).toBe(true);
    expect(calls.map((call) => [call.init.method, authorization(call.init)])).toEqual([
      ["GET", undefined],
      ["PATCH", `Bearer ${token}`],
    ]);
  });

  test("a 401 on the edit says that a token was sent, not a conflict", async () => {
    const { client } = setup(token, () => reply(401, REFUSAL));
    const result = await client.editCard("alpha", "task-0001", { revision: 2, goal: "g" });
    expect(!result.ok && accessTokenRefused(result)).toEqual({ hadToken: true });
  });

  test("a PUT would carry it too", () => {
    expect(requestHeaders("PATCH", true, token)).toEqual({
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
    });
    expect(requestHeaders("PUT", true, token)["Authorization"]).toBe(`Bearer ${token}`);
  });

  test("the workflow read carries none", async () => {
    const { client, calls } = setup(token, () => reply(200, { start: "inbox" }));
    await client.getWorkflow("alpha");
    expect(calls).toHaveLength(1);
    expect(calls[0]?.init.method).toBe("GET");
    expect(authorization(calls[0]?.init ?? {})).toBeUndefined();
  });

  test("the board and card-list reads carry none", async () => {
    const { client, calls } = setup(token, answerAll);
    expect((await client.listBoards()).ok).toBe(true);
    expect((await client.listCards("alpha")).ok).toBe(true);
    expect(calls).toHaveLength(2);
    for (const call of calls) {
      expect(call.init.method).toBe("GET");
      expect(call.init.headers).toBeUndefined();
    }
    expect(requestHeaders("GET", false, token)).toEqual({});
  });

  test("the bodies keep their actor", async () => {
    const { client, calls } = setup(token, answerAll);
    await client.moveCard("alpha", "task-0001", "propose");
    const sent = calls[0]?.init.body;
    expect(typeof sent).toBe("string");
    expect(JSON.parse(sent as string)).toEqual({ lane: "propose", actor: "owner" });
  });

  test("a 401 on a write says that a token was sent, and keeps the server's text", async () => {
    const { client } = setup(token, () => reply(401, REFUSAL));
    const result = await client.moveCard("alpha", "task-0001", "propose");
    expect(result).toEqual({
      ok: false,
      kind: "refused",
      status: 401,
      error: REFUSAL.error,
      accessToken: { hadToken: true },
    });
    if (!result.ok) expect(accessTokenRefused(result)).toEqual({ hadToken: true });
    expect(JSON.stringify(result)).not.toContain(token.slice(6));
  });
});

describe("without a token", () => {
  test("no write carries the header, and the requests are as before", async () => {
    const { client, calls } = setup(null, answerAll);
    await client.moveCard("alpha", "task-0001", "propose");
    await client.createBoard("beta", "Beta");
    for (const call of calls) {
      expect(call.init.headers).toEqual({ "Content-Type": "application/json" });
    }
  });

  test("a 401 on a write says that no token was sent", async () => {
    const { client } = setup(null, () => reply(401, REFUSAL));
    const result = await client.createCard("alpha", { title: "A" });
    expect(!result.ok && accessTokenRefused(result)).toEqual({ hadToken: false });
  });

  test("other refusals carry no access token part", async () => {
    const { client } = setup(null, () => reply(404, { error: "board not found" }));
    const result = await client.createCard("alpha", { title: "A" });
    expect(result).toEqual({ ok: false, kind: "refused", status: 404, error: "board not found" });
    expect(!result.ok && accessTokenRefused(result)).toBeNull();
  });

  test("the token is read at each write, so a saved one is used at once", async () => {
    let held: string | null = null;
    const calls: RequestInit[] = [];
    const client = createClient(
      (_path, init) => {
        calls.push(init);
        return Promise.resolve(reply(200, card));
      },
      10_000,
      () => held,
    );
    await client.moveCard("alpha", "task-0001", "propose");
    held = token;
    await client.moveCard("alpha", "task-0001", "propose");
    expect(calls.map(authorization)).toEqual([undefined, `Bearer ${token}`]);
  });
});
