export const MAX_SHOWN = 8;
export const MAX_RECENT = 20;

/**
 * The boards the top bar shows: the current one, then the most recently opened others that still
 * exist, topped up in key order, finally sorted by key so the buttons keep their places.
 */
export function shownBoards(
  allKeys: readonly string[],
  recent: readonly string[],
  current: string | null,
): string[] {
  const existing = new Set(allKeys);
  const chosen: string[] = [];
  const take = (key: string) => {
    if (chosen.length < MAX_SHOWN && existing.has(key) && !chosen.includes(key)) chosen.push(key);
  };
  if (current !== null) take(current);
  for (const key of recent) take(key);
  for (const key of [...allKeys].sort()) take(key);
  return chosen.sort();
}

/** Puts a board first in the recency list, once, keeping at most 20 keys. */
export function pushRecent(recent: readonly string[], key: string): string[] {
  return [key, ...recent.filter((candidate) => candidate !== key)].slice(0, MAX_RECENT);
}

export function parseRecent(raw: string | null): string[] {
  if (raw === null) return [];
  try {
    const parsed: unknown = JSON.parse(raw);
    if (!Array.isArray(parsed)) return [];
    return parsed.filter((item): item is string => typeof item === "string").slice(0, MAX_RECENT);
  } catch {
    return [];
  }
}

/** The board `/` opens: the most recent one that still exists, else the first by key. */
export function defaultBoard(allKeys: readonly string[], recent: readonly string[]): string | null {
  const existing = new Set(allKeys);
  const remembered = recent.find((key) => existing.has(key));
  return remembered ?? [...allKeys].sort()[0] ?? null;
}
