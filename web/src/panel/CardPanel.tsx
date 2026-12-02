import { useEffect, useId, useRef, useState } from "react";
import type { FormEvent, KeyboardEvent, ReactNode } from "react";
import { createPortal } from "react-dom";
import { failureText } from "../api/client";
import { compareCardIds } from "../api/ids";
import type { Card } from "../api/types";
import { addressAdvice } from "../app/deps";
import { MoveMenu } from "../board/MoveMenu";
import { etaStatusLabel } from "../board/CardTile";
import type { EtaTone } from "../board/CardTile";
import {
  formatEtaRemaining,
  formatLocalTime,
  formatStamp,
  isEtaOverdue,
  relativeTime,
} from "../board/format";
import type { BoardView } from "../board/derive";
import type { LaneSlug } from "../workflow/types";
import { Icon } from "../ui/Icon";
import type { Notice } from "./draft";
import { CommentsSection } from "./CommentsSection";
import type { SendBack } from "./CommentsSection";
import { PanelFields } from "./PanelFields";
import { RunsSection } from "./RunsSection";
import type { PanelCard } from "./usePanelCard";
import type { PanelComments } from "./useComments";
import type { PanelRuns } from "./useRuns";

function NoticeText({ notice }: { notice: Notice }): ReactNode {
  switch (notice.kind) {
    case "elsewhere":
      return "This card changed elsewhere. Your unsaved changes are kept; saving will compare them with the current card.";
    case "merged":
      return "This card changed elsewhere. Your changes are kept, and the other fields now show the current card. Fields you both changed show the current value beside yours.";
    case "saved":
      return "Saved.";
    case "unreachable":
      return (
        <>
          <span>Could not reach the Kaban server</span>{" "}
          <span>Your changes are kept; save again.</span>
        </>
      );
    case "gone":
      return "This card no longer exists. Your changes are kept here, but they cannot be saved.";
    case "refused":
    case "hand":
      return notice.text;
  }
}

/**
 * The lane an answer can send the card back to: its previous lane, when the card is in a lane of
 * kind `gate` and the page offers that move; else null.
 */
function sendBackOf(
  view: BoardView,
  id: string,
  lane: LaneSlug,
  previous: LaneSlug | null,
): SendBack | null {
  const current = view.workflow.lanes.find((candidate) => candidate.slug === lane);
  if (current?.kind !== "gate" || previous === null) return null;
  if (!view.allowedOf(id).includes(previous)) return null;
  return { slug: previous, name: view.nameOf(previous) };
}

/** A message that is news to the person, said at once, or a status that waits to be read. */
const URGENT: ReadonlySet<Notice["kind"]> = new Set(["unreachable", "gone", "refused", "hand"]);

const HIGHER_OVERLAY =
  'dialog.token-dialog, dialog.workflow-dialog, dialog.confirm, .move-menu, [role="listbox"]';

/** True while a higher-priority modal, menu, or listbox is open; Escape belongs to it first. */
function higherOverlayOpen(): boolean {
  return document.querySelector(HIGHER_OVERLAY) !== null;
}

