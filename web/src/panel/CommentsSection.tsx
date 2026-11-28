import { useEffect, useId, useRef, useState } from "react";
import type { KeyboardEvent, ReactNode, Ref } from "react";
import { failureText } from "../api/client";
import type { Comment } from "../api/types";
import { addressAdvice } from "../app/deps";
import { formatStamp, relativeTime } from "../board/format";
import { ANSWERED_ELSEWHERE_MESSAGE, answeredQuestions } from "./comments";
import type { FieldState, SendNotice, Target } from "./comments";
import type { PanelComments } from "./useComments";

/** The lane a card can be sent back to together with an answer, by its slug and its name. */
export interface SendBack {
  slug: string;
  name: string;
}

function NoticeText({ notice }: { notice: SendNotice }): ReactNode {
  switch (notice.kind) {
    case "unreachable":
      return (
        <>
          <span>Could not reach the Kaban server</span>{" "}
          <span>Your text is kept; send it again.</span>
        </>
      );
    case "gone":
      return "This card no longer exists, so nothing more can be added to it.";
    case "refused":
      return notice.text;
  }
}

/** Command or Control with Enter: send. Enter alone starts a new line. */
function sendKey(event: KeyboardEvent<HTMLTextAreaElement>, send: () => void) {
  if (event.key !== "Enter" || !(event.metaKey || event.ctrlKey)) return;
  // Never the panel's own Control with Enter, which saves the card's fields.
  event.preventDefault();
  event.stopPropagation();
  send();
}

/**
 * The card's comments under its fields, oldest first, as plain text; `New comment` with `Add
 * comment`; and for each open question an `Answer <id>` control that opens its answer field.
 */
