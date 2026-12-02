import type { Card, CardMovedEvent } from "../api/types";
import type { LaneSlug } from "../workflow/types";

export function makeCard(overrides: Partial<Card> & { id: string }): Card {
  return {
    board: "alpha",
    title: `Card ${overrides.id}`,
    lane: "inbox",
    type: null,
    goal: null,
    impact: null,
    urgency: null,
    source: null,
    repo: null,
    change: null,
    depends_on: [],
    ai_budget_usd: null,
    external_ref: null,
    start_date: null,
    due_date: null,
    parent_id: null,
    revision: 1,
    previous_lane: null,
    created: "2026-01-01T00:00:00Z",
    updated: "2026-01-01T00:00:00Z",
    ...overrides,
  };
}

export function makeEvent(
  card: string,
  lane: LaneSlug,
  revision: number,
  overrides: Partial<CardMovedEvent> = {},
): CardMovedEvent {
  return {
    id: `evt-${card}-${String(revision)}`,
    at: "2026-01-02T00:00:00Z",
    source: "board",
    kind: "card.moved",
    board: "alpha",
    card,
    lane,
    from: null,
    revision,
    key: `${card}:${lane}:${String(revision)}`,
    actor: "agent:test",
    ...overrides,
  };
}

/** A timestamp in the API's form, this long before the page's current time. */
export function iso(msAgo: number): string {
  return new Date(Date.now() - msAgo).toISOString().replace(/\.\d+Z$/, "Z");
}