function EtaSection({ card, now }: { card: Card; now: number }) {
  const headingId = useId();
  const eta = card.eta ?? null;
  const status = card.eta_status ?? null;
  const note = card.eta_note ?? null;
  const updated = card.eta_updated ?? null;
  const remaining = eta !== null ? formatEtaRemaining(eta, now) : null;
  if (remaining === null && status === null) return null;

  const overdue = eta !== null && isEtaOverdue(eta, now);
  const pillLabel = status !== null ? etaStatusLabel(status) : overdue ? "Delayed" : "On track";
  const tone: EtaTone =
    status === "stuck"
      ? "stuck"
      : status === "delayed"
        ? "delayed"
        : status === "queued"
          ? "queued"
          : overdue
            ? "delayed"
            : "on-track";
  const localClock = eta !== null ? formatLocalTime(eta, now) : null;

  return (
    <section className="pn-eta" aria-labelledby={headingId} data-eta-panel="">
      <h3 id={headingId} className="sr-only">
        ETA
      </h3>
      <div className="pn-eta-head">
        <span className={`eta-pill eta-${tone}`} data-eta-status={tone}>
          {pillLabel}
        </span>
        {eta !== null && remaining !== null && localClock !== null ? (
          <time dateTime={eta} title={formatStamp(eta)} className="pn-eta-time">
            {overdue ? `${remaining} (${localClock})` : `${remaining} left (${localClock})`}
          </time>
        ) : null}
        <span className="sp" />
        {updated !== null ? (
          <span className="pn-eta-updated">
            Updated{" "}
            <time dateTime={updated} title={formatStamp(updated)}>
              {relativeTime(updated, now)}
            </time>
          </span>
        ) : null}
      </div>
      {note !== null && note.trim() !== "" ? (
        <p className="pn-eta-note">
          <bdi>{note}</bdi>
        </p>
      ) : null}
    </section>
  );
}

function ChildDates({ child }: { child: Card }) {
  if (child.start_date !== null && child.due_date !== null) {
    return <span className="pn-child-dates mono">{`${child.start_date} → ${child.due_date}`}</span>;
  }
  if (child.due_date !== null) {
    return <span className="pn-child-dates mono">{`due ${child.due_date}`}</span>;
  }
  if (child.start_date !== null) {
    return <span className="pn-child-dates mono">{`starts ${child.start_date}`}</span>;
  }
  return null;
}

function ChildrenSection({
  id,
  cards,
  view,
  onOpenCard,
}: {
  id: string;
  cards: readonly Card[];
  view: BoardView;
  onOpenCard?: (id: string) => void;
}) {
  const headingId = useId();
  const children = cards
    .filter((card) => card.parent_id === id)
    .sort((a, b) => compareCardIds(a.id, b.id));
  if (children.length === 0) return null;

  return (
    <section className="pn-children" aria-labelledby={headingId}>
      <h3 id={headingId} className="pn-subhead">
        Subtasks / Milestones ({children.length})
      </h3>
      <ul className="pn-children-list" aria-label={`Subtasks of ${id}`}>
        {children.map((child) => {
          const lane = view.workflow.lanes.find((l) => l.slug === child.lane);
          const kind = lane?.kind ?? "queue";
          const laneLabel = lane?.name ?? child.lane;
          return (
            <li key={child.id}>
              <button
                type="button"
                className="pn-child"
                disabled={onOpenCard === undefined}
                onClick={() => {
                  onOpenCard?.(child.id);
                }}
              >
                <span className="mono pn-child-id">{child.id}</span>
                <span className="pn-child-title">
                  <bdi>{child.title}</bdi>
                </span>
                <span className={`wf-kind wf-kind-${kind}`}>{laneLabel}</span>
                <ChildDates child={child} />
              </button>
            </li>
          );
        })}
      </ul>
    </section>
  );
}

/**
 * The card panel: a non-modal side panel over the board that shows one card, edits it and saves.
 * It is drawn into `root`, outside `.app` so shell modals can mark both `.app` and `#panel-root`
 * inert independently.
 */
