export type Route =
  | { kind: "root" }
  | { kind: "board"; key: string }
  /** A board with the panel open for one card; `id` is whatever the address holds. */
  | { kind: "card"; key: string; id: string }
  /** The overview of all boards. */
  | { kind: "overview" }
  /** The overview with the panel open for one card of one board. */
  | { kind: "overviewCard"; key: string; id: string }
  | { kind: "other"; path: string };

function decode(part: string): string | null {
  try {
    return decodeURIComponent(part);
  } catch {
    return null;
  }
}

/**
 * `/` and `/index.html` are the root; `/boards/<key>` names a board; `/boards/<key>/cards/<id>`
 * names a board with a card open; `/overview` is the overview and
 * `/overview/boards/<key>/cards/<id>` the overview with a card open; anything else is not ours.
 */
export function parsePath(pathname: string): Route {
  if (pathname === "/" || pathname === "/index.html") return { kind: "root" };
  if (pathname === "/overview" || pathname === "/overview/") return { kind: "overview" };
  if (pathname.startsWith("/overview/")) {
    const inner = parsePath(pathname.slice("/overview".length));
    return inner.kind === "card"
      ? { kind: "overviewCard", key: inner.key, id: inner.id }
      : { kind: "other", path: pathname };
  }
  const cardMatch = /^\/boards\/([^/]+)\/cards\/([^/]+)\/?$/.exec(pathname);
  if (cardMatch?.[1] !== undefined && cardMatch[2] !== undefined) {
    const key = decode(cardMatch[1]);
    const id = decode(cardMatch[2]);
    if (key !== null && id !== null) return { kind: "card", key, id };
    return { kind: "other", path: pathname };
  }
  const match = /^\/boards\/([^/]+)\/?$/.exec(pathname);
  if (match?.[1] !== undefined) {
    const key = decode(match[1]);
    if (key !== null) return { kind: "board", key };
  }
  return { kind: "other", path: pathname };
}

/**
 * The key of the board a route shows, if it shows one. The overview shows no board, not even with
 * a card of one open: it neither counts as opening that board nor changes which one `/` opens.
 */
export function routeBoardKey(route: Route): string | null {
  return route.kind === "board" || route.kind === "card" ? route.key : null;
}

/** The route is the overview, with or without a card open. */
export function isOverviewRoute(
  route: Route,
): route is Extract<Route, { kind: "overview" | "overviewCard" }> {
  return route.kind === "overview" || route.kind === "overviewCard";
}

export function overviewPath(): string {
  return "/overview";
}

export function overviewCardPath(key: string, id: string): string {
  return `${overviewPath()}${cardPath(key, id)}`;
}

export function boardPath(key: string): string {
  return `/boards/${encodeURIComponent(key)}`;
}

export function cardPath(key: string, id: string): string {
  return `${boardPath(key)}/cards/${encodeURIComponent(id)}`;
}

export function pushPath(path: string): void {
  window.history.pushState(null, "", path);
}

/** Changes the address without adding a history entry. */
export function replacePath(path: string): void {
  window.history.replaceState(null, "", path);
}
