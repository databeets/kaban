import { act, render } from "@testing-library/react";
import type { ApiResult, Client, Failure } from "../api/client";
import type {
  Board,
  BoardDeleted,
  BoardDeletedEvent,
  BoardRenamedEvent,
  Card,
  CardCreated,
  CardDetail,
  CardEdit,
  CardEtaEvent,
  CardMovedEvent,
  CardCommentedEvent,
  CardRun,
  CardUpdatedEvent,
  Comment,
  CommentKind,
  EtaStatus,
  Overview,
  OverviewEntry,
  OverviewGroupId,
  Run,
  RunChangedEvent,
  StreamEvent,
  WorkflowReplacedEvent,
} from "../api/types";
import { App } from "../app/App";
import type { Deps } from "../app/deps";
import type { EventSourceLike } from "../live/stream";
import { defaultWorkflow } from "../workflow/fixtures";
import type { LaneSlug, Workflow } from "../workflow/types";
import { iso, makeCard } from "./factory";

/** A stand-in for the platform's EventSource that the test drives by hand. */
export class FakeSource implements EventSourceLike {
  onopen: ((event: Event) => void) | null = null;
  onerror: ((event: Event) => void) | null = null;
  closed = false;
  private listeners: { type: string; listener: (event: MessageEvent<string>) => void }[] = [];
  constructor(readonly url: string) {}
  addEventListener(type: string, listener: (event: MessageEvent<string>) => void) {
    this.listeners.push({ type, listener });
  }
  close() {
    this.closed = true;
  }
  open() {
    this.onopen?.(new Event("open"));
  }
  fail() {
    this.onerror?.(new Event("error"));
  }
  /** A message as the server's stream would send it, of any kind the page listens for. */
  sendRaw(type: string, data: string) {
    for (const entry of this.listeners) {
      if (entry.type === type) entry.listener(new MessageEvent(type, { data }));
    }
  }
  /** The server's `stream.ping` message. */
  ping() {
    const data = '{"kind":"stream.ping","at":"2026-01-02T03:04:05Z"}';
    for (const entry of this.listeners) {
      if (entry.type === "stream.ping") entry.listener(new MessageEvent(entry.type, { data }));
    }
  }
  send(event: StreamEvent | BoardDeletedEvent) {
    for (const entry of this.listeners) {
      if (entry.type === event.kind) {
        entry.listener(new MessageEvent(event.kind, { data: JSON.stringify(event) }));
      }
    }
  }
}

type Kind =
  | "listBoards"
  | "createBoard"
  | "deleteBoard"
  | "listCards"
  | "createCard"
  | "moveCard"
  | "getCard"
  | "editCard"
  | "getWorkflow"
  | "listComments"
  | "addComment"
  | "listRuns"
  | "getOverview";

export interface Call {
  kind: Kind;
  board?: string;
  id?: string;
  lane?: LaneSlug;
  /** The revision a move or an edit was based on. */
  revision?: number;
  body?: unknown;
  key?: string;
  name?: string;
}

/** An in-memory Kaban server behind the client's interface. */
export class FakeServer {
  boards: Board[];
  cards: Card[];
  /** The text of each card by id; a card without an entry has an empty one. */
  bodies: Record<string, string> = {};
  calls: Call[] = [];
  /** The workflow of each board; a board without an entry has the default workflow. */
  workflows: Record<string, Workflow> = {};
  private overrides = new Map<Kind, (() => Promise<ApiResult<never>>)[]>();
  private nextNumber: number;

  constructor(boards: Board[], cards: Card[] = []) {
    this.boards = boards;
    this.cards = cards;
    this.nextNumber =
      Math.max(0, ...cards.map((card) => Number(card.id.slice(card.id.indexOf("-") + 1)))) + 1;
  }

  /** The next request of this kind gets this failure. */
  failNext(kind: Kind, failure: Failure) {
    this.overrideNext(kind, () => Promise.resolve(failure));
  }

  /** The next request of this kind waits until the returned function is called. */
  holdNext(kind: Kind): { release: (result?: Failure | ApiResult<unknown>) => void } {
    let release: (result?: Failure | ApiResult<unknown>) => void = () => undefined;
    this.overrideNext(
      kind,
      () =>
        new Promise((resolve) => {
          release = (result) => {
            resolve((result ?? undefined) as never);
          };
        }),
    );
    return { release: (result) => release(result) };
  }

