import { parseWorkflow } from "../workflow/parse";
import { isLaneSlug } from "../workflow/types";
import type { LaneSlug, Workflow } from "../workflow/types";
import { CARD_ID } from "./ids";
import { getToken } from "./token";
import type {
  Board,
  BoardCreate,
  BoardDelete,
  BoardDeleted,
  Card,
  CardCreate,
  CardCreated,
  CardDetail,
  CardEdit,
  CardMove,
  Comment,
  CommentAdd,
  CardRun,
  EtaStatus,
  JsonType,
  Overview,
  OverviewEntry,
  OverviewGroup,
  Run,
  StuckReason,
} from "./types";
import {
  ETA_STATUSES,
  OVERVIEW_GROUPS,
  RUN_END_REASONS,
  RUN_STATES,
  STUCK_REASONS,
  boardDeletedFields,
  boardFields,
  cardCreatedFields,
  cardFields,
  cardRunFields,
  commentFields,
  overviewEntryFields,
  overviewFields,
  overviewGroupFields,
  runFields,
} from "./types";

export const ACTOR = "owner";
export const REQUEST_TIMEOUT_MS = 10_000;

/** A write refused with 401: the server wants an access token. `hadToken`: one was sent. */
export interface AccessTokenRefused {
  hadToken: boolean;
}

export type ApiResult<T> =
  | { ok: true; value: T }
  | {
      ok: false;
      kind: "refused";
      status: number;
      error: string;
      /** Set for a write refused with 401; every other refusal leaves it out. */
      accessToken?: AccessTokenRefused;
    }
  | { ok: false; kind: "address"; status: number; error: string }
  /** An edit based on an old revision (`card` is the card as it is now), or on a card file changed by hand (`card` is null). */
  | { ok: false; kind: "conflict"; error: string; card: CardDetail | null }
  | { ok: false; kind: "unreachable" };

export type Failure = Exclude<ApiResult<never>, { ok: true }>;

type FetchLike = (input: string, init: RequestInit) => Promise<Response>;
type Method = "GET" | "POST" | "PATCH" | "PUT";

/** The methods that change something; only they carry the access token. */
const WRITE_METHODS: readonly Method[] = ["POST", "PATCH", "PUT"];

/** The headers of a request: JSON for a body, and the token on a write when one is held. */
export function requestHeaders(
  method: Method,
  hasBody: boolean,
  token: string | null,
): Record<string, string> {
  const headers: Record<string, string> = {};
  if (hasBody) headers["Content-Type"] = "application/json";
  if (token !== null && WRITE_METHODS.includes(method)) {
    headers["Authorization"] = `Bearer ${token}`;
  }
  return headers;
}

/** The access token part of a failure, for a write refused with 401; null otherwise. */
export function accessTokenRefused(failure: Failure): AccessTokenRefused | null {
  return failure.kind === "refused" ? (failure.accessToken ?? null) : null;
}

function jsonTypeOf(value: unknown): JsonType | "other" {
  if (value === null) return "null";
  if (Array.isArray(value)) return "array";
  switch (typeof value) {
    case "string":
      return "string";
    case "boolean":
      return "boolean";
    case "number":
      return Number.isInteger(value) ? "integer" : "number";
    case "object":
      return "object";
    default:
      return "other";
  }
}

function matchesShape(
  value: unknown,
  shape: Record<string, readonly JsonType[]>,
  optionalKeys: ReadonlySet<string> = EMPTY_KEYS,
): boolean {
  if (typeof value !== "object" || value === null || Array.isArray(value)) return false;
  const record = value as Record<string, unknown>;
  return Object.entries(shape).every(([key, types]) => {
    const raw = record[key];
    if (raw === undefined && optionalKeys.has(key)) return true;
    const actual = jsonTypeOf(raw);
    // An integer is also a number.
    return (
      actual !== "other" &&
      (types.includes(actual) || (actual === "integer" && types.includes("number")))
    );
  });
}

const EMPTY_KEYS: ReadonlySet<string> = new Set();
const OPTIONAL_ENTRY_KEYS: ReadonlySet<string> = new Set(["overdue", "due_soon"]);
const OPTIONAL_OVERVIEW_KEYS: ReadonlySet<string> = new Set(["overdue"]);

function optionalStringOrNull(
  value: Record<string, unknown>,
  key: string,
): { ok: true; value: string | null } | { ok: false } {
  if (!(key in value) || value[key] === undefined) return { ok: true, value: null };
  const raw = value[key];
  return raw === null || typeof raw === "string" ? { ok: true, value: raw } : { ok: false };
}

