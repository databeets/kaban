import type { LaneSlug } from "../workflow/types";

export interface Board {
  key: string;
  name: string;
  created: string;
}

/** A card as the list endpoint returns it. */
export interface Card {
  id: string;
  board: string;
  title: string;
  lane: LaneSlug;
  type: string | null;
  goal: string | null;
  impact: number | null;
  urgency: number | null;
  source: string | null;
  repo: string | null;
  change: string | null;
  depends_on: string[];
  ai_budget_usd: number | null;
  external_ref: string | null;
  /** ISO calendar dates (`YYYY-MM-DD`) and optional same-board parent card ID (project scheduling). */
  start_date: string | null;
  due_date: string | null;
  parent_id: string | null;
  revision: number;
  /**
   * The revision at which the card entered its lane. Read as optional and not checked, so that an
   * older server's answers still count as cards; nothing here uses it.
   */
  lane_revision?: number;
  /**
   * The lane the card was in before its current one, `null` when it never left its first. Read as
   * optional (absent is `null`), so that a server without it still gives cards.
   */
  previous_lane: LaneSlug | null;
  created: string;
  updated: string;
  /**
   * The number of the card's comments, and the ids of its questions without an answer, oldest
   * first. Read as optional (absent means 0 and `[]`), so that a server without comments still
   * gives cards.
   */
  comment_count?: number;
  open_questions?: string[];
  /**
   * The run of the card's current visit to its lane, open or ended, or `null`. Read as optional
   * (absent is no run), so that an older server's answers still count as cards; a malformed one
   * counts as no run.
   */
  run?: CardRun | null;
  /**
   * Estimated completion time, status, single-line note and last update timestamp. Read as optional
   * (absent means no ETA), so that an older server's answers still count as cards.
   */
  eta?: string | null;
  eta_status?: EtaStatus | null;
  eta_note?: string | null;
  eta_updated?: string | null;
}

export const ETA_STATUSES = ["on-track", "delayed", "stuck", "queued"] as const;
export type EtaStatus = (typeof ETA_STATUSES)[number];

/** A card's `run`: the run of its current visit to its lane. */
export interface CardRun {
  id: string;
  state: "claimed" | "running" | "done" | "needs-input" | "failed";
  runner: string | null;
  claimed_by: string;
  claimed: string;
  started: string | null;
  ended: string | null;
}

/** A card as the create, read-one and edit endpoints return it. */
export interface CardCreated extends Card {
  body: string;
}
export type CardDetail = CardCreated;

export interface CardMovedEvent {
  id: string;
  at: string;
  source: string;
  kind: "card.moved";
  board: string;
  card: string;
  lane: LaneSlug;
  from: LaneSlug | null;
  revision: number;
  key: string;
  actor: string;
}

export interface CardUpdatedEvent {
  id: string;
  at: string;
  source: string;
  kind: "card.updated";
  board: string;
  card: string;
  lane: LaneSlug;
  revision: number;
  /** The names of the changed fields, without values. */
  fields: string[];
  key: string;
  actor: string;
}

/** A board's workflow was replaced; the event does not carry the new workflow. */
export interface WorkflowReplacedEvent {
  id: string;
  at: string;
  source: string;
  kind: "workflow.replaced";
  board: string;
}

/** A board's display name was changed in place. */
export interface BoardRenamedEvent {
  id: string;
  at: string;
  source: string;
  kind: "board.renamed";
  board: string;
  name: string;
  actor: string;
}

/** A comment, question or answer was added to a card; it carries no text. */
export interface CardCommentedEvent {
  id: string;
  at: string;
  source: string;
  kind: "card.commented";
  board: string;
  card: string;
  lane: LaneSlug;
  comment: string;
  comment_kind: CommentKind;
  answers: string | null;
  comment_count: number;
  open_questions: string[];
  key: string;
  actor: string;
}

/**
 * A card's run was claimed, reported on, or ended by a move (add-runs). The page reads only which
 * card it is about; the card read says what the run is now.
 */
export interface RunChangedEvent {
  id: string;
  at: string;
  source: string;
  kind: "run.changed";
  board: string;
  card: string;
  /** The run's id. */
  run: string;
  state: string;
  key: string;
  actor: string;
}

