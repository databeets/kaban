import { parseWorkflow } from "./parse";
import type { Workflow } from "./types";

/** A workflow as the server answers it, with `skill` and `runner`. Test only. */
export type RawWorkflow = Record<string, unknown>;

/**
 * The default workflow, as `GET /api/v1/boards/<key>/workflow` answers it for a board created
 * without one (the `board-workflows` spec, "Default workflow in full"), and the two shipped
 * examples as the server answers them. A test compares the examples with the YAML files.
 */
export const DEFAULT_JSON: RawWorkflow = {
  start: "inbox",
  lanes: [
    {
      slug: "backlog",
      name: "Backlog",
      kind: "queue",
      display: "rail",
      skill: null,
      runner: null,
      skills_by_type: null,
    },
    {
      slug: "inbox",
      name: "Inbox",
      kind: "queue",
      display: "column",
      skill: null,
      runner: null,
      skills_by_type: null,
    },
    {
      slug: "propose",
      name: "Propose",
      kind: "agent",
      display: "column",
      skill: null,
      runner: null,
      skills_by_type: null,
    },
    {
      slug: "approve",
      name: "Approve",
      kind: "gate",
      display: "column",
      skill: null,
      runner: null,
      skills_by_type: null,
    },
    {
      slug: "implement",
      name: "Implement",
      kind: "agent",
      display: "column",
      skill: null,
      runner: null,
      skills_by_type: null,
    },
    {
      slug: "verify",
      name: "Verify",
      kind: "gate",
      display: "column",
      skill: null,
      runner: null,
      skills_by_type: null,
    },
    {
      slug: "needs-input",
      name: "Needs input",
      kind: "gate",
      display: "column",
      skill: null,
      runner: null,
      skills_by_type: null,
    },
    {
      slug: "archive",
      name: "Archive",
      kind: "done",
      display: "rail",
      skill: null,
      runner: null,
      skills_by_type: null,
    },
  ],
  transitions: [
    {
      from: "*",
      to: "*",
      by: ["owner", "dispatcher", "agent"],
    },
  ],
  actors: {
    owner: ["owner"],
    dispatcher: ["dispatcher"],
  },
};

export const DOCUMENT_REVIEW_JSON: RawWorkflow = {
  start: "drafted",
  lanes: [
    {
      slug: "drafted",
      name: "Drafted",
      kind: "queue",
      display: "column",
      skill: null,
      runner: null,
      skills_by_type: null,
    },
    {
      slug: "open-for-comment",
      name: "Open for comment",
      kind: "waiting",
      display: "column",
      skill: null,
      runner: null,
      skills_by_type: null,
    },
    {
      slug: "revising",
      name: "Revising",
      kind: "agent",
      display: "column",
      skill: "revise-document",
      runner: "writer",
      skills_by_type: null,
    },
    {
      slug: "awaiting-decision",
      name: "Awaiting decision",
      kind: "gate",
      display: "column",
      skill: null,
      runner: null,
      skills_by_type: null,
    },
    {
      slug: "decided",
      name: "Decided",
      kind: "done",
      display: "rail",
      skill: null,
      runner: null,
      skills_by_type: null,
    },
  ],
  transitions: [
    {
      from: "drafted",
      to: "open-for-comment",
      by: ["owner"],
    },
    {
      from: "open-for-comment",
      to: "revising",
      by: ["owner", "dispatcher"],
    },
    {
      from: "revising",
      to: "awaiting-decision",
      by: ["dispatcher"],
    },
    {
      from: "awaiting-decision",
      to: "revising",
      by: ["owner"],
    },
    {
      from: "awaiting-decision",
      to: "open-for-comment",
      by: ["owner"],
    },
    {
      from: "awaiting-decision",
      to: "decided",
      by: ["owner"],
    },
  ],
  actors: {
    owner: ["owner"],
    dispatcher: ["dispatcher"],
  },
};

