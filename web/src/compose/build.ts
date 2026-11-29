import type { CardCreate } from "../api/types";
import { bodyProblem, dutyNameProblem, textProblem, titleProblem } from "../api/text";

export type FieldName = "title" | "body" | "dutyName" | "goal" | "repo" | "source";

export interface ComposerValues {
  title: string;
  body: string;
  /** "" (none), "change", "note" or "duty". */
  type: string;
  dutyName: string;
  goal: string;
  /** "" (none), "1", "2" or "3". */
  impact: string;
  urgency: string;
  repo: string;
  source: string;
  /** Picked dependency ids, in the order picked. */
  dependsOn: string[];
}

export const emptyValues: ComposerValues = {
  title: "",
  body: "",
  type: "",
  dutyName: "",
  goal: "",
  impact: "",
  urgency: "",
  repo: "",
  source: "",
  dependsOn: [],
};

export type Errors = Partial<Record<FieldName, string>>;

export type Built = { ok: true; body: Omit<CardCreate, "actor"> } | { ok: false; errors: Errors };

/** Checks every text field the way the server will, and builds the request without empty fields. */
export function buildCreateRequest(values: ComposerValues): Built {
  const errors: Errors = {};
  const title = values.title.trim();
  const dutyName = values.dutyName.trim();
  const goal = values.goal.trim();
  const repo = values.repo.trim();
  const source = values.source.trim();

  const titleMessage = titleProblem(values.title);
  if (titleMessage !== undefined) errors.title = titleMessage;
  const bodyMessage = bodyProblem(values.body);
  if (bodyMessage !== undefined) errors.body = bodyMessage;
  if (values.type === "duty") {
    const dutyMessage = dutyNameProblem(values.dutyName);
    if (dutyMessage !== undefined) errors.dutyName = dutyMessage;
  }
  for (const [name, raw] of [
    ["goal", values.goal],
    ["repo", values.repo],
    ["source", values.source],
  ] as const) {
    const problem = textProblem(raw);
    if (problem !== undefined) errors[name] = problem;
  }
  if (Object.keys(errors).length > 0) return { ok: false, errors };

  const body: Omit<CardCreate, "actor"> = { title };
  if (values.body.trim() !== "") body.body = values.body;
  if (values.type === "change" || values.type === "note") body.type = values.type;
  if (values.type === "duty") body.type = `duty:${dutyName}`;
  if (goal !== "") body.goal = goal;
  if (values.impact !== "") body.impact = Number(values.impact);
  if (values.urgency !== "") body.urgency = Number(values.urgency);
  if (repo !== "") body.repo = repo;
  if (source !== "") body.source = source;
  if (values.dependsOn.length > 0) body.depends_on = [...values.dependsOn];
  return { ok: true, body };
}

/** The distinct non-empty values, sorted: the suggestions a field offers. */
export function distinct(values: readonly (string | null)[]): string[] {
  return [
    ...new Set(values.filter((value): value is string => value !== null && value !== "")),
  ].sort();
}
