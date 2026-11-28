import type { LaneSlug } from "../lanes";

/** Moving a card out of one of these asks the owner first. */
export function leavesGate(from: LaneSlug): boolean {
  return from === "approve" || from === "verify";
}

/** The confirm control's name: what the move means as a decision. */
export function decisionName(from: LaneSlug, to: LaneSlug): string {
  if (from === "approve") {
    if (to === "implement") return "Approve";
    if (to === "propose" || to === "inbox") return "Send back";
    if (to === "archive") return "Drop";
    return "Move";
  }
  if (from === "verify") {
    if (to === "archive") return "Accept";
    if (to === "implement") return "Reject";
    return "Move";
  }
  return "Move";
}

/** The sentence under the confirmation's title (visual copy from the approved mock-up). */
export function decisionText(from: LaneSlug, to: LaneSlug, waitsOn: readonly string[]): string {
  const wait =
    to === "implement" && waitsOn.length > 0
      ? ` It waits in Blocked until ${waitsOn.join(" and ")} reach Archive.`
      : "";
  if (from === "approve") {
    if (to === "implement")
      return `Approving starts the build: an agent picks the card up in Implement.${wait}`;
    if (to === "propose") return "Back to Propose: an agent revises the proposal.";
    if (to === "inbox") return "Back to Inbox, to be triaged again.";
    if (to === "archive") return "Archived without being built. Nothing is deleted.";
    return "Leaves Approve without approving it; no build starts.";
  }
  if (to === "archive") return "Accepting marks the work as done and moves it to Archive.";
  if (to === "implement") return `Back to Implement: an agent builds it again.${wait}`;
  return "Leaves Verify without accepting the work.";
}
