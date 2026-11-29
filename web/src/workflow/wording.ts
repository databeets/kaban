import type { Lane, LaneKind, LaneSlug } from "./types";

/** How a lane is coloured; the colours are today's, so the default board keeps its look. */
export type Tone = "plain" | "gate" | "ask" | "done";

export interface Wording {
  /** The line under the header in Comfortable; empty for none. */
  sub: string;
  /** The tag in the header (visual only). */
  tag?: string;
  /** The shorter name the lane navigator shows (visual only). */
  short: string;
  emptyTitle: string;
  emptyHint: string;
  /** Shown in an open lane of kind `done` that has no card finished in the last week. */
  quiet: string;
  tone: Tone;
}

const QUIET = "Nothing in the last 7 days.";

/** Wording of the eight lanes of the default workflow, by slug and the kind they have there. */
const DEFAULT_LANES: Record<string, { kind: LaneKind; wording: Wording }> = {
  backlog: {
    kind: "queue",
    wording: {
      sub: "Parked for later, not yet queued",
      short: "Backlog",
      emptyTitle: "Backlog is empty",
      emptyHint: "Move cards here to park them for later.",
      quiet: QUIET,
      tone: "plain",
    },
  },
  inbox: {
    kind: "queue",
    wording: {
      sub: "New signals, not yet triaged",
      short: "Inbox",
      emptyTitle: "Inbox is clear",
      emptyHint: "Signals from chat, pull requests and incidents land here.",
      quiet: QUIET,
      tone: "plain",
    },
  },
  propose: {
    kind: "agent",
    wording: {
      sub: "Agents draft a plan or spec",
      short: "Propose",
      emptyTitle: "No proposals in progress",
      emptyHint: "Drag a card here to ask an agent for a proposal.",
      quiet: QUIET,
      tone: "plain",
    },
  },
  approve: {
    kind: "gate",
    wording: {
      sub: "You approve or send back",
      tag: "Your gate",
      short: "Approve",
      emptyTitle: "Nothing to approve",
      emptyHint: "Proposals that need your yes arrive here.",
      quiet: QUIET,
      tone: "gate",
    },
  },
  implement: {
    kind: "agent",
    wording: {
      sub: "Agents build",
      short: "Implement",
      emptyTitle: "Nothing being built",
      emptyHint: "Approved cards move here.",
      quiet: QUIET,
      tone: "plain",
    },
  },
  verify: {
    kind: "gate",
    wording: {
      sub: "You check the evidence",
      tag: "Your gate",
      short: "Verify",
      emptyTitle: "Nothing to verify",
      emptyHint: "Built work waits here for your check.",
      quiet: QUIET,
      tone: "gate",
    },
  },
  "needs-input": {
    kind: "gate",
    wording: {
      sub: "An agent asked you something",
      tag: "Your answer",
      short: "Input",
      emptyTitle: "No agent is waiting on you",
      emptyHint: "Questions from agents park their card here.",
      quiet: QUIET,
      tone: "ask",
    },
  },
  archive: {
    kind: "done",
    wording: {
      sub: "Finished work",
      short: "Archive",
      emptyTitle: "Archive is empty",
      emptyHint: "Finished cards end up here.",
      quiet: "Nothing archived in the last 7 days.",
      tone: "done",
    },
  },
};

const HINTS: Record<LaneKind, string> = {
  queue: "Cards wait here until someone moves them.",
  agent: "Cards here are for an agent to work on.",
  gate: "Cards here wait for your decision.",
  waiting: "Cards here wait on something outside the board.",
  done: "Finished cards end up here.",
};

/**
 * The words around a lane: today's for the seven lanes of the default workflow, when both the
 * slug and the kind match, and plain ones that fit any workflow for every other lane.
 */
export function wordingFor(lane: Pick<Lane, "slug" | "name" | "kind">): Wording {
  const known = DEFAULT_LANES[lane.slug];
  if (known?.kind === lane.kind) return known.wording;
  const tone: Tone = lane.kind === "gate" ? "gate" : lane.kind === "done" ? "done" : "plain";
  return {
    sub: "",
    ...(lane.kind === "gate" ? { tag: "Your gate" } : {}),
    short: lane.name,
    emptyTitle: `${lane.name} is empty`,
    emptyHint: HINTS[lane.kind],
    quiet: QUIET,
    tone,
  };
}

/** The lane that never asks for a confirmation when a card leaves it, although it is a gate. */
export const NEVER_ASKS = "needs-input";

