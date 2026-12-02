import type { Card } from "../api/types";
import { compareCardIds } from "../api/ids";
import type { LaneKind, Workflow } from "../workflow/types";
import { addDaysIsoDate, formatIsoDate, parseIsoDate, todayIsoDate } from "./schedule";

export type TimelineZoom = "week" | "month";

export const ZOOM_DAY_PX: Record<TimelineZoom, number> = {
  week: 40,
  month: 14,
};

const WEEKDAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"] as const;
const MONTHS_SHORT = [
  "Jan",
  "Feb",
  "Mar",
  "Apr",
  "May",
  "Jun",
  "Jul",
  "Aug",
  "Sep",
  "Oct",
  "Nov",
  "Dec",
] as const;

export interface TimelineRow {
  card: Card;
  depth: number;
  hasChildren: boolean;
  expanded: boolean;
  childCount: number;
  laneName: string;
  laneKind: LaneKind;
  startDay: number;
  dueDay: number;
  startIso: string;
  dueIso: string;
  isAggregated: boolean;
  isMilestone: boolean;
  isOverdue: boolean;
}

export interface TimelineHierarchy {
  rows: TimelineRow[];
  unscheduled: Card[];
}

interface TreeNode {
  card: Card;
  children: TreeNode[];
  explicitStart: number | null;
  explicitDue: number | null;
  startDay: number | null;
  dueDay: number | null;
  isAggregated: boolean;
  isMilestone: boolean;
}

function hasExplicitSchedule(card: Card): boolean {
  return parseIsoDate(card.start_date) !== null || parseIsoDate(card.due_date) !== null;
}

function sortNodes(nodes: TreeNode[]): void {
  nodes.sort((a, b) => {
    const aStart = a.startDay ?? Number.MAX_SAFE_INTEGER;
    const bStart = b.startDay ?? Number.MAX_SAFE_INTEGER;
    if (aStart !== bStart) return aStart - bStart;
    const aDue = a.dueDay ?? aStart;
    const bDue = b.dueDay ?? bStart;
    if (aDue !== bDue) return aDue - bDue;
    return compareCardIds(a.card.id, b.card.id);
  });
  for (const node of nodes) sortNodes(node.children);
}

/**
 * Builds the flat ordered rows for the Timeline left tree and canvas tracks, respecting collapsed
 * parents, computing aggregated date spans for parents lacking explicit dates, and gathering all
 * cards without dates (and not acting as scheduled parents) into `unscheduled`.
 */
