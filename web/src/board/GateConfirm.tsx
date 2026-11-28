import { useEffect, useRef } from "react";
import type { Card } from "../api/types";
import { laneDef, laneName } from "../lanes";
import type { LaneSlug } from "../lanes";
import { Icon } from "../ui/Icon";
import { decisionName, decisionText } from "./gates";

const WIDTH = 300;

/**
 * The in-page confirmation for a move out of Approve or Verify: a non-modal `<dialog>` next to the
 * target lane, with the confirm control named for the decision. Enter confirms, Escape cancels.
 */
export function GateConfirm({
  card,
  from,
  to,
  waitsOn,
  locked,
  onConfirm,
  onCancel,
}: {
  card: Card;
  from: LaneSlug;
  to: LaneSlug;
  waitsOn: readonly string[];
  /** The live connection is down: the move cannot be sent until it is back. */
  locked: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const confirm = useRef<HTMLButtonElement>(null);
  const verb = decisionName(from, to);

  useEffect(() => {
    confirm.current?.focus();
    // Sit beside the target lane; the position goes through the CSSOM, which the policy allows.
    const element = dialog.current;
    const lane = document.querySelector(`[data-lane="${to}"]`);
    if (element !== null && lane !== null) {
      const box = lane.getBoundingClientRect();
      let left = box.right + 12;
      if (left + WIDTH > window.innerWidth - 12) left = box.left - WIDTH - 12;
      left = Math.max(12, Math.min(window.innerWidth - WIDTH - 12, left));
      element.style.setProperty("--cf-left", `${String(left)}px`);
      element.style.setProperty("--cf-top", `${String(Math.max(60, box.top + 46))}px`);
    }
  }, [to]);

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

  const tag = (lane: LaneSlug) =>
    `cf-lane k-${laneDef(lane).kind === "plain" ? "plain" : laneDef(lane).kind === "archive" ? "done" : laneDef(lane).kind}`;
  return (
    <>
      <div className="confirm-wrap" onClick={onCancel} />
      <dialog ref={dialog} open className="confirm" aria-label={`${verb} ${card.id}`}>
        <div className="cf-route">
          <span className={tag(from)}>{laneName(from)}</span>
          <Icon name="arrow" />
          <span className={tag(to)}>{laneName(to)}</span>
        </div>
        <div className="cf-title">
          <span className="mono">{card.id}</span> {card.title}
        </div>
        <p className="cf-text">{decisionText(from, to, waitsOn)}</p>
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
