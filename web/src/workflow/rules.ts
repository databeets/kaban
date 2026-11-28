import type { ActorKind, LaneKind, LaneSlug, Workflow } from "./types";

/** The kind of actor a name counts as: an exact match on the workflow's lists, else an agent. */
export function actorKind(workflow: Workflow, name: string): ActorKind {
  if (workflow.actors.owner.includes(name)) return "owner";
  if (workflow.actors.dispatcher.includes(name)) return "dispatcher";
  return "agent";
}

/**
 * The slugs, in the workflow's order, of every lane other than `lane` that a card in `lane` may
 * be moved to by an actor of this kind. A transition matches when its `from` is the lane or `"*"`,
 * its `to` is the target, `"*"`, or `"@previous"` for the card's previous lane, and its `by`
 * lists the kind. This is the server's rule for a move.
 */
export function allowedTargets(
  workflow: Workflow,
  lane: LaneSlug,
  previousLane: LaneSlug | null,
  kind: ActorKind,
): LaneSlug[] {
  const matching = workflow.transitions.filter(
    (transition) =>
      (transition.from === lane || transition.from === "*") && transition.by.includes(kind),
  );
  return workflow.lanes
    .map((candidate) => candidate.slug)
    .filter(
      (target) =>
        target !== lane &&
        matching.some(
          (transition) =>
            transition.to === target ||
            transition.to === "*" ||
            (transition.to === "@previous" && target === previousLane),
        ),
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
