import { useEffect, useRef } from "react";
import type { Card } from "../api/types";
import type { Lane, LaneSlug } from "../workflow/types";
import { decisionName, decisionParts, wordingFor } from "../workflow/wording";
import { Icon } from "../ui/Icon";

const WIDTH = 300;

/**
 * The in-page confirmation for a move out of a gate lane: a non-modal `<dialog>` next to the
 * target lane, with the confirm control named for the decision. Enter confirms, Escape cancels.
 */
export function GateConfirm({
  card,
  from,
  to,
  waitsOn,
  nameOf,
  locked,
  anchor,
  mayWait = false,
  onConfirm,
  onCancel,
}: {
  card: Card;
  from: Lane;
  to: Lane;
  waitsOn: readonly string[];
  /** A lane's name in the workflow. */
  nameOf: (slug: LaneSlug) => string;
  /** The live connection is down: the move cannot be sent until it is back. */
  locked: boolean;
  /** The element to sit beside, by selector; the target lane when not given. */
  anchor?: string;
  /**
   * The card has dependencies whose lanes the page does not know: say that it may wait in
   * Blocked, instead of naming the ones it waits on.
   */
  mayWait?: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const confirm = useRef<HTMLButtonElement>(null);
  const verb = decisionName(from.slug, to.slug);

  useEffect(() => {
    confirm.current?.focus();
    // Sit beside the target lane; the position goes through the CSSOM, which the policy allows.
    const element = dialog.current;
    const lane = document.querySelector(anchor ?? `[data-lane="${to.slug}"]`);
    if (element !== null && lane !== null) {
      const box = lane.getBoundingClientRect();
      let left = box.right + 12;
      if (left + WIDTH > window.innerWidth - 12) left = box.left - WIDTH - 12;
      left = Math.max(12, Math.min(window.innerWidth - WIDTH - 12, left));
      element.style.setProperty("--cf-left", `${String(left)}px`);
      element.style.setProperty("--cf-top", `${String(Math.max(60, box.top + 46))}px`);
    }
  }, [to.slug, anchor]);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.preventDefault();
        onCancel();
      }
    };
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("keydown", onKey);
    };
  }, [onCancel]);

  const tag = (lane: Lane) => `cf-lane k-${wordingFor(lane).tone}`;
  return (
    <>
      <div className="confirm-wrap" onClick={onCancel} />
      <dialog ref={dialog} open className="confirm" aria-label={`${verb} ${card.id}`}>
        <div className="cf-route">
          <span className={tag(from)}>
            <bdi>{from.name}</bdi>
          </span>
          <Icon name="arrow" />
          <span className={tag(to)}>
            <bdi>{to.name}</bdi>
          </span>
        </div>
        <div className="cf-title">
          <span className="mono">{card.id}</span> <bdi>{card.title}</bdi>
        </div>
        <p className="cf-text">
          {decisionParts(from, to, waitsOn, nameOf).map((part, at) =>
            typeof part === "string" ? part : <bdi key={at}>{part.lane}</bdi>,
          )}
          {mayWait && to.kind === "agent"
            ? " It has dependencies, so it may wait in Blocked until they reach a done lane."
            : null}
        </p>
        {locked ? (
          <p className="cf-lock" role="alert">
            The connection to the Kaban server is down, so this move cannot be sent until the
            connection is back. You can cancel.
          </p>
        ) : null}
        <div className="cf-acts">
          <button
            type="button"
            className="btn primary"
            ref={confirm}
            disabled={locked}
            onClick={onConfirm}
          >
            {verb}
            <span className="kbd" aria-hidden="true">
              ⏎
            </span>
          </button>
          <button type="button" className="btn" onClick={onCancel}>
            Cancel
            <span className="kbd" aria-hidden="true">
              esc
            </span>
          </button>
        </div>
      </dialog>
    </>
  );
}