function isBoard(value: unknown): value is Board {
  return matchesShape(value, boardFields);
}

/**
 * A card from an answer, or `undefined` when it is malformed. `previous_lane` may be absent (an
 * older server) and is then `null`; present, it is a lane slug or `null`.
 */
function readCard(value: unknown): Card | undefined {
  if (!matchesShape(value, cardFields)) return undefined;
  // The comment keys are taken by `commentKeys`, which leaves out malformed ones.
  const card: Omit<Card, "previous_lane" | "start_date" | "due_date" | "parent_id"> & {
    previous_lane?: unknown;
    start_date?: unknown;
    due_date?: unknown;
    parent_id?: unknown;
  } = {
    ...(value as Omit<Card, "previous_lane" | "start_date" | "due_date" | "parent_id"> & {
      previous_lane?: unknown;
      start_date?: unknown;
      due_date?: unknown;
      parent_id?: unknown;
    }),
  };
  delete card.comment_count;
  delete card.open_questions;
  delete card.run;
  delete card.eta;
  delete card.eta_status;
  delete card.eta_note;
  delete card.eta_updated;
  const rawRecord = value as Record<string, unknown>;
  const startDate = optionalStringOrNull(rawRecord, "start_date");
  const dueDate = optionalStringOrNull(rawRecord, "due_date");
  const parentId = optionalStringOrNull(rawRecord, "parent_id");
  if (!startDate.ok || !dueDate.ok || !parentId.ok) return undefined;
  const previous = card.previous_lane ?? null;
  if (previous !== null && !isLaneSlug(previous)) return undefined;
  if (
    !CARD_ID.test(card.id) ||
    !isLaneSlug(card.lane) ||
    !card.depends_on.every((id) => typeof id === "string")
  ) {
    return undefined;
  }
  const run = runOf(value);
  return {
    ...card,
    start_date: startDate.value,
    due_date: dueDate.value,
    parent_id: parentId.value,
    previous_lane: previous,
    ...commentKeys(value),
    ...(run === undefined ? {} : { run }),
    ...etaKeys(value),
  };
}

/**
 * A card's optional ETA fields: absent keys stay absent (older server), valid strings/statuses and
 * nulls are kept, and malformed values count as null.
 */
function etaKeys(value: unknown): Pick<Card, "eta" | "eta_status" | "eta_note" | "eta_updated"> {
  if (typeof value !== "object" || value === null) return {};
  const result: Pick<Card, "eta" | "eta_status" | "eta_note" | "eta_updated"> = {};
  if ("eta" in value) {
    const raw = field(value, "eta");
    result.eta = typeof raw === "string" ? raw : null;
  }
  if ("eta_status" in value) {
    const raw = field(value, "eta_status");
    result.eta_status =
      typeof raw === "string" && (ETA_STATUSES as readonly string[]).includes(raw)
        ? (raw as EtaStatus)
        : null;
  }
  if ("eta_note" in value) {
    const raw = field(value, "eta_note");
    result.eta_note = typeof raw === "string" ? raw : null;
  }
  if ("eta_updated" in value) {
    const raw = field(value, "eta_updated");
    result.eta_updated = typeof raw === "string" ? raw : null;
  }
  return result;
}

/**
 * A card's `run` with exactly its seven keys: `undefined` when the card has none (an older
 * server), `null` when it is `null` or malformed (a malformed run is no run the page can show).
 */
function runOf(value: unknown): CardRun | null | undefined {
  if (typeof value !== "object" || value === null || !("run" in value)) return undefined;
  const run = field(value, "run");
  if (!matchesShape(run, cardRunFields)) return null;
  const { id, state, runner, claimed_by, claimed, started, ended } = run as CardRun;
  if (!RUN_STATES.includes(state)) return null;
  return { id, state, runner, claimed_by, claimed, started, ended };
}

function isGroupId(value: unknown): value is OverviewGroup["group"] {
  return (OVERVIEW_GROUPS as readonly unknown[]).includes(value);
}

