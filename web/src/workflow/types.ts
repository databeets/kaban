/** A lane's slug, as the server's pattern allows it: lower case words joined by hyphens. */
export type LaneSlug = string;

export const LANE_SLUG_PATTERN = /^[a-z][a-z0-9]*(-[a-z0-9]+)*$/;

export function isLaneSlug(value: unknown): value is LaneSlug {
  return typeof value === "string" && LANE_SLUG_PATTERN.test(value);
}

export const LANE_KINDS = ["queue", "agent", "gate", "waiting", "done"] as const;
export type LaneKind = (typeof LANE_KINDS)[number];

export const LANE_DISPLAYS = ["column", "rail"] as const;
export type LaneDisplay = (typeof LANE_DISPLAYS)[number];

/** The kinds of actor a transition names. */
export type ActorKind = "owner" | "dispatcher" | "agent";

/** Per-type skill and optional runner override for an `agent` lane. */
export interface SkillRoute {
  skill: string;
  runner: string | null;
}

/** A lane as the page uses it, including optional `skill`, `runner`, and `skills_by_type` metadata. */
export interface Lane {
  slug: LaneSlug;
  name: string;
  kind: LaneKind;
  display: LaneDisplay;
  skill?: string | null;
  runner?: string | null;
  skills_by_type?: Record<string, SkillRoute> | null;
}

/** `from` and `to` are slugs, or `"*"`; `to` may also be `"@previous"`. */
export interface Transition {
  from: string;
  to: string;
  by: string[];
}

/** The names that count as the owner and as a dispatcher; every other name is an agent. */
export interface Actors {
  owner: string[];
  dispatcher: string[];
}

/**
 * For one `agent` lane, the lane a card goes to after each outcome of a run (`null` where unset).
 */
export interface LaneOutcomes {
  done: LaneSlug | null;
  "needs-input": LaneSlug | null;
  failed: LaneSlug | null;
}
/** Keyed by the slug of an `agent` lane; `{}` when the workflow names none. */
export type WorkflowOutcomes = Record<LaneSlug, LaneOutcomes>;

/** Aging limits configured for one lane (`null` where unset). */
export interface LaneAging {
  stuck_after: string | null;
  run_stuck_after: string | null;
}
/** Keyed by lane slug; `{}` when the workflow names none. */
export type WorkflowAging = Record<LaneSlug, LaneAging>;

export interface Workflow {
  start: LaneSlug;
  lanes: Lane[];
  transitions: Transition[];
  actors: Actors;
  outcomes?: WorkflowOutcomes;
  aging?: WorkflowAging;
}

/** The type of every key the page reads, for the contract test against the server's schema. */
export const laneFields: Record<keyof Lane, "string" | readonly ("string" | "null" | "object")[]> =
  {
    slug: "string",
    name: "string",
    kind: "string",
    display: "string",
    skill: ["string", "null"],
    runner: ["string", "null"],
    skills_by_type: ["object", "null"],
  };
/** Keys of the server's lane schema that this page reads and ignores. */
export const laneUnused: readonly string[] = [];

export const transitionFields: Record<keyof Transition, "string" | "array"> = {
  from: "string",
  to: "string",
  by: "array",
};

export const actorsFields: Record<keyof Actors, "array"> = {
  owner: "array",
  dispatcher: "array",
};

export const workflowFields: Record<keyof Workflow, "string" | "array" | "object"> = {
  start: "string",
  lanes: "array",
  transitions: "array",
  actors: "object",
  outcomes: "object",
  aging: "object",
};
/** Keys of the server's workflow schemas that this page reads and ignores. */
export const workflowUnused: readonly string[] = [];