export function CommentsSection({
  id,
  comments,
  locked,
  now,
  sendBack,
  onSendBack,
}: {
  id: string;
  comments: PanelComments;
  /** The live connection is not up: sending waits. */
  locked: boolean;
  now: number;
  /** Where an answer can send the card back to, when the page offers that move; else null. */
  sendBack: SendBack | null;
  /**
   * Moves the card back, after its answer was saved; focus then returns to `element`. Returns why
   * the move was not sent, in words, or null when it was.
   */
  onSendBack: (element: HTMLElement | null) => string | null;
}) {
  const ids = useId();
  const section = useRef<HTMLElement>(null);
  const newComment = useRef<HTMLTextAreaElement>(null);
  // Set when an answer was saved but its move back could not be sent: said, never silent.
  const [notSentBack, setNotSentBack] = useState<string | null>(null);
  const { state } = comments;
  const { sending } = state;

  // Focus goes where the last action asked: the answer field opened, its `Answer <id>` after
  // `Cancel`, `New comment` after a saved answer, or a field whose check failed.
  const focus = state.focus;
  useEffect(() => {
    if (focus === null) return;
    const root = section.current;
    const to = focus.to;
    const selector =
      to.kind === "new"
        ? "[data-new-comment]"
        : to.kind === "answerField"
          ? `[data-answer-field="${to.question}"]`
          : `[data-answer-button="${to.question}"]`;
    root?.querySelector<HTMLElement>(selector)?.focus();
  }, [focus]);

  const headingId = `${ids}-heading`;
  const list = state.comments;
  const answered = list === null ? new Set<string>() : answeredQuestions(list);
  const isSending = (target: Target) =>
    sending !== null &&
    sending.kind === target.kind &&
    (sending.kind === "new" || (target.kind === "answer" && sending.question === target.question));

  const field = (
    target: Target,
    state: FieldState,
    label: string,
    fieldId: string,
    send: () => void,
    data: Record<string, string>,
    ref?: Ref<HTMLTextAreaElement>,
  ) => {
    const errorId = `${fieldId}-error`;
    return (
      <>
        <label htmlFor={fieldId}>{label}</label>
        <textarea
          id={fieldId}
          ref={ref}
          rows={3}
          value={state.text}
          readOnly={isSending(target)}
          {...data}
          {...(state.problem === undefined
            ? {}
            : { "aria-invalid": true as const, "aria-describedby": errorId })}
          onChange={(event) => {
            comments.type(target, event.target.value);
          }}
          onKeyDown={(event) => {
            sendKey(event, send);
          }}
        />
        {state.problem !== undefined ? (
          <span className="field-error" id={errorId}>
            {state.problem}
          </span>
        ) : null}
        {state.notice !== null ? (
          <p className="cm-notice" role="alert">
            <NoticeText notice={state.notice} />
          </p>
        ) : null}
      </>
    );
  };

  const answerField = (question: string, state: FieldState) => {
    const target: Target = { kind: "answer", question };
    const fieldId = `${ids}-answer-${question}`;
    const sendingThis = isSending(target);
    const send = () => {
      comments.sendAnswer(question);
    };
    return (
      <div className="cm-answer">
        {field(target, state, `Answer to ${question}`, fieldId, send, {
          "data-answer-field": question,
        })}
        {answered.has(question) ? <p className="cm-note">{ANSWERED_ELSEWHERE_MESSAGE}</p> : null}
        <div className="pn-acts">
          <button
            type="button"
            className="btn"
            disabled={sendingThis}
            onClick={() => {
              comments.cancelAnswer(question);
            }}
          >
            Cancel
          </button>
          <span className="sp" />
          <button type="button" className="btn" disabled={!comments.canSend} onClick={send}>
            {sendingThis && sending?.back !== true ? "Sending" : "Send answer"}
          </button>
          {sendBack !== null ? (
            <button
              type="button"
              className="btn primary"
              disabled={!comments.canSend}
              onClick={() => {
                if (!comments.canSend) return;
                setNotSentBack(null);
                comments.sendAnswer(question, () => {
                  const reason = onSendBack(newComment.current);
                  if (reason !== null) {
                    setNotSentBack(`${id} was answered but not sent back, because ${reason}.`);
                  }
                });
              }}
            >
              {sendingThis && sending?.back === true
                ? "Sending"
                : `Send answer and send back to ${sendBack.name}`}
            </button>
          ) : null}
        </div>
      </div>
    );
  };

  const item = (comment: Comment) => {
    const open = comment.kind === "question" && !answered.has(comment.id);
    const draft = state.answers[comment.id];
    return (
      <li key={comment.id} className="cm-item" data-comment={comment.id}>
        <div className="cm-head">
          <span className="mono cm-id">{comment.id}</span>
          {/* Names and ids from the server are other people's text: kept apart in direction. */}
          <span className="cm-author">
            <bdi>{comment.author}</bdi>
          </span>
          {comment.kind === "question" ? <span className="cm-kind">Question</span> : null}
          {comment.kind === "answer" && comment.answers !== null ? (
            <span className="cm-kind">
              Answer to <bdi>{comment.answers}</bdi>
            </span>
          ) : null}
          <span className="sp" />
          <time dateTime={comment.created} title={relativeTime(comment.created, now)}>
            {formatStamp(comment.created)}
          </time>
        </div>
        <p className="cm-text">{comment.text}</p>
        {open ? (
          <div className="cm-open-row">
            <span className="cm-open">Open question</span>
            {draft === undefined ? (
              <button
                type="button"
                className="btn"
                data-answer-button={comment.id}
                onClick={() => {
                  comments.openAnswer(comment.id);
                }}
              >
                {`Answer ${comment.id}`}
              </button>
            ) : null}
          </div>
        ) : null}
        {draft !== undefined && comment.kind === "question" ? answerField(comment.id, draft) : null}
      </li>
    );
  };

  const read = state.read;
  const sendComment = () => {
    comments.sendComment();
  };
  return (
    <section className="pn-comments" ref={section} aria-labelledby={headingId}>
      <h3 id={headingId}>Comments</h3>
      {list === null && read.kind === "loading" ? (
        <p className="pn-msg">Loading comments…</p>
      ) : null}
      {read.kind === "failed" ? (
        <div className="cm-failed" role="alert">
          <p>
            {failureText(read.failure)}
            {read.failure.kind === "address" ? ` ${addressAdvice()}` : ""}
          </p>
          <button type="button" className="btn" onClick={comments.retry}>
            Retry comments
          </button>
        </div>
      ) : null}
      {list !== null && list.length === 0 ? <p className="cm-none">No comments yet</p> : null}
      {list !== null && list.length > 0 ? (
        <ul className="cm-list" aria-label={`Comments on ${id}`}>
          {list.map(item)}
        </ul>
      ) : null}
      {notSentBack !== null ? (
        <p className="cm-notice" role="alert">
          {notSentBack}
        </p>
      ) : null}
      <div className="cm-new">
        {field(
          { kind: "new" },
          state.draft,
          "New comment",
          `${ids}-new`,
          sendComment,
          { "data-new-comment": "" },
          newComment,
        )}
        <div className="pn-acts">
          {locked ? (
            <span className="pn-lock">Comments wait until the connection is back.</span>
          ) : null}
          <span className="sp" />
          <button type="button" className="btn" disabled={!comments.canSend} onClick={sendComment}>
            {isSending({ kind: "new" }) ? "Sending" : "Add comment"}
          </button>
        </div>
      </div>
    </section>
  );
}