/** A card's ETA was updated or cleared; carries no revision bump. */
export interface CardEtaEvent {
  id: string;
  at: string;
  source: string;
  kind: "card.eta";
  board: string;
  card: string;
  lane: LaneSlug;
  eta: string | null;
  eta_status: EtaStatus | null;
  eta_note: string | null;
  eta_updated: string | null;
  key: string;
  actor: string;
}

export type CardEvent = CardMovedEvent | CardUpdatedEvent;
export type StreamEvent =
  | CardEvent
  | WorkflowReplacedEvent
  | CardCommentedEvent
  | RunChangedEvent
  | CardEtaEvent
  | BoardRenamedEvent;

/** A board was deleted: it is gone from every read. No event is sent for its cards. */
export interface BoardDeletedEvent {
  id: string;
  at: string;
  source: string;
  kind: "board.deleted";
  board: string;
  actor: string;
}

/** A board delete: `confirm` repeats the board's key exactly. */
export interface BoardDelete {
  actor: string;
  confirm: string;
}

/** The answer to a board delete: the board as it was, its card count, and deleted_at. */
export interface BoardDeleted {
  board: Board;
  cards: number;
  deleted_at: string;
}

export const boardDeleteFields: Record<keyof BoardDelete, readonly JsonType[]> = {
  actor: ["string"],
  confirm: ["string"],
};
export const boardDeleteRequired: readonly (keyof BoardDelete)[] = ["actor", "confirm"];
export const boardDeletedFields: Record<keyof BoardDeleted, readonly JsonType[]> = {
  board: ["object"],
  cards: ["integer"],
  deleted_at: ["string"],
};

export interface BoardCreate {
  key: string;
  name: string;
  actor: string;
}

export interface BoardRename {
  name: string;
  actor: string;
}

export const boardRenameFields: Record<keyof BoardRename, readonly JsonType[]> = {
  name: ["string"],
  actor: ["string"],
};
export const boardRenameRequired: readonly (keyof BoardRename)[] = ["name", "actor"];

/** Unset optional fields are left out, never sent as null. */
export interface CardCreate {
  title: string;
  actor: string;
  body?: string;
  type?: string;
  goal?: string;
  impact?: number;
  urgency?: number;
  source?: string;
  repo?: string;
  depends_on?: string[];
  start_date?: string;
  due_date?: string;
  parent_id?: string;
}

export interface CardMove {
  lane: LaneSlug;
  actor: string;
  /** The revision the move is based on; sent only when the caller knows one. */
  revision?: number;
}

/** What a client may change; a named field is replaced whole and `null` clears it. */
export interface CardEdit {
  revision: number;
  actor: string;
  title?: string;
  body?: string;
  type?: string | null;
  goal?: string | null;
  impact?: number | null;
  urgency?: number | null;
  source?: string | null;
  repo?: string | null;
  change?: string | null;
  depends_on?: string[];
  ai_budget_usd?: number | null;
  external_ref?: string | null;
  start_date?: string | null;
  due_date?: string | null;
  parent_id?: string | null;
}

/** The fields of `CardEdit` other than `revision` and `actor`. */
export type EditableField = Exclude<keyof CardEdit, "revision" | "actor">;

export interface ApiError {
  error: string;
}

export type JsonType = "string" | "integer" | "number" | "boolean" | "array" | "object" | "null";

/**
 * The JSON type of every key, written out so that code can check the keys against the server's
 * OpenAPI document and against answers at run time. Typed as a Record over the interface's keys,
 * so adding or removing a key in one place without the other fails the type check.
 */
export const boardFields: Record<keyof Board, readonly JsonType[]> = {
  key: ["string"],
  name: ["string"],
  created: ["string"],
};

/** The keys of a card that are read as optional, and so not part of its checked shape. */
type OptionalCardKey =
  | "start_date"
  | "due_date"
  | "parent_id"
  | "lane_revision"
  | "previous_lane"
  | "comment_count"
  | "open_questions"
  | "run"
  | "eta"
  | "eta_status"
  | "eta_note"
  | "eta_updated";

export const cardFields: Record<Exclude<keyof Card, OptionalCardKey>, readonly JsonType[]> = {
  id: ["string"],
  board: ["string"],
  title: ["string"],
  lane: ["string"],
  type: ["string", "null"],
  goal: ["string", "null"],
  impact: ["integer", "null"],
  urgency: ["integer", "null"],
  source: ["string", "null"],
  repo: ["string", "null"],
  change: ["string", "null"],
  depends_on: ["array"],
  ai_budget_usd: ["number", "null"],
  external_ref: ["string", "null"],
  revision: ["integer"],
  created: ["string"],
  updated: ["string"],
};

