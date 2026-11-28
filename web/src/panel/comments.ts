// The comments section of the card panel as pure state: the card's comments as last read, the
// comment and the answers being typed, and what a send is doing.
import { ACTOR } from "../api/client";
import type { Failure } from "../api/client";
import { bodyProblem } from "../api/text";
import type { Comment } from "../api/types";

/** The server's limit on a request body, which a comment is checked against before it is sent. */
export const MAX_COMMENT_REQUEST_BYTES = 1_048_576;
export const BLANK_MESSAGE = "Write something first.";
export const COMMENT_SIZE_MESSAGE = "Too long to send: a comment can be at most 1 MB.";
export const ANSWERED_ELSEWHERE_MESSAGE = "This question was already answered elsewhere.";

/** Where a text is typed: `New comment`, or the answer field of a question. */
export type Target = { kind: "new" } | { kind: "answer"; question: string };

/** Why the last send of a field failed, shown at the field. */
export type SendNotice =
  { kind: "refused"; text: string } | { kind: "gone" } | { kind: "unreachable" };

export interface FieldState {
  text: string;
  /** A check that failed before sending. */
  problem: string | undefined;
  notice: SendNotice | null;
}

export type ReadState =
  { kind: "loading" } | { kind: "ready" } | { kind: "failed"; failure: Failure };

export interface CommentsState {
  /** The comments as last read or added, oldest first; `null` until the first read answers. */
  comments: Comment[] | null;
  read: ReadState;
  /** Counts the reads started; only the answer to the latest one is taken. */
  readSeq: number;
  draft: FieldState;
  /** The open answer fields, by the id of the question they answer, in the order opened. */
  answers: Record<string, FieldState>;
  /**
   * The field whose send waits for its answer, and whether the send also sends the card back;
   * while one waits, no other is sent.
   */
  sending: (Target & { back: boolean }) | null;
  /** Set once a send was answered 404: the card is gone and nothing more can be sent. */
  gone: boolean;
  /** Where keyboard focus goes after the next render, with a count so the same place repeats. */
  focus: { seq: number; to: FocusTo } | null;
}

export type FocusTo =
  | { kind: "new" }
  | { kind: "answerField"; question: string }
  | { kind: "answerButton"; question: string };

export type CommentsAction =
  | { type: "readStarted" }
  | { type: "readOk"; seq: number; comments: Comment[] }
  | { type: "readFailed"; seq: number; failure: Failure }
  | { type: "typed"; target: Target; text: string }
  | { type: "openAnswer"; question: string }
  | { type: "cancelAnswer"; question: string }
  | { type: "problem"; target: Target; problem: string }
  | { type: "sendStarted"; target: Target; back: boolean }
  | { type: "sendOk"; target: Target; comment: Comment }
  | { type: "sendFailed"; target: Target; notice: SendNotice };

const EMPTY_FIELD: FieldState = { text: "", problem: undefined, notice: null };

export function initialCommentsState(): CommentsState {
  return {
    comments: null,
    read: { kind: "loading" },
    readSeq: 1,
    draft: EMPTY_FIELD,
    answers: {},
    sending: null,
    gone: false,
    focus: null,
  };
}

function number(id: string): number {
  return Number(id.slice(1));
}

/** The comments with one more, in id order and without a repeat (a read may already hold it). */
export function withComment(comments: readonly Comment[], comment: Comment): Comment[] {
  const others = comments.filter((candidate) => candidate.id !== comment.id);
  return [...others, comment].sort((a, b) => number(a.id) - number(b.id));
}

/** The ids of the questions that have an answer in the list. */
export function answeredQuestions(comments: readonly Comment[]): Set<string> {
  return new Set(
    comments.flatMap((comment) =>
      comment.kind === "answer" && comment.answers !== null ? [comment.answers] : [],
    ),
  );
}

function fieldOf(state: CommentsState, target: Target): FieldState | undefined {
  return target.kind === "new" ? state.draft : state.answers[target.question];
}

function withField(state: CommentsState, target: Target, field: FieldState): CommentsState {
  if (target.kind === "new") return { ...state, draft: field };
  if (state.answers[target.question] === undefined) return state;
  return { ...state, answers: { ...state.answers, [target.question]: field } };
}

