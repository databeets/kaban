import { ACTOR } from "../api/client";
import type { Failure } from "../api/client";
import { bodyProblem, dutyNameProblem, textProblem, titleProblem } from "../api/text";
import type { Card, CardDetail, CardEdit, CardEtaEvent, EditableField } from "../api/types";
import { parseIsoDate } from "../board/schedule";

/** The server's limit on a request body, which an edit is checked against before it is sent. */
export const MAX_EDIT_BYTES = 1_048_576;

/** The card's own fields a client may change, by their API names. */
export type FieldKey = EditableField;

/** The fields in the order the form shows them. */
export const FIELD_ORDER: readonly FieldKey[] = [
  "title",
  "type",
  "goal",
  "impact",
  "urgency",
  "source",
  "repo",
  "change",
  "external_ref",
  "ai_budget_usd",
  "start_date",
  "due_date",
  "parent_id",
  "depends_on",
  "body",
];

export const FIELD_LABEL: Record<FieldKey, string> = {
  title: "Title",
  type: "Type",
  goal: "Goal",
  impact: "Impact",
  urgency: "Urgency",
  source: "Source",
  repo: "Repo",
  change: "Change",
  external_ref: "External reference",
  ai_budget_usd: "AI budget",
  start_date: "Start date",
  due_date: "Due date",
  parent_id: "Parent",
  depends_on: "Depends on",
  body: "Text",
};

/** The field values as the person sees and edits them: strings, and a list of ids. */
export interface Values {
  title: string;
  /** "" (none), "change", "note" or "duty". */
  type: string;
  dutyName: string;
  goal: string;
  /** "" (none), "1", "2" or "3". */
  impact: string;
  urgency: string;
  source: string;
  repo: string;
  change: string;
  externalRef: string;
  /** US dollars as typed. */
  budget: string;
  /** Calendar date YYYY-MM-DD or "". */
  startDate: string;
  dueDate: string;
  /** Parent card ID or "". */
  parentId: string;
  dependsOn: string[];
  body: string;
}

/** A budget is digits with at most one decimal point. */
const BUDGET = /^[0-9]+(\.[0-9]+)?$/;

export function valuesFromCard(card: CardDetail): Values {
  const duty = card.type?.startsWith("duty:") === true;
  return {
    title: card.title,
    type: duty ? "duty" : (card.type ?? ""),
    dutyName: duty && card.type !== null ? card.type.slice("duty:".length) : "",
    goal: card.goal ?? "",
    impact: card.impact === null ? "" : String(card.impact),
    urgency: card.urgency === null ? "" : String(card.urgency),
    source: card.source ?? "",
    repo: card.repo ?? "",
    change: card.change ?? "",
    externalRef: card.external_ref ?? "",
    budget: card.ai_budget_usd === null ? "" : String(card.ai_budget_usd),
    startDate: card.start_date ?? "",
    dueDate: card.due_date ?? "",
    parentId: card.parent_id ?? "",
    dependsOn: [...card.depends_on],
    body: card.body,
  };
}

function orNull(text: string): string | null {
  const trimmed = text.trim();
  return trimmed === "" ? null : trimmed;
}

/**
 * One field in the form the API takes (and the form in which two values are compared): single-line
 * text trimmed, empty optional fields `null`, numbers as numbers and `type` as one value. `Text` is
 * compared with its line breaks turned into LF, and sent exactly as typed.
 */
function apiValue(values: Values, key: FieldKey, send: boolean): unknown {
  switch (key) {
    case "title":
      return values.title.trim();
    case "type":
      if (values.type === "") return null;
      return values.type === "duty" ? `duty:${values.dutyName.trim()}` : values.type;
    case "goal":
      return orNull(values.goal);
    case "impact":
      return values.impact === "" ? null : Number(values.impact);
    case "urgency":
      return values.urgency === "" ? null : Number(values.urgency);
    case "source":
      return orNull(values.source);
    case "repo":
      return orNull(values.repo);
    case "change":
      return orNull(values.change);
    case "external_ref":
      return orNull(values.externalRef);
    case "ai_budget_usd": {
      const text = values.budget.trim();
      if (text === "") return null;
      return BUDGET.test(text) ? Number(text) : text;
    }
    case "start_date":
      return orNull(values.startDate);
    case "due_date":
      return orNull(values.dueDate);
    case "parent_id":
      return orNull(values.parentId);
    case "depends_on":
      return [...values.dependsOn];
    case "body":
      return send ? values.body : values.body.replace(/\r\n?/g, "\n");
  }
}

function same(a: unknown, b: unknown): boolean {
  return JSON.stringify(a) === JSON.stringify(b);
}