function readEntry(value: unknown): OverviewEntry | undefined {
  if (!matchesShape(value, overviewEntryFields, OPTIONAL_ENTRY_KEYS)) return undefined;
  const entry = value as Record<string, unknown>;
  const card = readCard(entry["card"]);
  const reasons = entry["reasons"] as unknown[];
  if (card === undefined || !reasons.every((reason) => typeof reason === "string")) {
    return undefined;
  }
  const parsed: OverviewEntry = {
    card,
    board_name: entry["board_name"] as string,
    lane_name: entry["lane_name"] as string,
    lane_entered: entry["lane_entered"] as string,
    // A reason this page does not know (a newer server's) is left out, the known ones kept.
    reasons: reasons.filter((reason): reason is StuckReason =>
      (STUCK_REASONS as readonly unknown[]).includes(reason),
    ),
  };
  if (typeof entry["overdue"] === "boolean") parsed.overdue = entry["overdue"];
  if (typeof entry["due_soon"] === "boolean") parsed.due_soon = entry["due_soon"];
  return parsed;
}

/**
 * The overview from an answer, or `undefined` when it is not one: every group must be one of the
 * five, at most once, with a whole count and well-formed entries, each with its card.
 */
export function readOverview(value: unknown): Overview | undefined {
  if (!matchesShape(value, overviewFields, OPTIONAL_OVERVIEW_KEYS)) return undefined;
  const record = value as Record<string, unknown>;
  const groups: OverviewGroup[] = [];
  for (const raw of record["groups"] as unknown[]) {
    if (!matchesShape(raw, overviewGroupFields)) return undefined;
    const group = raw as Record<string, unknown>;
    const id = group["group"];
    const count = group["count"] as number;
    if (!isGroupId(id) || groups.some((seen) => seen.group === id) || count < 0) return undefined;
    const entries: OverviewEntry[] = [];
    for (const item of group["entries"] as unknown[]) {
      const entry = readEntry(item);
      if (entry === undefined) return undefined;
      entries.push(entry);
    }
    groups.push({ group: id, count, entries });
  }
  const result: Overview = {
    at: record["at"] as string,
    last_event: record["last_event"] as string | null,
    groups,
  };
  const rawOverdue = record["overdue"];
  if (Array.isArray(rawOverdue)) {
    const overdue: OverviewEntry[] = [];
    for (const item of rawOverdue) {
      const entry = readEntry(item);
      if (entry === undefined) return undefined;
      overdue.push(entry);
    }
    result.overdue = overdue;
  }
  return result;
}

export function isOverview(value: unknown): value is Overview {
  return readOverview(value) !== undefined;
}

/**
 * A card's `comment_count` and `open_questions` when both are well formed; an older server's card
 * lacks them, and then the card has no open question.
 */
function commentKeys(value: unknown): Pick<Card, "comment_count" | "open_questions"> {
  const count = field(value, "comment_count");
  const open = field(value, "open_questions");
  const valid =
    typeof count === "number" &&
    Number.isInteger(count) &&
    Array.isArray(open) &&
    open.every((id) => typeof id === "string");
  return valid ? { comment_count: count, open_questions: [...open] } : {};
}

const COMMENT_KINDS: readonly string[] = ["comment", "question", "answer"];

/** A comment from an answer, or `undefined` when it is malformed. */
function readComment(value: unknown): Comment | undefined {
  if (!matchesShape(value, commentFields)) return undefined;
  const comment = value as Comment;
  if (!COMMENT_KINDS.includes(comment.kind)) return undefined;
  if ((comment.kind === "answer") !== (comment.answers !== null)) return undefined;
  const { id, kind, answers, author, created, text } = comment;
  return { id, kind, answers, author, created, text };
}

/** A full run record from an answer, or `undefined` when it is malformed. */
function readRun(value: unknown): Run | undefined {
  if (!matchesShape(value, runFields)) return undefined;
  const run = value as Run;
  if (!isLaneSlug(run.lane) || !RUN_STATES.includes(run.state)) return undefined;
  if (run.end_reason !== null && !RUN_END_REASONS.includes(run.end_reason)) return undefined;
  return {
    id: run.id,
    board: run.board,
    card: run.card,
    lane: run.lane,
    lane_revision: run.lane_revision,
    state: run.state,
    skill: run.skill,
    runner: run.runner,
    claimed_by: run.claimed_by,
    reporter: run.reporter,
    claimed: run.claimed,
    started: run.started,
    ended: run.ended,
    end_reason: run.end_reason,
    ended_by: run.ended_by,
    cost_usd: run.cost_usd,
    question: run.question,
    note: run.note,
  };
}

