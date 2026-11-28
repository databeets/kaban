export type Route =
  { kind: "root" } | { kind: "board"; key: string } | { kind: "other"; path: string };

/** `/` and `/index.html` are the root; `/boards/<key>` names a board; anything else is not ours. */
export function parsePath(pathname: string): Route {
  if (pathname === "/" || pathname === "/index.html") return { kind: "root" };
  const match = /^\/boards\/([^/]+)\/?$/.exec(pathname);
  if (match?.[1] !== undefined) {
    try {
      return { kind: "board", key: decodeURIComponent(match[1]) };
    } catch {
      return { kind: "other", path: pathname };
    }
  }
  return { kind: "other", path: pathname };
}

export function boardPath(key: string): string {
  return `/boards/${encodeURIComponent(key)}`;
}

export function pushPath(path: string): void {
  window.history.pushState(null, "", path);
}

/** Changes the address without adding a history entry. */
export function replacePath(path: string): void {
  window.history.replaceState(null, "", path);
}