  private overrideNext(kind: Kind, answer: () => Promise<ApiResult<never>>) {
    const list = this.overrides.get(kind) ?? [];
    list.push(answer);
    this.overrides.set(kind, list);
  }

  private async answer<T>(kind: Kind, real: () => ApiResult<T>): Promise<ApiResult<T>> {
    const override = this.overrides.get(kind)?.shift();
    if (override !== undefined) {
      const result = await override();
      // A held request released without a result goes on to the real answer.
      if ((result as unknown) !== undefined) return result;
    }
    return real();
  }

  count(kind: Kind): number {
    return this.calls.filter((call) => call.kind === kind).length;
  }
  callsOf(kind: Kind): Call[] {
    return this.calls.filter((call) => call.kind === kind);
  }

  workflowOf(board: string): Workflow {
    return this.workflows[board] ?? defaultWorkflow;
  }

  /** Replaces a board's workflow as another client would, returning the event the stream carries. */
  replaceWorkflow(board: string, workflow: Workflow): WorkflowReplacedEvent {
    this.workflows[board] = workflow;
    return {
      id: `evt-workflow-${board}-${String(this.calls.length)}`,
      at: iso(0),
      source: "board",
      kind: "workflow.replaced",
      board,
    };
  }

  /** Deletes a board as another client would, returning the `board.deleted` event. */
  deleteElsewhere(key: string): BoardDeletedEvent {
    this.boards = this.boards.filter((item) => item.key !== key);
    this.cards = this.cards.filter((card) => card.board !== key);
    // A board created again with the same key has the default workflow.
    delete this.workflows[key];
    return {
      id: `evt-deleted-${key}-${String(this.calls.length)}`,
      at: iso(0),
      source: "board",
      kind: "board.deleted",
      board: key,
      actor: "owner",
    };
  }

  /** Renames a board as another client would, returning the `board.renamed` event. */
  renameElsewhere(key: string, name: string): BoardRenamedEvent {
    const existing = this.boards.find((item) => item.key === key);
    if (existing === undefined) throw new Error(`no board ${key}`);
    this.boards = this.boards.map((item) => (item.key === key ? { ...item, name } : item));
    return {
      id: `evt-renamed-${key}-${String(this.calls.length)}`,
      at: iso(0),
      source: "board",
      kind: "board.renamed",
      board: key,
      name,
      actor: "owner",
    };
  }

  cardsOf(board: string): Card[] {
    return this.cards.filter((card) => card.board === board);
  }

  /** Changes a card as another client would, returning the event the stream would carry. */
  moveElsewhere(id: string, lane: LaneSlug): CardMovedEvent {
    const card = this.cards.find((candidate) => candidate.id === id);
    if (card === undefined) throw new Error(`no card ${id}`);
    const from = card.lane;
    card.lane = lane;
    card.previous_lane = from;
    card.revision += 1;
    card.updated = iso(0);
    return this.eventFor(card, from);
  }

  /** Edits a card as another client would, returning the `card.updated` event the stream would carry. */
  editElsewhere(id: string, fields: Omit<CardEdit, "revision" | "actor">): CardUpdatedEvent {
    const card = this.cards.find((candidate) => candidate.id === id);
    if (card === undefined) throw new Error(`no card ${id}`);
    const changed = this.applyEdit(card, fields);
    return this.updatedEvent(card, changed);
  }

  /** The card as the read endpoint answers it. */
  detail(id: string): CardDetail {
    const card = this.cards.find((candidate) => candidate.id === id);
    if (card === undefined) throw new Error(`no card ${id}`);
    return { ...card, depends_on: [...card.depends_on], body: this.bodies[id] ?? "" };
  }

  private applyEdit(card: Card, fields: Omit<CardEdit, "revision" | "actor">): string[] {
    const changed: string[] = [];
    for (const [key, value] of Object.entries(fields)) {
      if (key === "body") {
        if ((this.bodies[card.id] ?? "") !== value) {
          this.bodies[card.id] = value as string;
          changed.push(key);
        }
        continue;
      }
      const record = card as unknown as Record<string, unknown>;
      if (JSON.stringify(record[key]) !== JSON.stringify(value)) {
        record[key] = value;
        changed.push(key);
      }
    }
    if (changed.length > 0) {
      card.revision += 1;
      card.updated = iso(0);
    }
    return changed.sort();
  }

