export type LaneSlug =
  "inbox" | "propose" | "approve" | "implement" | "verify" | "needs-input" | "archive";

export type LaneKind = "plain" | "gate" | "ask" | "archive";

export interface LaneDef {
  readonly slug: LaneSlug;
  /** The name shown in headers and read out by assistive technology. */
  readonly name: string;
  /** The shorter name the lane navigator shows. */
  readonly short: string;
  /** The owner's approval gates: moving a card out of one asks first. */
  readonly gate: boolean;
  readonly kind: LaneKind;
  /** The owner's tag in the header (visual only). */
  readonly tag?: string;
  /** One line under the header in Comfortable (visual only). */
  readonly sub: string;
}

/** The seven lanes in board order; Archive is the rail after the six lanes. */
export const LANES: readonly LaneDef[] = [
  {
    slug: "inbox",
    sub: "New signals, not yet triaged",
    name: "Inbox",
    short: "Inbox",
    gate: false,
    kind: "plain",
  },
  {
    slug: "propose",
    sub: "Agents draft a plan or spec",
    name: "Propose",
    short: "Propose",
    gate: false,
    kind: "plain",
  },
  {
    slug: "approve",
    sub: "You approve or send back",
    name: "Approve",
    short: "Approve",
    gate: true,
    kind: "gate",
    tag: "Your gate",
  },
  {
    slug: "implement",
    sub: "Agents build",
    name: "Implement",
    short: "Implement",
    gate: false,
    kind: "plain",
  },
  {
    slug: "verify",
    sub: "You check the evidence",
    name: "Verify",
    short: "Verify",
    gate: true,
    kind: "gate",
    tag: "Your gate",
  },
  {
    slug: "needs-input",
    sub: "An agent asked you something",
    name: "Needs input",
    short: "Input",
    gate: false,
    kind: "ask",
    tag: "Your answer",
  },
  {
    slug: "archive",
    sub: "Finished work",
    name: "Archive",
    short: "Archive",
    gate: false,
    kind: "archive",
  },
];

export const LANE_SLUGS: readonly LaneSlug[] = LANES.map((lane) => lane.slug);

export function laneDef(slug: LaneSlug): LaneDef {
  const lane = LANES.find((candidate) => candidate.slug === slug);
  if (lane === undefined) throw new Error(`unknown lane ${slug}`);
  return lane;
}

export function laneName(slug: LaneSlug): string {
  return laneDef(slug).name;
}

export function isLaneSlug(value: unknown): value is LaneSlug {
  return typeof value === "string" && LANE_SLUGS.some((slug) => slug === value);
}

/** The lanes in which cards wait on the owner. */
export const WAITING_LANES: readonly LaneSlug[] = ["approve", "verify", "needs-input"];
