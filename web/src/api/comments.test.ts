// The comment calls of the client and the comment keys of a card (task 5.1).
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import identitySnapshot from "./openapi.identity.snapshot.json";
import snapshot from "./openapi.snapshot.json";
import { createClient } from "./client";
import { commentAddFields, commentAddRequired, commentFields } from "./types";

const card = {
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
  lane_revision: 2,
  previous_lane: "inbox",
  created: "2026-01-01T00:00:00Z",
  updated: "2026-01-01T00:00:00Z",
};
const comment = {
  id: "c1",
  kind: "question",
  answers: null,
  author: "agent:writer",
  created: "2026-01-02T03:04:05Z",
  text: "Which store?",
};

function reply(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function setup(answer: () => Promise<Response>) {
  const calls: { path: string; init: RequestInit }[] = [];
  const client = createClient((path, init) => {
    calls.push({ path, init });
    return answer();
  });
  return { client, calls };
}

beforeEach(() => {
  vi.useFakeTimers();
});
afterEach(() => {
  vi.useRealTimers();
});

test("comments are read with one GET of the card's comments", async () => {
  const { client, calls } = setup(() =>
    Promise.resolve(reply(200, { comments: [comment, { ...comment, id: "c2", kind: "comment" }] })),
  );
  const result = await client.listComments("alpha", "task-0001");
  expect(result).toEqual({
    ok: true,
    value: [comment, { ...comment, id: "c2", kind: "comment" }],
  });
  expect(calls[0]?.path).toBe("/api/v1/boards/alpha/cards/task-0001/comments");
  expect(calls[0]?.init.method).toBe("GET");
  expect(calls[0]?.init.body).toBeUndefined();
});

test("a malformed comment list is no usable answer", async () => {
  for (const body of [
    { comments: "none" },
    { comments: [{ ...comment, text: 5 }] },
    { comments: [{ ...comment, kind: "note" }] },
    { comments: [{ ...comment, kind: "answer", answers: null }] },
  ]) {
    const { client } = setup(() => Promise.resolve(reply(200, body)));
    expect(await client.listComments("alpha", "task-0001")).toEqual({
      ok: false,
      kind: "unreachable",
    });
  }
});

test("a plain comment sends exactly the actor and the text", async () => {
  const added = { ...comment, kind: "comment", author: "owner", text: "Looks fine\nGo on" };
  const { client, calls } = setup(() => Promise.resolve(reply(201, added)));
  const result = await client.addComment("alpha", "task-0001", "Looks fine\nGo on");
  expect(result).toEqual({ ok: true, value: added });
  expect(calls[0]?.path).toBe("/api/v1/boards/alpha/cards/task-0001/comments");
  expect(calls[0]?.init.method).toBe("POST");
  expect(JSON.parse(calls[0]?.init.body as string)).toEqual({
    actor: "owner",
    text: "Looks fine\nGo on",
  });
});

test("an answer names its question and its kind", async () => {
  const added = { ...comment, id: "c2", kind: "answer", answers: "c1", author: "owner" };
  const { client, calls } = setup(() => Promise.resolve(reply(201, added)));
  await client.addComment("alpha", "task-0001", "Use files.", "c1");
  expect(JSON.parse(calls[0]?.init.body as string)).toEqual({
    actor: "owner",
    kind: "answer",
    answers: "c1",
    text: "Use files.",
  });
});

test("a refused comment carries the server's words", async () => {
  const { client } = setup(() =>
    Promise.resolve(reply(409, { error: "the card's comments are full" })),
  );
  expect(await client.addComment("alpha", "task-0001", "x")).toEqual({
    ok: false,
    kind: "refused",
    status: 409,
    error: "the card's comments are full",
  });
});

test("a comment that gets no answer within 10 seconds is unreachable", async () => {
  const { client } = setup(() => new Promise<Response>(() => undefined));
  const pending = client.addComment("alpha", "task-0001", "Hi");
  await vi.advanceTimersByTimeAsync(10_000);
  expect(await pending).toEqual({ ok: false, kind: "unreachable" });
});

test("a card without the comment keys is still a card, with no open question", async () => {
  const { client } = setup(() => Promise.resolve(reply(200, { cards: [card] })));
  const result = await client.listCards("alpha");
  expect(result.ok && result.value.length).toBe(1);
  expect(result.ok && result.value[0]?.open_questions).toBeUndefined();
});

test("a card's comment keys are read when they are well formed", async () => {
  const withKeys = { ...card, comment_count: 2, open_questions: ["c2"] };
  const broken = { ...card, id: "task-0002", comment_count: "2", open_questions: ["c2"] };
  const { client } = setup(() => Promise.resolve(reply(200, { cards: [withKeys, broken] })));
  const result = await client.listCards("alpha");
  if (!result.ok) throw new Error("the list was refused");
  expect(result.value[0]).toMatchObject({ comment_count: 2, open_questions: ["c2"] });
  expect(result.value[1]?.open_questions).toBeUndefined();
  expect(result.value[1]?.comment_count).toBeUndefined();
});

// The contract: the saved descriptions of the comment calls name the keys this app reads and sends.

interface Schema {
  type?: string;
  anyOf?: Schema[];
  properties?: Record<string, Schema>;
  required?: string[];
  additionalProperties?: boolean;
  $ref?: string;
}
interface Document {
  paths: Record<
    string,
    Record<
      string,
      {
        requestBody?: { content: Record<string, { schema: Schema }> };
        responses: Record<string, { content?: Record<string, { schema: Schema }> }>;
        security?: unknown;
      }
    >
  >;
  components: { schemas: Record<string, Schema> };
}
const PATH = "/api/v1/boards/{board}/cards/{card_id}/comments";

function resolve(document: Document, schema: Schema | undefined): Schema {
  const ref = schema?.$ref;
  if (ref === undefined) return schema ?? {};
  return document.components.schemas[ref.replace("#/components/schemas/", "")] ?? {};
}

function types(schema: Schema): string[] {
  if (schema.anyOf !== undefined) return schema.anyOf.flatMap(types);
  return schema.type === undefined ? [] : [schema.type];
}

for (const [name, document] of [
  ["identity off", snapshot as unknown as Document],
  ["identity on", identitySnapshot as unknown as Document],
] as const) {
  test(`the comment calls match the saved description (${name})`, () => {
    const item = document.paths[PATH];
    const listed = resolve(
      document,
      item?.["get"]?.responses["200"]?.content?.["application/json"]?.schema,
    );
    expect(Object.keys(listed.properties ?? {})).toEqual(["comments"]);
    const added = resolve(
      document,
      item?.["post"]?.responses["201"]?.content?.["application/json"]?.schema,
    );
    expect(Object.keys(added.properties ?? {}).sort()).toEqual(Object.keys(commentFields).sort());
    for (const [key, expected] of Object.entries(commentFields)) {
      expect(types(added.properties?.[key] ?? {}).sort(), key).toEqual([...expected].sort());
    }
    const body = resolve(
      document,
      item?.["post"]?.requestBody?.content["application/json"]?.schema,
    );
    expect(Object.keys(body.properties ?? {}).sort()).toEqual(Object.keys(commentAddFields).sort());
    expect(body.additionalProperties).toBe(false);
    const required = (body.required ?? []).filter((key) => key !== "actor").sort();
    expect(required).toEqual(commentAddRequired.filter((key) => key !== "actor"));
  });
}

test("with identity on, adding a comment declares the token and reading does not", () => {
  const item = (identitySnapshot as unknown as Document).paths[PATH];
  expect(item?.["post"]?.security).toEqual([{ bearer: [] }]);
  expect(item?.["get"]?.security).toBeUndefined();
  expect(Object.keys(item?.["post"]?.responses ?? {})).toEqual(
    expect.arrayContaining(["401", "403", "503"]),
  );
});
