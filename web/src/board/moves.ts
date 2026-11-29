import { ACTOR, failureText } from "../api/client";
import type { ApiResult } from "../api/client";
import type { Card } from "../api/types";
import { isolate } from "../ui/isolate";
import { actorKind, allowedTargets } from "../workflow/rules";
import type { LaneSlug, Workflow } from "../workflow/types";
import { leavesGate } from "./gates";

/**
 * The pure part of a move, shared by the board and the overview: which lanes are offered, whether
 * the owner is asked first, and what an answer means. (The request itself, with the revision when
 * the mover knows one, is the client's `moveCard`.) The effects (putting a tile
 * back, reading cards or a workflow again, notices) stay with whoever made the move.
 */

/**
 * The lanes the workflow lets the app move a card in `lane` to, in the workflow's order; none for
 * a lane the workflow does not have.
 */
export function moveTargets(
  workflow: Workflow,
  lane: LaneSlug,
  previousLane: LaneSlug | null,
): LaneSlug[] {
  if (!workflow.lanes.some((candidate) => candidate.slug === lane)) return [];
  return allowedTargets(workflow, lane, previousLane, actorKind(workflow, ACTOR));
}

/** A move out of `from` asks the owner first (the gate confirmation). */
export function asksFirst(workflow: Workflow, from: LaneSlug): boolean {
  return leavesGate(workflow, from);
}

/** What the page says after a move succeeded, for the status region. */
export function movedText(id: string, laneName: string): string {
  return `${id} moved to ${isolate(laneName)}`;
}

/** What a move's answer means for whoever made it. */
export type MoveOutcome =
  | { ok: true; card: Card }
  | {
      ok: false;
      /** The notice to show, naming the card. */
      notice: string;
      /** The server answered: what the page shows of the card may be out of date. */
      rereadCards: boolean;
      /** The server refused the move for its rules (403 or 409): the workflow may be out of date. */
      rereadWorkflow: boolean;
    };

export function moveOutcome(
  id: string,
  result: ApiResult<Card>,
  /** The address advice of `web-app-shell`, for a 403 or 421. */
  advice: () => string,
): MoveOutcome {
  if (result.ok) return { ok: true, card: result.value };
  const extra = result.kind === "address" ? ` ${advice()}` : "";
  return {
    ok: false,
    notice: `${id} was not moved: ${failureText(result)}${extra}`,
    rereadCards: result.kind !== "unreachable",
    rereadWorkflow:
      (result.kind === "address" && result.status === 403) ||
      (result.kind === "refused" && result.status === 409),
  };
}