/** The fields whose value in `draft` differs from the card `base`, in form order. */
export function changedKeys(base: CardDetail, draft: Values): FieldKey[] {
  const was = valuesFromCard(base);
  return FIELD_ORDER.filter((key) => !same(apiValue(was, key, false), apiValue(draft, key, false)));
}

/** True when any field differs from the card last read. */
export function isDirty(base: CardDetail, draft: Values): boolean {
  return changedKeys(base, draft).length > 0;
}

/** The edit as the API takes it (without `actor`): the revision and only the changed fields. */
export function patchBody(base: CardDetail, draft: Values): Omit<CardEdit, "actor"> {
  const body: Record<string, unknown> = { revision: base.revision };
  for (const key of changedKeys(base, draft)) body[key] = apiValue(draft, key, true);
  return body as unknown as Omit<CardEdit, "actor">;
}

export type Problems = Partial<Record<FieldKey | "dutyName", string>>;

export const BUDGET_MESSAGE = "Enter an amount of 0 or more, or leave it empty.";
export const DATE_MESSAGE = "Enter a valid calendar date (YYYY-MM-DD).";
export const DATE_ORDER_MESSAGE = "Start date must be on or before due date.";
export const SIZE_MESSAGE = "Too long to save: a card edit can be at most 1 MB.";

/** Checks the fields that would be sent, with the messages of the add-card form. */
export function check(base: CardDetail, draft: Values): Problems {
  const changed = new Set(changedKeys(base, draft));
  const problems: Problems = {};
  const note = (key: FieldKey | "dutyName", message: string | undefined) => {
    if (message !== undefined) problems[key] = message;
  };
  if (changed.has("title")) note("title", titleProblem(draft.title));
  if (changed.has("type") && draft.type === "duty")
    note("dutyName", dutyNameProblem(draft.dutyName));
  if (changed.has("goal")) note("goal", textProblem(draft.goal));
  if (changed.has("source")) note("source", textProblem(draft.source));
  if (changed.has("repo")) note("repo", textProblem(draft.repo));
  if (changed.has("change")) note("change", textProblem(draft.change));
  if (changed.has("external_ref")) note("external_ref", textProblem(draft.externalRef));
  if (changed.has("ai_budget_usd")) {
    const text = draft.budget.trim();
    if (text !== "" && !BUDGET.test(text)) note("ai_budget_usd", BUDGET_MESSAGE);
  }
  const trimmedStart = draft.startDate.trim();
  const trimmedDue = draft.dueDate.trim();
  const startDay = trimmedStart === "" ? null : parseIsoDate(trimmedStart);
  const dueDay = trimmedDue === "" ? null : parseIsoDate(trimmedDue);
  if (changed.has("start_date") && trimmedStart !== "" && startDay === null) {
    note("start_date", DATE_MESSAGE);
  }
  if (changed.has("due_date") && trimmedDue !== "" && dueDay === null) {
    note("due_date", DATE_MESSAGE);
  }
  if (
    (changed.has("start_date") || changed.has("due_date")) &&
    startDay !== null &&
    dueDay !== null &&
    startDay > dueDay
  ) {
    const target: FieldKey =
      changed.has("due_date") && !changed.has("start_date") ? "due_date" : "start_date";
    note(target, DATE_ORDER_MESSAGE);
  }
  if (changed.has("parent_id") && draft.parentId.trim() === base.id) {
    note("parent_id", "A card cannot be its own parent.");
  }
  if (changed.has("body")) note("body", bodyProblem(draft.body));
  return problems;
}

/** The message for an edit that would be larger than the server accepts, measured as sent. */
export function sizeProblem(body: Omit<CardEdit, "actor">): string | undefined {
  const sent = JSON.stringify({ ...body, actor: ACTOR });
  return new TextEncoder().encode(sent).length > MAX_EDIT_BYTES ? SIZE_MESSAGE : undefined;
}

/** Copies one field's form values from `source` into `target`. */
function copyField(target: Values, source: Values, key: FieldKey): void {
  switch (key) {
    case "title":
      target.title = source.title;
      break;
    case "type":
      target.type = source.type;
      target.dutyName = source.dutyName;
      break;
    case "goal":
      target.goal = source.goal;
      break;
    case "impact":
      target.impact = source.impact;
      break;
    case "urgency":
      target.urgency = source.urgency;
      break;
    case "source":
      target.source = source.source;
      break;
    case "repo":
      target.repo = source.repo;
      break;
    case "change":
      target.change = source.change;
      break;
    case "external_ref":
      target.externalRef = source.externalRef;
      break;
    case "ai_budget_usd":
      target.budget = source.budget;
      break;
    case "start_date":
      target.startDate = source.startDate;
      break;
    case "due_date":
      target.dueDate = source.dueDate;
      break;
    case "parent_id":
      target.parentId = source.parentId;
      break;
    case "depends_on":
      target.dependsOn = [...source.dependsOn];
      break;
    case "body":
      target.body = source.body;
      break;
  }
}