export function buildTimelineHierarchy(
  cards: readonly Card[],
  workflow: Workflow,
  collapsedIds: ReadonlySet<string>,
  nowMs: number,
): TimelineHierarchy {
  const byId = new Map<string, Card>(cards.map((c) => [c.id, c]));
  const laneMap = new Map(workflow.lanes.map((l) => [l.slug, l]));
  const childrenMap = new Map<string, Card[]>();
  const roots: Card[] = [];

  for (const card of cards) {
    if (card.parent_id !== null && card.parent_id !== card.id && byId.has(card.parent_id)) {
      const list = childrenMap.get(card.parent_id);
      if (list === undefined) childrenMap.set(card.parent_id, [card]);
      else list.push(card);
    } else {
      roots.push(card);
    }
  }

  const unscheduled: Card[] = [];
  const todayDay = parseIsoDate(todayIsoDate(nowMs)) as number;

  function buildNode(card: Card, ancestors: Set<string>): TreeNode | null {
    const rawChildren = childrenMap.get(card.id) ?? [];
    const childNodes: TreeNode[] = [];
    for (const child of rawChildren) {
      if (ancestors.has(child.id)) continue;
      const nextAncestors = new Set(ancestors);
      nextAncestors.add(child.id);
      const built = buildNode(child, nextAncestors);
      if (built !== null) childNodes.push(built);
    }

    const explicitStart = parseIsoDate(card.start_date);
    const explicitDue = parseIsoDate(card.due_date);

    let startDay: number | null = null;
    let dueDay: number | null = null;
    let isAggregated = false;
    let isMilestone = false;

    if (explicitStart !== null && explicitDue !== null) {
      startDay = explicitStart;
      dueDay = explicitDue;
      isMilestone = explicitStart === explicitDue;
    } else if (explicitStart !== null) {
      startDay = explicitStart;
      dueDay = explicitStart;
      isMilestone = true;
    } else if (explicitDue !== null) {
      startDay = explicitDue;
      dueDay = explicitDue;
      isMilestone = true;
    } else if (childNodes.length > 0) {
      let minStart = Number.POSITIVE_INFINITY;
      let maxDue = Number.NEGATIVE_INFINITY;
      for (const child of childNodes) {
        if (child.startDay !== null) minStart = Math.min(minStart, child.startDay);
        if (child.dueDay !== null) maxDue = Math.max(maxDue, child.dueDay);
      }
      if (Number.isFinite(minStart) && Number.isFinite(maxDue)) {
        startDay = minStart;
        dueDay = maxDue;
        isAggregated = true;
        isMilestone = minStart === maxDue;
      }
    }

    if (startDay === null || dueDay === null) {
      unscheduled.push(card);
      return null;
    }

    return {
      card,
      children: childNodes,
      explicitStart,
      explicitDue,
      startDay,
      dueDay,
      isAggregated,
      isMilestone,
    };
  }

  const rootNodes: TreeNode[] = [];
  for (const root of roots) {
    const built = buildNode(root, new Set([root.id]));
    if (built !== null) rootNodes.push(built);
  }
  sortNodes(rootNodes);
  unscheduled.sort((a, b) => compareCardIds(a.id, b.id));

  const rows: TimelineRow[] = [];
  function flatten(node: TreeNode, depth: number): void {
    const lane = laneMap.get(node.card.lane);
    const laneKind: LaneKind = lane?.kind ?? "queue";
    const laneName = lane?.name ?? node.card.lane;
    const startDay = node.startDay as number;
    const dueDay = node.dueDay as number;
    const expanded = !collapsedIds.has(node.card.id);
    const dueCheckDay = node.explicitDue ?? (node.isAggregated ? dueDay : null);
    const isOverdue =
      laneKind !== "done" &&
      ((node.explicitDue !== null && node.explicitDue < todayDay) ||
        (dueCheckDay !== null && dueCheckDay < todayDay && !hasExplicitSchedule(node.card)));

    rows.push({
      card: node.card,
      depth,
      hasChildren: node.children.length > 0,
      expanded,
      childCount: node.children.length,
      laneName,
      laneKind,
      startDay,
      dueDay,
      startIso: formatIsoDate(startDay),
      dueIso: formatIsoDate(dueDay),
      isAggregated: node.isAggregated,
      isMilestone: node.isMilestone,
      isOverdue,
    });
    if (expanded) {
      for (const child of node.children) flatten(child, depth + 1);
    }
  }
  for (const rootNode of rootNodes) flatten(rootNode, 0);

  return { rows, unscheduled };
}

export interface TimelineWindow {
  rangeStartDay: number;
  rangeEndDay: number;
  totalDays: number;
  todayDay: number;
}

/** Computes the timeline date bounds covering today and every visible scheduled row with padding. */
export function computeTimelineWindow(
  rows: readonly TimelineRow[],
  zoom: TimelineZoom,
  nowMs: number,
): TimelineWindow {
  const todayDay = parseIsoDate(todayIsoDate(nowMs)) as number;
  let minDay = todayDay;
  let maxDay = todayDay;
  for (const row of rows) {
    minDay = Math.min(minDay, row.startDay);
    maxDay = Math.max(maxDay, row.dueDay);
  }
  const padBefore = zoom === "week" ? 7 : 14;
  const padAfter = zoom === "week" ? 21 : 45;
  const rangeStartDay = minDay - padBefore;
  const rangeEndDay = Math.max(maxDay + padAfter, rangeStartDay + (zoom === "week" ? 28 : 60));
  return {
    rangeStartDay,
    rangeEndDay,
    totalDays: rangeEndDay - rangeStartDay + 1,
    todayDay,
  };
}

export interface TimelineTick {
  key: string;
  leftPx: number;
  widthPx: number;
  label: string;
  subLabel?: string;
  isWeekend?: boolean;
  isToday?: boolean;
}

export interface MonthSpan {
  key: string;
  leftPx: number;
  widthPx: number;
  label: string;
}

