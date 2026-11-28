// The access token for a server with identity on: kept in this origin's local storage, or, when
// the browser refuses site storage, for the open page only. Every storage access is inside try.
//
// A token is taken, kept and sent only on a page whose address has the host 127.0.0.1, or is
// HTTPS. Over plain HTTP elsewhere (`localhost` included, which may resolve to ::1, where the
// Kaban server does not listen and another local program could) the page holds no token at all.

export const TOKEN_STORAGE_KEY = "kaban.accessToken";
export const TOKEN_PATTERN = /^kaban_[0-9a-f]{64}$/;
const PROBE_KEY = "kaban.storageProbe";

/** The token kept for this page when storage cannot keep it. */
let pageOnly: string | null = null;

/** True when this text has the token form: `kaban_` and 64 lowercase hexadecimal characters. */
export function isToken(text: string): boolean {
  return TOKEN_PATTERN.test(text);
}

/** True when this page's address may hold a token: host 127.0.0.1, or HTTPS. */
export function tokenAllowedHere(): boolean {
  return window.location.protocol === "https:" || window.location.hostname === "127.0.0.1";
}

/** This page at 127.0.0.1: the same port, path and query, over plain HTTP. */
export function tokenAddress(): string {
  const { port, pathname, search } = window.location;
  return `http://127.0.0.1${port === "" ? "" : `:${port}`}${pathname}${search}`;
}

/** True when a token saved now would be remembered: a write to storage succeeds. */
export function storageWorks(): boolean {
  try {
    window.localStorage.setItem(PROBE_KEY, "1");
    window.localStorage.removeItem(PROBE_KEY);
    return true;
  } catch {
    return false;
  }
}

/** The token held, or null. A stored value without the token form is not a token. */
export function getToken(): string | null {
  if (!tokenAllowedHere()) return null; // storage is not even read
  if (pageOnly !== null) return pageOnly;
  try {
    const stored = window.localStorage.getItem(TOKEN_STORAGE_KEY);
    if (stored !== null && isToken(stored)) return stored;
  } catch {
    // Storage refused: nothing kept there.
  }
  return null;
}

/** Keeps the token, replacing any held one. Call it with a value that has the token form. */
export function saveToken(token: string): void {
  if (!isToken(token) || !tokenAllowedHere()) return;
  try {
    window.localStorage.setItem(TOKEN_STORAGE_KEY, token);
    pageOnly = null;
  } catch {
    pageOnly = token;
    // An older token may still be stored; it must not come back after a reload.
    try {
      window.localStorage.removeItem(TOKEN_STORAGE_KEY);
    } catch {
      // Storage refused altogether.
    }
  }
}

/** Removes the token from the page and from storage. */
export function forgetToken(): void {
  pageOnly = null;
  try {
    window.localStorage.removeItem(TOKEN_STORAGE_KEY);
  } catch {
    // Nothing was stored.
  }
}
