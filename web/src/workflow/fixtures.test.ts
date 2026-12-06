/// <reference types="node" />
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, test } from "vitest";
import {
  DEFAULT_JSON,
  DOCUMENT_REVIEW_JSON,
  FACTORY_JSON,
  defaultWorkflow,
  documentReview,
  factory,
} from "./fixtures";
import type { Workflow } from "./types";

/** The text of a shipped example, from the repository root. */
const example = (name: string): string =>
  readFileSync(resolve(process.cwd(), "..", "examples", "workflows", `${name}.yaml`), "utf8");

/** Reads the small subset of YAML the shipped examples use: block lanes, flow-style transitions. */
function readExample(text: string): Workflow {
  const list = (value: string): string[] =>
    value
      .replace(/^\[|\]$/g, "")
      .split(",")
      .map((item) => item.trim())
      .filter((item) => item !== "");
  const unquote = (value: string): string => value.replace(/^"|"$/g, "");
  const workflow: Workflow = {
    start: "",
    lanes: [],
    transitions: [],
    actors: { owner: [], dispatcher: [] },
  };
  let section = "";
  let lane: Record<string, string> | null = null;
  let outcomeSlug: string | null = null;
  const lanes: Record<string, string>[] = [];
  const outcomes: Record<string, Record<string, string>> = {};
  for (const line of text.split("\n")) {
    if (line.trim() === "") continue;
    const top = /^([a-z]+):\s*(.*)$/.exec(line);
    if (top?.[1] !== undefined) {
      section = top[1];
      outcomeSlug = null;
      if (section === "start") workflow.start = (top[2] ?? "").trim();
      continue;
    }
    if (section === "lanes") {
      const item = /^\s+(- )?([a-z]+):\s*(.+)$/.exec(line);
      if (item?.[2] === undefined || item[3] === undefined) continue;
      if (item[1] !== undefined) {
        lane = {};
        lanes.push(lane);
      }
      if (lane !== null) lane[item[2]] = item[3].trim();
    } else if (section === "transitions") {
      const match = /\{from: (.+), to: (.+), by: (\[.*\])\}/.exec(line);
      if (match?.[1] === undefined || match[2] === undefined || match[3] === undefined) continue;
      workflow.transitions.push({
        from: unquote(match[1]),
        to: unquote(match[2]),
        by: list(match[3]),
      });
    } else if (section === "actors") {
      const match = /^\s+(owner|dispatcher): (\[.*\])$/.exec(line);
      if (match?.[1] === "owner" && match[2] !== undefined) workflow.actors.owner = list(match[2]);
      if (match?.[1] === "dispatcher" && match[2] !== undefined) {
        workflow.actors.dispatcher = list(match[2]);
      }
    } else if (section === "outcomes") {
      const header = /^ {2}([a-z0-9-]+):\s*$/.exec(line);
      if (header?.[1] !== undefined) {
        outcomeSlug = header[1];
        outcomes[outcomeSlug] = {};
        continue;
      }
      const entry = /^ {4}(done|needs-input|failed):\s*(.+)$/.exec(line);
      if (outcomeSlug !== null && entry?.[1] !== undefined && entry[2] !== undefined) {
        const target = outcomes[outcomeSlug];
        if (target !== undefined) target[entry[1]] = entry[2].trim();
      }
    }
  }
  workflow.lanes = lanes.map((entry) => ({
    slug: entry["slug"] ?? "",
    name: entry["name"] ?? "",
    kind: entry["kind"] as Workflow["lanes"][number]["kind"],
    display: entry["display"] === "rail" ? "rail" : "column",
    ...(entry["skill"] !== undefined ? { skill: entry["skill"] } : {}),
    ...(entry["runner"] !== undefined ? { runner: entry["runner"] } : {}),
  }));
  const outcomeKeys = Object.keys(outcomes);
  if (outcomeKeys.length > 0) {
    workflow.outcomes = Object.fromEntries(
      outcomeKeys.map((slug) => [
        slug,
        {
          done: outcomes[slug]?.["done"] ?? null,
          "needs-input": outcomes[slug]?.["needs-input"] ?? null,
          failed: outcomes[slug]?.["failed"] ?? null,
        },
      ]),
    );
  }
  return workflow;
}

describe("the fixtures", () => {
  test("document-review equals the shipped example", () => {
    expect(documentReview).toEqual(readExample(example("document-review")));
  });

  test("factory equals the shipped example", () => {
    expect(factory).toEqual(readExample(example("factory")));
  });

  test("the default workflow is the body the board-workflows spec writes out", () => {
    expect(DEFAULT_JSON).toEqual({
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
      transitions: [{ from: "*", to: "*", by: ["owner", "dispatcher", "agent"] }],
      actors: { owner: ["owner"], dispatcher: ["dispatcher"] },
    });
    expect(defaultWorkflow.lanes.map((lane) => lane.slug)).toEqual([
      "backlog",
      "inbox",
      "propose",
      "approve",
      "implement",
      "verify",
      "needs-input",
      "archive",
    ]);
  });

  test("the raw examples keep their lane order and start", () => {
    expect(DOCUMENT_REVIEW_JSON["start"]).toBe("drafted");
    expect(FACTORY_JSON["start"]).toBe("inbox");
    expect(factory.lanes[0]?.slug).toBe("backlog");
  });
});
