import type { ActorKind, LaneKind, LaneSlug, Workflow } from "./types";

/** The kind of actor a name counts as: an exact match on the workflow's lists, else an agent. */
export function actorKind(workflow: Workflow, name: string): ActorKind {
  if (workflow.actors.owner.includes(name)) return "owner";
  if (workflow.actors.dispatcher.includes(name)) return "dispatcher";
  return "agent";
}

function outcomeTargets(workflow: Workflow, lane: LaneSlug): Set<LaneSlug> {
  const entry = workflow.outcomes?.[lane];
  if (entry === undefined) return new Set();
  const targets = new Set<LaneSlug>();
  for (const target of [entry.done, entry["needs-input"], entry.failed]) {
    if (target !== null) targets.add(target);
  }
  return targets;
}

/**
 * The slugs, in the workflow's order, of every lane other than `lane` that a card in `lane` may
 * be moved to by an actor of this kind. An `owner` may move between any two distinct lanes on
 * the board. Outcomes on an `agent` lane imply dispatcher moves to those targets, and transitions
 * match when `from` is the lane or `"*"`, `to` is the target, `"*"`, or `"@previous"` for the
 * card's previous lane, and `by` lists the kind. This mirrors the server's `Workflow.check_move`.
 */
export function allowedTargets(
  workflow: Workflow,
  lane: LaneSlug,
  previousLane: LaneSlug | null,
  kind: ActorKind,
): LaneSlug[] {
  if (!workflow.lanes.some((candidate) => candidate.slug === lane)) return [];
  if (kind === "owner") {
    return workflow.lanes.map((candidate) => candidate.slug).filter((target) => target !== lane);
  }
  const implied = kind === "dispatcher" ? outcomeTargets(workflow, lane) : new Set<LaneSlug>();
  const matching = workflow.transitions.filter(
    (transition) =>
      (transition.from === lane || transition.from === "*") && transition.by.includes(kind),
  );
  return workflow.lanes
    .map((candidate) => candidate.slug)
    .filter(
      (target) =>
        target !== lane &&
        (implied.has(target) ||
          matching.some(
            (transition) =>
              transition.to === target ||
              transition.to === "*" ||
              (transition.to === "@previous" && target === previousLane),
          )),
    );
}

/**
 * The nearest allowed lane from `lane` in the workflow's order: `step` is 1 for the right and
 * -1 for the left. Nothing when there is none.
 */
export function neighbourTarget(
  workflow: Workflow,
  allowed: readonly LaneSlug[],
  lane: LaneSlug,
  step: 1 | -1,
): LaneSlug | undefined {
  const slugs = workflow.lanes.map((candidate) => candidate.slug);
  for (let at = slugs.indexOf(lane) + step; at >= 0 && at < slugs.length; at += step) {
    const slug = slugs[at];
    if (slug !== undefined && allowed.includes(slug)) return slug;
  }
  return undefined;
}

/** The slugs of the workflow's lanes of this kind. */
export function lanesOfKind(workflow: Workflow, kind: LaneKind): Set<LaneSlug> {
  return new Set(workflow.lanes.filter((lane) => lane.kind === kind).map((lane) => lane.slug));
}

/** A lane's name in the workflow, or `undefined` for a slug it does not have. */
export function laneNameIn(workflow: Workflow, slug: LaneSlug): string | undefined {
  return workflow.lanes.find((lane) => lane.slug === slug)?.name;
}

const ALL_ACTOR_KINDS: readonly ActorKind[] = ["owner", "dispatcher", "agent"];

/** Why a move from one lane to another is not allowed under the workflow's rules. */
export type DisallowedReason =
  | { kind: "wrong-actor"; allowedActors: ActorKind[] }
  | {
      kind: "no-transition";
      /** Present when a transition from the lane uses `"@previous"` for this actor kind. */
      previousRule?: { previousLane: LaneSlug | null };
    };

export interface DisallowedMove {
  from: LaneSlug;
  to: LaneSlug;
  actorKind: ActorKind;
  reason: DisallowedReason;
  /** The lanes, in workflow order, that `actorKind` may move the card to from `from`. */
  allowed: LaneSlug[];
  /** Other actor kinds that have at least one allowed move out of `from`. */
  otherActorsFromLane: ActorKind[];
}

/**
 * Explains why moving a card from `from` to `to` is disallowed for `kind`, mirroring the server's
 * `Workflow.check_move` rules. Returns `null` for a same-lane or allowed move.
 */
export function explainDisallowedMove(
  workflow: Workflow,
  from: LaneSlug,
  to: LaneSlug,
  previousLane: LaneSlug | null,
  kind: ActorKind,
): DisallowedMove | null {
  if (from === to) return null;
  if (
    kind === "owner" &&
    workflow.lanes.some((lane) => lane.slug === from) &&
    workflow.lanes.some((lane) => lane.slug === to)
  ) {
    return null;
  }
  const outcomeAllows = outcomeTargets(workflow, from).has(to);
  if (kind === "dispatcher" && outcomeAllows) return null;
  const matching = workflow.transitions.filter(
    (transition) =>
      (transition.from === from || transition.from === "*") &&
      (transition.to === to ||
        transition.to === "*" ||
        (transition.to === "@previous" && previousLane !== null && to === previousLane)),
  );
  if (matching.some((transition) => transition.by.includes(kind))) return null;

  const allowed = allowedTargets(workflow, from, previousLane, kind);
  const otherActorsFromLane = ALL_ACTOR_KINDS.filter(
    (other) => other !== kind && allowedTargets(workflow, from, previousLane, other).length > 0,
  );

  let reason: DisallowedReason;
  if (matching.length > 0 || outcomeAllows) {
    const allowedActors = ALL_ACTOR_KINDS.filter(
      (candidate) =>
        candidate === "owner" ||
        (candidate === "dispatcher" && outcomeAllows) ||
        matching.some((transition) => transition.by.includes(candidate)),
    );
    reason = { kind: "wrong-actor", allowedActors };
  } else {
    const hasPreviousRule = workflow.transitions.some(
      (transition) =>
        (transition.from === from || transition.from === "*") &&
        transition.to === "@previous" &&
        transition.by.includes(kind),
    );
    reason = hasPreviousRule
      ? { kind: "no-transition", previousRule: { previousLane } }
      : { kind: "no-transition" };
  }

  return {
    from,
    to,
    actorKind: kind,
    reason,
    allowed,
    otherActorsFromLane,
  };
}
