import { describe, expect, test } from "vitest";
import identitySnapshot from "./openapi.identity.snapshot.json";
import snapshot from "./openapi.snapshot.json";
import type { JsonType } from "./types";
import {
  actorsFields,
  laneFields,
  laneUnused,
  transitionFields,
  workflowFields,
  workflowUnused,
} from "../workflow/types";
import {
  boardCreateFields,
  boardDeleteFields,
  boardDeleteRequired,
  boardDeletedFields,
  boardFields,
  boardRenameFields,
  boardRenameRequired,
  boardCreateRequired,
  boardCreateUnused,
  cardCreateFields,
  cardCreatedFields,
  cardFields,
  cardCreateRequired,
  cardCreateUnused,
  cardEditFields,
  cardEditRequired,
  cardEtaFields,
  cardMoveFields,
  cardMoveRequired,
  cardMoveUnused,
  cardRunFields,
  ETA_STATUSES,
  OVERVIEW_GROUPS,
  overviewEntryFields,
  overviewFields,
  overviewGroupFields,
  RUN_END_REASONS,
  RUN_STATES,
  runFields,
  STUCK_REASONS,
  unusedRoutes,
} from "./types";

interface Schema {
  type?: string;
  enum?: string[];
  $defs?: Record<string, Schema>;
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
  ["/api/v1/boards/{board}", "patch"],
  ["/api/v1/boards/{board}/cards", "post"],
  ["/api/v1/boards/{board}/cards/{card_id}/move", "post"],
  ["/api/v1/boards/{board}/cards/{card_id}", "patch"],
  ["/api/v1/boards/{board}/delete", "post"],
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
    identityBody("/api/v1/boards/{board}", "patch"),
    boardRenameFields,
    boardRenameRequired,
    [],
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
    cardMoveUnused,
    true,
  );
  checkBody(
    identityBody("/api/v1/boards/{board}/cards/{card_id}", "patch"),
    cardEditFields,
    cardEditRequired,
    [],
    true,
  );
  checkBody(
    identityBody("/api/v1/boards/{board}/delete", "post"),
    boardDeleteFields,
    boardDeleteRequired,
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
    ["/api/v1/boards/{board}/cards/{card_id}/runs", "get"],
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

test("the move body matches, with a string lane and the optional revision", () => {
  const schema = bodySchema("/api/v1/boards/{board}/cards/{card_id}/move", "post");
  checkBody(schema, cardMoveFields, cardMoveRequired, cardMoveUnused);
  expect(schema.required).not.toContain("revision");
  expect(jsonTypes(schema.properties?.["revision"] as Schema).sort()).toEqual(["integer", "null"]);
  const lane = schema.properties?.["lane"] as Schema;
  expect(lane.type).toBe("string");
  expect(lane.enum).toBeUndefined();
});

test("the workflow can be read and replaced", () => {
  const read = operation("/api/v1/boards/{board}/workflow", "get");
  expect(read.responses).toHaveProperty("200");
  expect(operation("/api/v1/boards/{board}/workflow", "put").responses).toHaveProperty("200");
});

describe("the workflow's schemas name the keys the page's types read", () => {
  const body = bodySchema("/api/v1/boards/{board}/workflow", "put");
  const workflow = body.properties?.["workflow"] as Schema;
  const defs = body.$defs ?? {};
  const keysOf = (schema: Schema | undefined) => Object.keys(schema?.properties ?? {}).sort();

  test("the workflow itself, with outcomes read and ignored", () => {
    expect(keysOf(workflow)).toEqual([...Object.keys(workflowFields), ...workflowUnused].sort());
  });

  test("lanes, with skill, runner, and skills_by_type", () => {
    expect(keysOf(defs["LaneIn"])).toEqual([...Object.keys(laneFields), ...laneUnused].sort());
  });

  test("transitions", () => {
    expect(keysOf(defs["TransitionIn"])).toEqual(Object.keys(transitionFields).sort());
  });

  test("actors", () => {
    expect(keysOf(defs["ActorsIn"])).toEqual(Object.keys(actorsFields).sort());
  });

  test("the answer's schemas name the same keys", () => {
    const schemas = (snapshot as unknown as { components: { schemas: Record<string, Schema> } })
      .components.schemas;
    expect(keysOf(schemas["WorkflowOut"])).toEqual(
      [...Object.keys(workflowFields), ...workflowUnused].sort(),
    );
    expect(keysOf(schemas["LaneOutcomesOut"])).toEqual(["done", "failed", "needs-input"]);
    expect(keysOf(defs["LaneOutcomesIn"])).toEqual(["done", "failed", "needs-input"]);
    expect(keysOf(schemas["LaneOut"])).toEqual([...Object.keys(laneFields), ...laneUnused].sort());
    expect(keysOf(schemas["SkillRouteOut"])).toEqual(["runner", "skill"]);
    expect(keysOf(schemas["TransitionOut"])).toEqual(Object.keys(transitionFields).sort());
    expect(keysOf(schemas["ActorsOut"])).toEqual(Object.keys(actorsFields).sort());
  });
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
// What a server with the workflow change adds: `previous_lane` on every card.
const realCardWithPreviousLane = { ...realCard, previous_lane: "inbox" };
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

test("previous_lane is an optional key of a card, a lane slug or null when present", () => {
  expect(Object.keys(realCardWithPreviousLane).sort()).toEqual(
    [...Object.keys(cardFields), "previous_lane"].sort(),
  );
});

test("a real board has exactly the keys of Board", () => {
  expect(Object.keys(realBoard).sort()).toEqual(Object.keys(boardFields).sort());
});

// What a server with runs adds: `run` on every card, the run of its current visit, or null.
const realCardWithRun = {
  ...realCard,
  run: {
    id: "r1",
    state: "claimed",
    runner: null,
    claimed_by: "dispatcher",
    claimed: "2026-11-28T02:44:09Z",
    started: null,
    ended: null,
  },
};

test("run is an optional key of a card, with the keys of CardRun when present", () => {
  expect(Object.keys(realCardWithRun).sort()).toEqual([...Object.keys(cardFields), "run"].sort());
  const schemas = (snapshot as unknown as { components: { schemas: Record<string, Schema> } })
    .components.schemas;
  expect(Object.keys(realCardWithRun.run).sort()).toEqual(
    Object.keys(schemas["RunSummaryOut"]?.properties ?? {}).sort(),
  );
});

const realCardWithEta = {
  ...realCard,
  eta: "2026-11-29T14:35:00Z",
  eta_status: "on-track",
  eta_note: "Step 140 · running tests",
  eta_updated: "2026-11-29T14:30:00Z",
};

test("eta fields are optional keys of a card, and PUT /eta declares ETA_STATUSES", () => {
  expect(Object.keys(realCardWithEta).sort()).toEqual(
    [...Object.keys(cardFields), ...Object.keys(cardEtaFields)].sort(),
  );
  const etaSchema = bodySchema("/api/v1/boards/{board}/cards/{card_id}/eta", "put");
  const statusProp = etaSchema.properties?.["eta_status"];
  const statusString = statusProp?.anyOf?.find((part) => part.type === "string");
  expect([...(statusString?.enum ?? [])].sort()).toEqual([...ETA_STATUSES].sort());
});

const realCardWithSchedule = {
  ...realCard,
  start_date: "2026-12-01",
  due_date: "2026-12-10",
  parent_id: "task-0001",
};

test("schedule and parent_id fields are optional keys of a card", () => {
  expect(Object.keys(realCardWithSchedule).sort()).toEqual(
    [...Object.keys(cardFields), "due_date", "parent_id", "start_date"].sort(),
  );
});

test("every route of the API is one the page calls or one it knowingly leaves alone", () => {
  const called: [string, string][] = [
    ["/api/v1/boards", "get"],
    ["/api/v1/boards", "post"],
    ["/api/v1/boards/{board}/cards", "get"],
    ["/api/v1/boards/{board}/cards", "post"],
    ["/api/v1/boards/{board}/cards/{card_id}", "get"],
    ["/api/v1/boards/{board}/cards/{card_id}", "patch"],
    ["/api/v1/boards/{board}/cards/{card_id}/move", "post"],
    ["/api/v1/boards/{board}/workflow", "get"],
    ["/api/v1/boards/{board}/workflow", "put"],
    ["/api/v1/events/stream", "get"],
    ["/api/v1/boards/{board}/cards/{card_id}/comments", "get"],
    ["/api/v1/boards/{board}/cards/{card_id}/comments", "post"],
    ["/api/v1/boards/{board}/cards/{card_id}/runs", "get"],
    ["/api/v1/boards/{board}/delete", "post"],
    ["/api/v1/overview", "get"],
  ];
  const known = [...called, ...unusedRoutes].map(([path, method]) => `${method} ${path}`).sort();
  const served = Object.entries(paths)
    .flatMap(([path, item]) => Object.keys(item).map((method) => `${method} ${path}`))
    .sort();
  expect(served).toEqual(known);
});

test("the board rename body matches, and its answer is BoardOut", () => {
  const schema = bodySchema("/api/v1/boards/{board}", "patch");
  checkBody(schema, boardRenameFields, boardRenameRequired);
  const answer = operation("/api/v1/boards/{board}", "patch").responses["200"]?.content?.[
    "application/json"
  ]?.schema;
  const name = answer?.$ref?.split("/").at(-1) ?? "";
  const schemas = (snapshot as unknown as { components: { schemas: Record<string, Schema> } })
    .components.schemas;
  const declared = schemas[name];
  expect(Object.keys(declared?.properties ?? {}).sort()).toEqual(Object.keys(boardFields).sort());
  expect([...(declared?.required ?? [])].sort()).toEqual(Object.keys(boardFields).sort());
});

// Board deletes (add-board-delete): the request, and the answer, which the server describes.
test("the board delete body matches, and its answer has the keys the page reads", () => {
  const schema = bodySchema("/api/v1/boards/{board}/delete", "post");
  checkBody(schema, boardDeleteFields, boardDeleteRequired);
  const answer = operation("/api/v1/boards/{board}/delete", "post").responses["200"]?.content?.[
    "application/json"
  ]?.schema;
  const name = answer?.$ref?.split("/").at(-1) ?? "";
  const schemas = (snapshot as unknown as { components: { schemas: Record<string, Schema> } })
    .components.schemas;
  const declared = schemas[name];
  expect(Object.keys(declared?.properties ?? {}).sort()).toEqual(
    Object.keys(boardDeletedFields).sort(),
  );
  expect([...(declared?.required ?? [])].sort()).toEqual(Object.keys(boardDeletedFields).sort());
  expect(jsonTypes(declared?.properties?.["cards"] as Schema)).toEqual(["integer"]);
  expect(jsonTypes(declared?.properties?.["deleted_at"] as Schema)).toEqual(["string"]);
});

describe("the overview's schemas name the keys the page reads", () => {
  const schemas = (snapshot as unknown as { components: { schemas: Record<string, Schema> } })
    .components.schemas;
  const keysOf = (name: string) => Object.keys(schemas[name]?.properties ?? {}).sort();
  const typesOf = (name: string, key: string) =>
    jsonTypes(schemas[name]?.properties?.[key] ?? {}).sort();

  test("the answer of GET /api/v1/overview is OverviewOut", () => {
    const content = operation("/api/v1/overview", "get").responses["200"]?.content;
    expect(content?.["application/json"]?.schema.$ref).toBe("#/components/schemas/OverviewOut");
  });

  test("the answer, its groups and its entries, with their JSON types", () => {
    for (const [name, fields] of [
      ["OverviewOut", overviewFields],
      ["GroupOut", overviewGroupFields],
      ["EntryOut", overviewEntryFields],
      ["RunSummaryOut", cardRunFields],
    ] as const) {
      expect(keysOf(name), name).toEqual(Object.keys(fields).sort());
      for (const [key, types] of Object.entries(fields)) {
        expect(typesOf(name, key), `${name}.${key}`).toEqual([...types].sort());
      }
    }
  });

  test("the group ids, the stuck reasons and the run states are the page's", () => {
    expect(schemas["GroupOut"]?.properties?.["group"]?.enum).toEqual([...OVERVIEW_GROUPS]);
    const reasons = schemas["EntryOut"]?.properties?.["reasons"] as Schema & { items?: Schema };
    expect(reasons.items?.enum).toEqual([...STUCK_REASONS]);
    expect(schemas["RunSummaryOut"]?.properties?.["state"]?.enum).toEqual([...RUN_STATES]);
  });
});

describe("the runs list schema matches Run", () => {
  const schemas = (snapshot as unknown as { components: { schemas: Record<string, Schema> } })
    .components.schemas;
  const keysOf = (name: string) => Object.keys(schemas[name]?.properties ?? {}).sort();
  const typesOf = (name: string, key: string) =>
    jsonTypes(schemas[name]?.properties?.[key] ?? {}).sort();

  test("the answer of GET /api/v1/boards/{board}/cards/{card_id}/runs is RunsOut", () => {
    const content = operation("/api/v1/boards/{board}/cards/{card_id}/runs", "get").responses["200"]
      ?.content;
    expect(content?.["application/json"]?.schema.$ref).toBe("#/components/schemas/RunsOut");
    const runsProp = schemas["RunsOut"]?.properties?.["runs"] as Schema & { items?: Schema };
    expect(runsProp.items?.$ref).toBe("#/components/schemas/RunOut");
  });

  test("RunOut has exactly the keys and JSON types of Run", () => {
    expect(keysOf("RunOut")).toEqual(Object.keys(runFields).sort());
    for (const [key, types] of Object.entries(runFields)) {
      expect(typesOf("RunOut", key), `RunOut.${key}`).toEqual([...types].sort());
    }
    expect(schemas["RunOut"]?.properties?.["state"]?.enum).toEqual([...RUN_STATES]);
    const endReason = schemas["RunOut"]?.properties?.["end_reason"]?.anyOf?.find(
      (part) => part.type === "string",
    );
    expect(endReason?.enum).toEqual([...RUN_END_REASONS]);
  });
});
