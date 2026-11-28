import { expect, test } from "vitest";
import snapshot from "./openapi.snapshot.json";
import type { JsonType } from "./types";
import {
  boardCreateFields,
  boardFields,
  boardCreateRequired,
  boardCreateUnused,
  cardCreateFields,
  cardCreatedFields,
  cardFields,
  cardCreateRequired,
  cardCreateUnused,
  cardMoveFields,
  cardMoveRequired,
  cardMoveUnused,
} from "./types";

interface Schema {
  type?: string;
  anyOf?: Schema[];
  properties?: Record<string, Schema>;
  required?: string[];
  additionalProperties?: boolean;
  $ref?: string;
}
interface Operation {
  requestBody?: { content: Record<string, { schema: Schema }> };
  responses: Record<string, { content?: Record<string, { schema: Schema }> }>;
}
const paths = (snapshot as unknown as { paths: Record<string, Record<string, Operation>> }).paths;

function operation(path: string, method: string): Operation {
  const found = paths[path]?.[method];
  if (found === undefined) throw new Error(`${method} ${path} is not in the snapshot`);
  return found;
}

function jsonTypes(schema: Schema): JsonType[] {
  if (schema.anyOf !== undefined) return schema.anyOf.flatMap(jsonTypes);
  return schema.type === undefined ? [] : [schema.type as JsonType];
}

function bodySchema(path: string, method: string): Schema {
  const content = operation(path, method).requestBody?.content["application/json"];
  if (content === undefined) throw new Error(`no JSON request body for ${method} ${path}`);
  return content.schema;
}

function checkBody(
  schema: Schema,
  fields: Record<string, readonly JsonType[]>,
  required: readonly string[],
  unused: readonly string[] = [],
) {
  const properties = schema.properties ?? {};
  // Every key the app sends exists in the schema, with the same JSON types.
  for (const [key, types] of Object.entries(fields)) {
    const declared = properties[key];
    expect(declared, `${key} in the server's schema`).toBeDefined();
    expect(jsonTypes(declared as Schema).sort(), `JSON types of ${key}`).toEqual([...types].sort());
  }
  // The server accepts nothing else but the keys this app knowingly leaves unused.
  expect(Object.keys(properties).sort()).toEqual([...Object.keys(fields), ...unused].sort());
  // `actor` is required by a server with identity off and optional with identity on (the
  // token's actor stands in); this app always sends it, so either form fits.
  const declared = (schema.required ?? []).filter((key) => key !== "actor");
  expect(declared.sort()).toEqual(required.filter((key) => key !== "actor").sort());
  expect(Object.keys(fields)).toContain("actor");
  expect(schema.additionalProperties).toBe(false);
}

/** The schema as a server with identity on describes it: `actor` is not required. */
function withOptionalActor(schema: Schema): Schema {
  return { ...schema, required: (schema.required ?? []).filter((key) => key !== "actor") };
}

test("the five JSON endpoints and the stream are in the snapshot", () => {
  expect(Object.keys(operation("/api/v1/boards", "get").responses)).toContain("200");
  expect(operation("/api/v1/boards", "post").responses).toHaveProperty("201");
  expect(operation("/api/v1/boards/{board}/cards", "get").responses).toHaveProperty("200");
  expect(operation("/api/v1/boards/{board}/cards", "post").responses).toHaveProperty("201");
  expect(operation("/api/v1/boards/{board}/cards/{card_id}/move", "post").responses).toHaveProperty(
    "200",
  );
  expect(operation("/api/v1/events/stream", "get").responses).toHaveProperty("200");
});

test("the board create body matches", () => {
  checkBody(
    bodySchema("/api/v1/boards", "post"),
    boardCreateFields,
    boardCreateRequired,
    boardCreateUnused,
  );
});

test("the write bodies also match a server with identity on, where actor is optional", () => {
  const create = bodySchema("/api/v1/boards", "post");
  expect(create.required).toContain("actor"); // the saved document is of identity off
  checkBody(withOptionalActor(create), boardCreateFields, boardCreateRequired, boardCreateUnused);
  checkBody(
    withOptionalActor(bodySchema("/api/v1/boards/{board}/cards", "post")),
    cardCreateFields,
    cardCreateRequired,
    cardCreateUnused,
  );
  checkBody(
    withOptionalActor(bodySchema("/api/v1/boards/{board}/cards/{card_id}/move", "post")),
    cardMoveFields,
    cardMoveRequired,
    cardMoveUnused,
  );
});

test("the card create body matches", () => {
  checkBody(
    bodySchema("/api/v1/boards/{board}/cards", "post"),
    cardCreateFields,
    cardCreateRequired,
    cardCreateUnused,
  );
});

test("the move body matches; the lane is any string, since each board has its own lanes", () => {
  const schema = bodySchema("/api/v1/boards/{board}/cards/{card_id}/move", "post");
  checkBody(schema, cardMoveFields, cardMoveRequired, cardMoveUnused);
  expect(schema.properties?.["lane"]).toEqual({ title: "Lane", type: "string" });
});

test("response schemas are objects; the server declares no response properties to compare", () => {
  const answers: [string, string, string][] = [
    ["/api/v1/boards", "get", "200"],
    ["/api/v1/boards", "post", "201"],
    ["/api/v1/boards/{board}/cards", "get", "200"],
    ["/api/v1/boards/{board}/cards", "post", "201"],
    ["/api/v1/boards/{board}/cards/{card_id}/move", "post", "200"],
  ];
  for (const [path, method, status] of answers) {
    const schema = operation(path, method).responses[status]?.content?.["application/json"]?.schema;
    expect(schema?.type, `${method} ${path} ${status}`).toBe("object");
    // If the server starts describing its answers, this test must start comparing them.
    expect(schema?.properties, `${method} ${path} ${status} properties`).toBeUndefined();
  }
});

// The server's OpenAPI document does not describe its answers, so these two are real answers
// captured from the server (the same fixtures the client's shape check is written against).
const realCard = {
  id: "task-0001",
  board: "demo",
  title: "A",
  lane: "propose",
  type: "duty:x",
  goal: "g",
  impact: 2,
  urgency: 3,
  source: "chat",
  repo: "a/b",
  change: null,
  depends_on: [],
  ai_budget_usd: null,
  external_ref: null,
  revision: 2,
  created: "2026-11-28T02:44:09Z",
  updated: "2026-11-28T02:44:09Z",
};
const realBoard = { key: "demo", name: "Demo", created: "2026-11-28T02:44:09Z" };

test("a real card has exactly the keys and JSON types of Card; a created card adds body", () => {
  expect(Object.keys(realCard).sort()).toEqual(Object.keys(cardFields).sort());
  for (const [key, types] of Object.entries(cardFields)) {
    const value = (realCard as Record<string, unknown>)[key];
    const actual = value === null ? "null" : Array.isArray(value) ? "array" : typeof value;
    const accepted = types.map((type) => (type === "integer" ? "number" : type));
    expect(accepted, key).toContain(actual);
  }
  expect(Object.keys(cardCreatedFields).sort()).toEqual([...Object.keys(realCard), "body"].sort());
});

test("a real board has exactly the keys of Board", () => {
  expect(Object.keys(realBoard).sort()).toEqual(Object.keys(boardFields).sort());
});