function focusOn(state: CommentsState, to: FocusTo): CommentsState["focus"] {
  return { seq: (state.focus?.seq ?? 0) + 1, to };
}

function sameTarget(a: Target | null, b: Target): boolean {
  if (a === null || a.kind !== b.kind) return false;
  return a.kind === "new" || (b.kind === "answer" && a.question === b.question);
}

export function commentsReducer(state: CommentsState, action: CommentsAction): CommentsState {
  switch (action.type) {
    case "readStarted":
      return { ...state, readSeq: state.readSeq + 1 };
    case "readOk": {
      if (action.seq !== state.readSeq) return state;
      // A comment this page added and the read missed (it was taken before) stays listed.
      const own = (state.comments ?? []).filter(
        (comment) => !action.comments.some((read) => read.id === comment.id),
      );
      const comments = own.reduce(withComment, action.comments);
      return { ...state, comments, read: { kind: "ready" } };
    }
    case "readFailed":
      if (action.seq !== state.readSeq) return state;
      return { ...state, read: { kind: "failed", failure: action.failure } };
    case "typed": {
      // A field whose send waits takes no change.
      if (sameTarget(state.sending, action.target)) return state;
      const field = fieldOf(state, action.target);
      if (field === undefined) return state;
      return withField(state, action.target, { ...field, text: action.text, problem: undefined });
    }
    case "openAnswer": {
      const question = action.question;
      const answers =
        state.answers[question] === undefined
          ? { ...state.answers, [question]: EMPTY_FIELD }
          : state.answers;
      return { ...state, answers, focus: focusOn(state, { kind: "answerField", question }) };
    }
    case "cancelAnswer": {
      const question = action.question;
      if (sameTarget(state.sending, { kind: "answer", question })) return state;
      const answers = Object.fromEntries(
        Object.entries(state.answers).filter(([key]) => key !== question),
      );
      return { ...state, answers, focus: focusOn(state, { kind: "answerButton", question }) };
    }
    case "problem": {
      const field = fieldOf(state, action.target);
      if (field === undefined) return state;
      const to: FocusTo =
        action.target.kind === "new"
          ? { kind: "new" }
          : { kind: "answerField", question: action.target.question };
      return {
        ...withField(state, action.target, { ...field, problem: action.problem }),
        focus: focusOn(state, to),
      };
    }
    case "sendStarted": {
      const field = fieldOf(state, action.target);
      if (field === undefined) return state;
      return {
        ...withField(state, action.target, { ...field, notice: null, problem: undefined }),
        sending: { ...action.target, back: action.back },
      };
    }
    case "sendOk": {
      const comments = withComment(state.comments ?? [], action.comment);
      const done = { ...state, comments, sending: null };
      if (action.target.kind === "new") return { ...done, draft: EMPTY_FIELD };
      const question = action.target.question;
      const answers = Object.fromEntries(
        Object.entries(state.answers).filter(([key]) => key !== question),
      );
      return { ...done, answers, focus: focusOn(state, { kind: "new" }) };
    }
    case "sendFailed": {
      const field = fieldOf(state, action.target);
      const next = { ...state, sending: null, gone: state.gone || action.notice.kind === "gone" };
      return field === undefined
        ? next
        : withField(next, action.target, { ...field, notice: action.notice });
    }
  }
}

/** True while `New comment` or an answer field holds text other than white space. */
export function hasTypedText(state: CommentsState): boolean {
  return (
    state.draft.text.trim() !== "" ||
    Object.values(state.answers).some((field) => field.text.trim() !== "")
  );
}

/** The request a send makes, as the client builds it, to measure it against the limit. */
function requestBytes(text: string, answers: string | undefined): number {
  const body =
    answers === undefined
      ? { actor: ACTOR, text }
      : { actor: ACTOR, kind: "answer", answers, text };
  return new TextEncoder().encode(JSON.stringify(body)).length;
}

/** Why a comment or an answer cannot be sent, or undefined when it can. */
export function commentProblem(text: string, answers?: string): string | undefined {
  if (text.trim() === "") return BLANK_MESSAGE;
  const problem = bodyProblem(text);
  if (problem !== undefined) return problem;
  if (requestBytes(text, answers) > MAX_COMMENT_REQUEST_BYTES) return COMMENT_SIZE_MESSAGE;
  return undefined;
}