export function CardPanel({
  id,
  titleHint,
  panel,
  cards,
  view,
  now,
  locked,
  canMove,
  askSeq,
  askTargetLabel = null,
  onOpenCard,
  onClose,
  onConfirmDiscard,
  onCancelAsk,
  onMove,
  root,
  comments,
  runs,
  closeAsks,
}: {
  id: string;
  /** The board's title for the card, shown until the card has been read. */
  titleHint: string | undefined;
  panel: PanelCard;
  cards: readonly Card[];
  /** The board as drawn: lane names, and the moves the workflow allows. */
  view: BoardView;
  now: number;
  /** The live connection is not up: saving and moving wait. */
  locked: boolean;
  /** The board holds the card and no move of it waits. */
  canMove: boolean;
  /** Counts up when a close, switch, or back navigation asks before discarding unsaved changes. */
  askSeq: number;
  /** Target label shown in `.pn-ask` when switching away from a dirty card, or null when closing. */
  askTargetLabel?: string | null;
  onOpenCard?: (id: string) => void;
  onClose: () => void;
  /** Confirms discarding unsaved changes (executes pending switch or closes the panel). */
  onConfirmDiscard?: () => void;
  /** Clears any pending switch/close intent when keeping edits or cancelling the prompt. */
  onCancelAsk?: () => void;
  /**
   * Moves the card, based on the revision the panel last read. `focusBack` takes the focus when
   * the move (or its confirmation) ends, instead of the panel's move control.
   */
  onMove: (lane: LaneSlug, revision: number, focusBack?: HTMLElement) => string | null;
  root: HTMLElement;
  /** The card's comments (add-card-comments). */
  comments: PanelComments;
  /** The card's run history, newest first. */
  runs: PanelRuns;
  /** Closing asks first: a field differs, or a comment or an answer holds typed text. */
  closeAsks: boolean;
}) {
  const ids = useId();
  const heading = useRef<HTMLHeadingElement>(null);
  const form = useRef<HTMLFormElement>(null);
  const moveButton = useRef<HTMLButtonElement>(null);
  const saveButton = useRef<HTMLButtonElement>(null);
  const keepButton = useRef<HTMLButtonElement>(null);
  const askedFrom = useRef<HTMLElement | null>(null);
  const [asking, setAsking] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);
  const { state } = panel;
  const { base, phase, notice, saving } = state;

  // On opening, the heading has the focus: reading never changes a field by accident.
  useEffect(() => {
    heading.current?.focus();
  }, []);

  // A check that failed moves the focus to the first field with a message.
  useEffect(() => {
    if (state.problemSeq > 0) {
      form.current?.querySelector<HTMLElement>('[aria-invalid="true"]')?.focus();
    }
  }, [state.problemSeq]);

  const panelBox = useRef<HTMLDivElement>(null);
  const askingRef = useRef(asking);
  useEffect(() => {
    askingRef.current = asking;
  }, [asking]);

  // `Save` is disabled while it waits and once it is done; the focus it had must not be left on a
  // control that takes no keys, so Escape and the rest keep working.
  const moveDisabled =
    locked || !canMove || saving || phase !== "ready" || view.allowedOf(id).length === 0;
  useEffect(() => {
    const active = document.activeElement;
    if (
      (!panel.canSave && active === saveButton.current) ||
      (moveDisabled && active === moveButton.current)
    ) {
      heading.current?.focus();
    }
  }, [panel.canSave, moveDisabled]);

  // Escape anywhere on the page (board, top bar, notices) closes the panel unless a higher-priority
  // overlay or inner control already handled it.
  const escapeRef = useRef<() => void>(() => undefined);
  useEffect(() => {
    const onEscape = (event: globalThis.KeyboardEvent) => {
      if (event.key !== "Escape" || event.defaultPrevented) return;
      if (higherOverlayOpen()) return;
      event.preventDefault();
      escapeRef.current();
    };
    document.addEventListener("keydown", onEscape);
    return () => {
      document.removeEventListener("keydown", onEscape);
    };
  }, []);

  const ask = () => {
    if (!askingRef.current) {
      const active = document.activeElement;
      askedFrom.current =
        active instanceof HTMLElement && panelBox.current?.contains(active) === true
          ? active
          : null;
    }
    setAsking(true);
  };

  // External close/switch/back requests with unsaved changes come here as a request to ask.
  const seen = useRef(askSeq);
  useEffect(() => {
    if (askSeq !== seen.current) {
      seen.current = askSeq;
      ask();
    }
  }, [askSeq]);

  useEffect(() => {
    if (asking) keepButton.current?.focus();
  }, [asking, askSeq]);

  const keepEditing = () => {
    setAsking(false);
    onCancelAsk?.();
    const back = askedFrom.current;
    askedFrom.current = null;
    if (back?.isConnected === true && panelBox.current?.contains(back) === true) back.focus();
    else heading.current?.focus();
  };

  const requestClose = () => {
    onCancelAsk?.();
    if (closeAsks) ask();
    else onClose();
  };

  useEffect(() => {
    escapeRef.current = () => {
      if (asking) keepEditing();
      else requestClose();
    };
  });

  const onKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    if (event.key !== "Escape" || event.defaultPrevented || higherOverlayOpen()) return;
    event.preventDefault();
    event.stopPropagation();
    if (asking) keepEditing();
    else requestClose();
  };

  const onSubmit = (event: FormEvent) => {
    // Never a native submission: the policy forbids it, and the page must not navigate.
    event.preventDefault();
    panel.save();
  };

  const onFormKeyDown = (event: KeyboardEvent<HTMLFormElement>) => {
    if (event.key === "Enter" && (event.metaKey || event.ctrlKey)) {
      event.preventDefault();
      panel.save();
    }
  };

  // An answer's move back runs once the answer is saved: by then the card or the board may have
  // changed, so it is judged on the panel as last drawn, not as it was when the answer was sent.
  const sendBackLatest = useRef<(element: HTMLElement | null) => string | null>(() => null);
  useEffect(() => {
    sendBackLatest.current = (element) => {
      if (base === null) return "the card is not shown";
      const back = sendBackOf(view, id, base.lane, base.previous_lane);
      if (back === null) {
        return `it is now in ${view.nameOf(base.lane)}, from where the panel offers no way back`;
      }
      return onMove(back.slug, base.revision, element ?? undefined);
    };
  });

  const headingId = `${ids}-heading`;
  const askId = `${ids}-ask`;
  const title = base?.title ?? titleHint;
  const ready = phase === "ready" || phase === "gone";

  let body: ReactNode;
  if (phase === "loading") {
    body = <p className="pn-msg">Loading…</p>;
  } else if (phase === "notFound") {
    body = (
      <p className="pn-msg" role="alert">
        {`Card ${id} not found`}
      </p>
    );
  } else if (phase === "failed" && state.failure !== null) {
    const advice = state.failure.kind === "address" ? ` ${addressAdvice()}` : "";
    body = (
      <div className="pn-msg" role="alert">
        <p>{`${failureText(state.failure)}${advice}`}</p>
        <button type="button" className="btn" onClick={panel.retry}>
          Retry
        </button>
      </div>
    );
  } else if (ready && base !== null) {
    body = (
      <form
        ref={form}
        className="pn-form"
        aria-label={`Edit ${id}`}
        noValidate
        onSubmit={onSubmit}
        onKeyDown={onFormKeyDown}
      >
        <div className="pn-body">
          {/* One region that stays in the page, whose text changes. A save is announced by the
              page's status region, so its "Saved." here is for the eye only. */}
          <div
            className="pn-live"
            role="status"
            aria-live={notice !== null && URGENT.has(notice.kind) ? "assertive" : "polite"}
          >
            {notice !== null && notice.kind !== "saved" ? (
              <div className={`pn-notice ${URGENT.has(notice.kind) ? "bad" : ""}`}>
                <NoticeText notice={notice} />
              </div>
            ) : null}
          </div>
          {notice?.kind === "saved" ? (
            <div className="pn-notice" aria-hidden="true">
              <NoticeText notice={notice} />
            </div>
          ) : null}
          <dl className="pn-ro">
            <dt>Id</dt>
            <dd className="mono">{base.id}</dd>
            <dt>Lane</dt>
            <dd>{view.nameOf(base.lane)}</dd>
            <dt>Revision</dt>
            <dd>{String(base.revision)}</dd>
            <dt>Created</dt>
            <dd>
              <time dateTime={base.created} title={relativeTime(base.created, now)}>
                {formatStamp(base.created)}
              </time>
            </dd>
            <dt>Updated</dt>
            <dd>
              <time dateTime={base.updated} title={relativeTime(base.updated, now)}>
                {formatStamp(base.updated)}
              </time>
            </dd>
          </dl>
          <EtaSection card={base} now={now} />
          <PanelFields
            id={id}
            state={state}
            cards={cards}
            laneNameOf={(dependency) => {
              const lane = view.laneOf(dependency);
              return lane === undefined ? undefined : view.nameOf(lane);
            }}
            onEdit={panel.edit}
            onTakeCurrent={panel.takeCurrent}
          />
          <ChildrenSection
            id={id}
            cards={cards}
            view={view}
            {...(onOpenCard === undefined ? {} : { onOpenCard })}
          />
          <RunsSection id={id} runs={runs} view={view} now={now} />
          <CommentsSection
            id={id}
            comments={comments}
            locked={locked}
            now={now}
            sendBack={sendBackOf(view, id, base.lane, base.previous_lane)}
            onSendBack={(element) => sendBackLatest.current(element)}
          />
        </div>
        <footer className="pn-foot">
          {asking ? (
            <div
              className="pn-ask"
              role="alertdialog"
              aria-labelledby={askId}
              onKeyDown={(event) => {
                if (event.key === "Escape") {
                  event.preventDefault();
                  event.stopPropagation();
                  keepEditing();
                }
              }}
            >
              <p id={askId}>
                {askTargetLabel !== null
                  ? `You have unsaved changes. Discard them and open ${askTargetLabel}?`
                  : "You have unsaved changes. Discard them and close this card?"}
              </p>
              <div className="pn-acts">
                <button type="button" className="btn" onClick={onConfirmDiscard ?? onClose}>
                  Discard
                </button>
                <button
                  type="button"
                  className="btn primary"
                  ref={keepButton}
                  aria-describedby={askId}
                  onClick={keepEditing}
                >
                  Keep editing
                </button>
              </div>
            </div>
          ) : null}
          {menuOpen ? (
            <MoveMenu
              cardId={id}
              lanes={view.allowedOf(id).map((slug) => ({ slug, name: view.nameOf(slug) }))}
              onChoose={(target) => {
                setMenuOpen(false);
                onMove(target, base.revision);
                moveButton.current?.focus();
              }}
              onClose={() => {
                setMenuOpen(false);
                moveButton.current?.focus();
              }}
            />
          ) : null}
          <div className="pn-acts">
            {panel.dirty ? <span className="pn-dirty">Unsaved changes</span> : null}
            {locked ? (
              <span className="pn-lock">Saving and moving wait until the connection is back.</span>
            ) : null}
            <span className="sp" />
            <button
              type="button"
              className="btn"
              ref={moveButton}
              data-panel-move=""
              aria-label={`Move ${id}`}
              aria-haspopup="menu"
              aria-expanded={menuOpen}
              disabled={moveDisabled}
              onClick={() => {
                setMenuOpen((open) => !open);
              }}
            >
              <Icon name="move" />
              Move
            </button>
            <button
              type="submit"
              className="btn primary"
              ref={saveButton}
              disabled={!panel.canSave}
            >
              {saving ? "Saving" : "Save"}
            </button>
          </div>
        </footer>
      </form>
    );
  }

  return createPortal(
    <div
      className="panel"
      ref={panelBox}
      role="dialog"
      aria-labelledby={headingId}
      tabIndex={-1}
      data-card-panel={id}
      onKeyDown={onKeyDown}
    >
      <header className="pn-head">
        <h2 id={headingId} ref={heading} tabIndex={-1} data-panel-heading="">
          <span className="mono pn-id">{id}</span>
          {title === undefined ? null : <> {title}</>}
        </h2>
        <button type="button" className="btn" onClick={requestClose}>
          Close
        </button>
      </header>
      {body}
    </div>,
    root,
  );
}