  private updatedEvent(card: Card, fields: string[]): CardUpdatedEvent {
    return {
      id: `evt-${card.id}-${String(card.revision)}`,
      at: card.updated,
      source: "board",
      kind: "card.updated",
      board: card.board,
      card: card.id,
      lane: card.lane,
      revision: card.revision,
      fields,
      key: `${card.id}:updated:${String(card.revision)}`,
      actor: "agent:test",
    };
  }

  createElsewhere(card: Card): CardMovedEvent {
    this.cards.push(card);
    return this.eventFor(card, null);
  }

  private eventFor(card: Card, from: LaneSlug | null): CardMovedEvent {
    return {
      id: `evt-${card.id}-${String(card.revision)}`,
      at: card.updated,
      source: "board",
      kind: "card.moved",
      board: card.board,
      card: card.id,
      lane: card.lane,
      from,
      revision: card.revision,
      key: `${card.id}:${card.lane}:${String(card.revision)}`,
      actor: "agent:test",
    };
  }

  /** The `last_event` the overview answers with; tests set it as the stream's events go by. */
  lastEventId: string | null = null;

  /**
   * The overview as a server would compute it from the cards and workflows held here, without
   * aging: gate, waiting and done lanes, open runs, and failed or unmoved runs as stuck.
   */
  overview(): Overview {
    const groups: Record<OverviewGroupId, OverviewEntry[]> = {
      "waiting-on-me": [],
      "agents-working": [],
      "waiting-outside": [],
      stuck: [],
      "recently-done": [],
    };
    const boards = [...this.boards].sort((a, b) => (a.key < b.key ? -1 : 1));
    for (const info of boards) {
      const workflow = this.workflowOf(info.key);
      for (const card of this.cardsOf(info.key)) {
        const lane = workflow.lanes.find((candidate) => candidate.slug === card.lane);
        const run = card.run ?? null;
        const reasons: OverviewEntry["reasons"] = [];
        if (run?.state === "failed") reasons.push("run-failed");
        if (card.eta_status === "stuck") reasons.push("run-stalled");
        if (run?.state === "done" || run?.state === "needs-input") {
          reasons.push("outcome-not-moved");
        }
        const entry: OverviewEntry = {
          card: { ...card, depends_on: [...card.depends_on] },
          board_name: info.name,
          lane_name: lane?.name ?? card.lane,
          lane_entered: card.updated,
          reasons,
        };
        if (lane?.kind === "gate") groups["waiting-on-me"].push(entry);
        if (run?.state === "claimed" || run?.state === "running") {
          groups["agents-working"].push(entry);
        }
        if (lane?.kind === "waiting") groups["waiting-outside"].push(entry);
        if (reasons.length > 0) groups.stuck.push(entry);
        if (lane?.kind === "done") groups["recently-done"].push(entry);
      }
    }
    return {
      at: iso(0),
      last_event: this.lastEventId,
      groups: Object.entries(groups).map(([group, entries]) => ({
        group: group as OverviewGroupId,
        count: entries.length,
        entries,
      })),
    };
  }

  /** The runs of each card by id, newest first. */
  runs: Record<string, Run[]> = {};

  runsOf(id: string): Run[] {
    return this.runs[id] ?? [];
  }

  /** Changes a card's run as a dispatcher would, returning the `run.changed` event. */
  runElsewhere(id: string, run: CardRun | null): RunChangedEvent {
    const card = this.cards.find((candidate) => candidate.id === id);
    if (card === undefined) throw new Error(`no card ${id}`);
    card.run = run;
    this.runSeq += 1;
    return {
      id: `evt-${id}-run-${String(this.runSeq)}`,
      at: iso(0),
      source: "board",
      kind: "run.changed",
      board: card.board,
      card: id,
      run: run?.id ?? "r1",
      state: run?.state ?? "failed",
      key: `${id}:run:${run?.id ?? "r1"}:${run?.state ?? "failed"}`,
      actor: "dispatcher",
    };
  }
  private runSeq = 0;

