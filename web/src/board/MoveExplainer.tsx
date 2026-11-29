import { useEffect, useRef } from "react";
import type { Card } from "../api/types";
import type { DisallowedMove } from "../workflow/rules";
import type { ActorKind, Lane, LaneSlug } from "../workflow/types";
import { wordingFor } from "../workflow/wording";
import { Icon } from "../ui/Icon";

const WIDTH = 320;

function formatActors(actors: readonly ActorKind[]): string {
  if (actors.length === 0) return "another actor";
  if (actors.length === 1) return actors[0] ?? "another actor";
  if (actors.length === 2) return `${actors[0]} or ${actors[1]}`;
  return `${actors.slice(0, -1).join(", ")}, or ${actors.at(-1)}`;
}

/**
 * In-page popup explaining why a card could not be moved to a lane, anchored beside the
 * attempted target lane. Lists every allowed target from the card's current lane as clickable
 * buttons so the owner can pick a valid move directly.
 */
export function MoveExplainer({
  card,
  from,
  to,
  explanation,
  allowedLanes,
  nameOf,
  locked,
  onChoose,
  onDismiss,
}: {
  card: Card;
  from: Lane;
  to: Lane;
  explanation: DisallowedMove;
  allowedLanes: readonly Lane[];
  nameOf: (slug: LaneSlug) => string;
  locked: boolean;
  onChoose: (target: LaneSlug) => void;
  onDismiss: () => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const dismiss = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    dismiss.current?.focus();
    // Sit beside the attempted target lane; the position goes through the CSSOM, which CSP allows.
    const element = dialog.current;
    const lane = document.querySelector(`[data-lane="${to.slug}"]`);
    if (element !== null && lane !== null) {
      const box = lane.getBoundingClientRect();
      let left = box.right + 12;
      if (left + WIDTH > window.innerWidth - 12) left = box.left - WIDTH - 12;
      left = Math.max(12, Math.min(window.innerWidth - WIDTH - 12, left));
      element.style.setProperty("--cf-left", `${String(left)}px`);
      element.style.setProperty("--cf-top", `${String(Math.max(60, box.top + 46))}px`);
    }
  }, [to.slug]);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.preventDefault();
        onDismiss();
      }
    };
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("keydown", onKey);
    };
  }, [onDismiss]);

  const tag = (lane: Lane) => `cf-lane k-${wordingFor(lane).tone}`;
  const { reason } = explanation;

  return (
    <>
      <div className="confirm-wrap" onClick={onDismiss} />
      <dialog
        ref={dialog}
        open
        className="confirm move-explainer"
        aria-label={`Cannot move ${card.id} to ${to.name}`}
      >
        <div className="cf-route">
          <span className={tag(from)}>
            <bdi>{from.name}</bdi>
          </span>
          <Icon name="arrow" />
          <span className="me-blocked" aria-hidden="true">
            ✕
          </span>
          <span className="sr-only">cannot move to</span>
          <Icon name="arrow" />
          <span className={tag(to)}>
            <bdi>{to.name}</bdi>
          </span>
        </div>
        <div className="cf-title">
          <span className="mono">{card.id}</span> <bdi>{card.title}</bdi>
        </div>
        <p className="cf-text">
          {reason.kind === "wrong-actor" ? (
            <>
              Only {formatActors(reason.allowedActors)} can move cards from <bdi>{from.name}</bdi>{" "}
              to <bdi>{to.name}</bdi> (you are acting as {explanation.actorKind}).
            </>
          ) : reason.previousRule !== undefined ? (
            reason.previousRule.previousLane !== null ? (
              <>
                The workflow does not allow moving cards from <bdi>{from.name}</bdi> to{" "}
                <bdi>{to.name}</bdi>. Returning to the previous lane only sends this card back to{" "}
                <bdi>{nameOf(reason.previousRule.previousLane)}</bdi>.
              </>
            ) : (
              <>
                The workflow does not allow moving cards from <bdi>{from.name}</bdi> to{" "}
                <bdi>{to.name}</bdi> (this card has no previous lane to return to).
              </>
            )
          ) : (
            <>
              The workflow does not allow moving cards from <bdi>{from.name}</bdi> to{" "}
              <bdi>{to.name}</bdi>.
            </>
          )}
        </p>
        {allowedLanes.length > 0 ? (
          <div className="me-allowed">
            <div className="me-label">
              Allowed moves from <bdi>{from.name}</bdi>
            </div>
            <div className="me-targets">
              {allowedLanes.map((target) => (
                <button
                  key={target.slug}
                  type="button"
                  className="btn me-target"
                  disabled={locked}
                  onClick={() => {
                    onChoose(target.slug);
                  }}
                >
                  <bdi>{target.name}</bdi>
                </button>
              ))}
            </div>
          </div>
        ) : (
          <p className="me-none">
            {explanation.otherActorsFromLane.length > 0 ? (
              <>
                No moves from <bdi>{from.name}</bdi> are allowed for {explanation.actorKind} (only{" "}
                {formatActors(explanation.otherActorsFromLane)} can move cards out).
              </>
            ) : (
              <>
                No moves from <bdi>{from.name}</bdi> are allowed in this workflow.
              </>
            )}
          </p>
        )}
        <div className="cf-acts">
          <button type="button" className="btn" ref={dismiss} onClick={onDismiss}>
            Got it
            <span className="kbd" aria-hidden="true">
              esc
            </span>
          </button>
        </div>
      </dialog>
    </>
  );
}
