import { describe, expect, test } from "vitest";
import { DEFAULT_JSON, DOCUMENT_REVIEW_JSON, FACTORY_JSON, defaultWorkflow } from "./fixtures";
import { parseWorkflow } from "./parse";

const withLane = (change: Record<string, unknown>) => ({
  ...DEFAULT_JSON,
  lanes: [{ slug: "inbox", name: "Inbox", kind: "queue", ...change }],
});

describe("parseWorkflow", () => {
  test("accepts the three fixtures", () => {
    for (const json of [DEFAULT_JSON, DOCUMENT_REVIEW_JSON, FACTORY_JSON]) {
      const workflow = parseWorkflow(json);
      expect(workflow?.lanes.length).toBeGreaterThan(0);
    }
    expect(parseWorkflow(DEFAULT_JSON)).toEqual(defaultWorkflow);
  });

  test("returns null for an answer that is not a workflow", () => {
    expect(parseWorkflow("text")).toBeNull();
    expect(parseWorkflow(null)).toBeNull();
    expect(parseWorkflow([])).toBeNull();
    expect(parseWorkflow({ ...DEFAULT_JSON, lanes: undefined })).toBeNull();
    expect(parseWorkflow({ ...DEFAULT_JSON, lanes: 1 })).toBeNull();
    expect(parseWorkflow({ ...DEFAULT_JSON, lanes: [] })).toBeNull();
    expect(parseWorkflow({ ...DEFAULT_JSON, start: "nowhere" })).toBeNull();
    expect(parseWorkflow({ ...DEFAULT_JSON, start: 3 })).toBeNull();
    expect(parseWorkflow({ ...DEFAULT_JSON, transitions: undefined })).toBeNull();
  });

  test("returns null for a duplicate slug, a nameless lane or a bad slug", () => {
    const lane = { slug: "inbox", name: "Inbox", kind: "queue" };
    expect(parseWorkflow({ ...DEFAULT_JSON, lanes: [lane, lane] })).toBeNull();
    expect(parseWorkflow(withLane({ name: undefined }))).toBeNull();
    expect(parseWorkflow(withLane({ name: "" }))).toBeNull();
    expect(parseWorkflow(withLane({ slug: "Inbox" }))).toBeNull();
  });

  test("returns null for a transition that is not well formed", () => {
    const transition = { from: "*", to: "*" };
    expect(
      parseWorkflow({ ...DEFAULT_JSON, transitions: [{ ...transition, by: "owner" }] }),
    ).toBeNull();
    expect(
      parseWorkflow({ ...DEFAULT_JSON, transitions: [{ ...transition, by: [1] }] }),
    ).toBeNull();
    expect(parseWorkflow({ ...DEFAULT_JSON, transitions: ["x"] })).toBeNull();
    expect(parseWorkflow({ ...DEFAULT_JSON, actors: { owner: "owner" } })).toBeNull();
  });

  test("reads an unknown kind as queue and an unknown display as column", () => {
    const workflow = parseWorkflow(withLane({ kind: "stream", display: "tab" }));
    expect(workflow?.lanes[0]).toEqual({
      slug: "inbox",
      name: "Inbox",
      kind: "queue",
      display: "column",
    });
  });

  test("a lane without a display is a column, and absent actors are empty", () => {
    const { actors, ...rest } = DEFAULT_JSON;
    expect(actors).toBeDefined();
    const workflow = parseWorkflow({
      ...rest,
      lanes: [{ slug: "inbox", name: "Inbox", kind: "gate" }],
    });
    expect(workflow?.lanes[0]?.display).toBe("column");
    expect(workflow?.actors).toEqual({ owner: [], dispatcher: [] });
  });

  test("ignores unknown keys", () => {
    const workflow = parseWorkflow({ ...DEFAULT_JSON, colour: "red" });
    expect(workflow).toEqual(defaultWorkflow);
  });

  test("preserves optional lane skill/runner and workflow outcomes/aging when configured", () => {
    const workflow = parseWorkflow({
      ...FACTORY_JSON,
      aging: {
        propose: { stuck_after: "2d", run_stuck_after: "30m" },
        inbox: { stuck_after: null, run_stuck_after: null },
      },
    });
    expect(workflow?.lanes.find((lane) => lane.slug === "propose")).toMatchObject({
      skill: "openspec-propose",
      runner: "planner",
    });
    expect(workflow?.outcomes?.["propose"]).toEqual({
      done: "approve",
      "needs-input": "needs-input",
      failed: "needs-input",
    });
    expect(workflow?.aging).toEqual({
      propose: { stuck_after: "2d", run_stuck_after: "30m" },
    });
  });

  test("parses skills_by_type in both full object and shorthand string forms", () => {
    const lanes = FACTORY_JSON["lanes"] as Record<string, unknown>[];
    const workflow = parseWorkflow({
      ...FACTORY_JSON,
      lanes: lanes.map((lane) =>
        lane["slug"] === "propose"
          ? {
              ...lane,
              skills_by_type: {
                "slack-amy": "amy-slack-intake",
                "duty:*": { skill: "amy-ritual", runner: null },
                "inbox:email": { skill: "amy-untrusted-triage", runner: "amy-untrusted" },
              },
            }
          : lane,
      ),
    });
    expect(workflow?.lanes.find((lane) => lane.slug === "propose")?.skills_by_type).toEqual({
      "slack-amy": { skill: "amy-slack-intake", runner: null },
      "duty:*": { skill: "amy-ritual", runner: null },
      "inbox:email": { skill: "amy-untrusted-triage", runner: "amy-untrusted" },
    });
    expect(
      workflow?.lanes.find((lane) => lane.slug === "implement")?.skills_by_type,
    ).toBeUndefined();
  });
});