export const cardCreatedFields: Record<
  Exclude<keyof CardCreated, OptionalCardKey>,
  readonly JsonType[]
> = {
  ...cardFields,
  body: ["string"],
};

export const boardCreateFields: Record<keyof BoardCreate, readonly JsonType[]> = {
  key: ["string"],
  name: ["string"],
  actor: ["string"],
};
export const boardCreateRequired: readonly (keyof BoardCreate)[] = ["key", "name", "actor"];
/** Keys of the server's board create schema that this app never sends: the workflow to give it. */
export const boardCreateUnused: readonly string[] = ["workflow"];

/** The request body schema also lists `change`, `ai_budget_usd` and `external_ref`. */
export const cardCreateFields: Record<keyof CardCreate, readonly JsonType[]> = {
  title: ["string"],
  actor: ["string"],
  body: ["string"],
  type: ["string", "null"],
  goal: ["string", "null"],
  impact: ["integer", "null"],
  urgency: ["integer", "null"],
  source: ["string", "null"],
  repo: ["string", "null"],
  depends_on: ["array"],
  start_date: ["string", "null"],
  due_date: ["string", "null"],
  parent_id: ["string", "null"],
};
export const cardCreateRequired: readonly (keyof CardCreate)[] = ["title", "actor"];
/** Keys of the server's create schema that this app never sends. */
export const cardCreateUnused: readonly string[] = ["change", "ai_budget_usd", "external_ref"];

export const cardMoveFields: Record<keyof CardMove, readonly JsonType[]> = {
  lane: ["string"],
  actor: ["string"],
  revision: ["integer", "null"],
};
export const cardMoveRequired: readonly (keyof CardMove)[] = ["lane", "actor"];
/** Keys of the server's move schema that this app never sends: the visit the move is based on. */
export const cardMoveUnused: readonly string[] = ["lane_revision"];

/**
 * API routes this page does not call: agent runs, card ETA updates, and `whoami`. Listed so that
 * the contract test notices any route it does not know.
 */
export const unusedRoutes: readonly [string, string][] = [
  ["/api/v1/boards/{board}", "patch"],
  ["/api/v1/boards/{board}/cards/{card_id}/eta", "put"],
  ["/api/v1/boards/{board}/cards/{card_id}/runs", "post"],
  ["/api/v1/boards/{board}/cards/{card_id}/runs/{run_id}", "get"],
  ["/api/v1/boards/{board}/cards/{card_id}/runs/{run_id}/report", "post"],
  ["/api/v1/boards/{board}/open-runs", "get"],
  ["/api/v1/whoami", "get"],
];

export const cardEtaFields: Record<
  "eta" | "eta_status" | "eta_note" | "eta_updated",
  readonly JsonType[]
> = {
  eta: ["string", "null"],
  eta_status: ["string", "null"],
  eta_note: ["string", "null"],
  eta_updated: ["string", "null"],
};

/** As the server's schema declares them: `null` is allowed by the schema, and checked at run time. */
export const cardEditFields: Record<keyof CardEdit, readonly JsonType[]> = {
  revision: ["integer"],
  actor: ["string"],
  title: ["string", "null"],
  body: ["string", "null"],
  type: ["string", "null"],
  goal: ["string", "null"],
  impact: ["integer", "null"],
  urgency: ["integer", "null"],
  source: ["string", "null"],
  repo: ["string", "null"],
  change: ["string", "null"],
  depends_on: ["array", "null"],
  ai_budget_usd: ["number", "null"],
  external_ref: ["string", "null"],
  start_date: ["string", "null"],
  due_date: ["string", "null"],
  parent_id: ["string", "null"],
};
export const cardEditRequired: readonly (keyof CardEdit)[] = ["revision", "actor"];

// Comments (add-card-comments)

export type CommentKind = "comment" | "question" | "answer";

/** A comment on a card, as the API returns it. */
export interface Comment {
  id: string;
  kind: CommentKind;
  /** The id of the question an answer answers; `null` for any other kind. */
  answers: string | null;
  author: string;
  created: string;
  text: string;
}

/** A plain comment leaves `kind` and `answers` out; an answer names its question. */
export interface CommentAdd {
  actor: string;
  text: string;
  kind?: "answer";
  answers?: string;
}

