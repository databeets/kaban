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
