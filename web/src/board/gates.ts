import { lanesOfKind } from "../workflow/rules";
import type { LaneSlug, Workflow } from "../workflow/types";
import { NEVER_ASKS } from "../workflow/wording";

/**
 * Moving a card out of a gate lane asks the owner first, except out of `needs-input`, which never
 * asked.
 */
export function leavesGate(workflow: Workflow, from: LaneSlug): boolean {
  return from !== NEVER_ASKS && lanesOfKind(workflow, "gate").has(from);
}
