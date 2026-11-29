import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { madeUpToken } from "../test/tokens";
import { createClient, failureText } from "./client";

const board = { key: "beta", name: "Beta work", created: "2026-01-01T00:00:00Z" };
const ANSWER = { board, cards: 3, deleted_at: "2026-01-01T00:00:00Z" };

function reply(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function setup(answer: () => Promise<Response>, token: string | null = null, timeoutMs = 10_000) {
  const calls: { path: string; init: RequestInit }[] = [];
  const fetchStub = (path: string, init: RequestInit) => {
    calls.push({ path, init });
    return answer();
  };
  return { client: createClient(fetchStub, timeoutMs, () => token), calls };
}

beforeEach(() => {
  vi.useFakeTimers();
});
afterEach(() => {
  vi.useRealTimers();
});

test("the exact path and body, and the answer", async () => {
  const { client, calls } = setup(() => Promise.resolve(reply(200, ANSWER)));
  const result = await client.deleteBoard("beta");
  expect(result).toEqual({ ok: true, value: ANSWER });
  expect(calls).toHaveLength(1);
  expect(calls[0]?.path).toBe("/api/v1/boards/beta/delete");
  expect(calls[0]?.init.method).toBe("POST");
  expect(JSON.parse(calls[0]?.init.body as string)).toEqual({ actor: "owner", confirm: "beta" });
  const headers = calls[0]?.init.headers as Record<string, string>;
  expect(headers["Content-Type"]).toBe("application/json");
  expect(headers["Authorization"]).toBeUndefined();
});

test("an answer of the wrong shape counts as no answer", async () => {
  for (const body of [
    { ...ANSWER, cards: "3" },
    { ...ANSWER, cards: -1 },
    { board: { key: "beta" }, cards: 3, deleted_at: "2026-01-01T00:00:00Z" },
    { board, cards: 3 },
  ]) {
    const { client } = setup(() => Promise.resolve(reply(200, body)));
    expect(await client.deleteBoard("beta")).toEqual({ ok: false, kind: "unreachable" });
  }
});

test("refusals carry the server's words", async () => {
  const cases: [number, unknown, string][] = [
    [403, { error: "only an owner of board beta may delete it" }, "only an owner"],
    [409, { error: "agents on task-0002", cards: ["task-0002"] }, "task-0002"],
    [500, { error: "could not move the folder" }, "could not move the folder"],
    [500, "not json", "The server answered 500"],
  ];
  for (const [status, body, text] of cases) {
    const { client } = setup(() => Promise.resolve(reply(status, body)));
    const result = await client.deleteBoard("beta");
    expect(result.ok).toBe(false);
    if (result.ok) continue;
    expect(failureText(result)).toContain(text);
  }
});

test("no answer within the time limit", async () => {
  const { client } = setup(() => new Promise<Response>(() => undefined), null, 50);
  const pending = client.deleteBoard("beta");
  await vi.advanceTimersByTimeAsync(60);
  const result = await pending;
  expect(result).toEqual({ ok: false, kind: "unreachable" });
  if (!result.ok) expect(failureText(result)).toBe("Could not reach the Kaban server");
});

test("the saved token goes with the delete", async () => {
  const token = madeUpToken();
  const { client, calls } = setup(() => Promise.resolve(reply(200, ANSWER)), token);
  await client.deleteBoard("beta");
  const headers = calls[0]?.init.headers as Record<string, string>;
  expect(headers["Authorization"]).toBe(`Bearer ${token}`);
});

test("the key is one path segment", async () => {
  const { client, calls } = setup(() => Promise.resolve(reply(404, { error: "board not found" })));
  await client.deleteBoard("a/b");
  expect(calls[0]?.path).toBe("/api/v1/boards/a%2Fb/delete");
});