  /** Updates or clears a card's ETA as a dispatcher would, returning the `card.eta` event. */
  etaElsewhere(
    id: string,
    fields: {
      eta?: string | null;
      eta_status?: EtaStatus | null;
      eta_note?: string | null;
      eta_updated?: string | null;
    },
  ): CardEtaEvent {
    const card = this.cards.find((candidate) => candidate.id === id);
    if (card === undefined) throw new Error(`no card ${id}`);
    const eta = fields.eta ?? null;
    const eta_status = fields.eta_status ?? null;
    const eta_note = fields.eta_note ?? null;
    const at = iso(0);
    const eta_updated =
      fields.eta_updated !== undefined
        ? fields.eta_updated
        : eta === null && eta_status === null && eta_note === null
          ? null
          : at;
    card.eta = eta;
    card.eta_status = eta_status;
    card.eta_note = eta_note;
    card.eta_updated = eta_updated;
    this.etaSeq += 1;
    return {
      id: `evt-${id}-eta-${String(this.etaSeq)}`,
      at,
      source: "board",
      kind: "card.eta",
      board: card.board,
      card: id,
      lane: card.lane,
      eta,
      eta_status,
      eta_note,
      eta_updated,
      key: `${id}:eta:${at}`,
      actor: "dispatcher",
    };
  }
  private etaSeq = 0;

  client: Client = {
    getOverview: () => {
      this.calls.push({ kind: "getOverview" });
      return this.answer("getOverview", () => ({ ok: true, value: this.overview() }));
    },
    listBoards: () => {
      this.calls.push({ kind: "listBoards" });
      return this.answer("listBoards", () => ({
        ok: true,
        value: this.boards.map((board) => ({ ...board })),
      }));
    },
    createBoard: (key, name) => {
      this.calls.push({ kind: "createBoard", key, name });
      return this.answer("createBoard", () => {
        const board: Board = { key, name, created: "2026-01-01T00:00:00Z" };
        this.boards.push(board);
        return { ok: true, value: board };
      });
    },
    deleteBoard: (key) => {
      this.calls.push({ kind: "deleteBoard", key, body: { actor: "owner", confirm: key } });
      return this.answer<BoardDeleted>("deleteBoard", () => {
        const found = this.boards.find((item) => item.key === key);
        if (found === undefined) {
          return { ok: false, kind: "refused", status: 404, error: "board not found" };
        }
        const cards = this.cardsOf(key).length;
        this.deleteElsewhere(key);
        return {
          ok: true,
          value: { board: { ...found }, cards, deleted_at: iso(0) },
        };
      });
    },
    listCards: (board) => {
      this.calls.push({ kind: "listCards", board });
      return this.answer("listCards", () => ({
        ok: true,
        value: this.cardsOf(board).map((card) => ({ ...card })),
      }));
    },
    createCard: (board, fields) => {
      this.calls.push({ kind: "createCard", board, body: fields });
      return this.answer<CardCreated>("createCard", () => {
        const id = `task-${String(this.nextNumber).padStart(4, "0")}`;
        this.nextNumber += 1;
        const card: Card = makeCard({
          id,
          board,
          lane: this.workflowOf(board).start,
          title: fields.title,
          type: fields.type ?? null,
          goal: fields.goal ?? null,
          impact: fields.impact ?? null,
          urgency: fields.urgency ?? null,
          repo: fields.repo ?? null,
          source: fields.source ?? null,
          depends_on: fields.depends_on ?? [],
          start_date: fields.start_date ?? null,
          due_date: fields.due_date ?? null,
          parent_id: fields.parent_id ?? null,
        });
        this.cards.push(card);
        if (fields.body !== undefined) this.bodies[id] = fields.body;
        return { ok: true, value: { ...card, body: fields.body ?? "" } };
      });
    },
    moveCard: (board, id, lane, revision) => {
      this.calls.push({
        kind: "moveCard",
        board,
        id,
        lane,
        ...(revision === undefined ? {} : { revision }),
      });
      return this.answer("moveCard", () => {
        const card = this.cards.find((candidate) => candidate.id === id);
        if (card === undefined) {
          return { ok: false, kind: "refused", status: 404, error: "card not found" };
        }
        if (revision !== undefined && revision !== card.revision) {
          return {
            ok: false,
            kind: "refused",
            status: 409,
            error: `the card is at revision ${String(card.revision)}, not ${String(revision)}`,
          };
        }
        card.previous_lane = card.lane;
        card.lane = lane;
        card.revision += 1;
        card.updated = iso(0);
        return { ok: true, value: { ...card } };
      });
    },
    getWorkflow: (board) => {
      this.calls.push({ kind: "getWorkflow", board });
      return this.answer("getWorkflow", () => ({ ok: true, value: this.workflowOf(board) }));
    },
    getCard: (board, id) => {
      this.calls.push({ kind: "getCard", board, id });
      return this.answer("getCard", () => {
        const card = this.cards.find(
          (candidate) => candidate.id === id && candidate.board === board,
        );
        if (card === undefined) {
          return { ok: false, kind: "refused", status: 404, error: "card not found" };
        }
        return { ok: true, value: this.detail(id) };
      });
    },
    listComments: (board, id) => this.commentCalls.listComments(board, id),
    addComment: (board, id, text, answers) =>
      this.commentCalls.addComment(board, id, text, answers),
    listRuns: (board, id) => {
      this.calls.push({ kind: "listRuns", board, id });
      return this.answer("listRuns", () => {
        if (!this.cards.some((card) => card.id === id && card.board === board)) {
          return { ok: false, kind: "refused", status: 404, error: "card not found" };
        }
        return { ok: true, value: this.runsOf(id).map((run) => ({ ...run })) };
      });
    },
    editCard: (board, id, fields) => {
      this.calls.push({ kind: "editCard", board, id, revision: fields.revision, body: fields });
      return this.answer("editCard", () => {
        const card = this.cards.find(
          (candidate) => candidate.id === id && candidate.board === board,
        );
        if (card === undefined) {
          return { ok: false, kind: "refused", status: 404, error: "card not found" };
        }
        if (fields.revision !== card.revision) {
          return {
            ok: false,
            kind: "conflict",
            error: `the card is at revision ${String(card.revision)}, not ${String(fields.revision)}`,
            card: this.detail(id),
          };
        }
        const named: Omit<CardEdit, "revision" | "actor"> & { revision?: number } = { ...fields };
        delete named.revision;
        const changed = this.applyEdit(card, named);
        // The stream would carry this edit: tests that want it deliver `lastEvent`.
        if (changed.length > 0) this.lastEvent = this.updatedEvent(card, changed);
        return { ok: true, value: this.detail(id) };
      });
    },
  };