export const FACTORY_JSON: RawWorkflow = {
  start: "inbox",
  lanes: [
    {
      slug: "backlog",
      name: "Backlog",
      kind: "queue",
      display: "rail",
      skill: null,
      runner: null,
      skills_by_type: null,
    },
    {
      slug: "inbox",
      name: "Inbox",
      kind: "queue",
      display: "column",
      skill: null,
      runner: null,
      skills_by_type: null,
    },
    {
      slug: "propose",
      name: "Propose",
      kind: "agent",
      display: "column",
      skill: "openspec-propose",
      runner: "planner",
      skills_by_type: null,
    },
    {
      slug: "approve",
      name: "Approve",
      kind: "gate",
      display: "column",
      skill: null,
      runner: null,
      skills_by_type: null,
    },
    {
      slug: "implement",
      name: "Implement",
      kind: "agent",
      display: "column",
      skill: "openspec-apply",
      runner: "sandboxed-builder",
      skills_by_type: null,
    },
    {
      slug: "verify",
      name: "Verify",
      kind: "gate",
      display: "column",
      skill: null,
      runner: null,
      skills_by_type: null,
    },
    {
      slug: "land",
      name: "Land",
      kind: "agent",
      display: "column",
      skill: "kaban-land",
      runner: "lander",
      skills_by_type: null,
    },
    {
      slug: "needs-input",
      name: "Needs input",
      kind: "gate",
      display: "column",
      skill: null,
      runner: null,
      skills_by_type: null,
    },
    {
      slug: "archive",
      name: "Archive",
      kind: "done",
      display: "rail",
      skill: null,
      runner: null,
      skills_by_type: null,
    },
  ],
  transitions: [
    {
      from: "*",
      to: "backlog",
      by: ["owner"],
    },
    {
      from: "*",
      to: "inbox",
      by: ["owner"],
    },
    {
      from: "*",
      to: "archive",
      by: ["owner"],
    },
    {
      from: "inbox",
      to: "propose",
      by: ["owner"],
    },
    {
      from: "propose",
      to: "approve",
      by: ["dispatcher"],
    },
    {
      from: "propose",
      to: "needs-input",
      by: ["dispatcher"],
    },
    {
      from: "approve",
      to: "implement",
      by: ["owner"],
    },
    {
      from: "approve",
      to: "propose",
      by: ["owner"],
    },
    {
      from: "implement",
      to: "verify",
      by: ["dispatcher"],
    },
    {
      from: "implement",
      to: "needs-input",
      by: ["dispatcher"],
    },
    {
      from: "implement",
      to: "approve",
      by: ["owner"],
    },
    {
      from: "implement",
      to: "propose",
      by: ["owner"],
    },
    {
      from: "verify",
      to: "land",
      by: ["owner"],
    },
    {
      from: "verify",
      to: "implement",
      by: ["owner"],
    },
    {
      from: "verify",
      to: "propose",
      by: ["owner"],
    },
    {
      from: "land",
      to: "archive",
      by: ["dispatcher"],
    },
    {
      from: "land",
      to: "needs-input",
      by: ["dispatcher"],
    },
    {
      from: "land",
      to: "verify",
      by: ["owner"],
    },
    {
      from: "land",
      to: "implement",
      by: ["owner"],
    },
    {
      from: "needs-input",
      to: "@previous",
      by: ["owner"],
    },
    {
      from: "needs-input",
      to: "propose",
      by: ["owner"],
    },
  ],
  actors: {
    owner: ["owner"],
    dispatcher: ["dispatcher"],
  },
  outcomes: {
    propose: {
      done: "approve",
      "needs-input": "needs-input",
      failed: "needs-input",
    },
    implement: {
      done: "verify",
      "needs-input": "needs-input",
      failed: "needs-input",
    },
    land: {
      done: "archive",
      "needs-input": "needs-input",
      failed: "needs-input",
    },
  },
};

function parsed(json: RawWorkflow): Workflow {
  const workflow = parseWorkflow(json);
  if (workflow === null) throw new Error("a fixture is not a workflow");
  return workflow;
}

export const defaultWorkflow: Workflow = parsed(DEFAULT_JSON);
export const documentReview: Workflow = parsed(DOCUMENT_REVIEW_JSON);
export const factory: Workflow = parsed(FACTORY_JSON);

/** A deep copy of a workflow, to change one lane or key for a test. */
export function variant(workflow: Workflow, change: (copy: Workflow) => void): Workflow {
  const copy = structuredClone(workflow);
  change(copy);
  return copy;
}
