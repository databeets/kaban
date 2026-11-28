import { expect, test } from "vitest";
import identitySnapshot from "./openapi.identity.snapshot.json";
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
  cardEditFields,
  cardEditRequired,
  cardMoveFields,
  cardMoveRequired,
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
  /** A server with identity on: `actor` may also be null there (null means left out). */
  identityOn = false,
) {
  const properties = schema.properties ?? {};
  // Every key the app sends exists in the schema, with the same JSON types.
  for (const [key, sentTypes] of Object.entries(fields)) {
    const types = identityOn && key === "actor" ? [...sentTypes, "null"] : sentTypes;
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

test("the six JSON endpoints and the stream are in the snapshot", () => {
  expect(Object.keys(operation("/api/v1/boards", "get").responses)).toContain("200");
  expect(operation("/api/v1/boards", "post").responses).toHaveProperty("201");
  expect(operation("/api/v1/boards/{board}/cards", "get").responses).toHaveProperty("200");
  expect(operation("/api/v1/boards/{board}/cards", "post").responses).toHaveProperty("201");
  expect(operation("/api/v1/boards/{board}/cards/{card_id}/move", "post").responses).toHaveProperty(
    "200",
  );
  expect(operation("/api/v1/boards/{board}/cards/{card_id}", "get").responses).toHaveProperty(
    "200",
  );
  expect(operation("/api/v1/boards/{board}/cards/{card_id}", "patch").responses).toHaveProperty(
    "200",
  );
  expect(operation("/api/v1/events/stream", "get").responses).toHaveProperty("200");
});

test("the card edit body matches, with revision and actor required", () => {
  const schema = bodySchema("/api/v1/boards/{board}/cards/{card_id}", "patch");
  checkBody(schema, cardEditFields, cardEditRequired);
  expect(schema.properties?.["revision"]?.type).toBe("integer");
});

test("the board create body matches", () => {
  checkBody(
    bodySchema("/api/v1/boards", "post"),
    boardCreateFields,
    boardCreateRequired,
    boardCreateUnused,
  );
});

// The same bodies against a server with identity on (KABAN_TOKENS_FILE set), saved by
// `npm run api:snapshot openapi.identity.snapshot.json`: `actor` is optional there, and this app
// still sends it.
interface IdentityOperation extends Operation {
  security?: Record<string, string[]>[];
}
const identityPaths = (
  identitySnapshot as unknown as { paths: Record<string, Record<string, IdentityOperation>> }
).paths;

function identityOperation(path: string, method: string): IdentityOperation {
  const found = identityPaths[path]?.[method];
  if (found === undefined) throw new Error(`${method} ${path} is not in the identity snapshot`);
  return found;
}

function identityBody(path: string, method: string): Schema {
  const content = identityOperation(path, method).requestBody?.content["application/json"];
  if (content === undefined) throw new Error(`no JSON request body for ${method} ${path}`);
  return content.schema;
}

const WRITES: [string, string][] = [
  ["/api/v1/boards", "post"],
  ["/api/v1/boards/{board}/cards", "post"],
  ["/api/v1/boards/{board}/cards/{card_id}/move", "post"],
  ["/api/v1/boards/{board}/cards/{card_id}", "patch"],
];

test("the write bodies match a server with identity on, where actor is optional", () => {
  checkBody(
    identityBody("/api/v1/boards", "post"),
    boardCreateFields,
    boardCreateRequired,
    boardCreateUnused,
    true,
  );
  checkBody(
    identityBody("/api/v1/boards/{board}/cards", "post"),
    cardCreateFields,
    cardCreateRequired,
    cardCreateUnused,
    true,
  );
  checkBody(
    identityBody("/api/v1/boards/{board}/cards/{card_id}/move", "post"),
    cardMoveFields,
    cardMoveRequired,
    [],
    true,
  );
  checkBody(
    identityBody("/api/v1/boards/{board}/cards/{card_id}", "patch"),
    cardEditFields,
    cardEditRequired,
    [],
    true,
  );
  for (const [path, method] of WRITES) {
    expect(identityBody(path, method).required ?? [], `${method} ${path}`).not.toContain("actor");
    expect(bodySchema(path, method).required, `${method} ${path}`).toContain("actor");
  }
});

test("with identity on, every write the app makes declares the token and its refusals", () => {
  for (const [path, method] of WRITES) {
    const found = identityOperation(path, method);
    expect(found.security, `${method} ${path}`).toEqual([{ bearer: [] }]);
    expect(Object.keys(found.responses)).toEqual(expect.arrayContaining(["401", "403", "503"]));
  }
  for (const [path, method] of [
    ["/api/v1/boards", "get"],
    ["/api/v1/boards/{board}/cards", "get"],
    ["/api/v1/boards/{board}/cards/{card_id}", "get"],
  ] as const) {
    expect(identityOperation(path, method).security, `${method} ${path}`).toBeUndefined();
  }
});

test("the card create body matches", () => {
  checkBody(
    bodySchema("/api/v1/boards/{board}/cards", "post"),
    cardCreateFields,
    cardCreateRequired,
    cardCreateUnused,
  );
});

test("the move body matches, with the optional revision; the lane is any string", () => {
  // Since board workflows each board names its own lanes, so the schema lists none.
  const schema = bodySchema("/api/v1/boards/{board}/cards/{card_id}/move", "post");
  checkBody(schema, cardMoveFields, cardMoveRequired);
  expect(schema.required).not.toContain("revision");
  expect(jsonTypes(schema.properties?.["revision"] as Schema).sort()).toEqual(["integer", "null"]);
  expect(schema.properties?.["lane"]).toEqual({ title: "Lane", type: "string" });
});

test("response schemas are objects; the server declares no response properties to compare", () => {
  const answers: [string, string, string][] = [
    ["/api/v1/boards", "get", "200"],
    ["/api/v1/boards", "post", "201"],
    ["/api/v1/boards/{board}/cards", "get", "200"],
    ["/api/v1/boards/{board}/cards", "post", "201"],
    ["/api/v1/boards/{board}/cards/{card_id}/move", "post", "200"],
    ["/api/v1/boards/{board}/cards/{card_id}", "get", "200"],
    ["/api/v1/boards/{board}/cards/{card_id}", "patch", "200"],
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
// What a server with the read-and-edit change adds: `lane_revision` on every card.
const realCardWithLaneRevision = { ...realCard, lane_revision: 2 };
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

test("lane_revision is the one optional key of a card, an integer when present", () => {
  expect(Object.keys(realCardWithLaneRevision).sort()).toEqual(
    [...Object.keys(cardFields), "lane_revision"].sort(),
  );
  expect(Number.isInteger(realCardWithLaneRevision.lane_revision)).toBe(true);
});

test("a real board has exactly the keys of Board", () => {
  expect(Object.keys(realBoard).sort()).toEqual(Object.keys(boardFields).sort());
});
