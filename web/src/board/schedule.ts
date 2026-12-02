import type { Card } from "../api/types";
import type { LaneKind } from "../workflow/types";

export const DATE_PATTERN = /^[0-9]{4}-[0-9]{2}-[0-9]{2}$/;
const DAY_MS = 86_400_000;
const DUE_SOON_DAYS = 3;
const MONTHS = [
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

/** Parses a strict `YYYY-MM-DD` calendar date into whole UTC days since epoch, or `null` if invalid. */
export function parseIsoDate(value: string | null | undefined): number | null {
  if (value === null || value === undefined || !DATE_PATTERN.test(value)) return null;
  const year = Number(value.slice(0, 4));
  const month = Number(value.slice(5, 7));
  const day = Number(value.slice(8, 10));
  if (month < 1 || month > 12 || day < 1 || day > 31) return null;
  const ms = Date.UTC(year, month - 1, day);
  const check = new Date(ms);
  if (
    check.getUTCFullYear() !== year ||
    check.getUTCMonth() !== month - 1 ||
    check.getUTCDate() !== day
  ) {
    return null;
  }
  return Math.floor(ms / DAY_MS);
}

/** Formats a UTC day number back into `YYYY-MM-DD`. */
export function formatIsoDate(day: number): string {
  const date = new Date(day * DAY_MS);
  const two = (n: number) => String(n).padStart(2, "0");
  return `${String(date.getUTCFullYear())}-${two(date.getUTCMonth() + 1)}-${two(date.getUTCDate())}`;
}

/** Shifts a `YYYY-MM-DD` string by `deltaDays`, returning `null` if input is invalid. */
export function addDaysIsoDate(isoDate: string, deltaDays: number): string | null {
  const parsed = parseIsoDate(isoDate);
  if (parsed === null) return null;
  return formatIsoDate(parsed + deltaDays);
}

/** Local calendar date (`YYYY-MM-DD`) at `nowMs`. */
export function todayIsoDate(nowMs: number): string {
  const date = new Date(nowMs);
  const two = (n: number) => String(n).padStart(2, "0");
  return `${String(date.getFullYear())}-${two(date.getMonth() + 1)}-${two(date.getDate())}`;
}

/** Short human date (`Dec 15`, or `2027-01-05` if invalid fallback). */
export function formatShortDate(isoDate: string): string {
  const parsed = parseIsoDate(isoDate);
  if (parsed === null) return isoDate;
  const date = new Date(parsed * DAY_MS);
  const monthName = MONTHS[date.getUTCMonth()] ?? "";
  return `${monthName} ${String(date.getUTCDate())}`;
}

export type DateTone = "overdue" | "due-soon" | "scheduled";

export interface ScheduleMarker {
  tone: DateTone;
  label: string;
  title: string;
  description: string;
}

/**
 * Computes the date badge shown on a board card when `start_date` or `due_date` is set.
 * Non-`done` cards are flagged red (`overdue`) when `due_date < today` and amber (`due-soon`)
 * within `DUE_SOON_DAYS` days of `today`.
 */
export function scheduleMarker(
  card: Pick<Card, "start_date" | "due_date">,
  laneKind: LaneKind | undefined,
  nowMs: number,
): ScheduleMarker | null {
  const start = parseIsoDate(card.start_date) !== null ? card.start_date : null;
  const due = parseIsoDate(card.due_date) !== null ? card.due_date : null;
  if (start === null && due === null) return null;

  const titleParts: string[] = [];
  if (start !== null) titleParts.push(`Start ${start}`);
  if (due !== null) titleParts.push(`Due ${due}`);
  const title = titleParts.join(" · ");

  let tone: DateTone = "scheduled";
  let label = "";
  let description = "";

  if (due !== null) {
    const dueDay = parseIsoDate(due) as number;
    const todayDay = parseIsoDate(todayIsoDate(nowMs)) as number;
    const diff = dueDay - todayDay;
    const shortDue = formatShortDate(due);
    if (laneKind !== "done" && diff < 0) {
      tone = "overdue";
      label = `Overdue · ${shortDue}`;
      description = `Overdue, due ${due}`;
    } else if (laneKind !== "done" && diff <= DUE_SOON_DAYS) {
      tone = "due-soon";
      label = diff === 0 ? "Due today" : `Due ${shortDue}`;
      description = diff === 0 ? `Due today (${due})` : `Due soon (${due})`;
    } else {
      label = `Due ${shortDue}`;
      description = `Due ${due}`;
    }
  } else if (start !== null) {
    const shortStart = formatShortDate(start);
    label = `Starts ${shortStart}`;
    description = `Starts ${start}`;
  }

  return { tone, label, title, description };
}

/**
 * Returns every descendant card ID under `rootId` (via `parent_id` links), guarded against cycles,
 * so choosing any of them as parent is prevented.
 */
export function descendantIdsOf(cards: readonly Card[], rootId: string): Set<string> {
  const childrenByParent = new Map<string, string[]>();
  for (const card of cards) {
    if (card.parent_id !== null && card.parent_id !== "") {
      const list = childrenByParent.get(card.parent_id);
      if (list === undefined) childrenByParent.set(card.parent_id, [card.id]);
      else list.push(card.id);
    }
  }
  const found = new Set<string>();
  const queue = [...(childrenByParent.get(rootId) ?? [])];
  while (queue.length > 0) {
    const next = queue.pop();
    if (next === undefined || next === rootId || found.has(next)) continue;
    found.add(next);
    const grandChildren = childrenByParent.get(next);
    if (grandChildren !== undefined) queue.push(...grandChildren);
  }
  return found;
}
