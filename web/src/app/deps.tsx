import { createContext, useContext } from "react";
import { createClient } from "../api/client";
import type { Client } from "../api/client";
import type { EventSourceLike } from "../live/stream";

/** What the app reaches the outside world with; tests replace these. */
export interface Deps {
  client: Client;
  createSource: (url: string) => EventSourceLike;
}

export const defaultDeps: Deps = {
  client: createClient(),
  createSource: (url) => new EventSource(url),
};

export const DepsContext = createContext<Deps>(defaultDeps);

export function useDeps(): Deps {
  return useContext(DepsContext);
}

/** The text that tells the user which address to open when the server refuses this one. */
export function addressAdvice(): string {
  const port = window.location.port;
  const suffix = port === "" ? "" : `:${port}`;
  return `Open Kaban at http://127.0.0.1${suffix} or http://localhost${suffix}.`;
}