export const commentFields: Record<keyof Comment, readonly JsonType[]> = {
  id: ["string"],
  kind: ["string"],
  answers: ["string", "null"],
  author: ["string"],
  created: ["string"],
  text: ["string"],
};

/** As the server's schema declares them; this app sends only `actor`, `text`, and for an answer `kind` and `answers`. */
export const commentAddFields: Record<keyof CommentAdd, readonly JsonType[]> = {
  actor: ["string"],
  text: ["string"],
  kind: ["string", "null"],
  answers: ["string", "null"],
};
export const commentAddRequired: readonly (keyof CommentAdd)[] = ["actor", "text"];

export const cardRunFields: Record<keyof CardRun, readonly JsonType[]> = {
  id: ["string"],
  state: ["string"],
  runner: ["string", "null"],
  claimed_by: ["string"],
  claimed: ["string"],
  started: ["string", "null"],
  ended: ["string", "null"],
};

export const RUN_STATES: readonly CardRun["state"][] = [
  "claimed",
  "running",
  "done",
  "needs-input",
  "failed",
];

export type RunEndReason = "reported" | "card-moved";

export const RUN_END_REASONS: readonly RunEndReason[] = ["reported", "card-moved"];

/** A full run record, as `GET /api/v1/boards/{board}/cards/{card_id}/runs` returns it. */
export interface Run {
  id: string;
  board: string;
  card: string;
  lane: LaneSlug;
  lane_revision: number;
  state: CardRun["state"];
  skill: string | null;
  runner: string | null;
  claimed_by: string;
  reporter: string | null;
  claimed: string;
  started: string | null;
  ended: string | null;
  end_reason: RunEndReason | null;
  ended_by: string | null;
  cost_usd: number | null;
  question: string | null;
  note: string | null;
}

export const runFields: Record<keyof Run, readonly JsonType[]> = {
  id: ["string"],
  board: ["string"],
  card: ["string"],
  lane: ["string"],
  lane_revision: ["integer"],
  state: ["string"],
  skill: ["string", "null"],
  runner: ["string", "null"],
  claimed_by: ["string"],
  reporter: ["string", "null"],
  claimed: ["string"],
  started: ["string", "null"],
  ended: ["string", "null"],
  end_reason: ["string", "null"],
  ended_by: ["string", "null"],
  cost_usd: ["number", "null"],
  question: ["string", "null"],
  note: ["string", "null"],
};

// The overview (add-overview, add-web-overview)

/** The groups of the overview, in the server's order. */
export const OVERVIEW_GROUPS = [
  "waiting-on-me",
  "agents-working",
  "waiting-outside",
  "stuck",
  "recently-done",
] as const;
export type OverviewGroupId = (typeof OVERVIEW_GROUPS)[number];

/** Why a card is stuck, in the server's order. */
export const STUCK_REASONS = [
  "run-failed",
  "run-stalled",
  "run-aged",
  "outcome-not-moved",
  "lane-aged",
] as const;
export type StuckReason = (typeof STUCK_REASONS)[number];

/** One card in a group of the overview. */
export interface OverviewEntry {
  /** The card as the board's card list holds it. */
  card: Card;
  board_name: string;
  lane_name: string;
  lane_entered: string;
  reasons: StuckReason[];
  overdue?: boolean | null;
  due_soon?: boolean | null;
}

export interface OverviewGroup {
  group: OverviewGroupId;
  /** Every card of the group, also those the answer leaves out. */
  count: number;
  entries: OverviewEntry[];
}

/** The answer of `GET /api/v1/overview`. */
export interface Overview {
  at: string;
  /** The id of the latest event the answer reflects, or `null` when the server has emitted none. */
  last_event: string | null;
  groups: OverviewGroup[];
  overdue?: OverviewEntry[] | null;
}

export const overviewFields: Record<keyof Overview, readonly JsonType[]> = {
  at: ["string"],
  last_event: ["string", "null"],
  groups: ["array"],
  overdue: ["array", "null"],
};
export const overviewGroupFields: Record<keyof OverviewGroup, readonly JsonType[]> = {
  group: ["string"],
  count: ["integer"],
  entries: ["array"],
};
export const overviewEntryFields: Record<keyof OverviewEntry, readonly JsonType[]> = {
  card: ["object"],
  board_name: ["string"],
  lane_name: ["string"],
  lane_entered: ["string"],
  reasons: ["array"],
  overdue: ["boolean", "null"],
  due_soon: ["boolean", "null"],
};