/** Builds month headers and either day ticks (Week zoom) or week ticks (Month zoom). */
export function buildTimelineTicks(
  window: TimelineWindow,
  zoom: TimelineZoom,
): { months: MonthSpan[]; ticks: TimelineTick[] } {
  const dayPx = ZOOM_DAY_PX[zoom];
  const months: MonthSpan[] = [];
  const ticks: TimelineTick[] = [];

  let currentMonthKey = "";
  let monthStartIndex = 0;

  for (let i = 0; i < window.totalDays; i += 1) {
    const day = window.rangeStartDay + i;
    const date = new Date(day * 86_400_000);
    const year = date.getUTCFullYear();
    const month = date.getUTCMonth();
    const dom = date.getUTCDate();
    const dow = date.getUTCDay();
    const monthKey = `${String(year)}-${String(month + 1)}`;

    if (monthKey !== currentMonthKey) {
      if (currentMonthKey !== "") {
        const spanDays = i - monthStartIndex;
        const prevDate = new Date((window.rangeStartDay + monthStartIndex) * 86_400_000);
        months.push({
          key: currentMonthKey,
          leftPx: monthStartIndex * dayPx,
          widthPx: spanDays * dayPx,
          label: `${MONTHS_SHORT[prevDate.getUTCMonth()] ?? ""} ${String(prevDate.getUTCFullYear())}`,
        });
      }
      currentMonthKey = monthKey;
      monthStartIndex = i;
    }

    if (zoom === "week") {
      ticks.push({
        key: formatIsoDate(day),
        leftPx: i * dayPx,
        widthPx: dayPx,
        label: String(dom),
        subLabel: WEEKDAYS[dow] ?? "",
        isWeekend: dow === 0 || dow === 6,
        isToday: day === window.todayDay,
      });
    } else if (dow === 1 || i === 0) {
      const remaining = window.totalDays - i;
      const daysUntilNextMon = dow === 1 ? 7 : dow === 0 ? 1 : 8 - dow;
      const span = Math.min(remaining, i === 0 ? daysUntilNextMon : 7);
      ticks.push({
        key: formatIsoDate(day),
        leftPx: i * dayPx,
        widthPx: span * dayPx,
        label: `${MONTHS_SHORT[month] ?? ""} ${String(dom)}`,
      });
    }
  }

  if (currentMonthKey !== "") {
    const spanDays = window.totalDays - monthStartIndex;
    const lastDate = new Date((window.rangeStartDay + monthStartIndex) * 86_400_000);
    months.push({
      key: currentMonthKey,
      leftPx: monthStartIndex * dayPx,
      widthPx: spanDays * dayPx,
      label: `${MONTHS_SHORT[lastDate.getUTCMonth()] ?? ""} ${String(lastDate.getUTCFullYear())}`,
    });
  }

  return { months, ticks };
}

export type DragMode = "move" | "start" | "end";

/**
 * Computes new `(start_date, due_date)` strings when dragging a bar (`move`), its left edge
 * (`start`), or its right edge (`end`) by `deltaDays`, enforcing `start_date <= due_date`.
 */
export function applyScheduleDrag({
  startDate,
  dueDate,
  mode,
  deltaDays,
}: {
  startDate: string | null;
  dueDate: string | null;
  mode: DragMode;
  deltaDays: number;
}): { start_date: string | null; due_date: string | null } {
  const validStart = parseIsoDate(startDate) !== null ? startDate : null;
  const validDue = parseIsoDate(dueDate) !== null ? dueDate : null;
  if (validStart === null && validDue === null) {
    return { start_date: null, due_date: null };
  }
  if (deltaDays === 0) {
    return { start_date: validStart, due_date: validDue };
  }
  if (mode === "move") {
    return {
      start_date: validStart === null ? null : addDaysIsoDate(validStart, deltaDays),
      due_date: validDue === null ? null : addDaysIsoDate(validDue, deltaDays),
    };
  }
  const anchorStart = validStart ?? validDue;
  const anchorDue = validDue ?? validStart;
  if (anchorStart === null || anchorDue === null) {
    return { start_date: null, due_date: null };
  }
  const startDay = parseIsoDate(anchorStart);
  const dueDay = parseIsoDate(anchorDue);
  if (startDay === null || dueDay === null) {
    return { start_date: null, due_date: null };
  }

  if (mode === "start") {
    const nextStart = Math.min(startDay + deltaDays, dueDay);
    return { start_date: formatIsoDate(nextStart), due_date: anchorDue };
  }
  const nextDue = Math.max(dueDay + deltaDays, startDay);
  return { start_date: anchorStart, due_date: formatIsoDate(nextDue) };
}
