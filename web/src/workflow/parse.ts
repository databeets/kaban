import { LANE_DISPLAYS, LANE_KINDS, LANE_SLUG_PATTERN } from "./types";
import type {
  Actors,
  Lane,
  LaneDisplay,
  LaneKind,
  SkillRoute,
  Transition,
  Workflow,
  WorkflowAging,
  WorkflowOutcomes,
} from "./types";

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isStringList(value: unknown): value is string[] {
  return Array.isArray(value) && value.every((item) => typeof item === "string");
}

function optionalText(value: unknown): string | null {
  return typeof value === "string" && value !== "" ? value : null;
}

/** A kind this page does not know (a newer server) is drawn as a queue. */
function kindOf(value: unknown): LaneKind {
  return LANE_KINDS.find((kind) => kind === value) ?? "queue";
}

/** A display this page does not know is drawn as a column. */
function displayOf(value: unknown): LaneDisplay {
  return LANE_DISPLAYS.find((display) => display === value) ?? "column";
}

function parseSkillRoutes(value: unknown): Record<string, SkillRoute> | undefined {
  if (!isRecord(value)) return undefined;
  const routes: Record<string, SkillRoute> = {};
  for (const [pattern, raw] of Object.entries(value)) {
    if (pattern.trim() === "") continue;
    if (typeof raw === "string") {
      if (raw.trim() !== "") routes[pattern] = { skill: raw, runner: null };
      continue;
    }
    if (!isRecord(raw)) continue;
    const skill = optionalText(raw["skill"]);
    if (skill === null || skill.trim() === "") continue;
    const runner = optionalText(raw["runner"]);
    routes[pattern] = { skill, runner: runner !== null && runner.trim() !== "" ? runner : null };
  }
  return Object.keys(routes).length > 0 ? routes : undefined;
}

function parseLane(value: unknown): Lane | null {
  if (!isRecord(value)) return null;
  const { slug, name } = value;
  if (typeof slug !== "string" || !LANE_SLUG_PATTERN.test(slug)) return null;
  if (typeof name !== "string" || name === "") return null;
  const skill = optionalText(value["skill"]);
  const runner = optionalText(value["runner"]);
  const skillsByType = parseSkillRoutes(value["skills_by_type"]);
  return {
    slug,
    name,
    kind: kindOf(value["kind"]),
    display: displayOf(value["display"]),
    ...(skill !== null ? { skill } : {}),
    ...(runner !== null ? { runner } : {}),
    ...(skillsByType !== undefined ? { skills_by_type: skillsByType } : {}),
  };
}

function parseTransition(value: unknown): Transition | null {
  if (!isRecord(value)) return null;
  const { from, to, by } = value;
  if (typeof from !== "string" || typeof to !== "string" || !isStringList(by)) return null;
  return { from, to, by };
}

function parseActors(value: unknown): Actors | null {
  if (value === undefined || value === null) return { owner: [], dispatcher: [] };
  if (!isRecord(value)) return null;
  const owner = value["owner"] ?? [];
  const dispatcher = value["dispatcher"] ?? [];
  if (!isStringList(owner) || !isStringList(dispatcher)) return null;
  return { owner, dispatcher };
}

function parseOutcomes(value: unknown): WorkflowOutcomes | undefined {
  if (!isRecord(value)) return undefined;
  const outcomes: WorkflowOutcomes = {};
  for (const [slug, raw] of Object.entries(value)) {
    if (!isRecord(raw)) continue;
    const done = optionalText(raw["done"]);
    const needsInput = optionalText(raw["needs-input"]);
    const failed = optionalText(raw["failed"]);
    if (done !== null || needsInput !== null || failed !== null) {
      outcomes[slug] = { done, "needs-input": needsInput, failed };
    }
  }
  return Object.keys(outcomes).length > 0 ? outcomes : undefined;
}

function parseAging(value: unknown): WorkflowAging | undefined {
  if (!isRecord(value)) return undefined;
  const aging: WorkflowAging = {};
  for (const [slug, raw] of Object.entries(value)) {
    if (!isRecord(raw)) continue;
    const stuckAfter = optionalText(raw["stuck_after"]);
    const runStuckAfter = optionalText(raw["run_stuck_after"]);
    if (stuckAfter !== null || runStuckAfter !== null) {
      aging[slug] = { stuck_after: stuckAfter, run_stuck_after: runStuckAfter };
    }
  }
  return Object.keys(aging).length > 0 ? aging : undefined;
}

/**
 * Reads a workflow answer defensively. Anything that is not a usable workflow is `null`: lanes
 * that are not a non-empty list of named lanes with distinct slugs, a start that names no lane,
 * or transitions that are not well formed. Unknown keys are ignored.
 */
export function parseWorkflow(value: unknown): Workflow | null {
  if (!isRecord(value)) return null;
  const { start, lanes: rawLanes, transitions: rawTransitions } = value;
  if (typeof start !== "string") return null;
  if (!Array.isArray(rawLanes) || rawLanes.length === 0) return null;
  const lanes: Lane[] = [];
  for (const raw of rawLanes) {
    const lane = parseLane(raw);
    if (lane === null) return null;
    lanes.push(lane);
  }
  const slugs = new Set(lanes.map((lane) => lane.slug));
  if (slugs.size !== lanes.length || !slugs.has(start)) return null;
  if (!Array.isArray(rawTransitions)) return null;
  const transitions: Transition[] = [];
  for (const raw of rawTransitions) {
    const transition = parseTransition(raw);
    if (transition === null) return null;
    transitions.push(transition);
  }
  const actors = parseActors(value["actors"]);
  if (actors === null) return null;
  const outcomes = parseOutcomes(value["outcomes"]);
  const aging = parseAging(value["aging"]);
  return {
    start,
    lanes,
    transitions,
    actors,
    ...(outcomes !== undefined ? { outcomes } : {}),
    ...(aging !== undefined ? { aging } : {}),
  };
}
