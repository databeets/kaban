/** `$8` for a whole number of dollars, `$2.50` otherwise. */
export function formatBudget(value: number): string {
  return Number.isInteger(value) ? `$${String(value)}` : `$${value.toFixed(2)}`;
}

/** The part of a repo after its last `/`. */
export function repoName(repo: string): string {
  return repo.slice(repo.lastIndexOf("/") + 1);
}

/** The id's number without its four-letter prefix. */
export function idNumber(id: string): string {
  return id.slice(id.indexOf("-") + 1);
}

/** A stable palette class for a goal's colour: g1 to g8 take the first eight, others are hashed. */
export function goalClass(goal: string): string {
  const named = /^g([1-8])$/.exec(goal);
  if (named?.[1] !== undefined) return `goal-c${String(Number(named[1]) - 1)}`;
  let hash = 0;
  for (const char of goal) hash = (hash * 31 + (char.codePointAt(0) ?? 0)) >>> 0;
  return `goal-c${String(hash % 8)}`;
}

export type SourceKind = "chat" | "pr" | "alert" | "link";

export function sourceKind(source: string): SourceKind {
  if (/slack|chat|message/i.test(source)) return "chat";
  if (/\/pull\/|\bpr\b|pull request/i.test(source)) return "pr";
  if (/incident|alert|pager/i.test(source)) return "alert";
  return "link";
}

/** A short relative time for a timestamp, for the Comfortable card footer. */
export function relativeTime(iso: string, now: number): string {
  const seconds = Math.max(0, (now - Date.parse(iso)) / 1000);
  if (seconds < 45) return "just now";
  if (seconds < 3600) return `${String(Math.round(seconds / 60))}m ago`;
  if (seconds < 86400) return `${String(Math.round(seconds / 3600))}h ago`;
  return `${String(Math.round(seconds / 86400))}d ago`;
}

/** A selector for the card element with this id; ids are checked where data enters, and quoted here. */
export function cardSelector(id: string): string {
  return `[data-card-id="${id.replace(/["\\]/g, "\\$&")}"]`;
}

/** A timestamp as local date and time, `YYYY-MM-DD HH:MM`, for the card panel. */
export function formatStamp(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  const two = (value: number) => String(value).padStart(2, "0");
  return `${String(date.getFullYear())}-${two(date.getMonth() + 1)}-${two(date.getDate())} ${two(date.getHours())}:${two(date.getMinutes())}`;
}

/**
 * Local wall-clock time: `HH:MM` when on the same local date as `nowMs`, otherwise `YYYY-MM-DD HH:MM`.
 */
export function formatLocalTime(iso: string, nowMs?: number): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  const two = (value: number) => String(value).padStart(2, "0");
  if (nowMs !== undefined) {
    const ref = new Date(nowMs);
    if (
      date.getFullYear() === ref.getFullYear() &&
      date.getMonth() === ref.getMonth() &&
      date.getDate() === ref.getDate()
    ) {
      return `${two(date.getHours())}:${two(date.getMinutes())}`;
    }
  }
  return formatStamp(iso);
}

/** True when `etaIso` is a valid ISO timestamp at or before `nowMs`. */
export function isEtaOverdue(etaIso: string, nowMs: number): boolean {
  const target = Date.parse(etaIso);
  return !Number.isNaN(target) && target <= nowMs;
}

/**
 * Formats remaining time until an ETA ISO timestamp (or how long overdue it is).
 * Future: `<1m`, `~12m`, `~1h`, `~1h 15m`. Past: `overdue`, `overdue 3m`, `overdue 1h 15m`.
 * Returns `null` for an invalid ISO string.
 */
export function formatEtaRemaining(etaIso: string, nowMs: number): string | null {
  const target = Date.parse(etaIso);
  if (Number.isNaN(target)) return null;
  const diffMs = target - nowMs;
  if (diffMs > 0) {
    if (diffMs < 60_000) return "<1m";
    const totalMinutes = Math.round(diffMs / 60_000);
    if (totalMinutes < 60) return `~${String(totalMinutes)}m`;
    const hours = Math.floor(totalMinutes / 60);
    const remMinutes = totalMinutes % 60;
    return remMinutes === 0 ? `~${String(hours)}h` : `~${String(hours)}h ${String(remMinutes)}m`;
  }
  const pastMs = -diffMs;
  if (pastMs < 60_000) return "overdue";
  const totalMinutes = Math.round(pastMs / 60_000);
  if (totalMinutes < 60) return `overdue ${String(totalMinutes)}m`;
  const hours = Math.floor(totalMinutes / 60);
  const remMinutes = totalMinutes % 60;
  return remMinutes === 0
    ? `overdue ${String(hours)}h`
    : `overdue ${String(hours)}h ${String(remMinutes)}m`;
}