function readBoardDeleted(value: unknown): BoardDeleted | undefined {
  if (!matchesShape(value, boardDeletedFields)) return undefined;
  const answer = value as BoardDeleted;
  if (!isBoard(answer.board) || answer.cards < 0) return undefined;
  return { board: answer.board, cards: answer.cards, deleted_at: answer.deleted_at };
}

function readCardCreated(value: unknown): CardCreated | undefined {
  if (!matchesShape(value, cardCreatedFields)) return undefined;
  const card = readCard(value);
  return card === undefined ? undefined : { ...card, body: (value as CardCreated).body };
}

function field(value: unknown, key: string): unknown {
  return typeof value === "object" && value !== null
    ? (value as Record<string, unknown>)[key]
    : undefined;
}

const UNREACHABLE: Failure = { ok: false, kind: "unreachable" };

export interface Client {
  listBoards: () => Promise<ApiResult<Board[]>>;
  createBoard: (key: string, name: string) => Promise<ApiResult<Board>>;
  listCards: (board: string) => Promise<ApiResult<Card[]>>;
  createCard: (board: string, fields: Omit<CardCreate, "actor">) => Promise<ApiResult<CardCreated>>;
  /** `revision` is sent only when given: the move is then refused when the card has changed. */
  moveCard: (
    board: string,
    id: string,
    lane: LaneSlug,
    revision?: number,
  ) => Promise<ApiResult<Card>>;
  getWorkflow: (board: string) => Promise<ApiResult<Workflow>>;
  /** The overview across all boards, as the server's default answer (no query). */
  getOverview: () => Promise<ApiResult<Overview>>;
  getCard: (board: string, id: string) => Promise<ApiResult<CardDetail>>;
  editCard: (
    board: string,
    id: string,
    fields: Omit<CardEdit, "actor">,
  ) => Promise<ApiResult<CardDetail>>;
  /** Deletes a board as the owner, repeating its key as the confirmation. */
  deleteBoard: (key: string) => Promise<ApiResult<BoardDeleted>>;
  /** A card's comments, oldest first. */
  listComments: (board: string, id: string) => Promise<ApiResult<Comment[]>>;
  /** Adds a comment as the owner; with `answers`, the answer to that question of the card. */
  addComment: (
    board: string,
    id: string,
    text: string,
    answers?: string,
  ) => Promise<ApiResult<Comment>>;
  /** A card's runs, newest first. */
  listRuns: (board: string, id: string) => Promise<ApiResult<Run[]>>;
}