/** Puts the current card's value of one field into the draft ("Use current <field>"). */
export function withCurrentValue(draft: Values, current: CardDetail, key: FieldKey): Values {
  const next = { ...draft };
  copyField(next, valuesFromCard(current), key);
  return next;
}

/**
 * The three-way merge after a stale save, field by field. A field the person did not change takes
 * the current card's value; a field only the person changed keeps his; a field both changed to
 * different values keeps his and is listed as a conflict, together with the conflicts that were
 * already listed and still differ.
 */
export function rebase(
  oldBase: CardDetail,
  draft: Values,
  current: CardDetail,
  earlier: readonly FieldKey[] = [],
): { draft: Values; conflicts: FieldKey[] } {
  const was = valuesFromCard(oldBase);
  const now = valuesFromCard(current);
  const merged: Values = { ...draft, dependsOn: [...draft.dependsOn] };
  const conflicts: FieldKey[] = [];
  for (const key of FIELD_ORDER) {
    const mine = apiValue(draft, key, false);
    const before = apiValue(was, key, false);
    const theirs = apiValue(now, key, false);
    if (same(mine, before)) {
      copyField(merged, now, key);
    } else if (!same(mine, theirs) && (!same(theirs, before) || earlier.includes(key))) {
      conflicts.push(key);
    }
  }
  return { draft: merged, conflicts };
}

/** The conflicts that still differ from the card last read, which is the current card. */
export function openConflicts(
  base: CardDetail,
  draft: Values,
  conflicts: readonly FieldKey[],
): FieldKey[] {
  const now = valuesFromCard(base);
  return conflicts.filter((key) => !same(apiValue(draft, key, false), apiValue(now, key, false)));
}

export type Phase = "loading" | "failed" | "notFound" | "ready" | "gone";

/** What the panel says about the card, apart from the messages at fields. */
export type Notice =
  | { kind: "elsewhere" }
  | { kind: "merged" }
  | { kind: "saved" }
  | { kind: "unreachable" }
  | { kind: "gone" }
  | { kind: "refused"; text: string }
  | { kind: "hand"; text: string };

export interface PanelState {
  id: string;
  phase: Phase;
  failure: Failure | null;
  /** The card as last read, with its text. */
  base: CardDetail | null;
  draft: Values | null;
  saving: boolean;
  /** Fields changed on both sides by the last stale save. */
  conflicts: FieldKey[];
  notice: Notice | null;
  /** Messages at fields; empty when none. */
  problems: Problems;
  /** Counts up each time a check fails, to move the focus to the first problem. */
  problemSeq: number;
  /** Counts up on `Retry`, to read the card again. */
  attempt: number;
}

export function initialPanelState(id: string): PanelState {
  return {
    id,
    phase: "loading",
    failure: null,
    base: null,
    draft: null,
    saving: false,
    conflicts: [],
    notice: null,
    problems: {},
    problemSeq: 0,
    attempt: 0,
  };
}

/** The messages at fields that go away when one of these form values is edited. */
const PROBLEM_OF: Record<keyof Values, readonly (FieldKey | "dutyName")[]> = {
  title: ["title"],
  type: ["type", "dutyName"],
  dutyName: ["dutyName"],
  goal: ["goal"],
  impact: ["impact"],
  urgency: ["urgency"],
  source: ["source"],
  repo: ["repo"],
  change: ["change"],
  externalRef: ["external_ref"],
  budget: ["ai_budget_usd"],
  startDate: ["start_date", "due_date"],
  dueDate: ["due_date", "start_date"],
  parentId: ["parent_id"],
  dependsOn: ["depends_on"],
  body: ["body"],
};

const KEY_VALUE: Partial<Record<FieldKey, keyof Values>> = {
  title: "title",
  goal: "goal",
  impact: "impact",
  urgency: "urgency",
  source: "source",
  repo: "repo",
  change: "change",
  external_ref: "externalRef",
  ai_budget_usd: "budget",
  start_date: "startDate",
  due_date: "dueDate",
  parent_id: "parentId",
  depends_on: "dependsOn",
  body: "body",
};

function withoutProblems(problems: Problems, edited: readonly (keyof Values)[]): Problems {
  const next: Problems = { ...problems };
  for (const name of edited) for (const key of PROBLEM_OF[name]) delete next[key];
  return next;
}