  /** The `card.updated` event of the latest edit made through `editCard`. */
  lastEvent: CardUpdatedEvent | null = null;

  // Comments (add-card-comments)

  /** The comments of each card by id, oldest first. */
  comments: Record<string, Comment[]> = {};
  /** The `card.commented` event of the latest comment added through `addComment`. */
  lastCommentEvent: CardCommentedEvent | null = null;

  commentsOf(id: string): Comment[] {
    return this.comments[id] ?? [];
  }

  /** The ids of a card's questions without an answer, oldest first. */
  openQuestionsOf(id: string): string[] {
    const comments = this.commentsOf(id);
    const answered = new Set(comments.map((comment) => comment.answers));
    return comments
      .filter((comment) => comment.kind === "question" && !answered.has(comment.id))
      .map((comment) => comment.id);
  }

  /**
   * Adds a comment as another client would, returning the event the stream would carry. The card
   * in the list gets its comment keys as the server's would.
   */
  commentElsewhere(
    id: string,
    text: string,
    options: { kind?: CommentKind; answers?: string; author?: string } = {},
  ): CardCommentedEvent {
    return this.addCommentTo(id, text, options.kind ?? "comment", options.answers ?? null, {
      author: options.author ?? "agent:writer",
    });
  }

  private addCommentTo(
    id: string,
    text: string,
    kind: CommentKind,
    answers: string | null,
    { author }: { author: string },
  ): CardCommentedEvent {
    const card = this.cards.find((candidate) => candidate.id === id);
    if (card === undefined) throw new Error(`no card ${id}`);
    const list = this.commentsOf(id);
    const last = list.at(-1);
    const number = last === undefined ? 1 : Number(last.id.slice(1)) + 1;
    const comment: Comment = {
      id: `c${String(number)}`,
      kind,
      answers,
      author,
      created: `2026-01-02T00:00:${String(number % 60).padStart(2, "0")}Z`,
      text,
    };
    this.comments[id] = [...list, comment];
    card.comment_count = this.comments[id].length;
    card.open_questions = this.openQuestionsOf(id);
    return {
      id: `evt-${id}-comment-${comment.id}`,
      at: comment.created,
      source: "board",
      kind: "card.commented",
      board: card.board,
      card: id,
      lane: card.lane,
      comment: comment.id,
      comment_kind: kind,
      answers,
      comment_count: card.comment_count,
      open_questions: [...card.open_questions],
      key: `${id}:comment:${comment.id}`,
      actor: author,
    };
  }

