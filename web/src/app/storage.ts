// Every read and write is inside try: storage can be missing in a WebView or a private window.

export function readStored(key: string): string | null {
  try {
    return window.localStorage.getItem(key);
  } catch {
    return null;
  }
}

export function writeStored(key: string, value: string): void {
  try {
    window.localStorage.setItem(key, value);
  } catch {
    // The page keeps working with this session's choice.
  }
}

export type BoardViewMode = "board" | "timeline";

export const STORAGE_KEYS = {
  recentBoards: "kaban.recentBoards",
  density: "kaban.density",
  theme: "kaban.theme",
  boardViewPrefix: "kaban.boardView.",
} as const;

export function readBoardViewMode(boardKey: string): BoardViewMode | null {
  const raw = readStored(`${STORAGE_KEYS.boardViewPrefix}${boardKey}`);
  return raw === "board" || raw === "timeline" ? raw : null;
}

export function writeBoardViewMode(boardKey: string, mode: BoardViewMode): void {
  writeStored(`${STORAGE_KEYS.boardViewPrefix}${boardKey}`, mode);
}