/** The agent lane that always shows its Blocked section, also when it holds no blocked card. */
export const ALWAYS_BLOCKED_SECTION = "implement";

/**
 * The confirm control's name: what a move out of a gate means as a decision. The words are tied
 * to the gate lanes with the slugs `approve` and `verify`; every other gate says `Move`.
 */
export function decisionName(from: LaneSlug, to: LaneSlug): string {
  if (from === "approve") {
    if (to === "implement") return "Approve";
    if (to === "propose" || to === "inbox") return "Send back";
    if (to === "backlog") return "Park";
    if (to === "archive") return "Drop";
    return "Move";
  }
  if (from === "verify") {
    if (to === "land") return "Land";
    if (to === "archive") return "Accept";
    if (to === "implement") return "Reject";
    if (to === "propose" || to === "inbox") return "Send back";
    if (to === "backlog") return "Park";
    return "Move";
  }
  return "Move";
}

/** A piece of a sentence: plain words, or the name of a lane, which comes from the server. */
export type Part = string | { lane: string };

/**
 * The sentence under the confirmation's title (visual copy from the approved mock-up), in parts so
 * that lane names can be shown isolated for text direction. Today's sentences stay for the gates
 * `approve` and `verify`, with the workflow's own names for the lanes they speak of; any other
 * gate says where the card goes. `waitsOn` are the numbers of the open dependencies the card
 * would wait on, and `nameOf` gives a lane's name in the workflow.
 */
export function decisionParts(
  from: Pick<Lane, "slug" | "name">,
  to: Pick<Lane, "slug" | "name" | "kind">,
  waitsOn: readonly string[],
  nameOf: (slug: LaneSlug) => string,
): Part[] {
  const ids = waitsOn.join(" and ");
  if (from.slug !== "approve" && from.slug !== "verify") {
    const wait: Part[] =
      to.kind === "agent" && waitsOn.length > 0
        ? [" It waits in Blocked in ", { lane: to.name }, ` until ${ids} reach a done lane.`]
        : [];
    return ["Leaves ", { lane: from.name }, " for ", { lane: to.name }, ".", ...wait];
  }
  const wait: Part[] =
    (to.slug === "implement" || to.slug === "land") && waitsOn.length > 0
      ? [` It waits in Blocked until ${ids} reach `, { lane: nameOf("archive") }, "."]
      : [];
  if (from.slug === "approve") {
    if (to.slug === "implement") {
      return [
        "Approving starts the build: an agent picks the card up in ",
        { lane: nameOf("implement") },
        ".",
        ...wait,
      ];
    }
    if (to.slug === "propose") {
      return ["Back to ", { lane: nameOf("propose") }, ": an agent revises the proposal."];
    }
    if (to.slug === "inbox")
      return ["Back to ", { lane: nameOf("inbox") }, ", to be triaged again."];
    if (to.slug === "backlog")
      return ["Parked in ", { lane: nameOf("backlog") }, " for later; no build starts."];
    if (to.slug === "archive") return ["Archived without being built. Nothing is deleted."];
    return ["Leaves ", { lane: from.name }, " without approving it; no build starts."];
  }
  if (to.slug === "land") {
    return [
      "Approving starts landing: an agent picks the card up in ",
      { lane: nameOf("land") },
      ".",
      ...wait,
    ];
  }
  if (to.slug === "archive") {
    return ["Accepting marks the work as done and moves it to ", { lane: nameOf("archive") }, "."];
  }
  if (to.slug === "implement") {
    return ["Back to ", { lane: nameOf("implement") }, ": an agent builds it again.", ...wait];
  }
  if (to.slug === "propose") {
    return ["Back to ", { lane: nameOf("propose") }, ": an agent revises the proposal."];
  }
  if (to.slug === "inbox") {
    return ["Back to ", { lane: nameOf("inbox") }, ", to be triaged again."];
  }
  if (to.slug === "backlog") {
    return ["Parked in ", { lane: nameOf("backlog") }, " for later without accepting the work."];
  }
  return ["Leaves ", { lane: from.name }, " without accepting the work."];
}

/** The sentence as plain text. */
export function decisionText(
  from: Pick<Lane, "slug" | "name">,
  to: Pick<Lane, "slug" | "name" | "kind">,
  waitsOn: readonly string[],
  nameOf: (slug: LaneSlug) => string,
): string {
  return decisionParts(from, to, waitsOn, nameOf)
    .map((part) => (typeof part === "string" ? part : part.lane))
    .join("");
}