  private commentCalls: Pick<Client, "listComments" | "addComment"> = {
    listComments: (board, id) => {
      this.calls.push({ kind: "listComments", board, id });
      return this.answer("listComments", () => {
        if (!this.cards.some((card) => card.id === id && card.board === board)) {
          return { ok: false, kind: "refused", status: 404, error: "card not found" };
        }
        return { ok: true, value: this.commentsOf(id).map((comment) => ({ ...comment })) };
      });
    },
    addComment: (board, id, text, answers) => {
      const body =
        answers === undefined
          ? { actor: "owner", text }
          : { actor: "owner", kind: "answer", answers, text };
      this.calls.push({ kind: "addComment", board, id, body });
      return this.answer<Comment>("addComment", () => {
        if (!this.cards.some((card) => card.id === id && card.board === board)) {
          return { ok: false, kind: "refused", status: 404, error: "card not found" };
        }
        if (answers !== undefined) {
          const question = this.commentsOf(id).find((comment) => comment.id === answers);
          if (question === undefined || question.kind !== "question") {
            return {
              ok: false,
              kind: "refused",
              status: 400,
              error: "answers: no such question on this card",
            };
          }
          if (!this.openQuestionsOf(id).includes(answers)) {
            return {
              ok: false,
              kind: "refused",
              status: 409,
              error: `question ${answers} already has an answer`,
            };
          }
        }
        this.lastCommentEvent = this.addCommentTo(
          id,
          text,
          answers === undefined ? "comment" : "answer",
          answers ?? null,
          { author: "owner" },
        );
        const added = this.commentsOf(id).at(-1);
        if (added === undefined) throw new Error("the comment was not added");
        return { ok: true, value: { ...added } };
      });
    },
  };
}

export const board = (key: string, name = key): Board => ({
  key,
  name,
  created: "2026-01-01T00:00:00Z",
});

export interface Rendered {
  sources: FakeSource[];
  /** The newest stream the page opened. */
  source(): FakeSource;
  /** Makes the stream connect, as the server answering would. */
  connect(): Promise<void>;
  /** Delivers events as the server's stream would. */
  deliver(...events: (StreamEvent | BoardDeletedEvent)[]): Promise<void>;
}

/** Lets pending promises and effects run. */
export async function settle(times = 4): Promise<void> {
  for (let index = 0; index < times; index += 1) {
    await act(async () => {
      await Promise.resolve();
    });
  }
}

export async function renderApp(
  server: FakeServer,
  options: { path?: string; connect?: boolean } = {},
): Promise<Rendered> {
  window.history.replaceState(null, "", options.path ?? "/");
  const sources: FakeSource[] = [];
  const deps: Deps = {
    client: server.client,
    createSource: (url) => {
      const source = new FakeSource(url);
      sources.push(source);
      return source;
    },
  };
  render(<App deps={deps} />);
  const rendered: Rendered = {
    sources,
    source: () => {
      const source = sources.at(-1);
      if (source === undefined) throw new Error("the page has not opened a stream");
      return source;
    },
    connect: async () => {
      await settle();
      act(() => {
        rendered.source().open();
      });
      await settle(8);
    },
    deliver: async (...events) => {
      act(() => {
        for (const event of events) rendered.source().send(event);
      });
      await settle(6);
    },
  };
  await settle(8);
  if (options.connect !== false && sources.length > 0) await rendered.connect();
  return rendered;
}

/** The count shown in a lane's header (or on the closed Archive rail). */
export function laneCount(name: string): string | undefined {
  const lane = document.querySelector(`[role="group"][aria-label="${name}"]`);
  return (
    lane?.querySelector(".lane-h .cnt")?.textContent ??
    lane?.querySelector(".rail .cnt")?.textContent ??
    undefined
  );
}