export type PanelAction =
  | { type: "retry" }
  | { type: "readOk"; card: CardDetail }
  | { type: "readFailed"; failure: Failure }
  | { type: "notFound" }
  | { type: "edit"; change: Partial<Values> }
  | { type: "useCurrent"; key: FieldKey }
  | { type: "problems"; problems: Problems }
  | { type: "saveStarted" }
  | { type: "saveOk"; card: CardDetail }
  | { type: "saveStale"; card: CardDetail }
  | { type: "saveFailed"; notice: Notice }
  | { type: "elsewhere" }
  | { type: "gone" }
  | { type: "moved"; card: Card }
  | { type: "etaUpdated"; event: CardEtaEvent };

/** True while the panel holds edits: any field differs from the card last read, or a save waits. */
export function panelDirty(state: PanelState): boolean {
  if (state.base === null || state.draft === null) return false;
  return state.saving || isDirty(state.base, state.draft);
}

export function panelReducer(state: PanelState, action: PanelAction): PanelState {
  const { base, draft } = state;
  switch (action.type) {
    case "retry":
      return { ...initialPanelState(state.id), attempt: state.attempt + 1 };
    case "readOk": {
      if (state.phase !== "loading" && state.phase !== "failed" && state.phase !== "ready") {
        return state;
      }
      if (base === null || draft === null || state.phase !== "ready") {
        return {
          ...state,
          phase: "ready",
          failure: null,
          base: action.card,
          draft: valuesFromCard(action.card),
          conflicts: [],
          notice: null,
          problems: {},
        };
      }
      // A re-read: never back to an older revision, and never over what the person typed.
      if (action.card.revision < base.revision) return state;
      if (isDirty(base, draft)) {
        if (action.card.revision === base.revision) return state;
        return { ...state, notice: { kind: "elsewhere" } };
      }
      if (action.card.revision === base.revision) return state;
      return {
        ...state,
        base: action.card,
        draft: valuesFromCard(action.card),
        conflicts: [],
        notice: null,
        problems: {},
      };
    }
    case "readFailed":
      return state.phase === "loading" || state.phase === "failed"
        ? { ...state, phase: "failed", failure: action.failure }
        : state;
    case "notFound":
      return { ...state, phase: "notFound", failure: null };
    case "edit":
      if (draft === null || state.saving) return state;
      return {
        ...state,
        draft: { ...draft, ...action.change },
        problems: withoutProblems(state.problems, Object.keys(action.change) as (keyof Values)[]),
      };
    case "useCurrent":
      if (base === null || draft === null || state.saving) return state;
      return {
        ...state,
        draft: withCurrentValue(draft, base, action.key),
        problems: withoutProblems(state.problems, [
          action.key === "type" ? "type" : (KEY_VALUE[action.key] ?? "title"),
        ]),
      };
    case "problems":
      return { ...state, problems: action.problems, problemSeq: state.problemSeq + 1 };
    case "saveStarted":
      return { ...state, saving: true, notice: null, problems: {} };
    case "saveOk":
      return {
        ...state,
        saving: false,
        phase: "ready",
        base: action.card,
        draft: valuesFromCard(action.card),
        conflicts: [],
        notice: { kind: "saved" },
        problems: {},
      };
    case "saveStale": {
      if (base === null || draft === null) return { ...state, saving: false };
      const merged = rebase(base, draft, action.card, state.conflicts);
      return {
        ...state,
        saving: false,
        base: action.card,
        draft: merged.draft,
        conflicts: merged.conflicts,
        notice: { kind: "merged" },
        problems: {},
      };
    }
    case "saveFailed":
      return {
        ...state,
        saving: false,
        phase: action.notice.kind === "gone" ? "gone" : state.phase,
        notice: action.notice,
      };
    case "elsewhere":
      return state.notice?.kind === "elsewhere"
        ? state
        : { ...state, notice: { kind: "elsewhere" } };
    case "gone":
      return state.phase === "ready"
        ? { ...state, phase: "gone", notice: { kind: "gone" } }
        : state;
    case "moved": {
      // A move changes no field the draft holds, so the card last read moves forward with it.
      if (base === null || action.card.id !== base.id || action.card.revision <= base.revision) {
        return state;
      }
      return {
        ...state,
        base: {
          ...base,
          lane: action.card.lane,
          revision: action.card.revision,
          updated: action.card.updated,
          ...(action.card.lane_revision === undefined
            ? {}
            : { lane_revision: action.card.lane_revision }),
          eta: null,
          eta_status: null,
          eta_note: null,
          eta_updated: null,
        },
      };
    }
    case "etaUpdated": {
      if (base === null || action.event.card !== base.id) return state;
      const { eta, eta_status, eta_note, eta_updated } = action.event;
      if (
        base.eta === eta &&
        base.eta_status === eta_status &&
        base.eta_note === eta_note &&
        base.eta_updated === eta_updated
      ) {
        return state;
      }
      return {
        ...state,
        base: { ...base, eta, eta_status, eta_note, eta_updated },
      };
    }
  }
}