export function createClient(
  fetchImpl: FetchLike = (input, init) => fetch(input, init),
  timeoutMs: number = REQUEST_TIMEOUT_MS,
  /** The token to send on writes, read at each request; reads never send one. */
  token: () => string | null = getToken,
): Client {
  async function request<T>(
    method: Method,
    path: string,
    body: object | undefined,
    parse: (json: unknown) => T | undefined,
    /** Makes a 409 a `conflict` carrying the current card when the answer holds one. */
    conflictCard?: (json: unknown) => CardDetail | null,
  ): Promise<ApiResult<T>> {
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout> | undefined;
    // The timeout covers the whole exchange, even when the platform ignores the abort signal.
    const timeout = new Promise<Failure>((resolve) => {
      timer = setTimeout(() => {
        controller.abort();
        resolve(UNREACHABLE);
      }, timeoutMs);
    });
    const exchange = async (): Promise<ApiResult<T>> => {
      try {
        const init: RequestInit = { method, signal: controller.signal };
        const sent = WRITE_METHODS.includes(method) ? token() : null;
        const headers = requestHeaders(method, body !== undefined, sent);
        if (Object.keys(headers).length > 0) init.headers = headers;
        if (body !== undefined) init.body = JSON.stringify(body);
        const response = await fetchImpl(path, init);
        let json: unknown;
        try {
          json = await response.json();
        } catch {
          json = undefined;
        }
        if (response.ok) {
          const value = json === undefined ? undefined : parse(json);
          return value === undefined ? UNREACHABLE : { ok: true, value };
        }
        const message = field(json, "error");
        const error = typeof message === "string" ? message : "";
        if (response.status === 403 || response.status === 421) {
          return { ok: false, kind: "address", status: response.status, error };
        }
        // A gateway that cannot reach the server answers 502 or 504: that is no answer from it.
        if (response.status === 502 || response.status === 504) return UNREACHABLE;
        if (response.status === 401 && WRITE_METHODS.includes(method)) {
          return {
            ok: false,
            kind: "refused",
            status: 401,
            error: error !== "" ? error : "The server needs an access token for changes",
            accessToken: { hadToken: sent !== null },
          };
        }
        if (response.status === 409 && conflictCard !== undefined) {
          return {
            ok: false,
            kind: "conflict",
            error: error !== "" ? error : "The server answered 409",
            card: conflictCard(json),
          };
        }
        // Any other status is the server's answer, a refusal, even without a JSON body.
        return {
          ok: false,
          kind: "refused",
          status: response.status,
          error: error !== "" ? error : `The server answered ${String(response.status)}`,
        };
      } catch {
        return UNREACHABLE;
      }
    };
    try {
      return await Promise.race([exchange(), timeout]);
    } finally {
      clearTimeout(timer);
    }
  }

  const enc = encodeURIComponent;
  return {
    listBoards: () =>
      request("GET", "/api/v1/boards", undefined, (json) => {
        const boards = field(json, "boards");
        return Array.isArray(boards) && boards.every(isBoard) ? boards : undefined;
      }),
    createBoard: (key, name) => {
      const body: BoardCreate = { key, name, actor: ACTOR };
      return request("POST", "/api/v1/boards", body, (json) => (isBoard(json) ? json : undefined));
    },
    deleteBoard: (key) => {
      const body: BoardDelete = { actor: ACTOR, confirm: key };
      return request("POST", `/api/v1/boards/${enc(key)}/delete`, body, readBoardDeleted);
    },
    listCards: (board) =>
      request("GET", `/api/v1/boards/${enc(board)}/cards`, undefined, (json) => {
        const cards = field(json, "cards");
        // One malformed card is left out; the rest of the list still shows.
        // An entry of `depends_on` that is not an id is kept: the card shows it as unreadable.
        return Array.isArray(cards)
          ? cards.flatMap((card) => {
              const read = readCard(card);
              return read === undefined ? [] : [read];
            })
          : undefined;
      }),
    createCard: (board, fields) => {
      const body: CardCreate = { ...fields, actor: ACTOR };
      return request("POST", `/api/v1/boards/${enc(board)}/cards`, body, (json) =>
        readCardCreated(json),
      );
    },
    moveCard: (board, id, lane, revision) => {
      const body: CardMove = {
        lane,
        actor: ACTOR,
        ...(revision === undefined ? {} : { revision }),
      };
      return request("POST", `/api/v1/boards/${enc(board)}/cards/${enc(id)}/move`, body, readCard);
    },
    getWorkflow: (board) =>
      request("GET", `/api/v1/boards/${enc(board)}/workflow`, undefined, (json) => {
        return parseWorkflow(json) ?? undefined;
      }),
    getOverview: () => request("GET", "/api/v1/overview", undefined, readOverview),
    getCard: (board, id) =>
      request("GET", `/api/v1/boards/${enc(board)}/cards/${enc(id)}`, undefined, readCardCreated),
    editCard: (board, id, fields) => {
      const body: CardEdit = { ...fields, actor: ACTOR };
      return request(
        "PATCH",
        `/api/v1/boards/${enc(board)}/cards/${enc(id)}`,
        body,
        readCardCreated,
        (json) => readCardCreated(field(json, "card")) ?? null,
      );
    },
    listComments: (board, id) =>
      request(
        "GET",
        `/api/v1/boards/${enc(board)}/cards/${enc(id)}/comments`,
        undefined,
        (json) => {
          const comments = field(json, "comments");
          if (!Array.isArray(comments)) return undefined;
          const read = comments.map(readComment);
          return read.every((comment) => comment !== undefined) ? read : undefined;
        },
      ),
    addComment: (board, id, text, answers) => {
      const body: CommentAdd =
        answers === undefined
          ? { actor: ACTOR, text }
          : { actor: ACTOR, kind: "answer", answers, text };
      return request(
        "POST",
        `/api/v1/boards/${enc(board)}/cards/${enc(id)}/comments`,
        body,
        readComment,
      );
    },
    listRuns: (board, id) =>
      request("GET", `/api/v1/boards/${enc(board)}/cards/${enc(id)}/runs`, undefined, (json) => {
        const runs = field(json, "runs");
        if (!Array.isArray(runs)) return undefined;
        const read = runs.map(readRun);
        return read.every((run) => run !== undefined) ? read : undefined;
      }),
  };
}

/** The text a notice shows for a failed request. */
export function failureText(failure: Failure): string {
  if (failure.kind === "unreachable") return "Could not reach the Kaban server";
  return failure.error;
}
